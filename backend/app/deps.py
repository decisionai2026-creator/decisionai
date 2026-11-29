from __future__ import annotations

from datetime import datetime

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import ModelRun, User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in.")
    try:
        data = decode_token(creds.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Please log in again.")
    user = db.get(User, int(data["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found or disabled.")
    # A password change or reset signs out every session that started before it
    if int(data.get("iat", 0)) < int((user.preferences or {}).get("password_changed_at", 0)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your password was changed. Please log in again.")
    user.last_active = datetime.utcnow()
    db.commit()
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this action.")
        return user
    return checker


def latest_run(db: Session, store_id: int, required: bool = True) -> ModelRun | None:
    run = db.scalars(select(ModelRun).where(ModelRun.store_id == store_id, ModelRun.status == "done")
                     .order_by(ModelRun.id.desc()).limit(1)).first()
    if run is None and required:
        raise HTTPException(status.HTTP_409_CONFLICT, "No analysis yet. Upload your sales data to get recommendations.")
    return run
