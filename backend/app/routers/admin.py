from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import latest_run, require_roles
from ..models import ROLES, AlertDelivery, Invoice, ModelRun, Upload, User
from ..security import hash_password
from ..ml import calendar_eg as cal
from ..config import settings
from ..services import calendar_sync, market_data
from ..services.notify import channels_status
from .uploads import _background_run

router = APIRouter(prefix="/api/admin", tags=["admin"])
ADMINS = require_roles("owner", "admin")
PLATFORM_ADMINS = require_roles("admin")      # the season calendar is shared by every store


class UserIn(BaseModel):
    name: str = Field(min_length=2)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: str = "staff"
    password: str = Field(min_length=8)


class CalendarDateIn(BaseModel):
    date: dt.date | None = None       # None = remove the admin date
    note: str = ""


class UserPatch(BaseModel):
    role: str | None = None
    is_active: bool | None = None


def user_row(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "is_active": u.is_active,
            "last_active": str(u.last_active) if u.last_active else None}


@router.get("/overview")
def overview(user: User = Depends(ADMINS), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id, required=False)
    last = db.scalars(select(ModelRun).where(ModelRun.store_id == user.store_id).order_by(ModelRun.id.desc()).limit(1)).first()
    users = db.scalars(select(User).where(User.store_id == user.store_id).order_by(User.id)).all()
    uploads = db.scalars(select(Upload).where(Upload.store_id == user.store_id).order_by(Upload.id.desc()).limit(5)).all()
    return {
        "model_health": run.backtest if run else [], "models": run.models if run else {},
        "last_run": None if last is None else {"id": last.id, "status": last.status, "started_at": str(last.started_at),
                                               "finished_at": str(last.finished_at) if last.finished_at else None,
                                               "seconds": last.seconds, "error": last.error, "trigger": last.trigger},
        "checks": run.checks if run else {}, "data_up_to": str(run.today) if run else None,
        "users": [user_row(u) for u in users],
        "uploads": [{"file_name": u.file_name, "status": u.status, "created_at": str(u.created_at)} for u in uploads],
        "runs_total": db.scalar(select(func.count()).select_from(ModelRun).where(ModelRun.store_id == user.store_id)),
        "alerts": {"channels_available": channels_status(),
                   "deliveries": [{"channel": d.channel, "kind": d.kind, "recipient": d.recipient, "status": d.status,
                                   "created_at": str(d.created_at)} for d in db.scalars(
                       select(AlertDelivery).where(AlertDelivery.store_id == user.store_id).order_by(AlertDelivery.id.desc()).limit(8)).all()]},
        "payments_to_confirm": int(db.scalar(select(func.count()).select_from(Invoice).where(
            Invoice.store_id == user.store_id, Invoice.status == "awaiting_confirmation")) or 0),
    }


@router.post("/retrain", status_code=202)
def retrain(background: BackgroundTasks, user: User = Depends(ADMINS)):
    background.add_task(_background_run, user.store_id, None)
    return {"status": "started"}


@router.post("/users", status_code=201)
def add_user(body: UserIn, user: User = Depends(ADMINS), db: Session = Depends(get_db)):
    if body.role not in ROLES:
        raise HTTPException(422, f"role must be one of {', '.join(ROLES)}")
    if db.scalars(select(User).where(func.lower(User.email) == body.email.lower())).first():
        raise HTTPException(409, "An account with this email already exists.")
    u = User(store_id=user.store_id, name=body.name, email=body.email.lower(), role=body.role, password_hash=hash_password(body.password))
    db.add(u)
    db.commit()
    return user_row(u)


@router.patch("/users/{user_id}")
def edit_user(user_id: int, body: UserPatch, user: User = Depends(ADMINS), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u is None or u.store_id != user.store_id:
        raise HTTPException(404, "User not found.")
    if u.id == user.id and body.is_active is False:
        raise HTTPException(422, "You cannot deactivate your own account.")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(422, f"role must be one of {', '.join(ROLES)}")
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    db.commit()
    return user_row(u)


# ---------------------------------------------------------------- season calendar

@router.get("/calendar")
def calendar(user: User = Depends(ADMINS), db: Session = Depends(get_db)):
    """Season dates for last year to two years ahead, with where each date comes from."""
    return {"dates": calendar_sync.table(), "sync": calendar_sync.status(db), "can_edit": user.role == "admin"}


@router.post("/calendar/sync")
def calendar_sync_now(user: User = Depends(PLATFORM_ADMINS), db: Session = Depends(get_db)):
    entry = calendar_sync.sync(db)
    return {"status": entry.status, "found": entry.dates_found, "changed": entry.dates_changed, "error": entry.error,
            "dates": calendar_sync.table()}


@router.put("/calendar/{key}/{year}")
def calendar_set(key: str, year: int, body: CalendarDateIn, user: User = Depends(PLATFORM_ADMINS), db: Session = Depends(get_db)):
    if key not in cal.KEYS:
        raise HTTPException(404, "Unknown season.")
    if body.date is not None and abs(body.date.year - year) > 1:
        raise HTTPException(422, "The date must be in the same year as the season.")
    calendar_sync.set_date(db, key, year, body.date, user.id, body.note)
    return {"dates": calendar_sync.table()}


# ---------------------------------------------------------------- market data

class MarketValueIn(BaseModel):
    value: float = Field(gt=0, lt=10_000_000)
    as_of: dt.date
    note: str = ""


@router.post("/market/sync")
def market_sync_now(user: User = Depends(PLATFORM_ADMINS), db: Session = Depends(get_db)):
    """Fetch the dollar, gold and EGX 30 now."""
    results = market_data.sync(db)
    return {"results": results, **market_data.payload(db)}


@router.post("/market/check")
def market_check_now(user: User = Depends(PLATFORM_ADMINS), db: Session = Depends(get_db)):
    """Ask the AI to read the latest fuel prices, inflation and Central Bank rates now (needs ANTHROPIC_API_KEY)."""
    if not settings.anthropic_api_key:
        raise HTTPException(422, "Automatic checks need ANTHROPIC_API_KEY in the server settings.")
    results = market_data.check_announced(db)
    return {"results": results, **market_data.payload(db)}


@router.put("/market/{key}")
def market_set(key: str, body: MarketValueIn, user: User = Depends(PLATFORM_ADMINS), db: Session = Depends(get_db)):
    """Enter an announced value: new fuel prices, this month's inflation or a Central Bank rate decision."""
    ind = market_data.BY_KEY.get(key)
    if ind is None:
        raise HTTPException(404, "Unknown indicator.")
    if ind["live"]:
        raise HTTPException(422, "This value updates live; use Update now.")
    market_data.set_value(db, key, body.value, body.as_of, body.note, user.id)
    return market_data.payload(db)
