"""Run the full router on eval/router_tests.yaml and print what it decided and why.
Used to TUNE thresholds and intent examples. Never tune on eval/questions.txt.

Run: .venv/bin/python scripts/tune_router.py
"""

import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from router import Router  # noqa: E402

# router_tests "expect" -> router route
EXPECTED_ROUTE = {"faq": "llm", "kb_gap": "llm"}
# router_tests "lang" -> what the language flag can detect
EXPECTED_LANG = {"gu-roman": "en"}  # romanised Gujarati is undetectable by script


def main():
    rows = yaml.safe_load((ROOT / "eval/router_tests.yaml").read_text(encoding="utf-8"))
    router = Router()

    ok_total, per_lang, per_layer = 0, defaultdict(lambda: [0, 0]), defaultdict(int)
    angry_ok = angry_n = lang_ok = 0
    by_intent = defaultdict(list)  # intent -> [(score, is_expected_intent)]

    print(f"{'':4} {'expected':13} {'got':13} {'layer':22} {'med':>5} {'ord':>5} {'off':>5} {'faq':>5} "
          f"{'marg':>5} {'kb':>5} lang  text")
    for r in rows:
        d = router.route(r["text"])
        want = EXPECTED_ROUTE.get(r["expect"], r["expect"])
        ok = d.route == want
        ok_total += ok
        per_lang[r["lang"]][0] += ok
        per_lang[r["lang"]][1] += 1
        per_layer[d.layer] += 1
        want_lang = EXPECTED_LANG.get(r["lang"], r["lang"])
        lang_ok += d.lang == want_lang
        if "angry" in r:
            angry_n += 1
            angry_ok += d.angry == r["angry"]

        s = d.intent_scores
        if s:
            for intent, score in s.items():
                exp_intent = {"order_no_id": "order_status", "decline": "off_topic"}.get(r["expect"], r["expect"])
                by_intent[intent].append((score, exp_intent == intent))
        fmt = lambda k: f"{s[k]:5.2f}" if k in s else "    -"
        kb = f"{d.kb_hits[0].score:5.2f}" if d.kb_hits else "    -"
        marg = f"{d.margin:5.2f}" if d.margin is not None else "    -"
        flag = "  " if ok else "XX"
        lang_mark = d.lang if d.lang == want_lang else f"{d.lang}!"
        angry_mark = " ANGRY" if d.angry else ""
        print(f"{flag:4} {want:13} {d.route:13} {d.layer:22} {fmt('medical')} {fmt('order_status')} "
              f"{fmt('off_topic')} {fmt('faq')} {marg} {kb} {lang_mark:5} {r['text'][:60]}{angry_mark}")

    n = len(rows)
    print(f"\nroute accuracy: {ok_total}/{n}")
    print("per language:  " + ", ".join(f"{k} {v[0]}/{v[1]}" for k, v in per_lang.items()))
    print(f"lang flag:     {lang_ok}/{n}    angry flag: {angry_ok}/{angry_n}")
    print("layers used:   " + ", ".join(f"{k} {v}" for k, v in sorted(per_layer.items())))

    print("\nintent score spread (semantic cases only): expected-intent rows vs the rest")
    for intent, pairs in by_intent.items():
        pos = sorted(s for s, e in pairs if e)
        neg = sorted(s for s, e in pairs if not e)
        pos_s = f"min {pos[0]:.2f}" if pos else "none"
        print(f"  {intent:13} expected: {pos_s:9}  others: max {neg[-1]:.2f}  (n={len(pos)}/{len(neg)})")


if __name__ == "__main__":
    main()
