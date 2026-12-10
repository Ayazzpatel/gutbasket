"""Convert a Claude Code JSONL transcript to readable, redacted Markdown.

Usage: python -I scripts/export_ai_logs.py <session.jsonl> <out.md> "<title>" [secret ...]
Every extra argument is an exact string to redact (pass the values from .env).
"""
import json
import re
import sys
from pathlib import Path

SRC, OUT, TITLE = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
SECRETS = [s for s in sys.argv[4:] if s]  # exact values to redact

RESULT_MAX = 1200
INPUT_MAX = 1500

PATTERNS = [
    (re.compile(r"ABSK[A-Za-z0-9+/=_-]{20,}"), "[REDACTED_BEDROCK_KEY]"),
    (re.compile(r"(AWS_BEARER_TOKEN_BEDROCK\s*=\s*)\S+"), r"\1[REDACTED]"),
    (re.compile(r"(DEMO_TOKEN\s*=\s*)[A-Za-z0-9_-]{20,}"), r"\1[REDACTED]"),
    (re.compile(r'("(?:accountUuid|organizationUuid)"\s*:\s*")[0-9a-f-]{36}'), r"\1[REDACTED]"),
    (re.compile(r"(AKIA|ASIA)[A-Z0-9]{16}"), "[REDACTED_AWS_KEY_ID]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.(?:edu|in|com)\b(?:\.in)?"), "[REDACTED_EMAIL]"),
]


def redact(text: str) -> str:
    for s in SECRETS:
        text = text.replace(s, "[REDACTED]")
    for pat, rep in PATTERNS:
        text = pat.sub(rep, text)
    return text


def cut(text: str, n: int) -> str:
    text = text.rstrip()
    if len(text) <= n:
        return text
    return text[:n] + f"\n… [{len(text) - n} more characters cut]"


def fence(text: str) -> str:
    ticks = "```"
    while ticks in text:
        ticks += "`"
    return f"{ticks}\n{text}\n{ticks}"


def tool_input(name: str, inp: dict) -> str:
    if name == "Bash":
        body = inp.get("command", "")
        head = inp.get("description", "")
    elif name in ("Write",):
        body = inp.get("content", "")
        head = inp.get("file_path", "")
    elif name == "Edit":
        body = f"--- old\n{inp.get('old_string','')}\n+++ new\n{inp.get('new_string','')}"
        head = inp.get("file_path", "")
    elif name == "Read":
        return f"`{inp.get('file_path','')}`"
    else:
        body = json.dumps(inp, ensure_ascii=False, indent=1)
        head = ""
    out = f"{head}\n" if head else ""
    return out + fence(cut(body, INPUT_MAX))


def result_text(block) -> str:
    c = block.get("content")
    if isinstance(c, list):
        c = "\n".join(b.get("text", "[image]") if b.get("type") == "text" else f"[{b.get('type')}]" for b in c)
    return str(c or "")


def main():
    lines = [f"# {TITLE}", "",
             "Exported from Claude Code (`~/.claude/projects/…/<session>.jsonl`). "
             "User prompts and assistant replies are complete. Tool calls and tool results "
             "are shortened. Internal reasoning blocks are left out. Secrets, tokens and the "
             "user's email are redacted.", ""]
    for raw in SRC.read_text().splitlines():
        d = json.loads(raw)
        t = d.get("type")
        if t not in ("user", "assistant") or d.get("isMeta"):
            continue
        ts = (d.get("timestamp") or "")[:16].replace("T", " ")
        content = d["message"]["content"]
        if t == "user":
            if d.get("isCompactSummary"):
                text = content if isinstance(content, str) else "\n".join(b.get("text", "") for b in content)
                lines += [f"---", f"### ⟲ Context compacted ({ts} UTC)", "",
                          "<details><summary>Summary Claude Code wrote to continue the session</summary>", "",
                          redact(text), "", "</details>", ""]
                continue
            if isinstance(content, str):
                if content.startswith("<task-notification>"):
                    lines += [f"*[{ts}] background task finished*", ""]
                    continue
                lines += ["---", f"## 👤 User · {ts} UTC", "", redact(content.strip()), ""]
                continue
            for b in content:
                if b.get("type") == "text":
                    lines += ["---", f"## 👤 User · {ts} UTC", "", redact(b["text"].strip()), ""]
                elif b.get("type") == "image":
                    lines += ["*[screenshot attached]*", ""]
                elif b.get("type") == "tool_result":
                    r = redact(cut(result_text(b), RESULT_MAX))
                    err = " (error)" if b.get("is_error") else ""
                    lines += [f"<details><summary>result{err}</summary>", "", fence(r), "", "</details>", ""]
        else:
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            for b in content:
                if b.get("type") == "text" and b["text"].strip():
                    lines += [f"### 🤖 Claude · {ts} UTC", "", redact(b["text"].strip()), ""]
                elif b.get("type") == "tool_use":
                    lines += [f"**Tool: {b['name']}** {redact(tool_input(b['name'], b.get('input', {})))}", ""]
    OUT.write_text("\n".join(lines) + "\n")
    print(OUT, len(lines))


main()
