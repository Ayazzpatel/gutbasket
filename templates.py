"""Fixed replies for every route that skips the LLM.

Language: the user's language if a template file exists for it, else English.
(Hindi/Arabic/Tamil currently fall back to English; translating via the LLM
would cost a call.)
"""

from pathlib import Path

import yaml

TEMPLATE_DIR = Path(__file__).parent / "config" / "templates"
FALLBACK = "en"

TEMPLATE_ROUTES = (
    "medical", "order_no_id", "order_with_id", "decline",
    "greeting", "thanks", "handoff", "empty",
)
# Routes that get the apology prefix when the customer is angry.
# order_no_id already opens with "Sorry for the wait!".
ANGRY_PREFIX_ROUTES = ("order_with_id", "handoff", "decline")


def load_templates() -> dict[str, dict[str, str]]:
    return {
        path.stem: yaml.safe_load(path.read_text(encoding="utf-8"))
        for path in sorted(TEMPLATE_DIR.glob("*.yaml"))
    }


_TEMPLATES = load_templates()


def render(route: str, lang: str = FALLBACK, ids: tuple[str, ...] = (), angry: bool = False) -> str:
    if route not in TEMPLATE_ROUTES:
        raise ValueError(f"no template for route {route!r} (it goes to the LLM)")
    t = _TEMPLATES.get(lang) or _TEMPLATES[FALLBACK]
    text = t[route].format(ids=", ".join(ids))
    if angry and route in ANGRY_PREFIX_ROUTES:
        text = f"{t['angry_prefix']} {text}"
    return text


def render_decision(decision) -> str:
    return render(decision.route, decision.lang, decision.ids, decision.angry)
