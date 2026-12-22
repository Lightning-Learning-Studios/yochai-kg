"""The offline builder and online reader agree on file names and model versions."""

import hashlib
from pathlib import Path

MODELS = {
    "dense": (
        "sentence-transformers/all-MiniLM-L6-v2",
        "4278337fd0ff3c68bfb6291042cad8ab363e1d9fbc43dcb499fe91c871902474",
        "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    ),
    "model": (
        "cross-encoder/ms-marco-MiniLM-L-6-v2",
        "3573b6b9593cb2f75987a31815d409ca3dd8808629118fd20451bb1a5d90cec7",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
}


def digest(path: Path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_model(directory, name):
    _, weights, tokenizer = MODELS[name]
    if digest(directory / name / "cpu.onnx") != weights or digest(directory / name / "tokenizer.json") != tokenizer:
        raise ValueError(f"Unexpected {name} model files")
