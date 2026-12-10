# Session 2 — side question about normalise.py

Exported from Claude Code (`~/.claude/projects/…/<session>.jsonl`). User prompts and assistant replies are complete. Tool calls and tool results are shortened. Internal reasoning blocks are left out. Secrets, tokens and the user's email are redacted.

---
## 👤 User · 2026-12-12 04:58 UTC

In normalise.py , what does zero width characters means ?

**Tool: Bash** Find zero-width references in normalise.py
```
grep -n -i -B3 -A10 "zero" /home/ayaz/GutBasket/normalise.py
```

<details><summary>result</summary>

```
36-
37-
38-def _drop_invisible(text: str, keep_joiners: bool) -> str:
39:    """Remove control (Cc) and format (Cf) characters, e.g. zero-width spaces,
40-    BOM, bidi marks. Tabs/newlines become spaces."""
41-    out = []
42-    for ch in text:
43-        if ch in "\t\n\r":
44-            out.append(" ")
45-            continue
46-        if keep_joiners and ch in _JOINERS:
47-            out.append(ch)
48-            continue
49-        if unicodedata.category(ch) in ("Cc", "Cf"):
```

</details>

**Tool: Bash** Show joiner handling
```
grep -n -B2 -A4 "_JOINERS\|keep_joiners" /home/ayaz/GutBasket/normalise.py | head -50
```

<details><summary>result</summary>

```
17-# Joiners carry meaning inside Indic/Arabic words and emoji sequences, so `clean`
18-# keeps them; `match` drops them.
19:_JOINERS = {"‌", "‍"}  # ZWNJ, ZWJ
20-
21-_WHITESPACE = re.compile(r"\s+")
22-
23-# 3+ repeats of a NON-digit collapse to 2: "hiiii" -> "hii", "!!!!" -> "!!".
--
36-
37-
38:def _drop_invisible(text: str, keep_joiners: bool) -> str:
39-    """Remove control (Cc) and format (Cf) characters, e.g. zero-width spaces,
40-    BOM, bidi marks. Tabs/newlines become spaces."""
41-    out = []
42-    for ch in text:
--
44-            out.append(" ")
45-            continue
46:        if keep_joiners and ch in _JOINERS:
47-            out.append(ch)
48-            continue
49-        if unicodedata.category(ch) in ("Cc", "Cf"):
50-            continue
--
77-
78-    clean = unicodedata.normalize("NFKC", text)
79:    clean = _drop_invisible(clean, keep_joiners=True)
80-    clean = _WHITESPACE.sub(" ", clean).strip()
81-    truncated = len(clean) > MAX_CHARS
82-    if truncated:
83-        clean = clean[:MAX_CHARS].rstrip()
84-
85:    match = _drop_invisible(clean, keep_joiners=False)
86-    match = match.casefold().translate(_QUOTES)
87-    match = _REPEATS.sub(r"\1\1", ma
… [43 more characters cut]
```

</details>

### 🤖 Claude · 2026-12-12 04:59 UTC

Zero-width characters are Unicode characters that take up no visible space. They're in the string, but you can't see them.

Common ones:
- **ZWSP (U+200B)**, zero-width space: an invisible word break.
- **ZWNJ (U+200C) and ZWJ (U+200D)**, the zero-width non-joiner and joiner: they control whether neighbouring characters join, as in Hindi or Arabic script and emoji like 👨‍👩‍👧.
- **BOM (U+FEFF)**: an invisible marker often left at the start of copy-pasted text.

**Why they matter:** `"pro\u200Bbiotic"` looks exactly like `"probiotic"` but won't match it, so keyword matching fails without any visible reason.

**What `normalise.py` does with them:**
- `_drop_invisible` (`normalise.py:38`) removes all of them. They fall under Unicode categories `Cc` (control) and `Cf` (format).
- `clean` keeps ZWNJ and ZWJ (`normalise.py:79`), because removing them changes Indic words and breaks emoji.
- `match` drops them too (`normalise.py:85`), because that text is only used for comparison.

