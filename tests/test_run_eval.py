"""run_eval: cost recomputation, blind sheet, unblinding, table. No LLM calls."""

import pytest

import run_eval as ev
from pricing import cost_inr


def res(answer, model="glm-4.7-flash", tin=100, tout=20, cr=0, cw=0, lat=1.0, stop="end_turn"):
    return {"question": "q", "answer": answer, "model": model, "input_tokens": tin,
            "output_tokens": tout, "cache_read_tokens": cr, "cache_write_tokens": cw,
            "latency_s": lat, "stop_reason": stop}


def test_template_costs_zero():
    assert ev.row_cost_inr(res("x", model="template", tin=0, tout=0)) == 0.0


def test_cached_cost_splits_input():
    r = res("x", model="kimi-k3", tin=1200, tout=300, cr=1187)
    assert ev.row_cost_inr(r) == pytest.approx(cost_inr("kimi-k3", 13, 300, 1187, 0))


def test_summarise_includes_template_zeros():
    s = ev.summarise([res("a", tin=200, tout=40, lat=2.0),
                      res("b", model="template", tin=0, tout=0, lat=0.0, stop="template")])
    assert s["avg_in"] == 100 and s["avg_out"] == 20 and s["avg_latency"] == 1.0
    assert s["per_1000"] == pytest.approx(cost_inr("glm-4.7-flash", 200, 40) / 2 * 1000)


def test_truncation_counted():
    assert ev.summarise([res("a", stop="max_tokens"), res("b")])["truncated"] == 1


def test_expected_has_15_rows_with_rules():
    rows = ev.expected_rows()
    assert sorted(rows) == list(range(1, 16))
    assert all(r["must"] and r["must_not"] for r in rows.values())


RESULTS = {
    "v1": [res("same template"), res("alpha")],
    "v2": [res("same   template"), res("beta")],     # whitespace differs only
    "v3": [res("other"), res("alpha")],
}


def test_identical_answers_share_one_item():
    items = ev.blind_items(RESULTS)
    q1 = [i for i in items if i["q"] == 1]
    assert len(q1) == 2
    assert sorted(v for i in q1 for v in i["versions"]) == ["v1", "v2", "v3"]
    shared = next(i for i in q1 if len(i["versions"]) == 2)
    assert shared["versions"] == ["v1", "v2"]


def test_every_version_once_per_question():
    for qi in (1, 2):
        vs = [v for i in ev.blind_items(RESULTS) if i["q"] == qi for v in i["versions"]]
        assert sorted(vs) == ["v1", "v2", "v3"]


def test_ids_deterministic_and_unique():
    a, b = ev.blind_items(RESULTS), ev.blind_items(RESULTS)
    assert a == b
    assert len({i["id"] for i in a}) == len(a)


def test_ids_do_not_reveal_version_order():
    # 15 questions with 4 distinct answers each: with a real shuffle, the
    # alphabetically first version must not always get label "a".
    rs = {v: [res(f"{v}-{q}") for q in range(15)] for v in ("a1", "b2", "c3", "d4")}
    firsts = [i["versions"][0] for i in ev.blind_items(rs) if i["id"].endswith("-a")]
    assert len(set(firsts)) > 1


@pytest.fixture
def scoring_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "SCORING", tmp_path)
    return tmp_path


def fill(path, marks):
    import csv
    rows = list(csv.DictReader(path.open()))
    for r in rows:
        r["good"] = marks.get(r["id"], "")
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, ["id", "good", "note"])
        w.writeheader()
        w.writerows(rows)


def _key(d):
    import json
    return json.loads((d / ".key.json").read_text())


def test_sheet_and_unblinding(scoring_dir):
    ev.write_sheet(RESULTS)
    key = _key(scoring_dir)
    marks = {i: ("1" if "alpha" in e["answer"] or "template" in e["answer"] else "0")
             for i, e in key.items()}
    fill(scoring_dir / "scores.csv", marks)
    good = ev.good_counts(ev.read_scores(), key, RESULTS)
    assert good == {"v1": (2, 2), "v2": (1, 2), "v3": (1, 2)}


def test_partial_scores_reported_as_partial(scoring_dir):
    ev.write_sheet(RESULTS)
    key = _key(scoring_dir)
    first = sorted(key)[0]
    fill(scoring_dir / "scores.csv", {first: "1"})
    good = ev.good_counts(ev.read_scores(), key, RESULTS)
    assert sum(s for _, s in good.values()) == len(key[first]["versions"])


def test_rerun_makes_scores_stale(scoring_dir):
    ev.write_sheet(RESULTS)
    key = _key(scoring_dir)
    fill(scoring_dir / "scores.csv", {i: "1" for i in key})
    rerun = {**RESULTS, "v3": [res("other"), res("new answer")]}
    good = ev.good_counts(ev.read_scores(), key, rerun)
    assert good["v3"] == (1, 1) and good["v1"] == (2, 2)


def test_sheet_refuses_to_overwrite_scores(scoring_dir):
    ev.write_sheet(RESULTS)
    fill(scoring_dir / "scores.csv", {sorted(_key(scoring_dir))[0]: "1"})
    with pytest.raises(SystemExit):
        ev.write_sheet(RESULTS)
    ev.write_sheet(RESULTS, force=True)


def test_bad_score_rejected(scoring_dir):
    ev.write_sheet(RESULTS)
    fill(scoring_dir / "scores.csv", {sorted(_key(scoring_dir))[0]: "2"})
    with pytest.raises(ValueError):
        ev.read_scores()


def test_table_marks_unscored():
    md = ev.table({"mine": [res("a")] * 15}, {"mine": (10, 12)})
    assert "not scored (12/15)" in md and "Cost formula" in md
    md = ev.table({"mine": [res("a")] * 15}, {"mine": (12, 15)})
    assert "| 12/15 |" in md


def test_no_escalation_switch(monkeypatch):
    import mine
    from tests.test_mine import StubRouter, capture, decision
    calls = capture(monkeypatch)
    d = decision(kb=(("kb-001", 0.45),), angry=True)
    mine.Pipeline(router=StubRouter(d), fake=True, escalate=False).answer("q")
    mine.Pipeline(router=StubRouter(d), fake=True).answer("q")
    assert [c["model"] for c in calls] == ["fake", "fake"]
    # model name is "fake" in both; check max_tokens which differs by role
    assert [c["max_tokens"] for c in calls] == [300, 1024]
