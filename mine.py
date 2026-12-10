"""mine.py: the optimised Brew Buddy. Built on baseline.py's prompt and output format.

question -> router.route()
             template route -> fixed reply, no LLM call (Rs 0)
             llm route      -> top-5 KB entries (not the whole KB)
                               -> GLM-4.7 Flash, short answer
                               -> Kimi K3 only on escalation (weak KB match / angry)

Run:  .venv/bin/python mine.py            (real models)
      .venv/bin/python mine.py --fake     (offline, fake LLM)
Writes results_mine.json in the same format as results_baseline.json, plus
routing details per question.
"""

import argparse
import json
import time
from pathlib import Path

import yaml

from llm import call_llm
from templates import TEMPLATE_ROUTES, render_decision

ROOT = Path(__file__).parent
CFG = yaml.safe_load((ROOT / "config" / "pipeline.yaml").read_text(encoding="utf-8"))

# Same rules as baseline.SYSTEM_PROMPT, plus length, language and tone rules.
SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew
coffee.
Answer ONLY using the knowledge base entries below. If the answer is not in
them, say you are not sure and offer to connect the customer to the support team.
Never give medical advice.

Style:
- At most 3 short sentences. Use a short numbered list only for steps.
- No emojis, no greetings, no closing questions like "anything else?".
- Reply in the customer's language and style ({lang_hint}).
{tone}
KNOWLEDGE BASE ENTRIES:
{kb}
"""

LANG_HINT = {
    "hinglish": "they wrote Hinglish, so reply in natural Hinglish (Roman script)",
    "hi": "they wrote Hindi, so reply in Hindi",
    "ar": "they wrote Arabic, so reply in Arabic",
    "ta": "they wrote Tamil, so reply in Tamil",
}
ANGRY_TONE = ("- The customer is upset: open with one sincere apology, then answer, "
              "then offer to connect them to the support team.\n")


def build_prompt(decision, kb_by_id: dict) -> str:
    kb = "\n".join(f"- {kb_by_id[h.id].text}" for h in decision.kb_hits)
    return SYSTEM_PROMPT.format(
        lang_hint=LANG_HINT.get(decision.lang, "match the language they wrote in"),
        tone=ANGRY_TONE if decision.angry else "",
        kb=kb,
    )


def should_escalate(decision) -> str:
    """Return the reason to use the big model, or '' to stay on the small one."""
    rules = CFG["escalate_when"]
    if rules.get("angry") and decision.angry:
        return "angry"
    if decision.kb_hits and decision.kb_hits[0].score < rules["kb_score_below"]:
        return "weak_kb_match"
    return ""


class Pipeline:
    def __init__(self, router=None, fake: bool = False, escalate: bool = True):
        if router is None:
            from router import Router
            router = Router()
        self.router = router
        self.kb_by_id = router.retriever.by_id
        self.fake = fake
        self.escalate = escalate  # False = always the small model (ablation row)

    def answer(self, question: str, escalate: bool | None = None) -> dict:
        """escalate: per-call override of self.escalate (the demo UI's switch)."""
        start = time.time()
        d = self.router.route(question)
        route_s = time.time() - start
        base = {
            "question": question, "route": d.route, "layer": d.layer, "lang": d.lang,
            "angry": d.angry, "kb_ids": [h.id for h in d.kb_hits],
            "kb_best": round(d.kb_hits[0].score, 3) if d.kb_hits else None,
            "route_latency_s": round(route_s, 3),
        }

        if d.route in TEMPLATE_ROUTES:
            return {**base, "answer": render_decision(d), "input_tokens": 0, "output_tokens": 0,
                    "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_inr": 0.0,
                    "model": "template", "escalated": "", "stop_reason": "template",
                    "latency_s": round(time.time() - start, 2)}

        use_escalation = self.escalate if escalate is None else escalate
        reason = should_escalate(d) if use_escalation else ""
        role = "escalation" if reason else "default"
        model = "fake" if self.fake else CFG["models"][role]
        r = call_llm(build_prompt(d, self.kb_by_id), question, model=model,
                     max_tokens=CFG["max_tokens"][role])
        return {**base, "answer": r.text, "input_tokens": r.input_tokens,
                "output_tokens": r.output_tokens, "cache_read_tokens": r.cache_read_tokens,
                "cache_write_tokens": r.cache_write_tokens, "cost_inr": round(r.cost_inr, 5),
                "model": r.model, "escalated": reason, "stop_reason": r.stop_reason,
                "latency_s": round(time.time() - start, 2)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true", help="offline fake LLM (not for reported numbers)")
    ap.add_argument("--out", default="results_mine.json")
    args = ap.parse_args()

    pipe = Pipeline(fake=args.fake)
    pipe.router.route("warm up")  # load models before timing (cold start excluded)
    questions = [q.strip() for q in open("eval/questions.txt", encoding="utf-8") if q.strip()]
    results = [pipe.answer(q) for q in questions]
    json.dump(results, open(args.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("done:", len(results), "questions")
