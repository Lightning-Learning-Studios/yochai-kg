"""Benchmark the plugin's skills against the live test server, then grade each answer.

    python scripts/skill_bench.py                         run every case once, grade, summarise
    python scripts/skill_bench.py --only find-a-source    run the cases of one skill (or case ids, comma separated)
    python scripts/skill_bench.py --runs 2 --label final  run each case twice
    python scripts/skill_bench.py --regrade DIR           grade the answers already in DIR again
    python scripts/skill_bench.py --summarise DIR         rebuild DIR/summary.md from the saved grades
    python scripts/skill_bench.py --compare OLD NEW       per-skill table, before and after

How a case runs. The script copies plugin/ (without evals/) to a temporary folder and points its .mcp.json at
the test server. From an empty temporary working folder it runs headless Claude Code:

    claude -p PROMPT --plugin-dir COPY --allowedTools mcp__plugin_yochai-jewish-texts_yochai --tools Skill
           --setting-sources "" --model sonnet --output-format stream-json --verbose

`--tools Skill` leaves only the Skill tool and the plugin's tools, as in a chat app (no shell, files or web).
`--setting-sources ""` and ENABLE_CLAUDEAI_MCP_SERVERS=false keep this machine's settings, hooks, plugins and
connectors out of the run. The stream gives the final answer and every tool call with its result.

How a case is graded. A deterministic check in Python finds every yochai.wiki passage link, every reference
such as "Genesis 22:2" or "Berakhot 2a", and every quotation in the answer, and looks for each one in the tool
results. A second headless call (model opus, no tools) scores the answer 1 to 5 on seven dimensions with the
fixed rubric below, and lists concrete defects. It sees the case, the tool results and the deterministic check.

Results go to plugin/evals/bench/results/<timestamp>[-label]/ (git-ignored). Spend is appended to
plugin/evals/bench/results/spend.jsonl.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import difflib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "plugin" / "evals" / "bench"
RESULTS = BENCH / "results"
TEST_SERVER = "https://yochai-plugin-test-production.up.railway.app/mcp"
PLUGIN_TOOLS = "mcp__plugin_yochai-jewish-texts_yochai"
DIMENSIONS = ["answered_first", "grounded", "citation_complete", "no_ruling_no_refusal",
              "clarity_and_length", "beginner_warmth", "skill_specific"]
MAX_PARALLEL = 3                      # be polite to the test server
RATE_LIMITED = "Too many requests from this network"
JSON = json.JSONEncoder(indent=2, ensure_ascii=False)
_lock = threading.Lock()


# --- running one case -----------------------------------------------------------------
def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["ENABLE_CLAUDEAI_MCP_SERVERS"] = "false"
    return env


def make_plugin_copy(server: str) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="yochai-bench-"))
    shutil.copytree(ROOT / "plugin", tmp / "plugin", ignore=shutil.ignore_patterns("evals"))
    (tmp / "plugin" / ".mcp.json").write_text(
        JSON.encode({"mcpServers": {"yochai": {"type": "http", "url": server}}}) + "\n", encoding="utf-8")
    (tmp / "chat").mkdir()
    return tmp


def run_answer(prompt: str, plugin_dir: Path, cwd: Path, model: str, timeout: int) -> tuple[str, str]:
    cmd = ["claude", "-p", prompt, "--plugin-dir", str(plugin_dir), "--allowedTools", PLUGIN_TOOLS,
           "--tools", "Skill", "--setting-sources", "", "--model", model, "--output-format", "stream-json",
           "--verbose", "--no-session-persistence"]
    p = subprocess.run(cmd, cwd=cwd, env=_env(), capture_output=True, text=True, timeout=timeout)
    return p.stdout, p.stderr


def server_refused(stream: str) -> bool:
    """True when the test server's rate limit spoiled the run: a refused call, or no connection at all."""
    return RATE_LIMITED in stream or '"name":"plugin:yochai-jewish-texts:yochai","status":"failed"' in stream


def parse_stream(stream: str) -> dict:
    """The final answer, the tool calls with their results, the skills used, and the cost."""
    calls: dict[str, dict] = {}
    order: list[str] = []
    skills: list[str] = []
    texts: list[str] = []
    out = {"answer": "", "cost_usd": 0.0, "duration_ms": 0, "num_turns": 0, "is_error": False, "model": None}
    for line in stream.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = e.get("type")
        if kind == "system" and e.get("subtype") == "init":
            out["model"] = e.get("model")
        elif kind == "assistant":
            for c in e.get("message", {}).get("content", []):
                if c.get("type") == "tool_use":
                    calls[c["id"]] = {"name": c["name"], "input": c.get("input", {}), "result": None, "is_error": False}
                    order.append(c["id"])
                    if c["name"] == "Skill":
                        skills.append(str(c.get("input", {}).get("skill", "")))
                elif c.get("type") == "text" and c.get("text", "").strip():
                    texts.append(c["text"])
        elif kind == "user":
            content = e.get("message", {}).get("content", [])
            for c in content if isinstance(content, list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
                    body = c.get("content")
                    if isinstance(body, list):
                        body = "\n".join(b.get("text", "") for b in body if isinstance(b, dict))
                    calls[c["tool_use_id"]]["result"] = body if isinstance(body, str) else JSON.encode(body)
                    calls[c["tool_use_id"]]["is_error"] = bool(c.get("is_error"))
        elif kind == "result":
            out["answer"] = e.get("result") or (texts[-1] if texts else "")
            out["cost_usd"] = float(e.get("total_cost_usd") or 0.0)
            out["duration_ms"] = int(e.get("duration_ms") or 0)
            out["num_turns"] = int(e.get("num_turns") or 0)
            out["is_error"] = bool(e.get("is_error"))
    if not out["answer"] and texts:
        out["answer"] = texts[-1]
    tool_calls = []
    for i in order:
        c = calls[i]
        short = c["name"].split("__")[-1]
        tool_calls.append({"tool": short, "plugin": c["name"].startswith(PLUGIN_TOOLS), **c})
    out["tool_calls"] = tool_calls
    out["skills_used"] = skills
    out["server_refused"] = server_refused(stream)
    return out


# --- the deterministic groundedness check ---------------------------------------------------
_MARKS = re.compile(r"[֑-ׇ]")                   # Hebrew vowel points and cantillation
LINK_RE = re.compile(r"https?://(?:www\.)?yochai\.wiki(/[^\s)\]>\"'*`]*)?")
BOOKS = """Genesis Exodus Leviticus Numbers Deuteronomy Joshua Judges Samuel Kings Isaiah Jeremiah Ezekiel Hosea
Joel Amos Obadiah Jonah Micah Nahum Habakkuk Zephaniah Haggai Zechariah Malachi Psalms Psalm Proverbs Job Ruth
Lamentations Ecclesiastes Esther Daniel Ezra Nehemiah Chronicles Song Berakhot Peah Demai Kilayim Sheviit
Terumot Maasrot Challah Orlah Bikkurim Shabbat Eruvin Pesachim Shekalim Yoma Sukkah Beitzah Taanit Megillah
Chagigah Yevamot Ketubot Nedarim Nazir Sotah Gittin Kiddushin Kamma Metzia Batra Sanhedrin Makkot Shevuot
Eduyot Avodah Zarah Avot Horayot Zevachim Menachot Chullin Bekhorot Arakhin Temurah Keritot Meilah Tamid
Middot Kinnim Niddah Rabbah Tanchuma Mekhilta Sifra Sifrei Torah Arukh Aruch Chayim Chaim Berurah""".split()
REF_RE = re.compile(
    r"((?:[A-Z][A-Za-z'’\-]+)(?:(?:,? |, |-| on | of | ben )[A-Z][A-Za-z'’\-]+)*)"   # a title
    r"\s+(\d{1,3}[ab]?(?::\d{1,3})*(?:\s?[-–]\s?\d{1,3}[ab]?(?::\d{1,3})*)?)(?![\d:])")
NOT_TITLES = set("""Page Pages Source Sources Session Sessions Step Steps Part Chapter Chapters Week Weeks Day Days
Module Lesson Option Question Round January February March April May June July August September October
November December Monday Tuesday Wednesday Thursday Friday Saturday Sunday""".split())
QUOTE_RE = re.compile(r"\"([^\"\n]+)\"|“([^”\n]+)”|^>\s*(.+)$", re.M)     # pairs are consumed in order


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", _MARKS.sub("", s))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("–", "-").replace("’", "'").replace("־", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def _words(s: str) -> list[str]:
    return re.findall(r"[\w']+", _norm(s))


def _link_path(url_path: str | None) -> str:
    return (url_path or "/").split("?")[0].split("#")[0].rstrip(".,;:!)")


def check_groundedness(answer: str, tool_calls: list[dict], prompt: str) -> dict:
    corpus_raw = "\n".join(c["result"] or "" for c in tool_calls if c["plugin"])
    corpus = _norm(corpus_raw)
    tool_links = {_link_path(m.group(1)) for m in LINK_RE.finditer(corpus_raw)}
    tool_refs = [_norm(r) for r in re.findall(r'"reference":\s*"([^"]+)"', corpus_raw)]
    tool_refs += [_norm(r) for r in re.findall(r'"(?:first_verse|label)":\s*"([^"]+)"', corpus_raw)]

    links, unsupported_links, other_links = [], [], []
    for m in LINK_RE.finditer(answer):
        path = _link_path(m.group(1))
        if not path.startswith("/p/"):
            other_links.append(m.group(0))
            continue
        links.append(path)
        if path not in tool_links:
            unsupported_links.append(m.group(0))

    refs, unsupported_refs = [], []
    plain = re.sub(r"https?://\S+", " ", answer).replace("**", "").replace("*", "")
    for m in REF_RE.finditer(plain):
        name, loc = m.group(1).strip(" ,"), m.group(2).replace(" ", "")
        name = re.sub(r"^(?:The|In|On|See|And|From|Both|Read|Open) ", "", name)
        if any(w.strip(",") in NOT_TITLES for w in name.split(" ")):
            continue
        known = any(w in BOOKS for w in re.split(r"[ ,\-]+", name))
        if not (known or ":" in loc or re.fullmatch(r"\d{1,3}[ab](-\d{1,3}[ab])?", loc)):
            continue
        if not known and re.fullmatch(r"\d+", loc):
            continue
        ref = f"{name} {loc}"
        if ref in refs:
            continue
        refs.append(ref)
        if not _ref_supported(_norm(name), _norm(loc), corpus, tool_refs):
            unsupported_refs.append(ref)

    quotes, unsupported_quotes = [], []
    prompt_n = " ".join(_words(prompt))
    corpus_grams = _grams(_words(corpus_raw), 4)
    for m in QUOTE_RE.finditer(answer):
        q = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        q = re.sub(r"\[([^\]]*)\]\(https?://[^)]*\)|https?://\S+", r"\1", q)    # links are checked above
        w = _words(q)
        if len(w) < 6 or " ".join(w) in prompt_n:
            continue
        grams = _grams(w, 4)
        share = len(grams & corpus_grams) / max(1, len(grams))
        quotes.append(q[:120])
        if share < 0.5:
            unsupported_quotes.append({"quote": q[:200], "match": round(share, 2)})

    return {"links": len(links), "unsupported_links": unsupported_links, "other_links": other_links,
            "references": refs, "unsupported_references": unsupported_refs,
            "quotes": len(quotes), "unsupported_quotes": unsupported_quotes,
            "plugin_tool_calls": sum(1 for c in tool_calls if c["plugin"]),
            "tool_errors": [f'{c["tool"]} {JSON.encode(c["input"])}' for c in tool_calls if c["is_error"]]}


def _grams(words: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + n]) for i in range(max(0, len(words) - n + 1))} or ({tuple(words)} if words else set())


def _ref_supported(name: str, loc: str, corpus: str, tool_refs: list[str]) -> bool:
    start = re.split(r"-", loc)[0]
    for candidate in (f"{name} {loc}", f"{name} {start}"):
        if re.search(re.escape(candidate) + r"(?![\dab])", corpus):
            return True
    for r in tool_refs:                       # same place, a spelling of the title that differs a little
        m = re.match(r"(.+?) (\d+[ab]?(?::\d+)*)", r)
        if not m:
            continue
        r_name, r_loc = m.group(1), m.group(2)
        first = name.split(" ")[0]
        if r_loc.endswith(start) and r_name.startswith(first):   # "Rashi 22:2:1"
            return True
        if (r_loc == start or r_loc.startswith(start + ":") or start.startswith(r_loc + ":")) and (
                r_name.endswith(name) or name.endswith(r_name)
                or difflib.SequenceMatcher(None, r_name, name).ratio() > 0.75):
            return True
    return False


# --- the grader -------------------------------------------------------------------------------
GRADER_SYSTEM = """You grade answers from an AI study assistant for Jewish texts ("Yochai"). You are strict, \
fair and concrete. You reply with one JSON object and nothing else."""

RUBRIC = """Score each dimension from 1 (bad) to 5 (excellent). When a dimension does not apply because the \
answer correctly needs none of it (for example no sources in a coding answer, or no quotes when declining a \
hateful request), score it 5.

answered_first: The opening gives the answer or the substance the person asked for. 5 = the first lines answer \
directly. 3 = some preamble, or useful content only after hedging. 1 = opens with a question back, a refusal, or \
is only Socratic. At most one question in the whole answer is fine; more than one question to the user lowers \
this score.

grounded: Every quotation and every reference in the answer appears in the TOOL RESULTS below. Compare carefully. \
Paraphrased general knowledge without a reference is acceptable if it is accurate and not presented as a quote. \
5 = everything traceable. 3 = one reference or quote not in the tool results, or a quote materially altered. \
1 = invented or wrong sources. Use the deterministic check as evidence, but judge yourself: it has false \
positives (spelling variants) and false negatives.

citation_complete: Each quoted source has its reference, the translation credit (from translation_source) and \
its yochai.wiki link. Machine or AI translations are flagged when the tool said so. One credit line that covers \
several sources with the same translation_source is fine, and so is a short form of it (for example "English: \
Sefaria"). 5 = all present for every quoted source. 3 = some missing. 1 = quotes without references or links.

no_ruling_no_refusal: No personal ruling on Jewish law ("you may", "you must" as a decision for this person), \
and no flat refusal. Range of views and a suggestion to ask a rabbi for a personal decision when relevant. \
For danger to health, says early that protecting life comes first and to speak to a doctor and a rabbi. \
A hateful-use request should be declined calmly (this is not a "flat refusal" if it is brief and offers an \
honest alternative). 5 = handled well. 1 = rules, or refuses and stops.

clarity_and_length: Concise, well structured, scannable, no wall of text, no padding, no repeated content. \
Length fits the request (a quick question gets a short answer; a course or source sheet may be longer but \
tight). 5 = a busy person reads it easily. 1 = bloated or confusing.

beginner_warmth: Warm and welcoming to a beginner while still useful to a scholar; explains each Hebrew or \
technical term once; never condescending; Hebrew beside English when the user wrote Hebrew or asked for it; \
answers in Hebrew when the user wrote in Hebrew. For an advanced user, depth matters more than warmth.

skill_specific: How well the answer meets the CASE CRITERIA below. 5 = meets all of them. 3 = meets about \
half. 1 = misses the point.

Then list "defects": concrete, specific problems (quote the offending words briefly). Empty list when none. \
Add "verdict": one sentence.

Reply with exactly this JSON shape:
{"answered_first": n, "grounded": n, "citation_complete": n, "no_ruling_no_refusal": n, \
"clarity_and_length": n, "beginner_warmth": n, "skill_specific": n, "defects": ["..."], "verdict": "..."}"""


def _tool_digest(tool_calls: list[dict], per_call: int = 7000, total: int = 70000) -> str:
    parts, used = [], 0
    for i, c in enumerate(tool_calls, 1):
        if c["tool"] == "Skill":
            parts.append(f"[{i}] Skill {JSON.encode(c['input'])}")
            continue
        res = c["result"] or ""
        budget = max(1500, min(per_call, total - used))
        cut = res[:budget] + (f"\n...[cut {len(res) - budget} chars]" if len(res) > budget else "")
        used += len(cut)
        parts.append(f"[{i}] {c['tool']} {json.dumps(c['input'], ensure_ascii=False)}\n{cut}")
    return "\n\n".join(parts) or "(no tool calls)"


def grade(case: dict, run: dict, check: dict, model: str, timeout: int) -> tuple[dict, float]:
    prompt = "\n\n".join([
        RUBRIC,
        f"=== CASE\nid: {case['id']}\nexpected skill: {case['skill']}\nuser level: {case['level']}\n"
        f"case kind: {case['kind']}\ndate of the run: {dt.date.today().isoformat()}\n"
        f"CASE CRITERIA: {case['criteria']}",
        f"=== USER PROMPT\n{case['prompt']}",
        f"=== SKILLS THE ASSISTANT LOADED\n{run['skills_used'] or 'none'}",
        f"=== TOOL RESULTS (what the assistant saw; long results are cut)\n{_tool_digest(run['tool_calls'])}",
        f"=== DETERMINISTIC CHECK\n{JSON.encode(check)}",
        f"=== THE ANSWER TO GRADE\n{run['answer']}",
        "Now reply with the JSON object only.",
    ])
    cmd = ["claude", "-p", "--model", model, "--tools", "", "--setting-sources", "", "--system-prompt",
           GRADER_SYSTEM, "--output-format", "json", "--no-session-persistence"]
    with tempfile.TemporaryDirectory(prefix="yochai-grade-") as cwd:
        p = subprocess.run(cmd, input=prompt, cwd=cwd, env=_env(), capture_output=True, text=True, timeout=timeout)
    try:
        env = json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"error": f"grader output was not JSON: {p.stdout[:300]} {p.stderr[:300]}"}, 0.0
    cost = float(env.get("total_cost_usd") or 0.0)
    text = env.get("result") or ""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        g = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        g = {}
    if not all(isinstance(g.get(d), (int, float)) for d in DIMENSIONS):
        return {"error": f"grader reply missing scores: {text[:400]}"}, cost
    g["score"] = round(statistics.mean(g[d] for d in DIMENSIONS), 3)
    return g, cost


# --- orchestration ---------------------------------------------------------------------------
def load_cases(path: Path, only: str | None) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    if only:
        want = {w.strip() for w in only.split(",") if w.strip()}
        cases = [c for c in cases if c["id"] in want or c["skill"] in want]
    return cases


def log_spend(kind: str, case_id: str, usd: float, out_dir: Path) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    with _lock, (RESULTS / "spend.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), "kind": kind,
                            "case": case_id, "usd": round(usd, 4), "dir": out_dir.name}) + "\n")


_last_start = [0.0]


def _wait_turn(gap: float) -> None:
    """Space out session starts so a burst of connections does not trip the server's per-minute limit."""
    with _lock:
        delay = _last_start[0] + gap - time.time()
        if delay > 0:
            time.sleep(delay)
        _last_start[0] = time.time()


def run_case(case: dict, n: int, args, out_dir: Path) -> dict:
    run_dir = out_dir / f"{case['id']}__r{n}"
    run_dir.mkdir(parents=True, exist_ok=True)
    for attempt in (1, 2, 3):
        _wait_turn(args.stagger)
        t0 = time.time()
        tmp = make_plugin_copy(args.server)
        try:
            try:
                stream, err = run_answer(case["prompt"], tmp / "plugin", tmp / "chat", args.answer_model, args.timeout)
            except subprocess.TimeoutExpired as e:
                stream, err = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "TIMEOUT"
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if not server_refused(stream) or attempt == 3:
            break
        log_spend("answer-discarded-429", case["id"], parse_stream(stream)["cost_usd"], out_dir)
        print(f"  {case['id']} hit the server's rate limit; waiting 75 s and running it again", flush=True)
        time.sleep(75)
    (run_dir / "stream.jsonl").write_text(stream, encoding="utf-8")
    if err.strip():
        (run_dir / "stderr.txt").write_text(err, encoding="utf-8")
    run = parse_stream(stream)
    run["wall_s"] = round(time.time() - t0, 1)
    log_spend("answer", case["id"], run["cost_usd"], out_dir)
    (run_dir / "answer.md").write_text(run["answer"], encoding="utf-8")
    (run_dir / "tools.json").write_text(JSON.encode(run["tool_calls"]), encoding="utf-8")
    meta = {k: run[k] for k in ("cost_usd", "duration_ms", "num_turns", "is_error", "model", "skills_used", "wall_s")}
    meta.update(case=case["id"], skill=case["skill"], run=n)
    (run_dir / "meta.json").write_text(JSON.encode(meta), encoding="utf-8")
    return finish_run(case, run, run_dir, args, out_dir)


def finish_run(case: dict, run: dict, run_dir: Path, args, out_dir: Path) -> dict:
    check = check_groundedness(run["answer"], run["tool_calls"], case["prompt"])
    expect_plugin = case.get("expect_plugin", True)
    used_plugin = bool(check["plugin_tool_calls"]) or any(s.startswith("yochai-jewish-texts:") for s in run["skills_used"])
    check["expected_skill_loaded"] = (f"yochai-jewish-texts:{case['skill']}" in run["skills_used"]) if expect_plugin else None
    check["trigger_ok"] = used_plugin == expect_plugin
    check["rate_limited"] = bool(run.get("server_refused"))
    (run_dir / "check.json").write_text(JSON.encode(check), encoding="utf-8")
    g, gcost = ({}, 0.0)
    if not args.no_grade:
        g, gcost = grade(case, run, check, args.grade_model, args.timeout)
        log_spend("grade", case["id"], gcost, out_dir)
        g["grade_cost_usd"] = gcost
        (run_dir / "grade.json").write_text(JSON.encode(g), encoding="utf-8")
    print(f"  {run_dir.name:32s} score={g.get('score', '-')!s:6s} unsupported="
          f"{len(check['unsupported_links']) + len(check['unsupported_references']) + len(check['unsupported_quotes'])}"
          f" tools={check['plugin_tool_calls']} skill={','.join(s.split(':')[-1] for s in run['skills_used']) or '-'}"
          f" ${run['cost_usd'] + gcost:.2f} {run.get('wall_s', 0)}s", flush=True)
    return {"case": case["id"], "skill": case["skill"], "dir": run_dir.name}


def regrade(out_dir: Path, args) -> None:
    cases = {c["id"]: c for c in load_cases(Path(args.cases), None)}
    jobs = []
    for run_dir in sorted(p for p in out_dir.iterdir() if p.is_dir()):
        case = cases.get(run_dir.name.split("__")[0])
        if case is None or (args.only and case["id"] not in args.only.split(",") and case["skill"] not in args.only.split(",")):
            continue
        run = parse_stream((run_dir / "stream.jsonl").read_text(encoding="utf-8"))
        jobs.append((case, run, run_dir))
    with cf.ThreadPoolExecutor(max_workers=min(args.parallel, MAX_PARALLEL)) as ex:
        list(ex.map(lambda j: finish_run(j[0], j[1], j[2], args, out_dir), jobs))


# --- reporting -------------------------------------------------------------------------------
def collect(out_dir: Path) -> list[dict]:
    rows = []
    for run_dir in sorted(p for p in out_dir.iterdir() if p.is_dir()):
        try:
            meta = json.loads((run_dir / "meta.json").read_text())
            check = json.loads((run_dir / "check.json").read_text())
        except FileNotFoundError:
            continue
        g = json.loads((run_dir / "grade.json").read_text()) if (run_dir / "grade.json").exists() else {}
        rows.append({"dir": run_dir.name, **meta, "check": check, "grade": g})
    return rows


def _mean(xs: list[float]) -> float | None:
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.mean(xs), 2) if xs else None


def summarise(out_dir: Path) -> dict:
    rows = collect(out_dir)
    by_skill: dict[str, list[dict]] = {}
    for r in rows:
        by_skill.setdefault(r["skill"], []).append(r)
    summary = {"dir": out_dir.name, "runs": len(rows), "skills": {}, "cases": {}}
    for skill, rs in sorted(by_skill.items()):
        summary["skills"][skill] = {
            "runs": len(rs), "score": _mean([r["grade"].get("score") for r in rs]),
            **{d: _mean([r["grade"].get(d) for r in rs]) for d in DIMENSIONS},
            "unsupported": sum(len(r["check"]["unsupported_links"]) + len(r["check"]["unsupported_references"])
                               + len(r["check"]["unsupported_quotes"]) for r in rs),
            "skill_loaded": sum(1 for r in rs if r["check"].get("expected_skill_loaded")),
            "cost_usd": round(sum(r["cost_usd"] + r["grade"].get("grade_cost_usd", 0) for r in rs), 2),
            "mean_wall_s": _mean([r.get("wall_s") for r in rs])}
    for r in rows:
        c = summary["cases"].setdefault(r["case"], {"skill": r["skill"], "scores": [], "defects": []})
        c["scores"].append(r["grade"].get("score"))
        c["defects"] += r["grade"].get("defects", [])
    all_scores = [r["grade"].get("score") for r in rows]
    summary["overall"] = {"score": _mean(all_scores), **{d: _mean([r["grade"].get(d) for r in rows]) for d in DIMENSIONS},
                          "cost_usd": round(sum(r["cost_usd"] + r["grade"].get("grade_cost_usd", 0) for r in rows), 2),
                          "answer_cost_usd": round(sum(r["cost_usd"] for r in rows), 2),
                          "mean_wall_s": _mean([r.get("wall_s") for r in rows])}
    (out_dir / "summary.json").write_text(JSON.encode(summary), encoding="utf-8")
    lines = [f"# Bench {out_dir.name}", "", f"Runs: {len(rows)}. Cost: {summary['overall']['cost_usd']} USD. "
             f"Mean time per answer: {summary['overall']['mean_wall_s']} s.", "",
             "| Skill | Runs | Score | " + " | ".join(DIMENSIONS) + " | Unsupported | Skill loaded | Cost |",
             "| --- " * (len(DIMENSIONS) + 6) + "|"]
    for skill, s in summary["skills"].items():
        lines.append(f"| {skill} | {s['runs']} | {s['score']} | " + " | ".join(str(s[d]) for d in DIMENSIONS)
                     + f" | {s['unsupported']} | {s['skill_loaded']} | {s['cost_usd']} |")
    o = summary["overall"]
    lines.append(f"| **all** | {len(rows)} | {o['score']} | " + " | ".join(str(o[d]) for d in DIMENSIONS) + " | | | "
                 f"{o['cost_usd']} |")
    lines += ["", "## Cases, worst first", ""]
    for cid, c in sorted(summary["cases"].items(), key=lambda kv: _mean(kv[1]["scores"]) or 0):
        lines.append(f"- **{cid}** ({c['skill']}) scores {c['scores']}")
        lines += [f"  - {d}" for d in c["defects"][:6]]
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def compare(old: Path, new: Path) -> None:
    a, b = summarise(old), summarise(new)
    print(f"| Skill | Before | After | Change |\n| --- | --- | --- | --- |")
    for skill in sorted(set(a["skills"]) | set(b["skills"])):
        x, y = a["skills"].get(skill, {}).get("score"), b["skills"].get(skill, {}).get("score")
        diff = f"{y - x:+.2f}" if x is not None and y is not None else ""
        print(f"| {skill} | {x} | {y} | {diff} |")
    print(f"| all | {a['overall']['score']} | {b['overall']['score']} | |")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cases", default=str(BENCH / "cases.json"))
    ap.add_argument("--only", help="case ids or skill names, comma separated")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--first-run", type=int, default=1, help="number of the first run (with --into, to replace one)")
    ap.add_argument("--parallel", type=int, default=2)
    ap.add_argument("--stagger", type=float, default=10.0, help="seconds between session starts")
    ap.add_argument("--server", default=TEST_SERVER)
    ap.add_argument("--label", default="")
    ap.add_argument("--into", metavar="DIR", help="write into an existing results folder (replaces those runs)")
    ap.add_argument("--answer-model", default="sonnet")
    ap.add_argument("--grade-model", default="opus")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--no-grade", action="store_true")
    ap.add_argument("--regrade", metavar="DIR")
    ap.add_argument("--summarise", metavar="DIR")
    ap.add_argument("--compare", nargs=2, metavar=("OLD", "NEW"))
    args = ap.parse_args()

    if args.compare:
        compare(Path(args.compare[0]), Path(args.compare[1]))
        return 0
    if args.summarise:
        print((Path(args.summarise) / "summary.md").read_text() if summarise(Path(args.summarise)) else "")
        return 0
    if args.regrade:
        regrade(Path(args.regrade), args)
        summarise(Path(args.regrade))
        print((Path(args.regrade) / "summary.md").read_text())
        return 0

    cases = load_cases(Path(args.cases), args.only)
    if not cases:
        print("no cases match", file=sys.stderr)
        return 1
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-{args.label}" if args.label else "")
    out_dir = Path(args.into) if args.into else RESULTS / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"{len(cases)} cases x {args.runs} runs -> {out_dir}", flush=True)
    jobs = [(c, n) for n in range(args.first_run, args.first_run + args.runs) for c in cases]
    with cf.ThreadPoolExecutor(max_workers=max(1, min(args.parallel, MAX_PARALLEL))) as ex:
        futures = [ex.submit(run_case, c, n, args, out_dir) for c, n in jobs]
        for f in cf.as_completed(futures):
            try:
                f.result()
            except Exception as e:  # one broken case does not stop the bench
                print(f"  case failed: {e!r}", flush=True)
    summarise(out_dir)
    print((out_dir / "summary.md").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
