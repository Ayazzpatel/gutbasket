"""Demo server: one prompt -> baseline and optimised answers side by side.

Run:  DEMO_TOKEN=... .venv/bin/uvicorn server.app:create_app --factory --port 8000
      (single worker: the rate limiter and budget live in this process)

POST /api/login     check the token, return status
GET  /api/status    spend today, prompts left this minute
POST /api/compare   {"prompt": "..."} -> NDJSON stream, one line per version as it
                    finishes (the faster one shows first), then a status line

Guards (server/guards.py): shared token, 5 prompts/min (global), failed logins
limited per IP, daily rupee budget reserved at worst case before any model call,
500-character prompts.
"""

import json
import logging
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from mine import CFG as PIPELINE
from pricing import cost_inr, model_config
from server.guards import Budget, BudgetExceeded, RateLimiter, check_token

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("brewbuddy.demo")

# Worst-case cost of one prompt, reserved before calling any model:
# max output tokens at the output price + a generous input at the highest
# input price. baseline.py caps output at 2048; mine escalates to Kimi K3 with
# 1024, or stays on GLM Flash with 300 when escalation is off (config/pipeline.yaml).
WORST_INPUT_TOKENS = 3000


def _worst(role: str, max_out: int) -> float:
    m = model_config(role)
    if m.get("cache_write_per_m") is None:  # no prompt cache: plain input price
        return cost_inr(role, WORST_INPUT_TOKENS, max_out)
    return cost_inr(role, 0, max_out, 0, WORST_INPUT_TOKENS)


WORST_INR = {
    "baseline": _worst("baseline", 2048),
    "mine": _worst("escalation", PIPELINE["max_tokens"]["escalation"]),
    "mine_no_escalation": _worst("default", PIPELINE["max_tokens"]["default"]),
}

PUBLIC_FIELDS = ["answer", "model", "input_tokens", "output_tokens", "cache_read_tokens",
                 "cost_inr", "latency_s", "stop_reason"]
MINE_FIELDS = ["route", "layer", "lang", "angry", "escalated"]


@dataclass(frozen=True)
class Settings:
    token: str
    budget_inr: float = 50.0
    prompts_per_min: int = 5
    failed_logins_per_min: int = 10
    max_chars: int = 500
    spend_file: Path = ROOT / "data" / "spend.json"
    baseline: bool = True       # DEMO_BASELINE=0: don't run the baseline (no Kimi K3 calls)
    escalation: bool = True     # DEMO_ESCALATION=0: optimised version stays on GLM Flash

    @classmethod
    def from_env(cls) -> "Settings":
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        token = os.environ.get("DEMO_TOKEN", "")
        if len(token) < 16:
            raise RuntimeError("DEMO_TOKEN must be set (at least 16 characters)")
        return cls(token=token,
                   budget_inr=float(os.environ.get("DAILY_BUDGET_INR", 50)),
                   prompts_per_min=int(os.environ.get("PROMPTS_PER_MIN", 5)),
                   max_chars=int(os.environ.get("MAX_PROMPT_CHARS", 500)),
                   spend_file=Path(os.environ.get("SPEND_FILE", ROOT / "data" / "spend.json")),
                   baseline=_flag("DEMO_BASELINE"), escalation=_flag("DEMO_ESCALATION"))


def _flag(name: str) -> bool:
    return os.environ.get(name, "1").strip().lower() not in ("0", "false", "no", "off")


def real_runners(escalation: bool = True) -> dict:
    """Load the pipeline once. One lock per version: baseline.py keeps its last
    result in a global, and the embedder is not shared across threads."""
    import baseline
    from mine import Pipeline

    pipe = Pipeline(escalate=escalation)
    pipe.router.route("warm up")  # load the embedding model before the first user
    locks = {"baseline": threading.Lock(), "mine": threading.Lock()}

    def run_baseline(q):
        with locks["baseline"]:
            return baseline.answer(q)

    def run_mine(q, escalate=None):
        with locks["mine"]:
            r = pipe.answer(q, escalate=escalate)
        r["kb"] = [{"id": i, "topic": pipe.kb_by_id[i].topic} for i in r["kb_ids"]]
        return r

    return {"baseline": run_baseline, "mine": run_mine}


class PromptIn(BaseModel):
    prompt: str
    # UI switches. The server's DEMO_BASELINE / DEMO_ESCALATION settings are the
    # upper limit: a switch can turn a model off, never on past the server setting.
    baseline: bool = True
    mine: bool = True
    escalation: bool = True


def public(side: str, r: dict) -> dict:
    out = {k: r.get(k) for k in PUBLIC_FIELDS}
    if side == "mine":
        out |= {k: r.get(k) for k in MINE_FIELDS}
        out["kb"] = r.get("kb", [])
    return out


def create_app(settings: Settings | None = None, runners: dict | None = None,
               clock=None) -> FastAPI:
    cfg = settings or Settings.from_env()
    sides = ["baseline", "mine"] if cfg.baseline else ["mine"]  # allowed by the server
    state: dict = {"runners": None}

    def use(all_runners: dict):
        state["runners"] = {s: all_runners[s] for s in sides}

    if runners is not None:
        use(runners)

    @asynccontextmanager
    async def lifespan(app):
        if state["runners"] is None:
            use(real_runners(escalation=cfg.escalation))
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    kw = {"clock": clock} if clock else {}
    prompts = RateLimiter(cfg.prompts_per_min, **kw)
    failures = RateLimiter(cfg.failed_logins_per_min, **kw)
    budget = Budget(cfg.budget_inr, cfg.spend_file)
    pool = ThreadPoolExecutor(max_workers=8)

    def status() -> dict:
        return {"spent_inr": round(budget.spent, 2), "budget_inr": cfg.budget_inr,
                "prompts_left": prompts.remaining(), "prompts_per_min": cfg.prompts_per_min,
                "max_chars": cfg.max_chars,
                "sides": sides, "escalation": cfg.escalation}

    def auth(request: Request, authorization: str | None):
        ip = request.client.host if request.client else "unknown"
        if failures.remaining(ip) <= 0:
            raise HTTPException(429, "Too many wrong tokens. Try again in a minute.")
        token = (authorization or "").removeprefix("Bearer ").strip()
        if not check_token(token, cfg.token):
            failures.hit(ip)
            raise HTTPException(401, "Wrong token.")

    @app.post("/api/login")
    def login(request: Request, authorization: str | None = Header(None)):
        auth(request, authorization)
        return status()

    @app.get("/api/status")
    def get_status(request: Request, authorization: str | None = Header(None)):
        auth(request, authorization)
        return status()

    @app.post("/api/compare")
    def compare(body: PromptIn, request: Request, authorization: str | None = Header(None)):
        auth(request, authorization)
        prompt = body.prompt.strip()
        if not prompt:
            raise HTTPException(422, "Prompt is empty.")
        if len(prompt) > cfg.max_chars:
            raise HTTPException(422, f"Prompt is longer than {cfg.max_chars} characters.")
        run_sides = [s for s in sides if getattr(body, s)]
        if not run_sides:
            raise HTTPException(422, "Turn on at least one version.")
        escalate = cfg.escalation and body.escalation
        worst = {"baseline": WORST_INR["baseline"],
                 "mine": WORST_INR["mine" if escalate else "mine_no_escalation"]}
        wait = prompts.hit()
        if wait is not None:
            raise HTTPException(429, f"Limit is {cfg.prompts_per_min} prompts a minute. "
                                     f"Try again in {math.ceil(wait)} s.")
        try:
            budget.reserve(sum(worst[s] for s in run_sides))
        except BudgetExceeded:
            raise HTTPException(503, "Today's demo budget is used up. Try again tomorrow (IST).")

        # Settle inside the worker (before its future completes), so the status
        # line is current and the cost is counted even if the browser has left.
        def job(side, fn):
            cost = 0.0
            try:
                r = fn(prompt, escalate=escalate) if side == "mine" else fn(prompt)
                cost = float(r.get("cost_inr") or 0)
                return r
            finally:
                budget.settle(worst[side], cost)

        futures = {pool.submit(job, s, state["runners"][s]): s for s in run_sides}

        def stream():
            from concurrent.futures import as_completed
            for fut in as_completed(futures):
                side = futures[fut]
                if fut.exception():
                    log.error("%s failed: %r", side, fut.exception())
                    line = {"side": side, "error": "The model call failed. Try again."}
                else:
                    line = {"side": side, "result": public(side, fut.result())}
                yield json.dumps(line, ensure_ascii=False) + "\n"
            yield json.dumps({"status": status()}) + "\n"

        return StreamingResponse(stream(), media_type="application/x-ndjson")

    dist = ROOT / "web" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    return app

