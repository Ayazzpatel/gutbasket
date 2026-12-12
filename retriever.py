"""Two-stage KB retrieval.

Stage 1 (hybrid): score = dense_cosine + sparse_weight * lexical_score
Stage 2 (rerank): a cross-encoder re-scores the top `rerank_candidates` and the
best `top_k` are kept. When reranking runs, Hit.score is the reranker score
(0..1); otherwise it is the stage-1 score.

Brute force over all entries with numpy: the KB has 19 entries, and this stays
fast up to ~100k. A vector database would add nothing here.
"""

import glob
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

from embedder import Embedder, Embedding, lexical_score
from reranker import Reranker

ROOT = Path(__file__).parent


@dataclass(frozen=True)
class KBEntry:
    id: str
    topic: str
    text: str


@dataclass(frozen=True)
class Hit:
    id: str
    score: float                 # final score used for ranking
    dense: float
    sparse: float
    rerank: float | None = None  # set only when stage 2 ran


_FROM_CONFIG = object()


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
                 sparse_weight: float | None = None, top_k: int | None = None,
                 reranker=_FROM_CONFIG, rerank_candidates: int | None = None):
        cfg = _config()
        self.entries = entries if entries is not None else load_kb()
        self.by_id = {e.id: e for e in self.entries}
        self.sparse_weight = cfg["sparse_weight"] if sparse_weight is None else sparse_weight
        self.top_k = top_k or cfg["top_k"]
        self.rerank_candidates = rerank_candidates or cfg.get("rerank_candidates", 10)
        if reranker is _FROM_CONFIG:
            name = cfg.get("rerank_model")
            reranker = Reranker(name) if name else None
        self.reranker = reranker

        # The topic word adds a little signal ("storage: Keep ... refrigerated").
        self.passages = [f"{e.topic}: {e.text}" for e in self.entries]
        embs = embedder.encode_cached(self.passages)
        self._dense = np.stack([e.dense for e in embs])   # (n_entries, dim)
        self._sparse = [e.sparse for e in embs]

    def search(self, query: Embedding, query_text: str | None = None, k: int | None = None,
               sparse_weight: float | None = None, rerank: bool = True) -> list[Hit]:
        """Top-k entries, best first.

        Reranking needs the query text and runs only if a reranker is set and
        rerank=True. Pass sparse_weight=0 for dense-only stage 1.
        """
        k = k or self.top_k
        w = self.sparse_weight if sparse_weight is None else sparse_weight
        dense = self._dense @ query.dense
        sparse = np.array([lexical_score(query.sparse, s) for s in self._sparse])
        scores = dense + w * sparse

        do_rerank = rerank and self.reranker is not None and query_text is not None
        n = max(k, self.rerank_candidates) if do_rerank else k
        order = np.argsort(-scores, kind="stable")[:n]
        hits = [
            Hit(self.entries[i].id, float(scores[i]), float(dense[i]), float(sparse[i]))
            for i in order
        ]
        if not do_rerank:
            return hits

        rr = self.reranker.score(query_text, [self.passages[i] for i in order])
        reranked = sorted(
            (Hit(h.id, r, h.dense, h.sparse, rerank=r) for h, r in zip(hits, rr)),
            key=lambda h: -h.score,
        )
        return reranked[:k]
