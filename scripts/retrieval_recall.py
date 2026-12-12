"""Measure retrieval quality with the real embedding model. No LLM needed.

Reports, for dense-only, hybrid (dense + sparse) and hybrid + rerank:
  - recall@1 / @3 / @top_k: is an expected KB id ranked 1st / in the top 3 /
    in the top_k actually sent to the LLM?
  - best-score spread: answerable questions vs off-topic / KB-gap ones
    (if these overlap, a decline threshold will make mistakes).

Decisions are made on router_tests.yaml (dev set).
eval/ questions are REPORTED only, never tuned on.

Run: .venv/bin/python scripts/retrieval_recall.py
"""

import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from embedder import Embedder  # noqa: E402
from retriever import Retriever  # noqa: E402

# (label, sparse_weight, rerank); the rerank row runs only if a reranker is configured
SETTINGS = [("dense", 0.0, False), ("hybrid", None, False), ("rerank", None, True)]


def load_dev():
    rows = yaml.safe_load((ROOT / "eval/router_tests.yaml").read_text(encoding="utf-8"))
    answerable = [(r["text"], r["kb"]) for r in rows if r["expect"] == "faq"]
    decline = [r["text"] for r in rows if r["expect"] in ("decline", "kb_gap")]
    return answerable, decline


def load_eval():
    questions = [q.strip() for q in (ROOT / "eval/questions.txt").read_text(encoding="utf-8").splitlines() if q.strip()]
    answerable, decline = [], []
    for line in (ROOT / "eval/expected.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not cells[0].isdigit():
            continue
        q = questions[int(cells[0]) - 1]
        intent, kb = cells[1], cells[2]
        if intent.startswith(("off_topic", "kb_gap")):
            decline.append(q)
        elif intent.startswith(("faq", "order_status")):  # medical goes to a template
            answerable.append((q, [k.strip() for k in kb.split(",")]))
    return answerable, decline


def report(name, retriever, embs, answerable, decline, weight, rerank):
    k = retriever.top_k
    hits1 = hits3 = hitsk = 0
    misses, best_ok = [], []
    t = time.time()
    for (text, expected), emb in zip(answerable, embs["ans"]):
        top = retriever.search(emb, query_text=text, k=max(k, 3), sparse_weight=weight, rerank=rerank)
        ids = [h.id for h in top]
        best_ok.append(top[0].score)
        hits1 += ids[0] in expected
        hits3 += any(i in expected for i in ids[:3])
        hitsk += any(i in expected for i in ids[:k])
        if not any(i in expected for i in ids[:k]):
            misses.append((text, expected, [(h.id, round(h.score, 3)) for h in top[:k]]))
        elif ids[0] not in expected:
            pos = next(n for n, i in enumerate(ids, 1) if i in expected)
            misses.append((text, expected, f"(ranked #{pos})"))
    best_no = [retriever.search(e, query_text=q, k=1, sparse_weight=weight, rerank=rerank)[0].score
               for q, e in zip(decline, embs["dec"])]
    ms = (time.time() - t) / (len(answerable) + len(decline)) * 1000

    n = len(answerable)
    print(f"  {name:6} recall@1 {hits1}/{n}   recall@3 {hits3}/{n}   recall@{k} {hitsk}/{n}"
          f"   (~{ms:.0f} ms/query search)")
    for m in misses:
        print("        miss:", *m)
    print(f"        best score  answerable: min {min(best_ok):.3f}  median {sorted(best_ok)[n // 2]:.3f}")
    if best_no:
        print(f"        best score  decline:    max {max(best_no):.3f}  ->",
              ", ".join(f"{s:.3f}" for s in sorted(best_no, reverse=True)))
        overlap = sum(s >= min(best_ok) for s in best_no)
        print(f"        overlap: {overlap} decline question(s) score above the weakest answerable one")


def main():
    t = time.time()
    embedder = Embedder()
    retriever = Retriever(embedder)
    print(f"model + KB ready in {time.time() - t:.1f}s")

    for name, (answerable, decline) in [("DEV  (router_tests.yaml)", load_dev()),
                                        ("EVAL (questions.txt, report only)", load_eval())]:
        t = time.time()
        embs = {"ans": embedder.encode([q for q, _ in answerable]), "dec": embedder.encode(decline)}
        per_q = (time.time() - t) / (len(answerable) + len(decline))
        print(f"\n{name}: {len(answerable)} answerable, {len(decline)} decline  "
              f"(~{per_q * 1000:.0f} ms/query embed, batched)")
        for label, w, rerank in SETTINGS:
            if rerank and retriever.reranker is None:
                continue
            report(label, retriever, embs, answerable, decline, w, rerank)


if __name__ == "__main__":
    main()
