from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .models import User
from .security import read_token

bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    payload = read_token(creds.credentials) if creds else None
    if not payload:
        raise HTTPException(401, "Please sign in.")
    user = db.get(User, int(payload["sub"]))
    if not user or user.tenant_id != payload.get("tid"):
        raise HTTPException(401, "Please sign in.")
    return user


def owner_only(user: User = Depends(current_user)) -> User:
    if user.role != "owner":
        raise HTTPException(403, "Only the organisation owner can do this.")
    return user
