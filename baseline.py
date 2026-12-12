# baseline.py: the naive version. Sends the WHOLE knowledge base every time.
# Starter code from the assignment, unchanged except:
#   - call_llm is plugged into llm.py (Kimi K3 on Amazon Bedrock, the "big model")
#   - each result also records stop_reason (truncation visible), the provider's
#     prompt-cache split and the cost, since Bedrock caches the KB automatically
import glob, time, json

from llm import call_llm as _call_llm

def load_kb():
    text = ""
    for path in sorted(glob.glob("kb/*")):
        text += open(path, encoding="utf-8").read() + "\n"
    return text

SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew
coffee.
Answer ONLY using the knowledge base below. If the answer is not in it, say you
are not sure and offer to connect the customer to the support team.
Never give medical advice.

KNOWLEDGE BASE:
{kb}
"""

_last = None  # full LLMResult of the latest call (cache split, cost, stop reason)

def call_llm(system, user):
    """Plug in your provider here (Claude, OpenAI, Gemini, Groq...).
    Must return: (answer_text, input_tokens, output_tokens).
    Most provider responses include token usage; use those numbers."""
    global _last
    # Generous cap: Kimi K3's reasoning tokens count as output, and the naive
    # baseline should not be cut short by a tight limit.
    r = _call_llm(system, user, model="baseline", max_tokens=2048)
    _last = r
    return r.text, r.input_tokens, r.output_tokens  # input = uncached + cached

def answer(question):
    kb = load_kb()
    start = time.time()
    text, tok_in, tok_out = call_llm(SYSTEM_PROMPT.format(kb=kb), question)
    return {"question": question, "answer": text,
            "input_tokens": tok_in, "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2),
            "stop_reason": _last.stop_reason,
            "cache_read_tokens": _last.cache_read_tokens,
            "cache_write_tokens": _last.cache_write_tokens,
            "cost_inr": round(_last.cost_inr, 5),
            "model": _last.model}

if __name__ == "__main__":
    questions = [q.strip() for q in open("eval/questions.txt", encoding="utf-8")
if q.strip()]
    results = [answer(q) for q in questions]
    json.dump(results, open("results_baseline.json", "w"), indent=2,
ensure_ascii=False)
    print("done:", len(results), "questions")
