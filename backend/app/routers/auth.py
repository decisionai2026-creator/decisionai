from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import Store, User
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
PLANS = ("Free", "Basic", "Pro", "Business")


class LoginIn(BaseModel):
    email: str
    password: str


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    store_name: str = Field(min_length=2, max_length=120)
    business_type: str = "Home and kitchen"
    phone: str = ""
    email: str = Field(min_length=5, max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    plan: str = "Free"


def user_out(u: User, store: Store | None = None) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "store_id": u.store_id,
            "store_name": store.name if store else None, "preferences": u.preferences or {}}


def _session(u: User, db: Session) -> dict:
    return {"token": create_token(u.id, u.store_id, u.role), "user": user_out(u, db.get(Store, u.store_id))}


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
