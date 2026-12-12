"""Turn one user message into three views, each for a different consumer.

raw   - exactly what the user typed. Used for the anger check (CAPS, "!!!") and logs.
clean - light cleanup only. Sent to the embedding model and the LLM, which work
        best on natural text.
match - heavy cleanup. Used only for exact regex / keyword matching.

Pure function: no I/O, no state.
"""

import re
import unicodedata
from dataclasses import dataclass

MAX_CHARS = 1000

# Joiners carry meaning inside Indic/Arabic words and emoji sequences, so `clean`
# keeps them; `match` drops them.
_JOINERS = {"‌", "‍"}  # ZWNJ, ZWJ

_WHITESPACE = re.compile(r"\s+")

# 3+ repeats of a NON-digit collapse to 2: "hiiii" -> "hii", "!!!!" -> "!!".
# Digits are excluded so order IDs and amounts survive ("DB10000", "1000").
_REPEATS = re.compile(r"(\D)\1{2,}")

_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


@dataclass(frozen=True)
class Normalised:
    raw: str
    clean: str
    match: str
    truncated: bool


def _drop_invisible(text: str, keep_joiners: bool) -> str:
    """Remove control (Cc) and format (Cf) characters, e.g. zero-width spaces,
    BOM, bidi marks. Tabs/newlines become spaces."""
    out = []
    for ch in text:
        if ch in "\t\n\r":
            out.append(" ")
            continue
        if keep_joiners and ch in _JOINERS:
            out.append(ch)
            continue
        if unicodedata.category(ch) in ("Cc", "Cf"):
            continue
        out.append(ch)
    return "".join(out)


def _is_word_char(ch: str) -> bool:
    """Letters, numbers and combining marks. Marks matter: Hindi/Tamil words end
    in vowel signs (category M*) which must not be stripped as punctuation.
    Variation selectors (emoji styling) are marks too, but belong to emoji."""
    if "︀" <= ch <= "️":
        return False
    return unicodedata.category(ch)[0] in ("L", "N", "M")


def _strip_edges(text: str) -> str:
    """Strip punctuation, symbols and emoji from both ends only."""
    start, end = 0, len(text)
    while start < end and not _is_word_char(text[start]):
        start += 1
    while end > start and not _is_word_char(text[end - 1]):
        end -= 1
    return text[start:end]


def normalise(text: str) -> Normalised:
    if not isinstance(text, str):
        raise TypeError(f"expected str, got {type(text).__name__}")

    clean = unicodedata.normalize("NFKC", text)
    clean = _drop_invisible(clean, keep_joiners=True)
    clean = _WHITESPACE.sub(" ", clean).strip()
    truncated = len(clean) > MAX_CHARS
    if truncated:
        clean = clean[:MAX_CHARS].rstrip()

    match = _drop_invisible(clean, keep_joiners=False)
    match = match.casefold().translate(_QUOTES)
    match = _REPEATS.sub(r"\1\1", match)
    match = _strip_edges(match)

    return Normalised(raw=text, clean=clean, match=match, truncated=truncated)
