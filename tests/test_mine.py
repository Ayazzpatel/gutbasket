"""Pipeline logic with a stub router and the fake LLM (no models, no cost)."""

from types import SimpleNamespace

import pytest

import mine
from retriever import Hit, load_kb
from router import Decision

KB = {e.id: e for e in load_kb()}


def decision(route="llm", kb=(("kb-001", 0.70),), lang="en", angry=False, ids=()):
    hits = tuple(Hit(i, s, s, 0.0) for i, s in kb)
    return Decision(route=route, layer=f"test:{route}", lang=lang, angry=angry,
                    angry_score=2 if angry else 0, kb_hits=hits, ids=ids)


class StubRouter:
    def __init__(self, d):
        self.d = d
        self.retriever = SimpleNamespace(by_id=KB)

    def route(self, text):
        return self.d


def run(d, question="q"):
    return mine.Pipeline(router=StubRouter(d), fake=True).answer(question)


@pytest.mark.parametrize("route", ["medical", "order_no_id", "decline", "greeting"])
def test_template_routes_skip_llm(route, monkeypatch):
    monkeypatch.setattr(mine, "call_llm", lambda *a, **k: pytest.fail("LLM must not be called"))
    out = run(decision(route=route, kb=()))
    assert out["model"] == "template" and out["cost_inr"] == 0.0
    assert out["input_tokens"] == out["output_tokens"] == 0
    assert out["answer"]


def test_order_with_id_template_shows_id():
    out = run(decision(route="order_with_id", kb=(), ids=("DB10231",)))
    assert "DB10231" in out["answer"]


def _fake_result():
    from llm import call_llm
    return call_llm("s", "u", model="fake")


def capture(monkeypatch):
    calls = []

    def fake_call(system, user, model, max_tokens):
        calls.append(dict(system=system, model=model, max_tokens=max_tokens))
        return _fake_result()

    monkeypatch.setattr(mine, "call_llm", fake_call)
    return calls


def test_llm_route_uses_only_retrieved_entries(monkeypatch):
    calls = capture(monkeypatch)
    out = mine.Pipeline(router=StubRouter(decision(kb=(("kb-001", 0.7), ("kb-009", 0.6)))),
                        fake=False).answer("q")
    system = calls[0]["system"]
    assert KB["kb-001"].text in system and KB["kb-009"].text in system
    assert KB["kb-016"].text not in system                   # not the whole KB
    assert out["kb_ids"] == ["kb-001", "kb-009"]


def test_default_uses_small_model_with_short_cap(monkeypatch):
    calls = capture(monkeypatch)
    pipe = mine.Pipeline(router=StubRouter(decision()), fake=False)
    out = pipe.answer("How long does it last?")
    assert calls[0]["model"] == "default" and calls[0]["max_tokens"] == 300
    assert out["escalated"] == ""


@pytest.mark.parametrize("d, reason", [
    (decision(angry=True), "angry"),
    (decision(kb=(("kb-015", 0.45),)), "weak_kb_match"),
])
def test_escalation(d, reason, monkeypatch):
    calls = capture(monkeypatch)
    out = mine.Pipeline(router=StubRouter(d), fake=False).answer("q")
    assert out["escalated"] == reason
    assert calls[0]["model"] == "escalation" and calls[0]["max_tokens"] == 1024


def test_prompt_language_and_tone():
    d = decision(lang="hinglish", angry=True)
    p = mine.build_prompt(d, KB)
    assert "Hinglish" in p and "apology" in p
    calm = mine.build_prompt(decision(), KB)
    assert "apology" not in calm


def test_output_has_baseline_fields():
    out = run(decision())
    for key in ("question", "answer", "input_tokens", "output_tokens", "latency_s",
                "stop_reason", "cost_inr", "model"):
        assert key in out


def test_answer_escalate_override(monkeypatch):
    calls = capture(monkeypatch)
    d = decision(kb=(("kb-001", 0.45),))            # weak match: would escalate
    pipe = mine.Pipeline(router=StubRouter(d), fake=True)
    pipe.answer("q", escalate=False)
    pipe.answer("q")
    off = mine.Pipeline(router=StubRouter(d), fake=True, escalate=False)
    off.answer("q", escalate=True)
    assert [c["max_tokens"] for c in calls] == [300, 1024, 1024]
