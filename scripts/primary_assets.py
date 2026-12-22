"""Reproduce the local experiment with public reader files and pinned model checksums."""

import hashlib
import json
import sys
from pathlib import Path

import httpx

from scripts.primary_index import GENRES, build

BUCKET = "https://myeyoafugkrkwcnfedlu.supabase.co/storage/v1/object/public/yochai/epubs/"
MODELS = {
    "dense": (
        "sentence-transformers/all-MiniLM-L6-v2",
        "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db",
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    ),
    "model": (
        "cross-encoder/ms-marco-MiniLM-L-6-v2",
        "821d1aa69520101d6e0737f78a042ae25b19e5cb9160701909d10434f4aeb0ae",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
}


def fetch(client, url, path, digest=None):
    if not path.exists():
        response = client.get(url)
        response.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
    if digest and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected model checksum for {path}")


def prepare(directory):
    catalog = json.loads((directory / "catalog.json").read_text())["entries"]
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        for folder, (repo, weights, tokens) in MODELS.items():
            for name, digest in [("model.safetensors", weights), ("tokenizer.json", tokens)]:
                fetch(client, f"https://huggingface.co/{repo}/resolve/main/{name}", directory / folder / name, digest)
        for book in catalog:
            if book["genre"] in GENRES:
                name = book["epubFile"]
                if Path(name).name != name or not name.endswith(".epub"):
                    raise ValueError(name)
                fetch(client, BUCKET + name, directory / "books" / name)
    build(directory)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
