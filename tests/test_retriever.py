"""Retriever logic tests with a fake embedder (no model download).
Retrieval QUALITY with the real model is measured by scripts/retrieval_recall.py."""

import numpy as np
import pytest

from embedder import Embedding, lexical_score
from retriever import KBEntry, Retriever, load_kb


def unit(*xs):
    v = np.array(xs, dtype=np.float32)
    return v / np.linalg.norm(v)


ENTRIES = [
    KBEntry("kb-a", "storage", "keep cold"),
    KBEntry("kb-b", "offers", "use code BREW15"),
    KBEntry("kb-c", "orders", "ships in 2 days"),
]


class FakeEmbedder:
    """Hand-made vectors per passage, so rankings are known in advance."""
    VECS = {
        "storage: keep cold": Embedding(unit(1, 0, 0), {"cold": 0.3}),
        "offers: use code BREW15": Embedding(unit(0, 1, 0), {"brew15": 0.5}),
        "orders: ships in 2 days": Embedding(unit(0, 0, 1), {"ships": 0.3}),
    }

    def encode_cached(self, texts):
        return [self.VECS[t] for t in texts]


class FakeReranker:
    """Scores passages by a fixed table, so the reranked order is known."""
    def __init__(self, table):
        self.table = table
        self.calls = []

    def score(self, query, passages):
        self.calls.append((query, passages))
        return [self.table[p] for p in passages]


@pytest.fixture
def retriever():
    return Retriever(FakeEmbedder(), ENTRIES, sparse_weight=0.3, top_k=3, reranker=None)


def test_lexical_score():
    assert lexical_score({"a": 0.5, "b": 0.2}, {"a": 0.4, "c": 1.0}) == pytest.approx(0.2)
    assert lexical_score({"a": 0.5}, {}) == 0.0
    assert lexical_score({"a": 0.5, "b": 0.2}, {"b": 0.5}) == lexical_score({"b": 0.5}, {"a": 0.5, "b": 0.2})


def test_dense_ranking(retriever):
    hits = retriever.search(Embedding(unit(0.9, 0.1, 0.0), {}))
    assert [h.id for h in hits] == ["kb-a", "kb-b", "kb-c"]
    assert hits[0].score >= hits[1].score >= hits[2].score


def test_sparse_breaks_dense_tie(retriever):
    # Dense is equal for kb-a and kb-b; the exact token "brew15" decides.
    q = Embedding(unit(1, 1, 0), {"brew15": 0.6})
    assert retriever.search(q)[0].id == "kb-b"
    # Dense-only ignores the token: tie keeps KB order.
    assert retriever.search(q, sparse_weight=0)[0].id == "kb-a"


def test_score_parts(retriever):
    h = retriever.search(Embedding(unit(0, 1, 0), {"brew15": 0.6}), k=1)[0]
    assert h.dense == pytest.approx(1.0)
    assert h.sparse == pytest.approx(0.3)
    assert h.score == pytest.approx(1.0 + 0.3 * 0.3)


def test_top_k(retriever):
    q = Embedding(unit(1, 0, 0), {})
    assert len(retriever.search(q, k=1)) == 1
    assert len(retriever.search(q)) == 3


def test_real_kb_loads():
    kb = load_kb()
    assert len(kb) == 19
    assert {e.id for e in kb} == {f"kb-{i:03d}" for i in range(1, 20)}


# --- Stage 2: reranking ----------------------------------------------------

RERANK_TABLE = {
    "storage: keep cold": 0.10,
    "offers: use code BREW15": 0.20,
    "orders: ships in 2 days": 0.90,   # stage 1 ranks this LAST for the query below
}


def make_reranking(candidates=3):
    rr = FakeReranker(RERANK_TABLE)
    r = Retriever(FakeEmbedder(), ENTRIES, sparse_weight=0.3, top_k=2,
                  reranker=rr, rerank_candidates=candidates)
    return r, rr


def test_rerank_reorders_and_trims():
    r, rr = make_reranking()
    hits = r.search(Embedding(unit(1, 0.1, 0), {}), query_text="when will it ship")
    assert [h.id for h in hits] == ["kb-c", "kb-b"]           # reranker order, top_k=2
    assert hits[0].score == hits[0].rerank == pytest.approx(0.90)
    assert len(rr.calls[0][1]) == 3                            # all candidates re-scored


def test_rerank_candidates_limit_stage1_pool():
    r, rr = make_reranking(candidates=2)
    hits = r.search(Embedding(unit(1, 0.1, 0), {}), query_text="when will it ship")
    # kb-c is outside the stage-1 top 2, so the reranker never sees it.
    assert "kb-c" not in [h.id for h in hits]
    assert len(rr.calls[0][1]) == 2


def test_no_rerank_without_query_text_or_when_disabled():
    r, rr = make_reranking()
    q = Embedding(unit(1, 0.1, 0), {})
    assert r.search(q)[0].rerank is None
    assert r.search(q, query_text="x", rerank=False)[0].rerank is None
    assert rr.calls == []
