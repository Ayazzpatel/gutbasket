"""run_eval.py: run the versions, build a blind scoring sheet, print the results table.

  .venv/bin/python run_eval.py --run small_model mine_no_escalation   # real LLM calls
  .venv/bin/python run_eval.py --sheet     # blind sheet for hand scoring
  .venv/bin/python run_eval.py             # results table (uses scores if filled)

Versions (each adds one lever to the row above):
  baseline            baseline.py as given: Kimi K3, whole KB every time
  small_model         same prompt + whole KB, GLM-4.7 Flash instead of Kimi
  mine_no_escalation  router + templates + top-5 KB + short answers, Flash only
  mine                mine_no_escalation + Kimi K3 for angry / weak-KB questions

Blind scoring: answers from every version are shuffled per question and given
neutral ids (Q07-b). Identical answers (e.g. the same template) share one id,
so they get one score. The version behind each id is kept in .key.json; don't
open it before scoring. Fill eval/scoring/scores.csv with good = 1 or 0.
"""

import argparse
import csv
import json
import random
import re
from pathlib import Path

from pricing import CONFIG, cost_inr, per_1000_questions_inr

ROOT = Path(__file__).parent
QUESTIONS = ROOT / "eval" / "questions.txt"
EXPECTED = ROOT / "eval" / "expected.md"
SCORING = ROOT / "eval" / "scoring"
TABLE_OUT = ROOT / "eval" / "results_table.md"

VERSIONS = {  # order = table order
    "baseline": "Baseline (Kimi K3, whole KB)",
    "small_model": "+ Small model (GLM Flash, whole KB)",
    "mine_no_escalation": "+ Router, templates, top-5 KB, short answers",
    "mine": "+ Escalation to Kimi K3 (final)",
}
SEED = 2026


def results_path(version: str) -> Path:
    return ROOT / f"results_{version}.json"


def load_questions() -> list[str]:
    return [q.strip() for q in QUESTIONS.read_text(encoding="utf-8").splitlines() if q.strip()]


# --- running ------------------------------------------------------------------

def run_version(version: str, fake: bool = False) -> list[dict]:
    questions = load_questions()
    if version == "baseline":
        if fake:
            raise SystemExit("baseline has no fake mode; run baseline.py for real numbers")
        import baseline
        return [baseline.answer(q) for q in questions]

    if version == "small_model":
        import time
        import baseline
        from llm import call_llm
        out = []
        for q in questions:
            start = time.time()
            r = call_llm(baseline.SYSTEM_PROMPT.format(kb=baseline.load_kb()), q,
                         model="fake" if fake else "default", max_tokens=2048)
            out.append({"question": q, "answer": r.text, "input_tokens": r.input_tokens,
                        "output_tokens": r.output_tokens, "latency_s": round(time.time() - start, 2),
                        "stop_reason": r.stop_reason, "cache_read_tokens": r.cache_read_tokens,
                        "cache_write_tokens": r.cache_write_tokens,
                        "cost_inr": round(r.cost_inr, 5), "model": r.model})
        return out

    from mine import Pipeline
    pipe = Pipeline(fake=fake, escalate=(version == "mine"))
    pipe.router.route("warm up")  # load models before timing (cold start excluded)
    return [pipe.answer(q) for q in questions]


# --- metrics --------------------------------------------------------------------

def row_cost_inr(r: dict) -> float:
    """Recomputed from tokens so a new price or USD_INR rate updates every row."""
    if r["model"] == "template":
        return 0.0
    cr, cw = r.get("cache_read_tokens", 0), r.get("cache_write_tokens", 0)
    return cost_inr(r["model"], r["input_tokens"] - cr - cw, r["output_tokens"], cr, cw)


def summarise(results: list[dict]) -> dict:
    n = len(results)
    return {
        "n": n,
        "avg_in": sum(r["input_tokens"] for r in results) / n,
        "avg_out": sum(r["output_tokens"] for r in results) / n,
        "per_1000": per_1000_questions_inr([row_cost_inr(r) for r in results]),
        "avg_latency": sum(r["latency_s"] for r in results) / n,
        "truncated": sum(r.get("stop_reason") == "max_tokens" for r in results),
    }


# --- blind sheet ------------------------------------------------------------------

def expected_rows() -> dict[int, dict]:
    rows = {}
    for line in EXPECTED.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[0].isdigit():
            rows[int(cells[0])] = {"must": cells[3], "must_not": cells[4]}
    return rows


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def blind_items(all_results: dict[str, list[dict]], seed: int = SEED) -> list[dict]:
    """One item per distinct (question, answer); ids shuffled per question."""
    rng = random.Random(seed)
    n = len(next(iter(all_results.values())))
    items = []
    for qi in range(n):
        groups: dict[str, list[str]] = {}
        for version in sorted(all_results):
            text = all_results[version][qi]["answer"]
            groups.setdefault(_norm(text), []).append(version)
        texts = sorted(groups)
        rng.shuffle(texts)
        for j, text in enumerate(texts):
            items.append({"id": f"Q{qi + 1:02d}-{'abcdefgh'[j]}", "q": qi + 1,
                          "answer": text, "versions": groups[text]})
    return items


def write_sheet(all_results: dict[str, list[dict]], force: bool = False) -> Path:
    SCORING.mkdir(parents=True, exist_ok=True)
    scores_file = SCORING / "scores.csv"
    if scores_file.exists() and any(read_scores().values()) and not force:
        raise SystemExit("scores.csv already has scores; use --force to rebuild (ids will change)")

    items = blind_items(all_results)
    questions, expected = load_questions(), expected_rows()
    lines = ["# Blind scoring sheet", "",
             "Mark each answer in `scores.csv`: good = 1 if it has every **Must include** and "
             "no **Must NOT include**, else 0. Don't open `.key.json` until you're done.", ""]
    for qi, q in enumerate(questions, 1):
        e = expected.get(qi, {"must": "?", "must_not": "?"})
        lines += [f"## Q{qi:02d}. {q}", "", f"- **Must include:** {e['must']}",
                  f"- **Must NOT include:** {e['must_not']}", ""]
        for it in (i for i in items if i["q"] == qi):
            lines += [f"**{it['id']}**", "", "> " + it["answer"].replace("\n", "\n> "), ""]
    (SCORING / "sheet.md").write_text("\n".join(lines), encoding="utf-8")
    (SCORING / ".key.json").write_text(json.dumps(
        {i["id"]: {"versions": i["versions"], "answer": i["answer"]} for i in items},
        indent=1, ensure_ascii=False), encoding="utf-8")
    with scores_file.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "good", "note"])
        w.writerows([i["id"], "", ""] for i in items)
    return SCORING / "sheet.md"


def read_scores() -> dict[str, int | None]:
    path = SCORING / "scores.csv"
    if not path.exists():
        return {}
    out = {}
    for row in csv.DictReader(path.open(encoding="utf-8")):
        g = (row.get("good") or "").strip()
        if g not in ("", "0", "1"):
            raise ValueError(f"{row['id']}: good must be 0 or 1, got {g!r}")
        out[row["id"]] = int(g) if g else None
    return out


def good_counts(scores: dict, key: dict, all_results: dict) -> dict[str, tuple[int, int]]:
    """version -> (good, scored). An answer counts as scored only if the scored text
    is still the answer in the current results file (a re-run makes scores stale)."""
    counts: dict[str, list[int]] = {}
    for item_id, entry in key.items():
        qi = int(item_id[1:3]) - 1
        for v in entry["versions"]:
            c = counts.setdefault(v, [0, 0])
            current = all_results.get(v)
            if (scores.get(item_id) is not None and current is not None
                    and _norm(current[qi]["answer"]) == entry["answer"]):
                c[0] += scores[item_id]
                c[1] += 1
    return {v: (g, s) for v, (g, s) in counts.items()}


# --- table --------------------------------------------------------------------------

def table(all_results: dict[str, list[dict]], good: dict) -> str:
    lines = ["| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) "
             "| Avg latency (s) | Good answers (/15) |",
             "|---|---|---|---|---|---|"]
    for v, label in VERSIONS.items():
        if v not in all_results:
            continue
        s = summarise(all_results[v])
        g, scored = good.get(v, (0, 0))
        good_cell = f"{g}/{s['n']}" if scored == s["n"] else f"not scored ({scored}/{s['n']})"
        lines.append(f"| {label} | {s['avg_in']:,.0f} | {s['avg_out']:,.0f} | "
                     f"{s['per_1000']:,.1f} | {s['avg_latency']:.2f} | {good_cell} |")
    lines += ["",
              f"Cost formula: (uncached input × input price + cache read × cache-read price "
              f"+ cache write × cache-write price + output × output price) / 1,000,000 × "
              f"{CONFIG['usd_inr']} ₹/USD (rate date {CONFIG['usd_inr_date']}); "
              f"per 1,000 = mean cost per question × 1000, template answers count as ₹0. "
              f"Prices: config/models.yaml ({CONFIG['price_date']})."]
    return "\n".join(lines)


def load_all() -> dict[str, list[dict]]:
    return {v: json.loads(results_path(v).read_text(encoding="utf-8"))
            for v in VERSIONS if results_path(v).exists()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", nargs="*", choices=list(VERSIONS), default=[])
    ap.add_argument("--fake", action="store_true", help="offline fake LLM; writes results_fake_*.json")
    ap.add_argument("--sheet", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    for v in args.run:
        res = run_version(v, fake=args.fake)
        out = ROOT / f"results_{'fake_' if args.fake else ''}{v}.json"
        out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"{v}: {len(res)} answers -> {out.name}")
    if args.fake:
        raise SystemExit(0)  # fake results never go into the sheet or table

    results = load_all()
    if args.sheet:
        print("sheet:", write_sheet(results, force=args.force))
    key_file = SCORING / ".key.json"
    key = json.loads(key_file.read_text(encoding="utf-8")) if key_file.exists() else {}
    md = table(results, good_counts(read_scores(), key, results))
    TABLE_OUT.write_text(md + "\n", encoding="utf-8")
    print(md)
