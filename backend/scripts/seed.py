"""Create the tables and load the demo store.

    python -m scripts.seed            # from the backend folder
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal, init_db  # noqa: E402
from app.services.seed import DEMO_USERS, seed_demo  # noqa: E402

logging.basicConfig(level=logging.INFO)

if __name__ == "__main__":
    init_db()
    with SessionLocal() as db:
        store = seed_demo(db)
    print(f"Demo store ready: {store.name}")
    for name, email, role in DEMO_USERS:
        print(f"  {role:8s} {email}  ({name})")
    print("  password: the DEMO_PASSWORD environment variable (default Decisionai2026!)")
