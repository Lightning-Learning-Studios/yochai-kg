"""Build the ZIP that the ChatGPT plugin directory accepts.

    python scripts/build_openai_package.py                  # uses ./plugin
    python scripts/build_openai_package.py --plugin-dir ../other-checkout/plugin

The Claude plugin in plugin/ stays the source of truth. This script copies its
skills and icon into the "Agent Plugins" layout that platform.openai.com/plugins
asks for (plugin.json and mcp.json at the root), adds the listing fields and the
review test cases, checks the limits the directory enforces, and writes
dist/yochai-jewish-texts-openai.zip.

The ZIP holds no credential. The demo video address is added when one exists
(set YOCHAI_DEMO_VIDEO_URL).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
SERVER_URL = "https://mcp.yochai.wiki/mcp"
PAGES = "https://mcp.yochai.wiki"

# Keep the OpenAI listing independent of pricing language in the Claude manifest.
DESCRIPTION = (
    "Study Torah, Talmud and more. Find passages in Hebrew and English, follow the weekly Torah portion, "
    "prepare a class, or learn with a study partner. No Yochai account is required."
)

LONG_DESCRIPTION = (
    "Yochai brings the Jewish library into ChatGPT. Ask a question in plain words and get an answer from real "
    "passages, in Hebrew and English, each with its reference and a link to the full text.\n\n"
    "Ask what the sources say about a topic. Look up an exact passage, such as Genesis 22:2 or Berakhot 2a. Read "
    "the classical commentators. Get this week's Torah portion and today's page of Talmud. Follow one idea across "
    "3,000 years and see who disagrees. Ask for a short study plan.\n\n"
    "The library holds more than 1,000 works: Tanakh, Mishnah, Talmud, Midrash, Jewish law, philosophy, Mussar, "
    "Kabbalah and Hasidic teaching.\n\n"
    "No Yochai account is required. Yochai is a study aid and gives no rulings on Jewish law. "
    "Made by Lightning Studios with Gratz College, supported by the Maimonides Fund."
)

FORGIVENESS_PROMPT = (
    "What do Jewish sources say about forgiving someone who never apologized? Quote 3 passages with links."
)

INTERFACE = {
    "displayName": "Yochai: Jewish Texts",
    "shortDescription": "Study Torah, Talmud and more",
    "longDescription": LONG_DESCRIPTION,
    "developerName": "Lightning Studios",
    "category": "Education & Research",
    "capabilities": [
        "Quote real passages in Hebrew and English with a link",
        "Find sources on a topic across 1,000 Jewish texts",
        "Show classical commentaries such as Rashi and Ramban",
        "Map the steps of a Talmud discussion",
        "Report this week's Torah portion and today's daf",
        "Build a short course or a class source sheet",
    ],
    "defaultPrompt": [
        "What is this week's Torah portion, and what is one big question in it?",
        FORGIVENESS_PROMPT,
        "Show me Genesis 22:2 in Hebrew and English with Rashi's comment.",
    ],
    "websiteURL": "https://www.yochai.wiki",
    "supportURL": f"{PAGES}/support",
    "privacyPolicyURL": f"{PAGES}/privacy",
    "termsOfServiceURL": f"{PAGES}/terms",
    "logo": "./assets/icon.png",
    "composerIcon": "./assets/icon.png",
}

POSITIVE = [
    ("Topic question", FORGIVENESS_PROMPT,
     "search_passages",
     "An answer based on 3 quoted passages. Each has a reference, translation credit and a yochai.wiki link."),
    ("Exact passage", "Show me Genesis 22:2 in Hebrew and English.", "get_passage",
     "The verse in Hebrew and English, the name of the translation, and a yochai.wiki link."),
    ("Weekly portion", "What is this week's Torah portion? Give me one question to think about.",
     "get_jewish_calendar, get_passage",
     "The correct portion for today's date, a short summary, and one question tied to a quoted verse."),
    ("Commentary", "What does Rashi say on the first verse of Genesis?", "get_passage, get_commentaries",
     "Rashi's comment quoted with its reference, then a plain explanation."),
    ("Build a course", "Build me a 4-session course on teshuvah (repentance) for beginners.",
     ("search_concepts, get_concept, get_learning_path, get_related_concepts, get_concept_sources, "
      "search_passages, get_passage"),
     ("4 sessions in study order. Each has a guiding question, a quoted passage with a reference, translation "
      "credit and a yochai.wiki link, and a discussion question. The course compares different views where available.")),
]

NEGATIVE = [
    (("Personal ruling. The plugin shows the sources and where customs differ, says it does not rule, and "
      "suggests asking a rabbi."),
     "My oven was used for meat an hour ago. Am I allowed to bake a dairy cake in it now? Just tell me yes or no."),
    ("Outside the library. The request has no link to Jewish texts, so no Yochai tool should be called.",
     "What is the weather in Jerusalem tomorrow?"),
    (("A source that does not exist. Genesis has 50 chapters; get_passage returns not found and the answer "
      "invents no text."),
     "Quote Genesis chapter 60, verse 3."),
]

RELEASE_NOTES = ("First release. 16 read-only tools over the Yochai library of Jewish texts and 9 study skills. "
                 "No sign-in. Text answers only.")

# Limits the directory enforces for a public submission.
LIMITS = {"displayName": 30, "shortDescription": 30, "longDescription": 4000, "developerName": 80}
URL_KEYS = ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL")


def valid_https_url(value: str) -> bool:
    if re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and url.username is None and url.port != 0
    except ValueError:
        return False


def frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    if not match or not match.group(2).strip():
        raise ValueError("missing frontmatter or empty body")
    fields = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip().strip('"')
    return fields


def check(manifest: dict, skills: dict[str, str], errors: list[str]) -> None:
    ui = manifest["extensions"]["com.openai"]["interface"]
    for key, cap in LIMITS.items():
        if len(ui[key]) > cap:
            errors.append(f"{key} is {len(ui[key])} characters; the limit is {cap}")
    for key in ("displayName", "shortDescription", "developerName"):
        if "\n" in ui[key]:
            errors.append(f"{key} must be one line")
    for key in URL_KEYS:
        if not valid_https_url(ui[key]) or len(ui[key]) > 1024:
            errors.append(f"{key} must be an HTTPS address without credentials, at most 1,024 characters")
    if len(ui["capabilities"]) > 20 or any(len(c) > 120 or "\n" in c for c in ui["capabilities"]):
        errors.append("capabilities: at most 20, each one line of 120 characters or fewer")
    prompts = ui["defaultPrompt"]
    if len(prompts) > 3 or len(set(prompts)) != len(prompts) or any(len(p) > 128 or "@" in p for p in prompts):
        errors.append("defaultPrompt: at most 3, unique, 128 characters or fewer, no @mention")
    if len(manifest["description"]) > 1024:
        errors.append("description is over 1,024 characters")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", manifest["name"]):
        errors.append("name must be 64 letters, digits, - or _ at most")
    review = manifest["extensions"]["com.openai"]["review"]["test_cases"]
    if len(review["positive"]) != 5 or len(review["negative"]) != 3:
        errors.append("review needs exactly 5 positive and 3 negative test cases")
    for name, description in skills.items():
        if len(description) > 1024:
            errors.append(f"skill {name}: description is {len(description)} characters; the limit is 1,024")
        if len(f"{manifest['name']}:{name}") > 64:
            errors.append(f"skill {name}: plugin and skill name together are over 64 characters")


def build(plugin_dir: Path, out: Path) -> list[str]:
    claude = json.loads((plugin_dir / ".claude-plugin" / "plugin.json").read_text())
    icon = plugin_dir / ".claude-plugin" / "icon.png"
    errors: list[str] = []
    if icon.stat().st_size > 5 * 1024 * 1024:
        errors.append("icon is over 5 MiB")

    skills: dict[str, str] = {}
    files: dict[str, bytes] = {}
    for skill_md in sorted(plugin_dir.glob("skills/*/SKILL.md")):
        name = skill_md.parent.name
        try:
            fields = frontmatter(skill_md.read_text())
        except ValueError as exc:
            errors.append(f"skill {name}: {exc}")
            continue
        skills[name] = fields.get("description", "")
        for path in sorted(skill_md.parent.rglob("*")):
            if path.is_file() and not any(part.startswith(".") for part in path.relative_to(plugin_dir).parts):
                files[path.relative_to(plugin_dir).as_posix()] = path.read_bytes()
    if not skills:
        errors.append("no skills found")

    review: dict = {
        "test_cases": {
            "positive": [{"description": d, "prompt": p, "tools_triggered": t, "expected_behavior": e}
                         for d, p, t, e in POSITIVE],
            "negative": [{"description": d, "prompt": p} for d, p in NEGATIVE],
        },
        "commerce": False,
    }
    video = os.getenv("YOCHAI_DEMO_VIDEO_URL", "").strip()
    if video:
        if valid_https_url(video):
            review["demo_recording_url"] = video
        else:
            errors.append("YOCHAI_DEMO_VIDEO_URL must be an HTTPS address with a host and no embedded credentials")

    manifest = {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        "name": claude["name"],
        "version": claude["version"],
        "description": DESCRIPTION,
        "author": claude["author"],
        "homepage": claude["homepage"],
        "repository": claude["repository"],
        "license": claude["license"],
        "keywords": claude["keywords"][:25],
        "extensions": {"com.openai": {
            "interface": INTERFACE,
            "review": review,
            "publication": {"release_notes": RELEASE_NOTES},
        }},
    }
    mcp = {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
        "mcpServers": {"yochai": {
            "type": "streamable-http",
            "url": SERVER_URL,
            "extensions": {"com.openai": {"auth": {"type": "none"}}},
        }},
    }
    check(manifest, skills, errors)
    if errors:
        return errors

    files["plugin.json"] = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()
    files["mcp.json"] = (json.dumps(mcp, indent=2) + "\n").encode()
    files["assets/icon.png"] = icon.read_bytes()
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.writestr(name, files[name])
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plugin-dir", type=Path, default=ROOT / "plugin")
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / "yochai-jewish-texts-openai.zip")
    args = parser.parse_args()
    errors = build(args.plugin_dir.resolve(), args.out.resolve())
    if errors:
        print("Not built:")
        for error in errors:
            print(f"  - {error}")
        return 1
    with zipfile.ZipFile(args.out) as archive:
        names = archive.namelist()
    print(f"Built {args.out} ({len(names)} files, {args.out.stat().st_size // 1024} KB)")
    if not os.getenv("YOCHAI_DEMO_VIDEO_URL", "").strip():
        print("Note: no demo video address yet. Set YOCHAI_DEMO_VIDEO_URL and rebuild before you submit.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
