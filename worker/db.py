from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, String, Text, create_engine, update
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from config import DATABASE_URL

# pre_ping: TiDB Serverless drops idle connections.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
Session = sessionmaker(engine)


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    company: Mapped[str] = mapped_column(String(255), default="")
    role: Mapped[str] = mapped_column(String(255), default="")
    # RUNNING while in progress, then FILLED / NEEDS_REVIEW / FAILED
    status: Mapped[str] = mapped_column(String(20), default="RUNNING")
    step: Mapped[str] = mapped_column(String(40), default="Launching Browser")
    message: Mapped[str] = mapped_column(Text, default="")
    mapper: Mapped[str] = mapped_column(String(20), default="")
    job_description: Mapped[str] = mapped_column(Text, default="")
    answers: Mapped[list] = mapped_column(JSON, default=list)
    screenshot_path: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    def to_dict(self, *skip: str) -> dict:
        row = {c.name: getattr(self, c.name) for c in self.__table__.columns if c.name not in skip}
        return {k: v.isoformat() + "Z" if isinstance(v, datetime) else v for k, v in row.items()}


def init_db() -> None:
    Base.metadata.create_all(engine)
    with Session.begin() as s:
        s.execute(
            update(Application)
            .where(Application.status == "RUNNING")
            .values(status="FAILED", message="The worker stopped before this run finished.")
        )


def save(job_id: str, **values) -> None:
    with Session.begin() as s:
        s.execute(update(Application).where(Application.id == job_id).values(**values))
