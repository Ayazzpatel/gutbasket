"""Router: decides which path a message takes. It never writes answers.

  normalise -> fast path (regex/keywords) -> hit? done.
            -> embed once (BGE-M3)
                 -> intent scores vs config/intents.yaml examples
                 -> KB hits from the retriever (same vector)
            -> decide()

Routes:
  fast path : medical | order_with_id | greeting | thanks | handoff | empty
  semantic  : medical | order_no_id | decline
  default   : llm   (anything not clearly one of the above)

Flags on every decision: lang, angry. They change tone/language, not the route.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml

import fastpath
from embedder import Embedder
from normalise import normalise
from retriever import Hit, Retriever

ROOT = Path(__file__).parent

ROUTED_INTENTS = ("medical", "order_status", "off_topic")


@dataclass(frozen=True)
class Decision:
    route: str
    layer: str
    lang: str
    angry: bool
    angry_score: int
    intent: str | None = None
    intent_scores: dict = field(default_factory=dict)
    margin: float | None = None
    kb_hits: tuple[Hit, ...] = ()
    ids: tuple[str, ...] = ()
    matched: str = ""


def _load(name: str) -> dict:
    with open(ROOT / "config" / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


# --- pure decision logic (unit-tested without a model) ----------------------

def decide(intent_scores: dict[str, float], best_kb: float, th: dict) -> tuple[str, str, float]:
    """Return (route, layer, margin) from intent scores and the best KB score."""
    ranked = sorted(intent_scores.items(), key=lambda kv: -kv[1])
    top, top_score = ranked[0]
    margin = top_score - ranked[1][1] if len(ranked) > 1 else top_score

    # Medical: wide net (no margin needed), but it must be the top intent.
    # Measured: as a bare threshold it caught "Is there sugar in the cold brew?"
    # (medical 0.80, faq 0.88) and other caffeine/ingredient FAQs.
    if top == "medical" and top_score >= th["medical"]:
        return "medical", "router:medical", margin
    confident = margin >= th["margin"]
    if top == "order_status" and top_score >= th["order_status"] and confident:
        return "order_no_id", "router:order_status", margin
    if top == "off_topic" and top_score >= th["off_topic"] and confident:
        return "decline", "router:off_topic", margin
    if best_kb < th["kb_min"]:
        return "decline", "retrieval:low_score", margin
    return "llm", "llm", margin


# --- flags --------------------------------------------------------------------

class Flags:
    def __init__(self, cfg: dict):
        a = cfg["angry"]
        self.angry_threshold = a["threshold"]
        self.lexicon = [re.compile(r"(?<![a-z])(?:" + p + ")", re.IGNORECASE) for p in a["lexicon"]]
        self.hinglish = set(cfg["hinglish_words"])

    def angry_score(self, raw: str, match: str) -> int:
        score = 2 * sum(1 for p in self.lexicon if p.search(match))
        if re.search(r"[!?]{2,}", raw):
            score += 1
        latin = [c for c in raw if "a" <= c.lower() <= "z"]
        if len(latin) >= 10 and sum(c.isupper() for c in latin) / len(latin) > 0.6:
            score += 1
        return score

    def lang(self, text: str) -> str:
        counts = {"hi": 0, "ar": 0, "ta": 0, "gu": 0, "bn": 0}
        for c in text:
            o = ord(c)
            if 0x0900 <= o <= 0x097F: counts["hi"] += 1
            elif 0x0600 <= o <= 0x06FF: counts["ar"] += 1
            elif 0x0B80 <= o <= 0x0BFF: counts["ta"] += 1
            elif 0x0A80 <= o <= 0x0AFF: counts["gu"] += 1
            elif 0x0980 <= o <= 0x09FF: counts["bn"] += 1
        script, n = max(counts.items(), key=lambda kv: kv[1])
        if n:
            return script
        words = re.findall(r"[a-z]+", text.lower())
        return "hinglish" if sum(w in self.hinglish for w in words) >= 2 else "en"


# --- router -------------------------------------------------------------------

class Router:
    def __init__(self, embedder: Embedder | None = None, retriever: Retriever | None = None):
        cfg = _load("router.yaml")
        self.th = cfg["thresholds"]
        self.flags = Flags(cfg)
        self.embedder = embedder or Embedder()
        self.retriever = retriever or Retriever(self.embedder)

        intents = _load("intents.yaml")
        texts, labels = [], []
        for intent, examples in intents.items():
            texts += examples
            labels += [intent] * len(examples)
        embs = self.embedder.encode_cached(texts)
        self._ex_dense = np.stack([e.dense for e in embs])
        self._ex_labels = np.array(labels)
        self._ex_texts = texts
        self.intents = list(intents)

    def intent_scores(self, dense: np.ndarray) -> tuple[dict[str, float], dict[str, str]]:
        """Per intent: similarity of the closest example, and that example."""
        sims = self._ex_dense @ dense
        scores, nearest = {}, {}
        for intent in self.intents:
            idx = np.where(self._ex_labels == intent)[0]
            best = idx[np.argmax(sims[idx])]
            scores[intent] = float(sims[best])
            nearest[intent] = self._ex_texts[best]
        return scores, nearest

    def route(self, text: str) -> Decision:
        norm = normalise(text)
        angry = self.flags.angry_score(norm.raw, norm.match)
        flags = dict(angry_score=angry, angry=angry >= self.flags.angry_threshold)

        hit = fastpath.check(norm)
        if hit:
            return Decision(route=hit.route, layer=hit.layer,
                            lang=hit.locale or self.flags.lang(norm.clean),
                            ids=hit.ids, matched=hit.matched, **flags)

        emb = self.embedder.encode_one(norm.clean)
        scores, nearest = self.intent_scores(emb.dense)
        kb_hits = self.retriever.search(emb, query_text=norm.clean)
        route, layer, margin = decide(scores, kb_hits[0].score, self.th)
        top = max(scores, key=scores.get)
        return Decision(route=route, layer=layer, lang=self.flags.lang(norm.clean),
                        intent=top, intent_scores=scores, margin=margin,
                        kb_hits=tuple(kb_hits), matched=nearest[top], **flags)
