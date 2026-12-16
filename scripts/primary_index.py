"""Build a local experiment index from Yochai reader EPUBs. No service or graph writes."""

import json
import re
import sys
import zipfile
from pathlib import Path

from lxml import etree

GENRES = {"tanakh": "Tanakh", "mishnah": "Mishnah", "talmud_bavli": "Bavli"}


def segments(book, path, *, credits=False):
    with zipfile.ZipFile(path) as epub:
        for name in sorted(epub.namelist()):
            if not name.endswith(".xhtml") or "chapter_" not in name:
                continue
            root = etree.fromstring(epub.read(name), etree.XMLParser(resolve_entities=False, no_network=True))
            etree.strip_elements(root, "{*}sup", with_tail=False)
            for verse in root.iterfind(".//*[@data-canonical-id]"):
                ident = verse.get("data-canonical-id")
                match = re.fullmatch(r"(.+)_(\d+)_(\d+)", ident)
                if not match or match[1] != book["slug"]:
                    continue
                ch, line = int(match[2]), int(match[3])
                title = "Pirkei Avot" if book["slug"] == "mishnah-avot" else book["title"]
                if book["genre"] == "talmud_bavli":
                    loc = f"{(ch + 1) // 2}{'a' if ch % 2 else 'b'}"
                else:
                    loc = f"{ch}:{line}"

                def text(lang, verse=verse):
                    parts = verse.iterfind(f".//*[@data-lang='{lang}']")
                    return " ".join(" ".join("".join(p.itertext()) for p in parts).split())

                en, he = text("en"), text("he")
                if en or he:
                    row = [GENRES[book["genre"]], f"{title} {loc}", ident, en, he]
                    if credits:
                        english = verse.find(".//*[@data-lang='en']")
                        row.append(english.get("data-en-source") if english is not None else None)
                    yield row


def build(directory):
    catalog = json.loads((directory / "catalog.json").read_text())["entries"]
    with (directory / "passages.jsonl").open("w") as out:
        for book in catalog:
            if book["genre"] not in GENRES:
                continue
            count = 0
            for row in segments(book, directory / "books" / book["epubFile"]):
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                count += 1
            print(book["slug"], count, flush=True)
            if not count:
                raise ValueError(f"No passages in {book['slug']}")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
