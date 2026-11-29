from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..models import ChatMessage, User
from ..services.assistant import answer

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@router.post("/ask")
def ask(body: AskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    out = answer(db, run, body.question.strip())
    db.add_all([ChatMessage(store_id=user.store_id, user_id=user.id, role="user", content=body.question.strip()),
                ChatMessage(store_id=user.store_id, user_id=user.id, role="assistant", content=out["answer"], sources=out["sources"])])
    db.commit()
    return out


@router.get("/history")
def history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ChatMessage).where(ChatMessage.store_id == user.store_id, ChatMessage.user_id == user.id)
                      .order_by(ChatMessage.id.desc()).limit(40)).all()
    return {"messages": [{"role": m.role, "content": m.content, "sources": m.sources, "created_at": str(m.created_at)} for m in reversed(rows)]}


@router.delete("/history", status_code=204)
def clear(user: User = Depends(current_user), db: Session = Depends(get_db)):
    for m in db.scalars(select(ChatMessage).where(ChatMessage.store_id == user.store_id, ChatMessage.user_id == user.id)).all():
        db.delete(m)
    db.commit()
