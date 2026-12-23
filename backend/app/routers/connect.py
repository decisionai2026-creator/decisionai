"""Connections: the shop's own Shopify store and Odoo database. Only the owner sets them up; the key is never sent back."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import require_roles
from ..models import Integration, User
from ..services.connect.odoo import Odoo
from ..services.connect.shopify import Shopify
from ..services.connect.sync import claim, sync_in_background
from ..services.connect.vault import ConnectError, seal

router = APIRouter(prefix="/api/connections", tags=["connections"])
OWNER = require_roles("owner", "admin")
VIEWERS = require_roles("owner", "manager", "admin")


class ShopifyIn(BaseModel):
    shop: str = Field(min_length=1, max_length=200)
    client_id: str = Field("", max_length=200)
    secret: str = Field(min_length=8, max_length=300)


class OdooIn(BaseModel):
    url: str = Field(min_length=4, max_length=200)
    database: str = Field(min_length=1, max_length=120)
    login: str = Field("", max_length=200)
    key: str = Field(min_length=8, max_length=300)


def _out(i: Integration) -> dict:
    return {"kind": i.kind, "address": i.address, "name": i.account.get("name", ""), "status": i.status, "error": i.error, "report": i.report,
            "started_at": str(i.started_at) if i.started_at else None, "finished_at": str(i.finished_at) if i.finished_at else None}


def _mine(db: Session, user: User, kind: str) -> Integration | None:
    return db.scalar(select(Integration).where(Integration.store_id == user.store_id, Integration.kind == kind))


def _save(db: Session, user: User, kind: str, address: str, account: dict, secret: str) -> Integration:
    i = _mine(db, user, kind)
    if i is not None and i.address != address:
        i.synced_to = None                  # another store: read it from the start
    if i is None:
        i = Integration(store_id=user.store_id, kind=kind, address=address)
        db.add(i)
    i.address, i.account, i.secret_enc, i.error = address, account, seal(secret), ""
    db.commit()
    return i


@router.get("")
def connections(user: User = Depends(VIEWERS), db: Session = Depends(get_db)):
    rows = db.scalars(select(Integration).where(Integration.store_id == user.store_id).order_by(Integration.kind.desc())).all()
    return {"connections": [_out(i) for i in rows], "every_hours": settings.connect_sync_hours, "can_edit": user.role in ("owner", "admin")}


def _start(db: Session, i: Integration, background: BackgroundTasks) -> dict:
    if claim(db, i):
        background.add_task(sync_in_background, i.id)
    return _out(i)


@router.post("/shopify", status_code=201)
def connect_shopify(body: ShopifyIn, background: BackgroundTasks, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    try:
        c = Shopify(body.shop, body.client_id, body.secret)
        info = c.check()                    # tried before anything is saved
        i = _save(db, user, "shopify", c.shop, {"client_id": body.client_id.strip(), "name": info["name"]}, body.secret.strip())
    except ConnectError as e:
        raise HTTPException(422, str(e)) from e
    return _start(db, i, background)


@router.post("/odoo", status_code=201)
def connect_odoo(body: OdooIn, background: BackgroundTasks, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    try:
        c = Odoo(body.url, body.database, body.login, body.key)
        info = c.check()
        i = _save(db, user, "odoo", c.url, {"database": c.db, "login": c.login, "api": info["api"], "name": info["name"]}, body.key.strip())
    except ConnectError as e:
        raise HTTPException(422, str(e)) from e
    return _start(db, i, background)


@router.post("/{kind}/sync")
def sync_now(kind: str, background: BackgroundTasks, user: User = Depends(VIEWERS), db: Session = Depends(get_db)):
    i = _mine(db, user, kind)
    if i is None:
        raise HTTPException(404, "This connection does not exist.")
    return _start(db, i, background)


@router.delete("/{kind}", status_code=204)
def disconnect(kind: str, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    """Forgets the key. The products and sales that already came in stay."""
    i = _mine(db, user, kind)
    if i is None:
        raise HTTPException(404, "This connection does not exist.")
    db.delete(i)
    db.commit()
