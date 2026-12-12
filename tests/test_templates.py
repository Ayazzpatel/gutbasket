import re

import pytest

from retriever import load_kb
from templates import ANGRY_PREFIX_ROUTES, TEMPLATE_ROUTES, load_templates, render

TEMPLATES = load_templates()
LOCALES = list(TEMPLATES)


def test_english_has_every_route():
    assert set(TEMPLATE_ROUTES) | {"angry_prefix"} <= set(TEMPLATES["en"])


@pytest.mark.parametrize("locale", LOCALES)
def test_locales_have_same_keys(locale):
    assert set(TEMPLATES[locale]) == set(TEMPLATES["en"])


@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("route", TEMPLATE_ROUTES)
def test_renders_cleanly(route, locale):
    text = render(route, locale, ids=("DB10231",))
    assert text.strip()
    assert "{" not in text and "}" not in text        # no unfilled placeholders
    assert len(text) < 400                            # short: 1-3 sentences


def test_order_with_id_uses_ids_and_never_asks_again():
    text = render("order_with_id", "en", ids=("DB10231", "DB10232"))
    assert "DB10231, DB10232" in text
    assert "order number" not in text


def test_order_no_id_asks_for_number():
    assert "order number" in render("order_no_id", "en")


@pytest.mark.parametrize("route", TEMPLATE_ROUTES)
def test_angry_prefix(route):
    angry = render(route, "en", ids=("DB10231",), angry=True)
    calm = render(route, "en", ids=("DB10231",), angry=False)
    prefix = TEMPLATES["en"]["angry_prefix"]
    assert angry.startswith(prefix) == (route in ANGRY_PREFIX_ROUTES)
    assert angry.endswith(calm)


def test_unknown_language_falls_back_to_english():
    assert render("greeting", "ar") == render("greeting", "en")
    assert render("greeting", "hinglish") != render("greeting", "en")


def test_llm_route_has_no_template():
    with pytest.raises(ValueError):
        render("llm")


KB_TEXT = " ".join(e.text for e in load_kb())

# A number WITH its unit is a fact ("3–7 business days"). Checking bare digits
# is too weak: "3–9 business days" passed it, since 3 and 9 both occur in the KB.
FACT = re.compile(
    r"₹\s?\d[\d,]*"
    r"|\d+(?:–\d+)?\s?(?:mg|ml|business days|days|am|pm|°C|weeks?|months?|hours?|%)"
)


def _facts(text):
    return set(FACT.findall(text))


@pytest.mark.parametrize("locale", LOCALES)
def test_every_fact_comes_from_the_kb(locale):
    """Templates must not drift from the KB: every number+unit phrase in a
    template must appear verbatim in the KB, and no bare number may be new."""
    kb_numbers = set(re.findall(r"\d+", KB_TEXT))
    for route in TEMPLATE_ROUTES:
        text = TEMPLATES[locale][route]
        missing = {f for f in _facts(text) if f not in KB_TEXT}
        assert not missing, f"{locale}/{route} states facts not in the KB: {missing}"
        extra = set(re.findall(r"\d+", text)) - kb_numbers
        assert not extra, f"{locale}/{route} has numbers not in the KB: {extra}"


@pytest.mark.parametrize("wrong", ["arrive in 3–9 business days", "about 200 mg", "₹59 shipping"])
def test_fact_check_catches_drift(wrong):
    assert {f for f in _facts(wrong) if f not in KB_TEXT}


def test_key_facts_present():
    en = TEMPLATES["en"]
    assert "150 mg" in en["medical"] and "60 mg" in en["medical"] and "doctor" in en["medical"]
    assert "1–2 business days" in en["order_no_id"] and "3–7 business days" in en["order_no_id"]
    assert "9 am to 7 pm IST" in en["handoff"]
