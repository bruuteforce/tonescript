from datetime import datetime, timezone
from typing import Generator
from sqlalchemy import (
    create_engine,
    String,
    Text,
    Integer,
    Float,
    DateTime,
    ForeignKey,
    JSON,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session
from .config import get_settings


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False, default="local")
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Untitled Project")
    context: Mapped[str] = mapped_column(String(40), nullable=False, default="narration")
    source_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    settings_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    segments: Mapped[list["Segment"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="Segment.position",
    )
    jobs: Mapped[list["RenderJob"]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="RenderJob.created_at.desc()",
    )


class Segment(Base):
    __tablename__ = "segments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False, default="local")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    seg_type: Mapped[str] = mapped_column(String(24), nullable=False, default="speech")  # speech | sfx | lyric | cue
    speaker: Mapped[str] = mapped_column(String(80), nullable=False, default="NARRATOR")
    section: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    voice: Mapped[str] = mapped_column(String(80), nullable=False, default="en-us-warm")
    emotion: Mapped[str] = mapped_column(String(40), nullable=False, default="neutral")
    speed: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    pause_after_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=400)
    duration_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    meta_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cached_audio_key: Mapped[str | None] = mapped_column(String(255), nullable=True)

    project: Mapped["Project"] = relationship(back_populates="segments")


class RenderJob(Base):
    __tablename__ = "render_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False, default="local")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")  # queued | running | completed | failed
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    current_step: Mapped[str] = mapped_column(String(200), nullable=False, default="Queued")
    output_format: Mapped[str] = mapped_column(String(16), nullable=False, default="mp3")
    output_storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_sec: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    engine_used: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    logs_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    project: Mapped["Project"] = relationship(back_populates="jobs")


settings = get_settings()
db_url = settings.resolved_database_url
connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}

engine = create_engine(db_url, connect_args=connect_args, future=True)

if db_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
