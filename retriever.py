"""Hybrid KB retrieval: score = dense_cosine + sparse_weight * lexical_score.

A cross-encoder reranker was tried and dropped: no recall gain on the dev set,
~3.6 s/query on CPU, and near-zero scores on Hinglish/angry messages.

Brute force over all entries with numpy: the KB has 19 entries, and this stays
fast up to ~100k. A vector database would add nothing here.
"""

import glob
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

from embedder import Embedder, Embedding, lexical_score

ROOT = Path(__file__).parent


@dataclass(frozen=True)
class KBEntry:
    id: str
    topic: str
    text: str


@dataclass(frozen=True)
class Hit:
    id: str
    score: float  # dense + sparse_weight * sparse, used for ranking
    dense: float
    sparse: float


def load_kb(kb_dir: Path = ROOT / "kb") -> list[KBEntry]:
    entries = []
    for path in sorted(glob.glob(str(kb_dir / "*.yaml"))):
        with open(path, encoding="utf-8") as f:
            entries += [KBEntry(e["id"], e["topic"], e["text"]) for e in yaml.safe_load(f)]
    ids = [e.id for e in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate KB ids")
    return entries


def _config() -> dict:
    with open(ROOT / "config" / "retrieval.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


class Retriever:
    def __init__(self, embedder: Embedder, entries: list[KBEntry] | None = None,
                 sparse_weight: float | None = None, top_k: int | None = None):
        cfg = _config()
        self.entries = entries if entries is not None else load_kb()
        self.by_id = {e.id: e for e in self.entries}
        self.sparse_weight = cfg["sparse_weight"] if sparse_weight is None else sparse_weight
        self.top_k = top_k or cfg["top_k"]

        # The topic word adds a little signal ("storage: Keep ... refrigerated").
        self.passages = [f"{e.topic}: {e.text}" for e in self.entries]
        embs = embedder.encode_cached(self.passages)
        self._dense = np.stack([e.dense for e in embs])   # (n_entries, dim)
        self._sparse = [e.sparse for e in embs]

    def search(self, query: Embedding, k: int | None = None,
               sparse_weight: float | None = None) -> list[Hit]:
        """Top-k entries, best first. Pass sparse_weight=0 for dense only."""
        k = k or self.top_k
        w = self.sparse_weight if sparse_weight is None else sparse_weight
        dense = self._dense @ query.dense
        sparse = np.array([lexical_score(query.sparse, s) for s in self._sparse])
        scores = dense + w * sparse
        order = np.argsort(-scores, kind="stable")[:k]
        return [
            Hit(self.entries[i].id, float(scores[i]), float(dense[i]), float(sparse[i]))
            for i in order
        ]
