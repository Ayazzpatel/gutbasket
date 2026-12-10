"""Cost and abuse guards for the demo server.

- check_token: constant-time comparison with the one shared token.
- RateLimiter: sliding window. Global for prompts (one shared token, so per-IP
  limits would add nothing); per IP for failed logins.
- Budget: daily rupee limit. Each prompt reserves its worst-case cost before
  any model call and settles the real cost after, so parallel requests can't
  overshoot the limit. Spent amounts survive restarts (JSON file).
"""

import hmac
import json
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))


def ist_today() -> str:
    return datetime.now(IST).date().isoformat()


def check_token(given: str | None, expected: str) -> bool:
    if not given:
        return False
    return hmac.compare_digest(given.encode(), expected.encode())


class RateLimiter:
    def __init__(self, limit: int, window_s: float = 60.0, clock=time.monotonic):
        self.limit, self.window, self.clock = limit, window_s, clock
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def _q(self, key: str) -> deque:
        q = self._hits.setdefault(key, deque())
        now = self.clock()
        while q and now - q[0] >= self.window:
            q.popleft()
        return q

    def hit(self, key: str = "global") -> float | None:
        """Record one request. Returns None if allowed, else seconds to wait."""
        with self._lock:
            q = self._q(key)
            if len(q) >= self.limit:
                return max(0.0, self.window - (self.clock() - q[0]))
            q.append(self.clock())
            return None

    def remaining(self, key: str = "global") -> int:
        with self._lock:
            return self.limit - len(self._q(key))


class BudgetExceeded(Exception):
    pass


class Budget:
    def __init__(self, limit_inr: float, path: Path, today=ist_today):
        self.limit, self.path, self.today = limit_inr, Path(path), today
        self._lock = threading.Lock()
        self._reserved = 0.0
        self._date, self._spent = self._load()

    def _load(self) -> tuple[str, float]:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            return d["date"], float(d["spent_inr"])
        except (FileNotFoundError, KeyError, ValueError):
            return self.today(), 0.0

    def _roll(self):
        if self._date != self.today():
            self._date, self._spent = self.today(), 0.0

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"date": self._date, "spent_inr": self._spent}), encoding="utf-8")
        tmp.replace(self.path)

    def reserve(self, amount: float) -> None:
        with self._lock:
            self._roll()
            if self._spent + self._reserved + amount > self.limit:
                raise BudgetExceeded
            self._reserved += amount

    def settle(self, reserved: float, actual: float) -> None:
        with self._lock:
            self._roll()
            self._reserved = max(0.0, self._reserved - reserved)
            self._spent += actual
            self._save()

    @property
    def spent(self) -> float:
        with self._lock:
            self._roll()
            return self._spent
