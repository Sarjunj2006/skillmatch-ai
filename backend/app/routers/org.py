"""Organisation (client) management for owners: team members and usage/cost."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import owner_only
from ..models import AICache, Analysis, ResumeVersion, Tenant, UsageLog, User, UserSettings
from ..security import hash_password
from ..services import iso, month_start, plan_limit, runs_this_month
from .auth import valid_password

router = APIRouter(prefix="/api/org", tags=["organisation"])


class MemberIn(BaseModel):
    email: EmailStr
    password: str      # initial password: the owner shares it, the member can change it later

    _pw = field_validator("password")(valid_password)


@router.get("")
def org_overview(owner: User = Depends(owner_only), db: Session = Depends(get_db)):
    tenant = db.get(Tenant, owner.tenant_id)
    totals = db.execute(select(func.coalesce(func.sum(UsageLog.input_tokens + UsageLog.output_tokens), 0),
                               func.coalesce(func.sum(UsageLog.cost_usd), 0.0))
                        .where(UsageLog.tenant_id == tenant.id, UsageLog.created_at >= month_start())).one()
    members = db.scalars(select(User).where(User.tenant_id == tenant.id).order_by(User.id)).all()
    return {
        "name": tenant.name, "plan": tenant.plan, "runs_limit": plan_limit(tenant),
        "runs_used": runs_this_month(db, tenant.id), "tokens_used": int(totals[0]), "cost_usd": round(float(totals[1]), 4),
        "members": [{"id": m.id, "email": m.email, "role": m.role, "created_at": iso(m.created_at),
                     "runs_used": runs_this_month(db, tenant.id, m.id)} for m in members],
    }


@router.post("/members", status_code=201)
def add_member(body: MemberIn, owner: User = Depends(owner_only), db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists.")
    db.add(User(tenant_id=owner.tenant_id, email=email, password_hash=hash_password(body.password), role="member"))
    db.commit()
    return {"ok": True}


@router.delete("/members/{member_id}", status_code=204)
def remove_member(member_id: int, owner: User = Depends(owner_only), db: Session = Depends(get_db)):
    m = db.scalar(select(User).where(User.id == member_id, User.tenant_id == owner.tenant_id))
    if not m or m.role == "owner":
        raise HTTPException(404, "Member not found.")
    db.execute(delete(ResumeVersion).where(ResumeVersion.user_id == m.id))
    db.execute(delete(Analysis).where(Analysis.user_id == m.id))
    db.execute(delete(AICache).where(AICache.user_id == m.id))
    db.execute(delete(UserSettings).where(UserSettings.user_id == m.id))
    db.delete(m)
    db.commit()
