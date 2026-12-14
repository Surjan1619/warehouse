"""
Limits on password guessing: the login and the password asked before clearing the database.

Every attempt is counted when it starts, and a correct password takes it back.
Counting first means parallel requests cannot squeeze more tries through than
the limit allows: there is no await between the check and the count.

The counters live in the memory of the process. That is enough for one uvicorn
process, which is how the app runs; a restart forgets them. With several
processes each would count on its own, and the limit would have to move to the
database.
"""
import time
from collections import deque

# A user may mistype a few times; a script trying a dictionary is stopped
LOGIN_MAX_FAILURES = 5
# All clients behind one address (an office, the docker port mapping) share this one
LOGIN_IP_MAX_FAILURES = 30
CLEAR_MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60
# Forget expired keys when this many pile up, so made-up usernames cannot fill the memory
MAX_KEYS = 10_000


class FailureLimiter:
    """At most `max_failures` failed attempts per key within a sliding window of `window_seconds`."""

    def __init__(self, max_failures: int, window_seconds: int = WINDOW_SECONDS, clock=time.monotonic):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.clock = clock
        self._attempts: dict[str, deque[float]] = {}

    def _fresh(self, key: str, now: float) -> deque[float]:
        attempts = self._attempts.get(key)
        if attempts is None:
            return deque()
        while attempts and attempts[0] <= now - self.window_seconds:
            attempts.popleft()
        if not attempts:
            del self._attempts[key]
        return attempts

    def retry_after(self, key: str) -> int:
        """Seconds until the key may try again; 0 if it may try now."""
        now = self.clock()
        attempts = self._fresh(key, now)
        if len(attempts) < self.max_failures:
            return 0
        return max(1, int(attempts[0] + self.window_seconds - now + 0.999))

    def hit(self, key: str) -> int:
        """
        Count an attempt that is about to be checked. Returns 0 if it may go on,
        otherwise the seconds to wait; a refused attempt is not counted.
        """
        wait = self.retry_after(key)
        if wait:
            return wait
        if len(self._attempts) >= MAX_KEYS:
            self._forget_expired()
        self._attempts.setdefault(key, deque()).append(self.clock())
        return 0

    def undo(self, key: str) -> None:
        """Take back the last attempt of the key: it turned out to be right."""
        attempts = self._attempts.get(key)
        if attempts:
            attempts.pop()
            if not attempts:
                del self._attempts[key]

    def reset(self, key: str) -> None:
        self._attempts.pop(key, None)

    def clear(self) -> None:
        self._attempts.clear()

    def _forget_expired(self) -> None:
        now = self.clock()
        for key in list(self._attempts):
            self._fresh(key, now)


login_by_name = FailureLimiter(LOGIN_MAX_FAILURES)
login_by_ip = FailureLimiter(LOGIN_IP_MAX_FAILURES)
clear_by_admin = FailureLimiter(CLEAR_MAX_FAILURES)

ALL = (login_by_name, login_by_ip, clear_by_admin)
TOO_MANY = "Too many failed attempts"
