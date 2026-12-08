"""Remove the demo store (Nile Home Store) and all its data, so you can start with your own store.

    docker compose exec backend python scripts/remove_demo.py          # shows what would be removed
    docker compose exec backend python scripts/remove_demo.py --yes    # removes it

Also set SEED_DEMO=0 in .env, or the demo store is created again the next time the app starts.
Other stores and accounts are not touched.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.models import SalesLine, Store, User  # noqa: E402
from app.services.remove_store import remove_store  # noqa: E402
from app.services.seed import DEMO_USERS  # noqa: E402

if __name__ == "__main__":
    init_db()
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == DEMO_USERS[0][1]))
        if owner is None:
            print("There is no demo store in this database. Nothing to remove.")
            sys.exit(0)
        store = db.get(Store, owner.store_id)
        users = db.scalars(select(User.email).where(User.store_id == store.id)).all()
        lines = db.scalar(select(func.count()).select_from(SalesLine).where(SalesLine.store_id == store.id))
        print(f"Demo store: {store.name} (id {store.id})")
        print(f"  accounts: {', '.join(users)}")
        print(f"  sales lines: {lines:,}")
        if "--yes" not in sys.argv:
            print("\nNothing was removed. Run again with --yes to remove this store and all its data.")
            sys.exit(0)
        removed = remove_store(db, store.id)
        print("\nRemoved:", ", ".join(f"{t} {n:,}" for t, n in sorted(removed.items())))
        print("Done. Set SEED_DEMO=0 in .env so it is not created again, then sign up for your own store.")
