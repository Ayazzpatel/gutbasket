"""BGE-M3 embeddings: one call gives a dense vector (meaning) and sparse
lexical weights (exact tokens like "BREW15").

- Dense vectors are unit length, so cosine similarity = dot product.
- BGE-M3 needs no "query:" / "passage:" prefixes.
- The model loads lazily on first use (~2.3 GB download the first time).
- encode_cached() stores KB / intent-example embeddings in .cache/ keyed by
  model + text hash, so they are rebuilt only when the text changes.
"""

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).parent
CACHE_DIR = ROOT / ".cache" / "embeddings"

# Only the files BGE-M3 needs: skips the ONNX copy and README images,
# which halves the download (~4.3 GB -> ~2.3 GB).
_MODEL_FILES = [
    "*.json", "pytorch_model.bin", "sparse_linear.pt", "colbert_linear.pt",
    "sentencepiece.bpe.model", "1_Pooling/*",
]


@dataclass(frozen=True)
class Embedding:
    dense: np.ndarray            # shape (1024,), unit length
    sparse: dict[str, float]     # token id -> weight


def lexical_score(a: dict[str, float], b: dict[str, float]) -> float:
    """BGE-M3 sparse similarity: sum of weight products over shared tokens."""
    if len(a) > len(b):
        a, b = b, a
    return float(sum(w * b[t] for t, w in a.items() if t in b))


def _config() -> dict:
    with open(ROOT / "config" / "retrieval.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


class Embedder:
    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or _config()["embed_model"]
        self._model = None

    def _load(self):
        if self._model is None:
            os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
            from FlagEmbedding import BGEM3FlagModel
            from huggingface_hub import snapshot_download

            path = snapshot_download(self.model_name, allow_patterns=_MODEL_FILES)
            self._model = BGEM3FlagModel(path, use_fp16=False, devices="cpu")
        return self._model

    def encode(self, texts: list[str]) -> list[Embedding]:
        if not texts:
            return []
        out = self._load().encode(
            texts, batch_size=32, max_length=512,
            return_dense=True, return_sparse=True, return_colbert_vecs=False,
        )
        return [
            Embedding(
                dense=np.asarray(vec, dtype=np.float32),
                sparse={str(t): float(w) for t, w in lw.items()},
            )
            for vec, lw in zip(out["dense_vecs"], out["lexical_weights"])
        ]

    def encode_one(self, text: str) -> Embedding:
        return self.encode([text])[0]

    def encode_cached(self, texts: list[str]) -> list[Embedding]:
        key = hashlib.sha256(
            (self.model_name + "\x00" + "\x00".join(texts)).encode("utf-8")
        ).hexdigest()[:16]
        path = CACHE_DIR / f"{key}.npz"
        if path.exists():
            data = np.load(path, allow_pickle=False)
            sparse = json.loads(str(data["sparse"]))
            return [Embedding(d, s) for d, s in zip(data["dense"], sparse)]

        embs = self.encode(texts)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        np.savez(
            path,
            dense=np.stack([e.dense for e in embs]),
            sparse=np.array(json.dumps([e.sparse for e in embs])),
        )
        return embs
