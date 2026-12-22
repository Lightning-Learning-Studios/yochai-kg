"""CPU MiniLM inference. All inputs are local, versioned artifacts."""

from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer


class Encoder:
    def __init__(self, path: Path, length: int, threads: int = 1):
        self.tokens = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokens.enable_truncation(max_length=length)
        self.tokens.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.enable_mem_pattern = False
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(str(path / "cpu.onnx"), options, providers=["CPUExecutionProvider"])
        self.fields = {f.name for f in self.session.get_inputs()}

    def __call__(self, items):
        if len(items) > 5:
            # Sort by passage length to avoid padding every candidate to the longest one.
            order = sorted(
                range(len(items)), key=lambda i: len(items[i][-1] if isinstance(items[i], tuple) else items[i])
            )
            parts = [self([items[j] for j in order[i : i + 5]]) for i in range(0, len(order), 5)]
            return np.concatenate(parts)[np.argsort(order)]
        batch = self.tokens.encode_batch(items)
        inputs = {
            k: np.array([getattr(b, attr) for b in batch], dtype=np.int64)
            for k, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"), ("token_type_ids", "type_ids"))
            if k in self.fields
        }
        output = self.session.run(None, inputs)[0]
        if output.ndim == 3:
            pooled = (output * inputs["attention_mask"][:, :, None].astype(np.float32)).sum(axis=1)
            output = pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)
        if not np.isfinite(output).all():
            raise ValueError("Invalid inference result")
        return output.ravel() if output.shape[-1] == 1 else output
