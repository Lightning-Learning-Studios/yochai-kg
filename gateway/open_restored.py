"""Open-server tools for the detailed study layer: arguments, quoted sources, terms, tensions.

These tools are off by default (OPEN_STUDY_TOOLS). The assistant directories review the exact tool
list of a server, so a person turns the tools on when a new review can start.
"""
from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from . import models as M
from . import open_tools as T
from . import restored
from .refs import Catalog

Ref = Annotated[str, Field(description="A passage reference such as 'Genesis 22:2', 'Berakhot 2a' or 'Rashi on "
                                       "Genesis 22:2', or a Yochai passage ID.")]
Limit = Annotated[int | None, Field(description="How many results to return. Default 8, maximum 20.")]
_NOTE = "These are study notes made by software, not the words of the text. Check them against the passage."


def _title(slug: str | None, catalog: Catalog) -> str | None:
    info = catalog.by_slug.get(slug or "")
    return info.title if info else None


def _at(cid: str | None, catalog: Catalog) -> dict[str, Any]:
    return {"reference": T._pretty_id(cid, catalog), "id": cid, "link": T.link_for(cid)} if cid else {}


def _link(cid: str | None, catalog: Catalog) -> M.PassageLink | None:
    return M.PassageLink(**_at(cid, catalog)) if cid else None


def _using(row: dict[str, Any], catalog: Catalog) -> dict[str, Any]:
    """The shared fields of a passage found through a citation or a term."""
    return {**_at(row["canonical_id"], catalog), "text_title": _title(row.get("text_slug"), catalog),
            "excerpt": T.clean_english(row.get("english"), slug=row.get("text_slug")) or row.get("hebrew") or None}


async def _passage_notes(kind: str, reference: str, limit: int | None, result, load, shape):
    """Resolve the reference, read the notes for its verses, and shape the answer."""
    n = T._limit(limit, T.LIST_DEFAULT, T.LIST_MAX)
    ref, catalog, ids = await T._base_ids(reference, cap=restored.MAX_VERSES)
    if not ids:
        message, suggestions = T._unresolved(ref, catalog)
        return result(found=False, reference=reference, message=message, suggestions=suggestions)
    label = T._moved_to(ref, [{"canonical_id": i} for i in ids], catalog) or T._ref_label(ref, catalog)

    async def run():
        rows = await load(T._read, ids, n)
        return shape(rows, label, catalog)

    return await T._cached(f"{kind}|{'|'.join(ids)}|{n}", run)


async def get_arguments(reference: str, limit: int | None = None) -> M.ArgumentsResult:
    def shape(rows, label, catalog) -> M.ArgumentsResult:
        out = [M.Argument(**{k: v for k, v in r.items() if k not in ("id", "passage_id")},
                          passage=_link(r["passage_id"], catalog)) for r in rows]
        return M.ArgumentsResult(found=bool(out), reference=label, count=len(out), arguments=out,
                                 message=_NOTE if out else f"No arguments are recorded for {label}.")

    return await _passage_notes("args", reference, limit, M.ArgumentsResult, restored.arguments, shape)


async def get_quoted_sources(reference: str, limit: int | None = None) -> M.QuotedSourcesResult:
    def shape(rows, label, catalog) -> M.QuotedSourcesResult:
        out = [M.QuotedSource(
            reference=r["reference"], quote=r["quote"], kind=r["kind"], purpose=r["purpose"], formula=r["formula"],
            source=_link(r["target_id"], catalog),
            quoted_in=_link(r["passage_id"], catalog), probable=r["probable"]) for r in rows]
        return M.QuotedSourcesResult(found=bool(out), reference=label, count=len(out), sources=out,
                                     message=_NOTE if out else f"No checked quotations are recorded in {label}.")

    return await _passage_notes("quoted", reference, limit, M.QuotedSourcesResult, restored.quoted_sources, shape)


async def get_quoting_passages(reference: str, limit: int | None = None) -> M.QuotingPassagesResult:
    def shape(got, label, catalog) -> M.QuotingPassagesResult:
        rows, total = got
        out = [M.QuotingPassage(**_using(r, catalog), kind=r.get("kind") or None, purpose=r.get("purpose") or None,
                                quote=restored.clip(r.get("quote"), 300), probable=r.get("tier") == "B") for r in rows]
        return M.QuotingPassagesResult(
            found=bool(out), reference=label, total=total, count=len(out), passages=out,
            message=None if out else f"No passage that quotes {label} is recorded. Try get_cross_references.")

    return await _passage_notes("quoting", reference, limit, M.QuotingPassagesResult, restored.quoting_passages, shape)


async def get_tensions(reference: str, limit: int | None = None) -> M.TensionsResult:
    def shape(rows, label, catalog) -> M.TensionsResult:
        out = [M.Tension(**{k: v for k, v in r.items() if k not in ("id", "passage_id")},
                         passage=_link(r["passage_id"], catalog)) for r in rows]
        return M.TensionsResult(found=bool(out), reference=label, count=len(out), tensions=out,
                                message=_NOTE if out else f"No disagreements are recorded for {label}.")

    return await _passage_notes("tension", reference, limit, M.TensionsResult, restored.tensions, shape)


async def search_terms(term: str, limit: int | None = None) -> M.TermResult:
    word = (term or "").strip()[:100]
    n = T._limit(limit, T.LIST_DEFAULT, T.LIST_MAX)
    catalog = await T.get_catalog()

    async def run() -> M.TermResult:
        found, uses, near = await restored.term(T._read, word, n)
        if not found:
            return M.TermResult(
                found=False, term=word, close_terms=near,
                message=("No term matches. Give 1 Hebrew or Aramaic term of 3 letters or more, with any prefix letters."
                         + (f" Terms that begin with these letters: {', '.join(near)}." if near else "")))
        out = [M.TermUse(**_using(r, catalog), form=r.get("form") or None,
                         meaning_here=restored.clip(r.get("definition"), 240)) for r in uses]
        return M.TermResult(found=True, **found, count=len(out), passages=out, close_terms=near, message=_NOTE)

    return await T._cached(f"term|{word!r}|{n}", run)


def register(tool) -> None:
    """Add the tools to the open server. `tool` is the server's own decorator."""

    @tool("get_arguments", "Read the arguments in a passage")
    async def arguments_tool(reference: Ref, limit: Limit = None) -> M.ArgumentsResult:
        """Use this when the user wants the reasoning of a passage step by step. Returns each recorded argument
        with its premises, its conclusion, the rule of interpretation it uses and the named speaker."""
        return await get_arguments(reference, limit)

    @tool("get_quoted_sources", "Find the sources a passage quotes")
    async def quoted_sources_tool(reference: Ref, limit: Limit = None) -> M.QuotedSourcesResult:
        """Use this when the user asks which verses or earlier texts a passage quotes, and why. Returns each checked
        quotation with its source, its purpose and a link to the quoted passage where it is known."""
        return await get_quoted_sources(reference, limit)

    @tool("get_quoting_passages", "Find passages that quote this passage")
    async def quoting_passages_tool(reference: Ref, limit: Limit = None) -> M.QuotingPassagesResult:
        """Use this when the user asks who quotes a verse or passage and what they use it for. Returns passages from
        different texts that quote it, each with the quoted words, the purpose and a link."""
        return await get_quoting_passages(reference, limit)

    @tool("get_tensions", "Find the disagreements in a passage")
    async def tensions_tool(reference: Ref, limit: Limit = None) -> M.TensionsResult:
        """Use this when the user asks what is in dispute in a passage. Returns each recorded tension with its 2 sides,
        who holds each side and whether it is resolved, where the library has them."""
        return await get_tensions(reference, limit)

    @tool("search_terms", "Look up a Hebrew or Aramaic term")
    async def terms_tool(
        term: Annotated[str, Field(description="One Hebrew or Aramaic term, for example 'תשובה'. Vowel points are "
                                               "not needed.")],
        limit: Limit = None,
    ) -> M.TermResult:
        """Use this when the user asks what a Hebrew or Aramaic term means or where it is used. Returns its meaning,
        its written forms and passages from different texts that use it, with the meaning in each place."""
        return await search_terms(term, limit)
