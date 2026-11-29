from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_roles
from ..models import Store, User
from ..services.notify import channels_status, prefs_of

router = APIRouter(prefix="/api/settings", tags=["settings"])


class StoreIn(BaseModel):
    name: str | None = None
    business_type: str | None = None
    city: str | None = None
    phone: str | None = None
    currency: str | None = None
    week_ends_on: str | None = None


class PrefsIn(BaseModel):
    language: str | None = None          # en | ar
    theme: str | None = None             # light | dark
    notifications: dict[str, bool] | None = None   # urgent_restock, weekly_plan, high_value, seasons
    channels: dict[str, bool] | None = None        # email, whatsapp


def store_out(s: Store) -> dict:
    return {"name": s.name, "business_type": s.business_type, "city": s.city, "phone": s.phone, "currency": s.currency,
            "week_ends_on": s.week_ends_on, "plan": s.plan}


@router.get("")
def get_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    notes, channels = prefs_of(user)
    p = user.preferences or {}
    prefs = {"language": p.get("language", "en"), "theme": p.get("theme", "light"), "notifications": notes, "channels": channels}
    return {"store": store_out(db.get(Store, user.store_id)), "preferences": prefs, "channels_available": channels_status(),
            "phone": p.get("phone", "")}


@router.put("/store")
def update_store(body: StoreIn, user: User = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    s = db.get(Store, user.store_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    db.commit()
    return store_out(s)


@router.put("/preferences")
def update_prefs(body: PrefsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prefs = dict(user.preferences or {})
    for k, v in body.model_dump(exclude_none=True).items():
        prefs[k] = {**(prefs.get(k) or {}), **v} if isinstance(v, dict) else v
    user.preferences = prefs
    db.commit()
    return {k: v for k, v in prefs.items() if k not in ("avatar", "password_changed_at", "password_version")}
