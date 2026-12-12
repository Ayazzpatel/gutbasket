from pathlib import Path

import pytest
import yaml

from fastpath import check
from normalise import normalise


def hit(text):
    return check(normalise(text))


# --- Order IDs / AWB -------------------------------------------------------

@pytest.mark.parametrize("text, ids", [
    ("db-10231", ("DB10231",)),
    ("DB 10231 kab aayega", ("DB10231",)),
    ("#DB10231.", ("DB10231",)),
    ("Where is DB10232?", ("DB10232",)),
    ("orders DB10231 and db10232 both missing", ("DB10231", "DB10232")),
    ("DB10231 DB10231", ("DB10231",)),          # duplicates collapsed
    ("AWB DL883201", ("DL883201",)),
    ("bd772110 tracking?", ("BD772110",)),
])
def test_order_ids(text, ids):
    h = hit(text)
    assert h and h.route == "order_with_id" and h.ids == ids


@pytest.mark.parametrize("text", [
    "ABDB123456",                # ID inside a longer code
    "DB1023199999",              # too many digits
    "DB123",                     # too few digits
    "call me on 9876500011",     # phone number is not an AWB
    "my pincode is 560034",
    "I want 10231 beans",        # no DB prefix
])
def test_not_order_ids(text):
    assert hit(text) is None


# --- Medical backstop ------------------------------------------------------

@pytest.mark.parametrize("text", [
    "I'm pregnant, can I drink cold brew?",
    "Is coffee okay during pregnancy?",
    "breastfeeding mom here, is cold brew fine?",
    "I take BP tablets, is coffee fine for me?",
    "I have a heart condition",
    "My doctor told me to cut down on caffeine",
    "pregnancy mein cold brew pi sakti hoon?",
    "bp ki dawai leta hoon, coffee chalegi?",
    "क्या गर्भावस्था में कॉफी पीना ठीक है?",
    "هل القهوة آمنة وأنا حامل؟",
])
def test_medical(text):
    h = hit(text)
    assert h and h.route == "medical"


@pytest.mark.parametrize("text", [
    "Which beans are at the heart of your cold brew?",
    "I heart your cold brew",
    "Is there sugar in the cold brew?",
    "it spills everywhere when I open the bottle",   # "pills" inside a word
    "ek bottle mein kitna caffeine hai?",           # caffeine fact, not medical
    "How much caffeine is in one bottle?",
])
def test_not_medical(text):
    assert hit(text) is None


def test_medical_beats_order_id():
    h = hit("My order DB10231 came, I'm pregnant, is it safe to drink?")
    assert h.route == "medical"


# --- Whole-message phrases -------------------------------------------------

@pytest.mark.parametrize("text, route, locale", [
    ("hi", "greeting", "en"),
    ("Hiiii 👋", "greeting", "en"),
    ("hello there!", "greeting", "en"),
    ("Good morning", "greeting", "en"),
    ("namaste", "greeting", "hinglish"),
    ("नमस्ते", "greeting", "hi"),
    ("مرحبا", "greeting", "ar"),
    ("thanksss!!!", "thanks", "en"),
    ("Thank you so much!", "thanks", "en"),
    ("ok thanks", "thanks", "en"),
    ("okk", "thanks", "en"),
    ("shukriya", "thanks", "hinglish"),
    ("धन्यवाद", "thanks", "hi"),
    ("شكرا", "thanks", "ar"),
    ("agent", "handoff", "en"),
    ("talk to a human", "handoff", "en"),
    ("Customer care please", "handoff", "en"),
    ("insaan se baat karao", "handoff", "hinglish"),
])
def test_whole_message(text, route, locale):
    h = hit(text)
    assert h and h.route == route and h.locale == locale


@pytest.mark.parametrize("text", [
    "hi, my order hasn't arrived",              # starts with a greeting
    "thanks, but my parcel still hasn't come",  # starts with thanks
    "I want to talk to a human about my refund",
    "hire",                                     # "hi" + more letters
    "this",
    "ok so how do I make cold brew",
])
def test_not_whole_message(text):
    assert hit(text) is None


# --- Emoji-only / empty ----------------------------------------------------

@pytest.mark.parametrize("text, route", [
    ("👍", "thanks"),
    ("🙏🏽", "thanks"),       # with skin tone
    ("👋", "greeting"),
    ("❤️", "empty"),
    ("   ", "empty"),
    ("!!!", "empty"),
])
def test_emoji_and_empty(text, route):
    assert hit(text).route == route


# --- Cross-check against the router test set -------------------------------

FAST_ROUTES = {"greeting", "thanks", "handoff", "order_with_id"}
ROUTER_TESTS = yaml.safe_load(
    (Path(__file__).parent.parent / "eval" / "router_tests.yaml").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", ROUTER_TESTS, ids=lambda c: c["text"])
def test_router_tests_consistency(case):
    """Fast-path routes must hit; medical may hit or be left to embeddings;
    everything else must NOT be caught by the fast path."""
    h = hit(case["text"])
    expect = case["expect"]
    if expect in FAST_ROUTES:
        assert h is not None and h.route == expect
    elif expect == "medical":
        assert h is None or h.route == "medical"
    else:
        assert h is None, f"fast path wrongly caught it as {h.route} ({h.matched!r})"
