from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import AlertDelivery, Notification, User
from ..services.notify import channels_status, prefs_of

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _unread(db: Session, user: User) -> int:
    return int(db.scalar(select(func.count()).select_from(Notification)
                         .where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0)


@router.get("")
def list_notifications(unread_only: bool = False, limit: int = 50, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    items = db.scalars(q.order_by(Notification.id.desc()).limit(max(1, min(limit, 200)))).all()
    deliveries = db.scalars(select(AlertDelivery).where(AlertDelivery.user_id == user.id)
                            .order_by(AlertDelivery.id.desc()).limit(10)).all()
    _, channels = prefs_of(user)
    return {
        "unread": _unread(db, user),
        "items": [{"id": n.id, "kind": n.kind, "level": n.level, "title": n.title, "body": n.body, "link": n.link,
                   "read": n.read_at is not None, "created_at": n.created_at.isoformat() if n.created_at else None} for n in items],
        "channels": channels, "channels_available": channels_status(),
        "deliveries": [{"channel": d.channel, "kind": d.kind, "recipient": d.recipient, "subject": d.subject, "status": d.status,
                        "error": d.error, "created_at": d.created_at.isoformat() if d.created_at else None} for d in deliveries],
    }


@router.get("/count")
def unread_count(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"unread": _unread(db, user)}


@router.post("/{notification_id}/read")
def mark_read(notification_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found.")
    n.read_at = n.read_at or datetime.utcnow()
    db.commit()
    return {"unread": _unread(db, user)}


@router.post("/read-all")
def mark_all_read(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
               .values(read_at=datetime.utcnow()))
    db.commit()
    return {"unread": 0}
