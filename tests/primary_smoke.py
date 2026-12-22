"""Offline smoke test for the production image. Mount a built bundle at /primary."""

import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from gateway.primary_cpu import Index
from scripts import build_primary


def sample(root, output):
    output.mkdir()
    for name in ("dense", "model"):
        shutil.copytree(root / name, output / name)
    rows = [
        ["Tanakh", "Genesis 1:3", "a", "Let there be light", "יהי אור", None],
        ["Bavli", "Sample 2a", "b", "“Let there be light” (Genesis 1:3)", "אור", None],
        ["Mishnah", "Example 1:1", "c", "Remember the morning", "בקר", None],
    ]
    (output / "passages.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    return [row[3] for row in rows]


def main():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "bundle"
        with patch.object(build_primary, "prepare", sample):
            build_primary.build(Path("/primary"), path)
        index = Index(path, True)
        query = "Let there be light"
        candidates = index.retrieve(query)
        assert index.model is not None
        assert index.unique(index.refine(query, candidates), 3)[0][1] == "Genesis 1:3"
        assert not index.retrieve("אור").pool
        (path / "model/cpu.onnx").unlink()
        assert Index(path, True).model is None
        (path / "vectors.npy").write_bytes(b"bad")
        try:
            Index(path, False)
        except ValueError as exc:
            assert "manifest" in str(exc)
        else:
            raise AssertionError("Corrupt vectors were accepted")


if __name__ == "__main__":
    main()
