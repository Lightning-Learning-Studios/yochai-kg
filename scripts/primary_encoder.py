"""Local MiniLM inference on Apple silicon for a retrieval experiment."""

import json
import sys
import time
from pathlib import Path

import mlx.core as mx
import numpy as np
from mlx import nn
from tokenizers import Tokenizer


class Encoder:
    """Six-layer MiniLM with mean pooling or a pair classification head."""

    def __init__(self, path, length):
        self.tokens = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokens.enable_truncation(max_length=length)
        self.tokens.enable_padding(pad_to_multiple_of=16)
        weights = mx.load(str(path / "model.safetensors"))
        self.w = {k.removeprefix("bert."): v.astype(mx.float16) for k, v in weights.items() if not k.endswith("ids")}
        mx.eval(self.w)

    def __call__(self, items):
        batch = self.tokens.encode_batch(items)
        ids = mx.array([b.ids for b in batch])
        types = mx.array([b.type_ids for b in batch])
        mask = mx.array([b.attention_mask for b in batch])
        size, length = ids.shape
        w = self.w

        def norm(x, key):
            return mx.fast.layer_norm(x, w[key + ".weight"], w[key + ".bias"], 1e-12)

        def linear(x, key):
            return mx.addmm(w[key + ".bias"], x, w[key + ".weight"].T)

        x = w["embeddings.word_embeddings.weight"][ids] + w["embeddings.position_embeddings.weight"][:length]
        x = norm(x + w["embeddings.token_type_embeddings.weight"][types], "embeddings.LayerNorm")
        bias = ((mask[:, None, None, :] - 1) * 10000).astype(x.dtype)
        for i in range(6):
            layer = f"encoder.layer.{i}."
            qkv = [
                linear(x, layer + "attention.self." + name).reshape(size, length, 12, 32).transpose(0, 2, 1, 3)
                for name in ("query", "key", "value")
            ]
            y = mx.fast.scaled_dot_product_attention(*qkv, scale=32**-0.5, mask=bias)
            y = y.transpose(0, 2, 1, 3).reshape(size, length, 384)
            x = norm(x + linear(y, layer + "attention.output.dense"), layer + "attention.output.LayerNorm")
            y = nn.gelu(linear(x, layer + "intermediate.dense"))
            x = norm(x + linear(y, layer + "output.dense"), layer + "output.LayerNorm")
        if "classifier.weight" in w:
            x = linear(mx.tanh(linear(x[:, 0], "pooler.dense")), "classifier")
            return np.array(x.astype(mx.float32)).ravel()
        pooled = (x.astype(mx.float32) * mask[:, :, None]).sum(axis=1)
        return pooled / mx.linalg.norm(pooled, axis=1, keepdims=True)


def embed(directory):
    start = time.perf_counter()
    model = Encoder(directory / "dense", 96)
    with (directory / "passages.jsonl").open() as f:
        texts = [json.loads(line)[3] for line in f]
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    vectors = np.zeros((len(texts), 384), dtype=np.float16)
    for i in range(0, len(order), 128):
        indices = order[i : i + 128]
        vectors[indices] = np.array(model([texts[j] for j in indices]))
        if i % 6400 == 0:
            print(i, round(time.perf_counter() - start, 1), flush=True)
    np.save(directory / "vectors.npy", vectors)


if __name__ == "__main__":
    embed(Path(sys.argv[1]))
