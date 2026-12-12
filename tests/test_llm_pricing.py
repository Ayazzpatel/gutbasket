import pytest

import llm
from pricing import CONFIG, cost_inr, cost_usd, model_config, per_1000_questions_inr


# --- pricing ----------------------------------------------------------------

def test_cost_formula_kimi():
    # (1000 * 3.30 + 100 * 16.50) / 1e6 = 0.00495 USD
    assert cost_usd("kimi-k3", 1000, 100) == pytest.approx(0.00495)
    assert cost_inr("kimi-k3", 1000, 100) == pytest.approx(0.00495 * CONFIG["usd_inr"])


def test_cost_formula_flash():
    # (1000 * 0.07 + 100 * 0.40) / 1e6 = 0.00011 USD
    assert cost_usd("glm-4.7-flash", 1000, 100) == pytest.approx(0.00011)


def test_roles_resolve():
    assert model_config("baseline")["alias"] == "kimi-k3"
    assert model_config("default")["alias"] == "glm-4.7-flash"
    assert model_config("escalation")["alias"] == "kimi-k3"
    with pytest.raises(KeyError):
        model_config("gpt-unknown")


def test_per_1000_counts_template_answers_as_zero():
    # 2 LLM answers at 0.5 INR + 2 template answers at 0 -> mean 0.25 -> 250 per 1000
    assert per_1000_questions_inr([0.5, 0.5, 0.0, 0.0]) == pytest.approx(250)
    assert per_1000_questions_inr([]) == 0.0


def test_big_small_gap_is_real():
    big, small = model_config("baseline"), model_config("default")
    assert big["input_per_m"] / small["input_per_m"] > 10
    assert big["output_per_m"] / small["output_per_m"] > 10


# --- llm -------------------------------------------------------------------

def test_fake_model_offline():
    r = llm.call_llm("system", "hello", model="fake")
    assert r.text.startswith("[fake") and r.model == "fake" and r.cost_inr == 0.0


CONVERSE_RESPONSE = {
    "output": {"message": {"role": "assistant", "content": [
        {"reasoningContent": {"reasoningText": {"text": "thinking..."}}},
        {"text": "Finish within "},
        {"text": "7 days."},
    ]}},
    "stopReason": "end_turn",
    "usage": {"inputTokens": 1200, "outputTokens": 80, "totalTokens": 1280},
}


def test_parse_converse_separates_reasoning_from_answer():
    out = llm.parse_converse(CONVERSE_RESPONSE)
    assert out["text"] == "Finish within 7 days."
    assert out["reasoning"] == "thinking..."
    assert (out["input_tokens"], out["output_tokens"]) == (1200, 80)


class StubClient:
    def __init__(self):
        self.kwargs = None

    def converse(self, **kwargs):
        self.kwargs = kwargs
        return CONVERSE_RESPONSE


def test_bedrock_request_shape_and_cost(monkeypatch):
    stub = StubClient()
    monkeypatch.setattr(llm, "_bedrock", lambda: stub)
    r = llm.call_llm("You are Brew Buddy.", "How long does it last?", model="baseline", max_tokens=256)

    assert stub.kwargs["modelId"] == "us.moonshotai.kimi-k3"
    assert stub.kwargs["system"] == [{"text": "You are Brew Buddy."}]
    assert stub.kwargs["messages"][0]["content"] == [{"text": "How long does it last?"}]
    assert stub.kwargs["inferenceConfig"] == {"maxTokens": 256}   # Kimi rejects temperature
    assert "additionalModelRequestFields" not in stub.kwargs   # empty extra -> omitted
    assert r.text == "Finish within 7 days." and r.model == "kimi-k3"
    assert r.cost_inr == pytest.approx(cost_inr("kimi-k3", 1200, 80))


def test_temperature_sent_when_configured(monkeypatch):
    stub = StubClient()
    monkeypatch.setattr(llm, "_bedrock", lambda: stub)
    llm.call_llm("s", "u", model="default", max_tokens=100)
    assert stub.kwargs["modelId"] == "zai.glm-4.7-flash"
    assert stub.kwargs["inferenceConfig"] == {"maxTokens": 100, "temperature": 0.0}
