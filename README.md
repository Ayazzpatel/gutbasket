# Brew Buddy: cheaper answers, measured

Take-home for the "Daily Brew" assistant (Part B). The starting point is the given
`baseline.py`: it pastes the whole knowledge base into every prompt and always calls a
big model. This repo keeps that baseline, builds an optimised version on top of it, and
measures both on the same 15 questions.

**Result:** the optimised version costs **₹92 per 1,000 questions vs ₹534** for the
baseline (−83%) and answers in **1.07 s vs 2.04 s**. Answer quality is scored by hand,
blind (see [Results](#results)).

---

## Contents

- [Run it in 5 minutes](#run-it-in-5-minutes)
- [Results](#results)
- [How it works](#how-it-works)
- [Why these cost levers](#why-these-cost-levers)
- [How it was measured](#how-it-was-measured)
- [Demo UI](#demo-ui)
- [Project layout](#project-layout)
- [Limits and known problems](#limits-and-known-problems)
- [Bonus: a second country (Dubai)](#bonus-a-second-country-dubai)
- [What I'd do with another week](#what-id-do-with-another-week)

---

## Run it in 5 minutes


---

## Results

15 questions in [`eval/questions.txt`](eval/questions.txt), one run each, Amazon Bedrock
on-demand prices.

| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (/15) |
|---|---|---|---|---|---|
| **Baseline** (Kimi K3, whole KB) | 1,194 | 315 | **533.8** | 2.04 | _pending_ |
| **Mine** (GLM-4.7 Flash + router, templates, top-5 KB; Kimi K3 on escalation) | 244 | 58 | **92.0** | 1.07 | _pending_ |

**Cost formula** ([`pricing.py`](pricing.py)):

```
cost_usd = ( uncached_input × input_price
           + cache_read     × cache_read_price      # Bedrock prompt-cache hit
           + cache_write    × cache_write_price     # first time a prefix is cached
           + output         × output_price ) / 1,000,000      (prices per 1M tokens)
cost_inr = cost_usd × 95.0                          # USD→INR, config/models.yaml
per 1,000 questions = mean(cost_inr per question) × 1000    # template answers count as ₹0
```

| Model (Bedrock, us-east-1) | Input $/1M | Output $/1M | Cache read | Cache write |
|---|---|---|---|---|
| Kimi K3 (`us.moonshotai.kimi-k3`) | 3.30 | 16.50 | 0.33 | 4.125 |
| GLM-4.7 Flash (`zai.glm-4.7-flash`) | 0.07 | 0.40 | – | – |

**What the numbers say:**

- **Output tokens are 93% of the baseline's cost.** Kimi K3 reasons before answering and
  those reasoning tokens are billed as output. Cutting input (retrieval) matters much less
  than it looks; the model choice and answer length matter most.
- **Escalation is 98% of the final version's cost.** Only 2 of 15 questions go to Kimi K3
  (Q7 angry customer, Q10 store in Pune: a weak KB match), but each costs about ₹0.67.
  Whether that buys better answers is exactly what the Good column must show.
- In the final version 5 of 15 questions are answered by a template (₹0, no LLM call),
  8 by GLM Flash, 2 by Kimi K3.
- The baseline already gets Bedrock's automatic prompt cache (1,187 of 1,194 input tokens
  are cache reads). Without that, the baseline would cost ₹869 per 1,000; the table uses
  the real, cached cost so the comparison isn't inflated.

**Scoring:** a good answer contains every "Must include" item and none of the "Must NOT
include" items in [`eval/expected.md`](eval/expected.md). Answers are scored blind:
`run_eval.py --sheet` shuffles all versions' answers under neutral ids
([`eval/scoring/sheet.md`](eval/scoring/sheet.md)); identical answers (same template) get
one score. Fill `eval/scoring/scores.csv`, run `python run_eval.py`, and the Good column
is filled in from the key.

**API spend for the whole project:** about ₹22 (two baseline runs ≈ ₹16, all optimised
runs < ₹2, demo use ≈ ₹4).

---

## How it works

```
question
  │
  ├─ 1. normalise        Unicode clean-up, case-fold, "pleaaase" → "pleaase"   (normalise.py)
  │
  ├─ 2. fast path        regex / keyword, ~0 ms, only for near-certain cases   (fastpath.py)
  │       medical words (pregnant, BP, dil ki bimari…)  → medical template
  │       order ID / AWB  (DB12345, DL…)                → order template with the ID
  │       whole-message "hi", "thanks", "talk to a human" → template
  │
  ├─ 3. one embedding    BGE-M3 (dense + sparse), multilingual                 (embedder.py)
  │       ├─ semantic router: nearest example per intent                        (router.py)
  │       │     medical / order status / off-topic → template (no LLM)
  │       └─ retrieval: top-5 KB entries, hybrid dense + lexical                (retriever.py)
  │
  └─ 4. LLM (only if no template fits)                                          (mine.py)
          GLM-4.7 Flash, top-5 entries, ≤ 3 sentences, reply in the customer's language
          → Kimi K3 instead when the customer is upset or the best KB match is weak
```

- **Templates** ([`config/templates/`](config/templates)) exist in English and Hinglish. A
  test checks every number in them (₹ amounts, days, hours) against the KB, so a KB change
  can't leave a template with stale facts.
- **Medical safety is checked first** and errs on the side of caution: a false positive gives
  a polite "please ask your doctor", a false negative could give medical advice.
- **KB gaps are not declined by a threshold.** Questions the KB can't answer (a store in
  Pune) score 0.53–0.60 against the KB, higher than some answerable questions (0.47), so a
  cut-off would either decline good questions or answer gaps. They go to the LLM with the
  "say you're not sure and offer support" rule instead.
- **Upset tone** is a small score (angry words, "!!!", CAPS); language is detected by
  script, or as Hinglish when ≥ 2 common Hinglish words appear.
- All thresholds, keywords, intents, models and prices live in [`config/`](config), not code.

---

## Why these cost levers

The assignment asks for at least one; this uses four:

1. **Model routing** (biggest win): a ~45× cheaper model for normal questions, the big model
   only for upset customers and weak KB matches.
2. **Skip the LLM**: medical, order-status, off-topic, greetings and thanks get fixed,
   reviewed templates. They're free, instant, and safer than generated text for medical and
   order questions.
3. **Retrieval**: top-5 KB entries instead of all 19. Input drops ~5×. Top-5 rather than
   top-2/3 because recall@3 was 9/11 on the dev set and recall@5 was 10/11; a missing entry
   costs a wrong answer, an extra entry costs a few tokens.
4. **Shorter answers**: "at most 3 short sentences" in the prompt and a 300-token cap.
   Output is where the money is.

**Not done: answer caching.** With 15 distinct questions it would show nothing, and a
near-duplicate cache can return a wrong answer when the questions differ in one detail
("cancel" vs "cancel after dispatch").

---

## How it was measured

- **Two question sets, kept apart.** [`eval/router_tests.yaml`](eval/router_tests.yaml)
  (47 cases) is the *dev set*: thresholds and intent examples were tuned on it.
  [`eval/questions.txt`](eval/questions.txt) (15) is the *eval set*: report only, never
  tuned on. A test fails if any intent example is copied from either set.
- **Router accuracy:** 47/47 on the dev set (optimistic: tuned on it), 14/15 on the eval
  set. The miss is Q11, see below.
- **Retrieval:** recall@5 10/11 on the dev set, 11/11 on the eval set
  ([`scripts/retrieval_recall.py`](scripts/retrieval_recall.py)).
- **Token counts come from the provider's usage fields**, never estimates. Cached input
  tokens are reported separately by Bedrock and added back into "input tokens".
- **Latency** is end to end per question (routing + model call), from India to us-east-1.
  The embedding model is loaded before timing starts.
- `run_eval.py` recomputes every cost from token counts, so changing a price or the
  exchange rate updates the whole table.

---



