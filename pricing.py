"""Cost formula used for every number in the results table.

cost_usd = ( uncached_input * input_price
           + cache_read     * cache_read_price     (provider prompt cache hit)
           + cache_write    * cache_write_price    (first time a prefix is cached)
           + output         * output_price ) / 1,000,000      prices are per 1M tokens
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


def _price(m: dict, key: str, tokens: int) -> float:
    price = m.get(key)
    if price is None:
        if tokens:
            raise ValueError(f"{m['alias']}: {tokens} tokens need {key}, which is not configured")
        return 0.0
    return tokens * price


def cost_usd(model: str, input_tokens: int, output_tokens: int,
             cache_read: int = 0, cache_write: int = 0) -> float:
    """input_tokens = UNCACHED input only; cached parts are passed separately."""
    m = model_config(model)
    return (_price(m, "input_per_m", input_tokens)
            + _price(m, "cache_read_per_m", cache_read)
            + _price(m, "cache_write_per_m", cache_write)
            + _price(m, "output_per_m", output_tokens)) / 1_000_000


def cost_inr(model: str, input_tokens: int, output_tokens: int,
             cache_read: int = 0, cache_write: int = 0) -> float:
    return cost_usd(model, input_tokens, output_tokens, cache_read, cache_write) * CONFIG["usd_inr"]


def per_1000_questions_inr(costs_inr: list[float]) -> float:
    """Average cost per question (zeros included) x 1000."""
    return sum(costs_inr) / len(costs_inr) * 1000 if costs_inr else 0.0
