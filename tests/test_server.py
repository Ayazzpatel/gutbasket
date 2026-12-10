"""Demo server guards and API, with stub runners (no models, no cost)."""

import json
import threading

import pytest
from fastapi.testclient import TestClient

from server.app import WORST_INR, Settings, create_app
from server.guards import Budget, BudgetExceeded, RateLimiter, check_token

TOKEN = "t" * 24
H = {"Authorization": f"Bearer {TOKEN}"}


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def stub(cost, fail=False, **extra):
    def run(q, escalate=None):
        if fail:
            raise RuntimeError("boom")
        return {"answer": f"ans:{q}", "model": "glm-4.7-flash", "input_tokens": 10,
                "output_tokens": 5, "cache_read_tokens": 0, "cost_inr": cost,
                "latency_s": 0.1, "stop_reason": "end_turn", **extra}
    return run


MINE_EXTRA = dict(route="llm", layer="semantic", lang="en", angry=False, escalated="",
                  kb=[{"id": "kb-001", "topic": "storage"}], kb_ids=["kb-001"])


def client(tmp_path, runners=None, clock=None, **kw):
    s = Settings(token=TOKEN, spend_file=tmp_path / "spend.json", **kw)
    runners = runners or {"baseline": stub(0.5), "mine": stub(0.1, **MINE_EXTRA)}
    return TestClient(create_app(s, runners, clock=clock or Clock()))


def lines(resp):
    return [json.loads(l) for l in resp.text.splitlines() if l]


# --- guards -----------------------------------------------------------------

def test_check_token():
    assert check_token(TOKEN, TOKEN)
    assert not check_token("x" * 24, TOKEN)
    assert not check_token("", TOKEN) and not check_token(None, TOKEN)


def test_rate_limiter_window():
    c = Clock()
    rl = RateLimiter(2, clock=c)
    assert rl.hit() is None and rl.hit() is None
    assert rl.hit() == pytest.approx(60)
    c.t = 30
    assert rl.hit() == pytest.approx(30)
    c.t = 60                   # both t=0 hits expire; the blocked t=30 call was not recorded
    assert rl.hit() is None
    assert rl.remaining() == 1
    assert rl.hit("other") is None  # separate keys


def test_budget_reserve_settle_and_persist(tmp_path):
    f = tmp_path / "spend.json"
    b = Budget(10.0, f, today=lambda: "2026-12-10")
    b.reserve(6)
    with pytest.raises(BudgetExceeded):
        b.reserve(6)          # 6 reserved + 6 > 10
    b.settle(6, 0.7)
    assert b.spent == pytest.approx(0.7)
    b.reserve(6)              # reservation released
    assert Budget(10.0, f, today=lambda: "2026-12-10").spent == pytest.approx(0.7)


def test_budget_resets_next_day(tmp_path):
    day = ["2026-12-10"]
    b = Budget(10.0, tmp_path / "s.json", today=lambda: day[0])
    b.reserve(5)
    b.settle(5, 9.5)
    with pytest.raises(BudgetExceeded):
        b.reserve(1)
    day[0] = "2026-12-11"
    b.reserve(1)
    assert b.spent == 0


def test_budget_thread_safe(tmp_path):
    b = Budget(1000.0, tmp_path / "s.json", today=lambda: "d")

    def work():
        for _ in range(100):
            b.reserve(1)
            b.settle(1, 0.01)

    ts = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert b.spent == pytest.approx(8.0)


def test_worst_case_covers_real_costs():
    # The worst-case reservation must exceed any cost seen in real runs.
    for side, files in {"baseline": ["results_baseline.json"],
                        "mine": ["results_mine.json"]}.items():
        for f in files:
            costs = [r["cost_inr"] for r in json.load(open(f, encoding="utf-8"))]
            assert max(costs) < WORST_INR[side]


# --- API ----------------------------------------------------------------------

def test_requires_token(tmp_path):
    c = client(tmp_path)
    assert c.post("/api/compare", json={"prompt": "hi"}).status_code == 401
    assert c.post("/api/login", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = c.post("/api/login", headers=H)
    assert r.status_code == 200 and r.json()["prompts_left"] == 5


def test_failed_logins_lock_out_even_the_right_token(tmp_path):
    c = client(tmp_path)
    for _ in range(10):
        c.post("/api/login", headers={"Authorization": "Bearer wrong"})
    assert c.post("/api/login", headers=H).status_code == 429


def test_compare_streams_both_and_status(tmp_path):
    c = client(tmp_path)
    r = c.post("/api/compare", json={"prompt": "  hello  "}, headers=H)
    assert r.status_code == 200
    out = lines(r)
    sides = {l["side"]: l["result"] for l in out if "side" in l}
    assert set(sides) == {"baseline", "mine"}
    assert sides["mine"]["answer"] == "ans:hello"
    assert sides["mine"]["kb"] == [{"id": "kb-001", "topic": "storage"}]
    assert "route" not in sides["baseline"]
    assert out[-1]["status"]["spent_inr"] == pytest.approx(0.6)


def test_prompt_validation(tmp_path):
    c = client(tmp_path)
    assert c.post("/api/compare", json={"prompt": "   "}, headers=H).status_code == 422
    assert c.post("/api/compare", json={"prompt": "x" * 501}, headers=H).status_code == 422
    assert c.post("/api/compare", json={"prompt": "x" * 500}, headers=H).status_code == 200


def test_five_prompts_per_minute(tmp_path):
    clock = Clock()
    c = client(tmp_path, clock=clock)
    for _ in range(5):
        assert c.post("/api/compare", json={"prompt": "q"}, headers=H).status_code == 200
    r = c.post("/api/compare", json={"prompt": "q"}, headers=H)
    assert r.status_code == 429 and "60 s" in r.json()["detail"]
    clock.t = 61
    assert c.post("/api/compare", json={"prompt": "q"}, headers=H).status_code == 200


def test_budget_stops_prompts(tmp_path):
    called = []

    def counting(q, escalate=None):
        called.append(q)
        return stub(0.5)(q)

    c = client(tmp_path, runners={"baseline": counting, "mine": stub(0.1, **MINE_EXTRA)},
               budget_inr=WORST_INR["baseline"] + WORST_INR["mine"] + 0.5, prompts_per_min=100)
    assert c.post("/api/compare", json={"prompt": "a"}, headers=H).status_code == 200
    # spent 0.6 + worst case (reserved before calling) > limit now
    r = c.post("/api/compare", json={"prompt": "b"}, headers=H)
    assert r.status_code == 503 and called == ["a"]


def test_one_failing_model_still_returns_the_other(tmp_path):
    c = client(tmp_path, runners={"baseline": stub(0, fail=True), "mine": stub(0.1, **MINE_EXTRA)})
    out = lines(c.post("/api/compare", json={"prompt": "q"}, headers=H))
    by = {l["side"]: l for l in out if "side" in l}
    assert "error" in by["baseline"] and "boom" not in by["baseline"]["error"]
    assert by["mine"]["result"]["answer"] == "ans:q"
    assert out[-1]["status"]["spent_inr"] == pytest.approx(0.1)


def test_no_api_docs_exposed(tmp_path):
    c = client(tmp_path)
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert c.get(path).status_code == 404


def test_missing_token_env_refuses_to_start(monkeypatch):
    monkeypatch.setenv("DEMO_TOKEN", "short")
    with pytest.raises(RuntimeError):
        Settings.from_env()


# --- Kimi switched off (DEMO_BASELINE=0, DEMO_ESCALATION=0) -----------------------

def test_baseline_off_runs_only_mine(tmp_path):
    runners = {"baseline": lambda q, **k: pytest.fail("baseline must not run"),
               "mine": stub(0.01, **MINE_EXTRA)}
    c = client(tmp_path, runners=runners, baseline=False, escalation=False)
    assert c.post("/api/login", headers=H).json()["sides"] == ["mine"]
    out = lines(c.post("/api/compare", json={"prompt": "q"}, headers=H))
    assert [l["side"] for l in out if "side" in l] == ["mine"]


def test_escalation_off_reserves_only_flash_worst_case(tmp_path):
    small = WORST_INR["mine_no_escalation"] + 0.01
    assert small < WORST_INR["mine"]
    off = client(tmp_path, baseline=False, escalation=False, budget_inr=small)
    assert off.post("/api/compare", json={"prompt": "q"}, headers=H).status_code == 200
    on = client(tmp_path / "on", baseline=False, escalation=True, budget_inr=small)
    assert on.post("/api/compare", json={"prompt": "q"}, headers=H).status_code == 503


@pytest.mark.parametrize("value,expected", [("0", False), ("false", False), ("OFF", False),
                                            ("1", True), ("", True)])
def test_flags_from_env(monkeypatch, value, expected):
    monkeypatch.setenv("DEMO_TOKEN", TOKEN)
    monkeypatch.setenv("DEMO_BASELINE", value)
    monkeypatch.setenv("DEMO_ESCALATION", value)
    s = Settings.from_env()
    assert s.baseline is expected and s.escalation is expected


# --- per-request switches from the UI ------------------------------------------------

def recording(calls, cost=0.01, **extra):
    def run(q, escalate=None):
        calls.append(escalate)
        return stub(cost, **extra)(q)
    return run


def test_ui_switches_pick_versions(tmp_path):
    base, mine_calls = [], []
    c = client(tmp_path, runners={"baseline": recording(base),
                                  "mine": recording(mine_calls, **MINE_EXTRA)})
    out = lines(c.post("/api/compare", json={"prompt": "q", "baseline": False}, headers=H))
    assert [l["side"] for l in out if "side" in l] == ["mine"] and base == []
    out = lines(c.post("/api/compare", json={"prompt": "q", "mine": False}, headers=H))
    assert [l["side"] for l in out if "side" in l] == ["baseline"] and len(mine_calls) == 1
    r = c.post("/api/compare", json={"prompt": "q", "baseline": False, "mine": False}, headers=H)
    assert r.status_code == 422


def test_escalation_switch_passed_and_capped_by_server(tmp_path):
    calls = []
    runners = {"baseline": stub(0.5), "mine": recording(calls, **MINE_EXTRA)}
    c = client(tmp_path, runners=runners)
    c.post("/api/compare", json={"prompt": "q", "escalation": False}, headers=H)
    c.post("/api/compare", json={"prompt": "q"}, headers=H)
    capped = client(tmp_path / "capped", runners=runners, escalation=False)
    capped.post("/api/compare", json={"prompt": "q", "escalation": True}, headers=H)
    assert calls == [False, True, False]


def test_server_cap_beats_ui_switch_for_baseline(tmp_path):
    runners = {"baseline": lambda q, **k: pytest.fail("baseline is capped off"),
               "mine": stub(0.01, **MINE_EXTRA)}
    c = client(tmp_path, runners=runners, baseline=False)
    out = lines(c.post("/api/compare", json={"prompt": "q", "baseline": True}, headers=H))
    assert [l["side"] for l in out if "side" in l] == ["mine"]


def test_switch_lowers_reservation(tmp_path):
    # Budget fits Flash-only but not a Kimi escalation: the switch decides.
    small = WORST_INR["mine_no_escalation"] + 0.01
    c = client(tmp_path, budget_inr=small, prompts_per_min=100)
    body = {"prompt": "q", "baseline": False}
    assert c.post("/api/compare", json={**body, "escalation": True}, headers=H).status_code == 503
    assert c.post("/api/compare", json={**body, "escalation": False}, headers=H).status_code == 200
