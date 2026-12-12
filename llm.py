"""One interface for every LLM call.

call_llm(system, user, model, max_tokens) -> LLMResult

`model` is an alias or role from config/models.yaml ("kimi-k3", "baseline",
"default", "escalation", "fake"). Token counts come from the provider's own
usage numbers, never estimates (except the fake model, which is never reported).
"""

import os
import time
from dataclasses import dataclass, field

from dotenv import load_dotenv

from pricing import CONFIG, cost_inr, model_config

load_dotenv()


@dataclass(frozen=True)
class LLMResult:
    text: str
    input_tokens: int            # TOTAL input = uncached + cache_read + cache_write
    output_tokens: int           # includes reasoning tokens
    latency_s: float
    model: str
    cost_inr: float
    stop_reason: str = ""
    reasoning: str = ""          # reasoning/thinking text, if the model returned any
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    raw_usage: dict = field(default_factory=dict)


# --- adapters ---------------------------------------------------------------

def _fake(system: str, user: str, max_tokens: int, extra: dict) -> dict:
    """Deterministic offline stand-in. Token counts are rough estimates."""
    text = f"[fake answer to: {user[:60]}]"
    return {
        "text": text, "reasoning": "", "stop_reason": "end_turn",
        "input_tokens": (len(system) + len(user)) // 4, "output_tokens": len(text) // 4,
        "cache_read": 0, "cache_write": 0, "raw_usage": {"estimated": True},
    }


_bedrock_client = None


def _bedrock():
    global _bedrock_client
    if _bedrock_client is None:
        import boto3
        from botocore.config import Config

        _bedrock_client = boto3.client(
            "bedrock-runtime",
            region_name=os.environ.get("AWS_REGION") or None,
            config=Config(retries={"mode": "adaptive", "max_attempts": 8}, read_timeout=300),
        )
    return _bedrock_client


def parse_converse(resp: dict) -> dict:
    """Pull answer text, reasoning and usage out of a Bedrock Converse response.

    Bedrock reports cached prompt tokens SEPARATELY from inputTokens: with an
    automatic prompt cache, inputTokens can be 7 while 1,181 more were read from
    cache. Reading only inputTokens undercounts input ~170x.
    """
    text, reasoning = [], []
    for block in resp["output"]["message"]["content"]:
        if "text" in block:
            text.append(block["text"])
        elif "reasoningContent" in block:
            rt = block["reasoningContent"].get("reasoningText", {})
            reasoning.append(rt.get("text", ""))
    usage = resp.get("usage", {})
    return {
        "text": "".join(text).strip(), "reasoning": "".join(reasoning),
        "stop_reason": resp.get("stopReason", ""),
        "input_tokens": usage.get("inputTokens", 0),            # uncached part only
        "output_tokens": usage.get("outputTokens", 0),
        "cache_read": usage.get("cacheReadInputTokens", 0),
        "cache_write": usage.get("cacheWriteInputTokens", 0),
        "raw_usage": usage,
    }


def _bedrock_call(model_id: str, system: str, user: str, max_tokens: int, extra: dict,
                  temperature: float | None) -> dict:
    inference = {"maxTokens": max_tokens}
    if temperature is not None:  # some models reject the field entirely
        inference["temperature"] = temperature
    kwargs = dict(
        modelId=model_id,
        system=[{"text": system}],
        messages=[{"role": "user", "content": [{"text": user}]}],
        inferenceConfig=inference,
    )
    if extra:
        kwargs["additionalModelRequestFields"] = extra
    return parse_converse(_bedrock().converse(**kwargs))


# --- public -------------------------------------------------------------------

def call_llm(system: str, user: str, model: str = "default", max_tokens: int = 1024) -> LLMResult:
    m = model_config(model)
    start = time.time()
    if m["alias"] == "fake":
        out = _fake(system, user, max_tokens, m["extra_request"])
    elif CONFIG["provider"] == "bedrock":
        out = _bedrock_call(m["id"], system, user, max_tokens, m["extra_request"],
                            m.get("temperature"))
    else:
        raise ValueError(f"unknown provider {CONFIG['provider']!r}")
    total_in = out["input_tokens"] + out["cache_read"] + out["cache_write"]
    return LLMResult(
        text=out["text"], input_tokens=total_in, output_tokens=out["output_tokens"],
        latency_s=round(time.time() - start, 3), model=m["alias"],
        cost_inr=cost_inr(m["alias"], out["input_tokens"], out["output_tokens"],
                          out["cache_read"], out["cache_write"]),
        stop_reason=out["stop_reason"], reasoning=out["reasoning"],
        cache_read_tokens=out["cache_read"], cache_write_tokens=out["cache_write"],
        raw_usage=out["raw_usage"],
    )
