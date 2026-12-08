"""Remove a store and everything that belongs to it (users, sales, products, analyses, uploads, credit book…).

Tables are emptied children-first: rows with the store's id, rows of its analyses (run_id), its users (user_id) and its
uploads (upload_id). Shared rows (like holiday dates an owner corrected) are kept, with the link to the user cleared.
Other stores are not touched.
"""
from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..db import Base
from ..models import ModelRun, Store, Upload, User


def remove_store(db: Session, store_id: int) -> dict[str, int]:
    runs = list(db.scalars(select(ModelRun.id).where(ModelRun.store_id == store_id)))
    users = list(db.scalars(select(User.id).where(User.store_id == store_id)))
    uploads = list(db.scalars(select(Upload.id).where(Upload.store_id == store_id)))
    by_fk = {"model_runs": runs, "users": users, "uploads": uploads}
    removed: dict[str, int] = {}
    for table in reversed(Base.metadata.sorted_tables):
        if table.name == "stores":
            continue
        if "store_id" in table.c:
            n = db.execute(delete(table).where(table.c.store_id == store_id)).rowcount or 0
            if n:
                removed[table.name] = n
            continue
        for col in table.c:
            for fk in col.foreign_keys:
                ids = by_fk.get(fk.column.table.name)
                if not ids:
                    continue
                if col.nullable:
                    db.execute(update(table).where(col.in_(ids)).values({col.name: None}))
                else:
                    n = db.execute(delete(table).where(col.in_(ids))).rowcount or 0
                    if n:
                        removed[table.name] = removed.get(table.name, 0) + n
    db.execute(delete(Store.__table__).where(Store.__table__.c.id == store_id))
    db.commit()
    removed["stores"] = 1
    return removed
