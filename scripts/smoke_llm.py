"""One tiny real call per model, to confirm before the baseline run:
  - the model IDs work in your region
  - token usage is reported
  - whether reasoning blocks come back (and how big outputTokens gets)
Cost: a few paise.

Run: .venv/bin/python scripts/smoke_llm.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from llm import call_llm  # noqa: E402

SYSTEM = "You are a helpful assistant. Answer in one short sentence."
USER = "How long does opened cold brew coffee last in the fridge?"

for model in ("kimi-k3", "glm-4.7-flash"):
    try:
        r = call_llm(SYSTEM, USER, model=model, max_tokens=512)
    except Exception as e:  # show the real error (bad ID, no access, region...)
        print(f"{model}: FAILED  {type(e).__name__}: {e}\n")
        continue
    print(f"{model}: OK  {r.latency_s}s  in={r.input_tokens} out={r.output_tokens} "
          f"stop={r.stop_reason}  cost=₹{r.cost_inr:.4f}")
    print(f"  answer:    {r.text!r}")
    print(f"  reasoning: {len(r.reasoning)} chars{' -> ' + repr(r.reasoning[:120]) if r.reasoning else ''}")
    print(f"  raw usage: {r.raw_usage}\n")
