import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

URL = os.environ.get("DATABASE_URL", "sqlite:///./glasshouse.db")
if URL.startswith("postgres://"):
    URL = URL.replace("postgres://", "postgresql+psycopg://", 1)
elif URL.startswith("postgresql://"):
    URL = URL.replace("postgresql://", "postgresql+psycopg://", 1)

if URL.startswith("sqlite"):
    engine = create_engine(URL, connect_args={"check_same_thread": False})
else:
    # Serverless (Vercel): no long-lived pool; Supabase's pooler keeps the real connections.
    # prepare_threshold=None because the transaction pooler does not support prepared statements.
    from sqlalchemy.pool import NullPool
    engine = create_engine(URL, poolclass=NullPool, connect_args={"prepare_threshold": None})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def reset_database(today=None):
    """Drop every table, create them again and load the demo data (used by the reset script and endpoint)."""
    import time
    from .models import Base
    from .seed import seed
    t = time.time()
    Base.metadata.drop_all(engine); print(f"reset: dropped in {time.time()-t:.1f}s", flush=True)
    Base.metadata.create_all(engine); print(f"reset: created in {time.time()-t:.1f}s", flush=True)
    with SessionLocal() as db:
        seed(db, today)
    print(f"reset: seeded in {time.time()-t:.1f}s", flush=True)
