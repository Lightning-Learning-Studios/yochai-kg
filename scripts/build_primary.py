"""Build a versioned CPU search bundle. The serving process never downloads files."""

import argparse
import json
import time
from pathlib import Path

import httpx
import numpy as np

from gateway.primary_core import pack
from gateway.primary_encoder import Encoder
from gateway.primary_files import MODELS, digest, verify_model
from scripts.primary_assets import BUCKET, fetch
from scripts.primary_index import GENRES, segments


def prepare(root, output):
    books = json.loads(Path(__file__).with_name("primary_catalog.json").read_text())["entries"]
    output.mkdir(parents=True, exist_ok=False)
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        for folder, (repo, weights, tokens) in MODELS.items():
            for source, dest, checksum in [
                ("onnx/model_qint8_arm64.onnx", "cpu.onnx", weights),
                ("tokenizer.json", "tokenizer.json", tokens),
            ]:
                cached = root / folder / dest
                fetch(client, f"https://huggingface.co/{repo}/resolve/main/{source}", cached, checksum)
                path = output / folder / dest
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(cached.read_bytes())
            verify_model(output, folder)
        texts, ids = [], set()
        with (output / "passages.jsonl").open("w") as stream:
            for book in books:
                if book["genre"] not in GENRES:
                    continue
                name = book["epubFile"]
                if Path(name).name != name or not name.endswith(".epub"):
                    raise ValueError(name)
                path = root / "books" / name
                fetch(client, BUCKET + name, path)
                count = 0
                for row in segments(book, path, credits=True):
                    if row[2] in ids:
                        raise ValueError("Duplicate passage")
                    ids.add(row[2])
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    texts.append(row[3])
                    count += 1
                if not count:
                    raise ValueError(name)
    return texts


def build(root, output, reuse=False):
    start = time.monotonic()
    texts = prepare(root, output)
    if reuse:
        # The frozen MLX experiment used the same dense architecture.
        # Pin both inputs and verify every canonical id and translation.
        if (
            digest(root / "passages.jsonl") != "4380db47dbe82d791d90a91e9e2660becdd0cecc74711aa60987ce5dfcf7fa9a"
            or digest(root / "vectors.npy") != "c6bcbccbfbea09b52dab5da5431c4432a539802e265ff927d23481039ae48182"
        ):
            raise ValueError("Unrecognized offline vectors. Rebuild without --reuse-frozen.")
        with (root / "passages.jsonl").open() as old, (output / "passages.jsonl").open() as new:
            if any(json.loads(x) != json.loads(y)[:5] for x, y in zip(old, new, strict=True)):
                raise ValueError("Passages or order changed")
        vectors = np.load(root / "vectors.npy", allow_pickle=False).astype(np.float32)
    else:
        encoder = Encoder(output / "dense", 96, threads=4)
        vectors = np.zeros((len(texts), 384), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        for i in range(0, len(order), 32):
            indices = order[i : i + 32]
            vectors[indices] = encoder([texts[j] for j in indices])
            if i % 6400 == 0:
                print(i, round(time.monotonic() - start, 1), flush=True)
    count = len(texts)
    np.save(output / "vectors.npy", vectors)
    del vectors
    texts.clear()
    if not reuse:
        del encoder, order
    pack(output)
    hashes = {p.name: digest(p) for p in output.iterdir() if p.is_file()}
    (output / "manifest.json").write_text(json.dumps({"format": 2, "rows": count, "files": hashes}))
    print("Ready", count, round(time.monotonic() - start, 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reuse-frozen", action="store_true")
    args = parser.parse_args()
    build(args.root, args.output, args.reuse_frozen)
