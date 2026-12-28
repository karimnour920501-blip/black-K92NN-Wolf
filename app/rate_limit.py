"""SQLite-backed authentication rate limiting."""
import math
import time
from typing import Optional

from app.db import hash_token

LOGIN_MAX_ATTEMPTS = 10
LOGIN_WINDOW_SECONDS = 300
REGISTER_MAX_ATTEMPTS = 10
REGISTER_WINDOW_SECONDS = 300
ACCOUNT_BACKOFF_BASE_SECONDS = 0.25
MAX_ACCOUNT_DELAY_SECONDS = 2
PRUNE_AFTER_SECONDS = max(LOGIN_WINDOW_SECONDS, REGISTER_WINDOW_SECONDS)


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        super().__init__("RATE_LIMITED")
        self.retry_after = max(1, int(retry_after))


class AuthRateLimiter:
    def __init__(self, db):
        self.db = db
        with self.db._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_rate_limits (
                    bucket TEXT PRIMARY KEY,
                    attempts INTEGER NOT NULL,
                    window_start REAL NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_auth_rate_limits_window_start "
                "ON auth_rate_limits(window_start)"
            )

    def _bucket(self, scope: str, identifier: str) -> str:
        return f"{scope}:{hash_token(identifier.strip().lower())}"

    @staticmethod
    def _prune(conn, now: float) -> None:
        conn.execute(
            "DELETE FROM auth_rate_limits WHERE window_start <= ?",
            (now - PRUNE_AFTER_SECONDS,),
        )

    def reserve(
        self, scope: str, identifier: str, max_attempts: int, window_seconds: int
    ) -> tuple[int, float]:
        now = time.time()
        bucket = self._bucket(scope, identifier)
        with self.db._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._prune(conn, now)
            row = conn.execute(
                "SELECT attempts, window_start FROM auth_rate_limits WHERE bucket = ?",
                (bucket,),
            ).fetchone()
            if row and now - row["window_start"] < window_seconds:
                if row["attempts"] >= max_attempts:
                    raise RateLimitExceeded(math.ceil(window_seconds - (now - row["window_start"])))
                attempts = row["attempts"] + 1
                window_start = row["window_start"]
            else:
                attempts = 1
                window_start = now
            conn.execute(
                "INSERT INTO auth_rate_limits (bucket, attempts, window_start) VALUES (?, ?, ?) "
                "ON CONFLICT(bucket) DO UPDATE SET attempts=excluded.attempts, "
                "window_start=excluded.window_start",
                (bucket, attempts, window_start),
            )
        return attempts, window_start

    def record_failure(self, scope: str, identifier: str, window_seconds: int) -> float:
        now = time.time()
        bucket = self._bucket(scope, identifier)
        with self.db._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._prune(conn, now)
            row = conn.execute(
                "SELECT attempts, window_start FROM auth_rate_limits WHERE bucket = ?",
                (bucket,),
            ).fetchone()
            if not row or now - row["window_start"] >= window_seconds:
                attempts = 1
                window_start = now
            else:
                attempts = row["attempts"] + 1
                window_start = row["window_start"]
            conn.execute(
                "INSERT INTO auth_rate_limits (bucket, attempts, window_start) VALUES (?, ?, ?) "
                "ON CONFLICT(bucket) DO UPDATE SET attempts=excluded.attempts, "
                "window_start=excluded.window_start",
                (bucket, attempts, window_start),
            )
        if attempts < 2:
            return 0.0
        exponent = min(attempts - 2, 3)
        return min(MAX_ACCOUNT_DELAY_SECONDS, ACCOUNT_BACKOFF_BASE_SECONDS * (2 ** exponent))

    def clear(
        self,
        scope: str,
        identifier: str,
        expected: Optional[tuple[int, float]] = None,
    ) -> None:
        bucket = self._bucket(scope, identifier)
        with self.db._connect() as conn:
            if expected is None:
                conn.execute("DELETE FROM auth_rate_limits WHERE bucket = ?", (bucket,))
            else:
                attempts, window_start = expected
                conn.execute(
                    "DELETE FROM auth_rate_limits "
                    "WHERE bucket = ? AND attempts = ? AND window_start = ?",
                    (bucket, attempts, window_start),
                )
