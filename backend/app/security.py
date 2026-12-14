import time
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import settings

ALGO = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


DUMMY_HASH = hash_password("not-a-real-password")   # used so unknown emails cost the same time as wrong passwords


def make_token(user_id: int, tenant_id: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=settings.token_minutes)
    return jwt.encode({"sub": str(user_id), "tid": tenant_id, "exp": exp}, settings.secret_key, algorithm=ALGO)


def read_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None


class LoginThrottle:
    """Blocks an email after too many failed logins. In-memory: use Redis if you run several app instances."""

    def __init__(self, max_fails: int = 8, window_s: int = 600) -> None:
        self.max, self.window, self.fails = max_fails, window_s, {}

    def _recent(self, key: str) -> list[float]:
        now = time.time()
        recent = [t for t in self.fails.get(key, []) if now - t < self.window]
        self.fails[key] = recent
        return recent

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.max

    def fail(self, key: str) -> None:
        self._recent(key).append(time.time())

    def reset(self, key: str) -> None:
        self.fails.pop(key, None)


throttle = LoginThrottle()
