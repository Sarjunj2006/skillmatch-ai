from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import config
from ..db import get_db
from ..deps import current_user
from ..models import AICache, Analysis, ResumeVersion, Tenant, UsageLog, User, UserSettings
from ..security import DUMMY_HASH, hash_password, make_token, throttle, verify_password
from ..services import check_text, get_patterns, me_payload, rewrite_sections, set_patterns, set_rewrite_sections

router = APIRouter(prefix="/api", tags=["auth"])


def valid_password(v: str) -> str:
    if len(v) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if len(v.encode()) > 72:
        raise ValueError("Password is too long (max 72 bytes).")
    return v


class RegisterIn(BaseModel):
    email: EmailStr
    password: str
    org_name: str = ""

    _pw = field_validator("password")(valid_password)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ResumeIn(BaseModel):
    text: str


def _token(user: User) -> dict:
    return {"access_token": make_token(user.id, user.tenant_id), "token_type": "bearer"}


@router.post("/auth/register", status_code=201)
def register(body: RegisterIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists.")
    tenant = Tenant(name=(body.org_name.strip() or f"{email.split('@')[0]}'s workspace")[:120])
    db.add(tenant)
    db.flush()
    user = User(tenant_id=tenant.id, email=email, password_hash=hash_password(body.password), role="owner")
    db.add(user)
    db.commit()
    return _token(user)


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    email = body.email.lower()
    if throttle.blocked(email):
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not user or not ok:
        throttle.fail(email)
        raise HTTPException(401, "Wrong email or password.")
    throttle.reset(email)
    return _token(user)


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return me_payload(db, user)


@router.put("/me/resume")
def save_resume(body: ResumeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    user.resume_text = check_text(body.text, "Resume") if body.text.strip() else ""
    db.commit()
    return {"ok": True}


class SettingsIn(BaseModel):
    rewrite_sections: list[str] | None = None     # each Settings card saves its own part
    patterns: dict[str, str] | None = None


@router.put("/me/settings")
def save_settings(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.rewrite_sections is not None:
        if any(x not in config.REWRITE_SECTIONS for x in body.rewrite_sections):
            raise HTTPException(400, "Unknown section.")
        set_rewrite_sections(db, user, body.rewrite_sections)
    if body.patterns is not None:
        set_patterns(db, user, body.patterns)
    return {"rewrite_sections": rewrite_sections(db, user), "patterns": get_patterns(db, user)}


@router.delete("/me", status_code=204)
def delete_account(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Delete the account and everything the user stored (resumes and analyses are personal data)."""
    others = db.scalar(select(func.count(User.id)).where(User.tenant_id == user.tenant_id, User.id != user.id)) or 0
    if user.role == "owner" and others:
        raise HTTPException(400, "Remove the other members of your organisation before deleting the owner account.")
    db.execute(delete(ResumeVersion).where(ResumeVersion.user_id == user.id))
    db.execute(delete(Analysis).where(Analysis.user_id == user.id))
    db.execute(delete(AICache).where(AICache.user_id == user.id))
    db.execute(delete(UserSettings).where(UserSettings.user_id == user.id))
    tenant_id = user.tenant_id
    db.delete(user)
    if not others:   # last user: remove the organisation and its usage records too
        db.execute(delete(UsageLog).where(UsageLog.tenant_id == tenant_id))
        db.execute(delete(Tenant).where(Tenant.id == tenant_id))
    db.commit()
