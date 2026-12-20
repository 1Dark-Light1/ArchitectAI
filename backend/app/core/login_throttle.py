"""Failed-login throttle: blocks guessing passwords for one e-mail."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

# shortcut: in-process memory, per e-mail only; with several workers the limit
# is per worker and a distributed attacker is not slowed. Move to Redis/DB then.
_lock = threading.Lock()
_failures: dict[str, deque[float]] = defaultdict(deque)


def _prune(key: str, window: float, now: float) -> deque[float]:
    queue = _failures[key]
    while queue and now - queue[0] > window:
        queue.popleft()
    return queue


def retry_after(email: str, max_failures: int, window: float) -> int:
    """Seconds until another attempt is allowed, 0 when not blocked."""
    now = time.monotonic()
    with _lock:
        queue = _prune(email.lower(), window, now)
        if len(queue) < max_failures:
            return 0
        return max(1, int(window - (now - queue[0])) + 1)


def record_failure(email: str, window: float) -> None:
    now = time.monotonic()
    with _lock:
        _prune(email.lower(), window, now).append(now)


def reset(email: str | None = None) -> None:
    with _lock:
        if email is None:
            _failures.clear()
        else:
            _failures.pop(email.lower(), None)
