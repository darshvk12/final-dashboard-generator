from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, LargeBinary, String, UniqueConstraint, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from . import config

config.DATA_DIR.mkdir(parents=True, exist_ok=True)
SQLITE = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(config.DATABASE_URL, pool_pre_ping=True, connect_args={"check_same_thread": False, "timeout": 15} if SQLITE else
                       {"prepare_threshold": None})  # connection poolers such as Neon's and Supabase's can't keep prepared statements
if SQLITE:
    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")

SessionLocal = sessionmaker(engine, expire_on_commit=False)


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(100))
    # Raised on password change, which signs out every other session.
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    plan: Mapped[str] = mapped_column(String(20), default="free")
    stripe_customer: Mapped[str | None] = mapped_column(String(64), index=True)
    stripe_subscription: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(255))
    rows: Mapped[int] = mapped_column(Integer)
    columns: Mapped[int] = mapped_column(Integer)
    report: Mapped[dict] = mapped_column(JSON)
    model: Mapped[dict] = mapped_column(JSON)
    tiles: Mapped[list] = mapped_column(JSON)
    insights: Mapped[list] = mapped_column(JSON)
    summary: Mapped[str | None] = mapped_column(String(4000))
    # Changes whenever the cleaned data changes; part of the data file's name.
    revision: Mapped[str] = mapped_column(String(32), default=new_id)
    share_token: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=now)


class Usage(Base):
    __tablename__ = "usage"
    __table_args__ = (UniqueConstraint("user_id", "month"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    month: Mapped[str] = mapped_column(String(7))
    asks: Mapped[int] = mapped_column(Integer, default=0)


class DatasetFile(Base):
    """Uploads and cleaned tables, only used when FILES_IN_DATABASE is on. No foreign key: files are saved before their dataset row."""
    __tablename__ = "dataset_files"
    dataset_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    content: Mapped[bytes] = mapped_column(LargeBinary)


def create_tables():
    with engine.begin() as conn:
        if not SQLITE:  # several copies of the server can start at once
            conn.execute(text("SELECT pg_advisory_xact_lock(724001)"))
        Base.metadata.create_all(conn)


def get_db():
    with SessionLocal() as s:
        yield s


