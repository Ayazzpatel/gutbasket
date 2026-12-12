"""Fast path: near-certain routing with regex / keywords, before any model call.

Order of checks (first hit wins):
  1. medical keyword        -> "medical"        (safety first)
  2. order ID / AWB         -> "order_with_id"
  3. whole-message phrase   -> "greeting" | "thanks" | "handoff"
  4. emoji-only / empty     -> "thanks" | "greeting" | "empty"
Anything else returns None and goes on to the embedding router.

This module only decides the route. Template text lives elsewhere.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from normalise import Normalised

CONFIG_DIR = Path(__file__).parent / "config"

# Latin keywords must not start mid-word ("spills" must not match "pills").
# For Hindi/Arabic the preceding char is never a-z, so this is a plain
# substring search there (\b is unreliable around Indic vowel signs).
_NOT_AFTER_LATIN = r"(?<![a-z0-9])"
_NOT_BEFORE_ALNUM = r"(?![a-z0-9])"


@dataclass(frozen=True)
class FastHit:
    route: str
    layer: str
    locale: str | None = None
    ids: tuple[str, ...] = ()
    matched: str = ""  # what triggered the hit, for logs and debugging


def _load(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def _compile_ids(cfg: dict) -> re.Pattern:
    alternatives = [p for key in ("order_id", "awb") for p in cfg.get(key, [])]
    return re.compile(
        _NOT_AFTER_LATIN + "(?:" + "|".join(alternatives) + ")" + _NOT_BEFORE_ALNUM,
        re.IGNORECASE,
    )


def _compile_medical(cfg: dict) -> list[re.Pattern]:
    return [
        re.compile(_NOT_AFTER_LATIN + "(?:" + p + ")", re.IGNORECASE)
        for patterns in cfg.values()
        for p in patterns
    ]


def _compile_whole(cfg: dict) -> list[tuple[str, str, re.Pattern]]:
    return [
        (route, locale, re.compile(p, re.IGNORECASE))
        for route, by_locale in cfg.items()
        for locale, patterns in by_locale.items()
        for p in patterns
    ]


_IDS = _compile_ids(_load("id_patterns.yaml"))
_KEYWORDS = _load("keywords.yaml")
_MEDICAL = _compile_medical(_KEYWORDS["medical"])
_WHOLE = _compile_whole(_KEYWORDS["whole_message"])
_EMOJI = _KEYWORDS.get("emoji", {})


def _canonical_id(found: str) -> str:
    return re.sub(r"[^0-9a-z]", "", found.lower()).upper()


def check(norm: Normalised) -> FastHit | None:
    text = norm.match

    for pattern in _MEDICAL:
        m = pattern.search(text)
        if m:
            return FastHit("medical", "fastpath:medical_kw", matched=m.group(0))

    ids = tuple(dict.fromkeys(_canonical_id(m.group(0)) for m in _IDS.finditer(text)))
    if ids:
        return FastHit("order_with_id", "fastpath:order_id", ids=ids, matched=ids[0])

    for route, locale, pattern in _WHOLE:
        if pattern.fullmatch(text):
            return FastHit(route, f"fastpath:{route}", locale=locale, matched=text)

    if not text:  # emoji-only, punctuation-only or blank: `match` is empty
        for route, emojis in _EMOJI.items():
            if any(e in norm.clean for e in emojis):
                return FastHit(route, f"fastpath:{route}", matched=norm.clean)
        return FastHit("empty", "fastpath:empty", matched=norm.clean)

    return None
