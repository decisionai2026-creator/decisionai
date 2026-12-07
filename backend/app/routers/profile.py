from __future__ import annotations

import base64
import re

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import Store, User
from ..security import hash_password, verify_password
from .auth import Password, mark_password_changed, token_for, user_out

router = APIRouter(prefix="/api/profile", tags=["profile"])
AVATAR = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)$")
MAX_AVATAR_BYTES = 300_000


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    avatar: str | None = None        # data URL of a small image, or "" to remove it
    guide_done: bool | None = None   # the first-time voice guide was finished or skipped


class PasswordIn(BaseModel):
    current_password: str
    new_password: Password


def profile_out(u: User, db: Session) -> dict:
    p = u.preferences or {}
    return {**user_out(u, db.get(Store, u.store_id)), "phone": p.get("phone", ""),
            "last_active": u.last_active.isoformat() if u.last_active else None,
            "member_since": u.created_at.isoformat() if u.created_at else None}


@router.get("")
def get_profile(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return profile_out(user, db)


@router.put("")
def update_profile(body: ProfileIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prefs = dict(user.preferences or {})
    if body.name is not None:
        user.name = body.name.strip()
    if body.phone is not None:
        phone = body.phone.strip()
        if phone and not re.fullmatch(r"[+0-9 ()-]{8,20}", phone):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter the phone number with digits only, e.g. 01012345678.")
        prefs["phone"] = phone
    if body.avatar is not None:
        if body.avatar:
            m = AVATAR.match(body.avatar)
            if not m:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The photo must be a PNG, JPG or WebP image.")
            if len(base64.b64decode(m.group(2))) > MAX_AVATAR_BYTES:
                raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "The photo is too large. Use an image under 300 KB.")
        prefs["avatar"] = body.avatar
    if body.guide_done is not None:
        prefs["guide_done"] = body.guide_done
    user.preferences = prefs
    db.commit()
    return profile_out(user, db)


@router.post("/password")
def change_password(body: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The current password is not correct.")
    user.password_hash = hash_password(body.new_password)
    mark_password_changed(user)
    db.commit()
    # Other devices are signed out; this one gets a fresh session
    return {"message": "Password changed.", "token": token_for(user)}
