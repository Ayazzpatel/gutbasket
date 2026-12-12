"""Router logic tests without the embedding model: decide() rules, flags,
and that intent examples are not copied from the test sets.
Accuracy with the real model: scripts/tune_router.py."""

from pathlib import Path

import pytest
import yaml

from normalise import normalise
from router import Flags, decide

ROOT = Path(__file__).parent.parent
CFG = yaml.safe_load((ROOT / "config/router.yaml").read_text(encoding="utf-8"))
TH = {"medical": 0.65, "order_status": 0.60, "off_topic": 0.58, "margin": 0.10, "kb_min": 0.40}


def scores(med=0.4, order=0.4, off=0.4, faq=0.4):
    return {"medical": med, "order_status": order, "off_topic": off, "faq": faq}


# --- decide() -------------------------------------------------------------

@pytest.mark.parametrize("s, kb, route", [
    (scores(med=0.70), 0.6, "medical"),                 # top + above threshold
    (scores(med=0.70, faq=0.71), 0.6, "llm"),           # medical not top -> no
    (scores(med=0.60), 0.6, "llm"),                     # below threshold
    (scores(med=0.70, order=0.69), 0.6, "medical"),     # medical needs no margin
    (scores(order=0.80, faq=0.60), 0.6, "order_no_id"),
    (scores(order=0.66, faq=0.60), 0.6, "llm"),         # margin 0.06 < 0.10
    (scores(order=0.55, faq=0.40), 0.6, "llm"),         # below threshold
    (scores(off=0.65, faq=0.50), 0.6, "decline"),
    (scores(off=0.65, faq=0.60), 0.6, "llm"),           # margin too small
    (scores(), 0.30, "decline"),                        # nothing related in KB
    (scores(), 0.60, "llm"),
])
def test_decide(s, kb, route):
    assert decide(s, kb, TH)[0] == route


def test_decide_layers():
    assert decide(scores(off=0.65), 0.6, TH)[1] == "router:off_topic"
    assert decide(scores(), 0.30, TH)[1] == "retrieval:low_score"


# --- flags ------------------------------------------------------------------

FLAGS = Flags(CFG)


@pytest.mark.parametrize("text, angry", [
    ("WORST COFFEE EVER!!! the bottle was leaking", True),
    ("bakwas service, 2 bottle toot ke aaye", True),
    ("This is ridiculous!!! two bottles were leaking", True),
    ("WHERE IS MY ORDER", False),            # caps alone is not enough
    ("where is my order??", False),          # "??" alone is not enough
    ("What is your refund policy?", False),
    ("Is this the best coffee?", False),
])
def test_angry(text, angry):
    n = normalise(text)
    assert (FLAGS.angry_score(n.raw, n.match) >= CFG["angry"]["threshold"]) == angry


@pytest.mark.parametrize("text, lang", [
    ("How long does cold brew last?", "en"),
    ("cold brew kitne din chalega?", "hinglish"),
    ("BREW15 code kaise use karun", "hinglish"),
    ("mera order", "en"),                    # one Hinglish word is not enough
    ("मेरा ऑर्डर कहाँ है", "hi"),
    ("أين طلبي؟", "ar"),
    ("என் ஆர்டர் எங்கே", "ta"),
    ("મારો ઓર્ડર ક્યાં છે", "gu"),
])
def test_lang(text, lang):
    assert FLAGS.lang(text) == lang


# --- intent examples must not leak from the test sets ------------------------

def _all_test_texts():
    rows = yaml.safe_load((ROOT / "eval/router_tests.yaml").read_text(encoding="utf-8"))
    qs = (ROOT / "eval/questions.txt").read_text(encoding="utf-8").splitlines()
    return {normalise(t).match for t in [r["text"] for r in rows] + qs if t.strip()}


def test_intent_examples_not_copied_from_tests():
    intents = yaml.safe_load((ROOT / "config/intents.yaml").read_text(encoding="utf-8"))
    tests = _all_test_texts()
    copied = [ex for exs in intents.values() for ex in exs if normalise(ex).match in tests]
    assert copied == []


def test_intent_examples_unique():
    intents = yaml.safe_load((ROOT / "config/intents.yaml").read_text(encoding="utf-8"))
    flat = [normalise(ex).match for exs in intents.values() for ex in exs]
    assert len(flat) == len(set(flat))
