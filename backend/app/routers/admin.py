"""Operator endpoints (you, not your clients). Protected by the ADMIN_TOKEN env var; disabled when it is unset.
Use these to move a client to a paid plan until Stripe billing is wired in."""
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config
from ..db import get_db
from ..models import Tenant, UsageLog, User
from ..services import iso, runs_this_month

router = APIRouter(prefix="/api/admin", tags=["admin"])


def admin_only(x_admin_token: str = Header(default="")) -> None:
    expected = config.settings.admin_token
    if not expected or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(404, "Not found")      # 404 so the endpoints are invisible without the token


class PlanIn(BaseModel):
    plan: str


@router.get("/tenants", dependencies=[Depends(admin_only)])
def list_tenants(db: Session = Depends(get_db)):
    out = []
    for t in db.scalars(select(Tenant).order_by(Tenant.id)).all():
        cost = db.scalar(select(func.coalesce(func.sum(UsageLog.cost_usd), 0.0)).where(UsageLog.tenant_id == t.id))
        out.append({"id": t.id, "name": t.name, "plan": t.plan, "created_at": iso(t.created_at),
                    "users": db.scalar(select(func.count(User.id)).where(User.tenant_id == t.id)),
                    "runs_this_month": runs_this_month(db, t.id), "total_cost_usd": round(float(cost), 4)})
    return out


@router.put("/tenants/{tenant_id}/plan", dependencies=[Depends(admin_only)])
def set_plan(tenant_id: int, body: PlanIn, db: Session = Depends(get_db)):
    if body.plan not in config.PLANS:
        raise HTTPException(400, f"Plan must be one of: {', '.join(config.PLANS)}")
    t = db.get(Tenant, tenant_id)
    if not t:
        raise HTTPException(404, "Tenant not found")
    t.plan = body.plan
    db.commit()
    return {"id": t.id, "plan": t.plan}
