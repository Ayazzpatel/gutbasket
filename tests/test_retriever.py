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


@pytest.fixture
def retriever():
    return Retriever(FakeEmbedder(), ENTRIES, sparse_weight=0.3, top_k=3)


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
