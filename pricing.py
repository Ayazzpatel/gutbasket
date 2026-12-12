"""Cost formula used for every number in the results table.

cost_usd = (input_tokens * input_price_per_M + output_tokens * output_price_per_M) / 1,000,000
cost_inr = cost_usd * usd_inr
cost per 1,000 questions = mean(cost_inr per question) * 1000
  (template / fast-path answers count as 0: no LLM call was made)
"""

from pathlib import Path

import yaml

CONFIG = yaml.safe_load((Path(__file__).parent / "config" / "models.yaml").read_text(encoding="utf-8"))


def model_config(alias: str) -> dict:
    alias = CONFIG["roles"].get(alias, alias)   # accept a role ("baseline") or an alias
    if alias not in CONFIG["models"]:
        raise KeyError(f"unknown model {alias!r}")
    return {"alias": alias, **CONFIG["models"][alias]}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    m = model_config(model)
    return (input_tokens * m["input_per_m"] + output_tokens * m["output_per_m"]) / 1_000_000


def cost_inr(model: str, input_tokens: int, output_tokens: int) -> float:
    return cost_usd(model, input_tokens, output_tokens) * CONFIG["usd_inr"]


def per_1000_questions_inr(costs_inr: list[float]) -> float:
    """Average cost per question (zeros included) x 1000."""
    return sum(costs_inr) / len(costs_inr) * 1000 if costs_inr else 0.0
