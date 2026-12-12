import pytest

from normalise import MAX_CHARS, normalise

# (input, expected clean, expected match)
CASES = [
    # whitespace
    ("  hello   world \n", "hello world", "hello world"),
    ("line1\nline2\tend", "line1 line2 end", "line1 line2 end"),
    # invisible characters (copy-paste from WhatsApp / phones)
    ("hi​", "hi", "hi"),                      # zero-width space
    ("﻿hello", "hello", "hello"),             # BOM
    ("‏مرحبا", "مرحبا", "مرحبا"),              # RTL mark
    ("hi\x07there", "hithere", "hithere"),         # control char
    # NFKC: full-width letters, non-breaking space
    ("ｈｉ", "hi", "hi"),
    ("cold brew", "cold brew", "cold brew"),
    # case: raw/clean keep it, match folds it
    ("WHERE IS MY ORDER", "WHERE IS MY ORDER", "where is my order"),
    # repeated characters
    ("hiiiii", "hiiiii", "hii"),
    ("thanksss!!!", "thanksss!!!", "thankss"),
    ("coffee", "coffee", "coffee"),                # double letters untouched
    ("whereee is it???", "whereee is it???", "wheree is it"),
    # digits are never collapsed (order IDs, amounts)
    ("DB10000", "DB10000", "db10000"),
    ("paid ₹1000", "paid ₹1000", "paid ₹1000"),
    # edge punctuation / emoji stripped, internal kept
    ("thanks!!", "thanks!!", "thanks"),
    ("hi 👋", "hi 👋", "hi"),
    ("db-10231?", "db-10231?", "db-10231"),
    ("is it ok? yes!", "is it ok? yes!", "is it ok? yes"),
    # curly quotes from phone keyboards
    ("hasn’t arrived", "hasn’t arrived", "hasn't arrived"),
    # Indic / Arabic: trailing vowel signs (combining marks) must survive
    ("मेरा ऑर्डर नहीं आया", "मेरा ऑर्डर नहीं आया", "मेरा ऑर्डर नहीं आया"),
    ("नहीं!", "नहीं!", "नहीं"),
    ("என் ஆர்டர் இன்னும் வரவில்லை", "என் ஆர்டர் இன்னும் வரவில்லை", "என் ஆர்டர் இன்னும் வரவில்லை"),
    ("أين طلبي؟", "أين طلبي؟", "أين طلبي"),       # Arabic question mark stripped
    # empty / emoji-only: match becomes empty
    ("   ", "", ""),
    ("", "", ""),
    ("👍", "👍", ""),
    ("❤️", "❤️", ""),                              # emoji + variation selector
    ("!!!", "!!!", ""),
]


@pytest.mark.parametrize("text, clean, match", CASES)
def test_views(text, clean, match):
    n = normalise(text)
    assert n.raw == text
    assert n.clean == clean
    assert n.match == match


def test_joiners_kept_in_clean_dropped_in_match():
    text = "क्‍ष"  # ZWJ inside a Devanagari conjunct
    n = normalise(text)
    assert "‍" in n.clean
    assert "‍" not in n.match


def test_truncation():
    n = normalise("a" * (MAX_CHARS + 500))
    assert n.truncated
    assert len(n.clean) == MAX_CHARS
    assert not normalise("short").truncated


def test_raw_is_untouched_even_when_truncated():
    text = "  HELLO!!!  " + "x" * 2000
    assert normalise(text).raw == text


def test_rejects_non_string():
    with pytest.raises(TypeError):
        normalise(None)
