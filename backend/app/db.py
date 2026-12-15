import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

URL = os.environ.get("DATABASE_URL", "sqlite:///./glasshouse.db")
if URL.startswith("postgres://"):
    URL = URL.replace("postgres://", "postgresql+psycopg://", 1)
elif URL.startswith("postgresql://"):
    URL = URL.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(URL, pool_pre_ping=True, **({"connect_args": {"check_same_thread": False}} if URL.startswith("sqlite") else {}))
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def reset_database(today=None):
    """Drop every table, create them again and load the demo data (used by the reset script and endpoint)."""
    from .models import Base
    from .seed import seed
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db, today)
