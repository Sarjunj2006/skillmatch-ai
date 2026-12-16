"""Answer cache: if the same text is sent to the same model with the same prompt, reuse the saved answer (no OpenAI cost).

The cache is per user, expires after TTL_DAYS, and can never break a request: any error here just means "no cache".
"""
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..db import SessionLocal
from ..models import AICache

log = logging.getLogger("skillmatch")
TTL_DAYS = 30


def make_key(model: str, system: str, user: str, schema_name: str) -> str:
    raw = json.dumps([model, system, user, schema_name], ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get(user_id: int, key: str) -> dict | None:
    try:
        with SessionLocal() as s:
            row = s.scalar(select(AICache).where(AICache.user_id == user_id, AICache.key == key))
            if row is None:
                return None
            created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) - created > timedelta(days=TTL_DAYS):
                s.delete(row)
                s.commit()
                return None
            return row.payload
    except Exception:
        log.warning("cache read failed", exc_info=True)
        return None


def put(tenant_id: int, user_id: int, key: str, payload: dict) -> None:
    try:
        with SessionLocal() as s:
            s.execute(delete(AICache).where(AICache.user_id == user_id, AICache.key == key))
            s.add(AICache(tenant_id=tenant_id, user_id=user_id, key=key, payload=payload))
            s.commit()
    except IntegrityError:
        pass                                    # another request saved the same answer at the same moment
    except Exception:
        log.warning("cache write failed", exc_info=True)
