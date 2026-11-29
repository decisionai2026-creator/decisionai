from __future__ import annotations

import hashlib
import secrets
import time
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..config import settings
from ..models import PasswordReset, Store, User
from ..security import create_token, hash_password, verify_password
from ..services.notify import deliver

router = APIRouter(prefix="/api/auth", tags=["auth"])
PLANS = ("Free", "Basic", "Pro", "Business")   # Chapter 3; prices in routers/billing.py
Password = Annotated[str, Field(min_length=8, max_length=128)]


class LoginIn(BaseModel):
    email: str
    password: str


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    store_name: str = Field(min_length=2, max_length=120)
    business_type: str = "Home and kitchen"
    phone: str = ""
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: Password
    plan: str = "Free"


RESET_MINUTES = 60


def user_out(u: User, store: Store | None = None) -> dict:
    prefs = {k: v for k, v in (u.preferences or {}).items() if k not in ("avatar", "password_changed_at", "password_version")}
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "store_id": u.store_id,
            "store_name": store.name if store else None, "plan": store.plan if store else None,
            "avatar": (u.preferences or {}).get("avatar", ""), "preferences": prefs}


def mark_password_changed(u: User) -> None:
    """Every session issued before this change stops working (see deps.current_user)."""
    prefs = u.preferences or {}
    u.preferences = {**prefs, "password_version": int(prefs.get("password_version", 0)) + 1, "password_changed_at": int(time.time())}


def token_for(u: User) -> str:
    return create_token(u.id, u.store_id, u.role, int((u.preferences or {}).get("password_version", 0)))


class ForgotIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: Password


def _session(u: User, db: Session) -> dict:
    return {"token": token_for(u), "user": user_out(u, db.get(Store, u.store_id))}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalars(select(User).where(func.lower(User.email) == body.email.strip().lower())).first()
    if u is None or not u.is_active or not verify_password(body.password, u.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    return _session(u, db)


@router.post("/signup", status_code=201)
def signup(body: SignupIn, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalars(select(User).where(func.lower(User.email) == email)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    if body.plan not in PLANS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Plan must be one of {', '.join(PLANS)}.")
    store = Store(name=body.store_name.strip(), business_type=body.business_type, phone=body.phone, plan=body.plan)
    db.add(store)
    db.flush()
    u = User(store_id=store.id, name=body.name.strip(), email=email, password_hash=hash_password(body.password), role="owner",
             preferences={"language": "en", "theme": "light"})
    db.add(u)
    db.commit()
    return _session(u, db)


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_out(user, db.get(Store, user.store_id))


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _send_reset(user_id: int, link: str) -> None:
    from ..db import SessionLocal
    with SessionLocal() as db:
        u = db.get(User, user_id)
        ar = (u.preferences or {}).get("language") == "ar"
        if ar:
            subject = "Decisionai: إعادة تعيين كلمة المرور"
            text = (f"أهلًا {u.name}،\n\nاضغط على الرابط ده عشان تختار كلمة مرور جديدة (صالح لمدة ساعة):\n{link}\n\n"
                    "لو ما طلبتش ده، تجاهل الرسالة وكلمة المرور هتفضل زي ما هي.")
        else:
            subject = "Decisionai: reset your password"
            text = (f"Hello {u.name},\n\nOpen this link to choose a new password (it works for one hour):\n{link}\n\n"
                    "If you did not ask for this, ignore this email and your password will stay the same.")
        deliver(db, u, subject, text, kind="password_reset", channels={"email": True})
        db.commit()


@router.post("/forgot-password")
def forgot_password(body: ForgotIn, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Always gives the same answer, so the page cannot be used to find out which emails have accounts."""
    u = db.scalars(select(User).where(func.lower(User.email) == body.email.strip().lower())).first()
    if u is not None and u.is_active:
        token = secrets.token_urlsafe(32)
        db.add(PasswordReset(user_id=u.id, token_hash=_hash(token), expires_at=datetime.utcnow() + timedelta(minutes=RESET_MINUTES)))
        db.commit()
        background.add_task(_send_reset, u.id, f"{settings.app_url}/#/reset-password?token={token}")
    return {"message": "If an account uses this email, a reset link is on its way. It works for one hour."}


@router.post("/reset-password")
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    r = db.scalars(select(PasswordReset).where(PasswordReset.token_hash == _hash(body.token))).first()
    if r is None or r.used_at is not None or r.expires_at < datetime.utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is not valid any more. Ask for a new one.")
    u = db.get(User, r.user_id)
    if u is None or not u.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is not valid any more. Ask for a new one.")
    u.password_hash = hash_password(body.password)
    mark_password_changed(u)
    r.used_at = datetime.utcnow()
    # any other unused links for this user stop working too
    for other in db.scalars(select(PasswordReset).where(PasswordReset.user_id == u.id, PasswordReset.used_at.is_(None))).all():
        other.used_at = r.used_at
    db.commit()
    return {"message": "Your password has been changed. You can log in now."}
