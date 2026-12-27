import json
import re
from datetime import datetime, timezone

import certifi
from sqlalchemy import JSON, DateTime, LargeBinary, String, Text, create_engine, make_url, update
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

import config


def database_url(raw: str) -> URL:
    """Accepts mysql:// as well as mysql+pymysql://, and forces verified TLS for remote hosts."""
    url = make_url(raw)
    if url.drivername == "mysql":
        url = url.set(drivername="mysql+pymysql")
    if url.get_backend_name() == "mysql" and url.host not in (None, "localhost", "127.0.0.1"):
        # With only ssl_ca, PyMySQL verifies certificate and hostname. If ssl_verify_* are also in the
        # URL it discards the CA that SQLAlchemy passes and stops checking the hostname.
        url = url.difference_update_query(["ssl_verify_cert", "ssl_verify_identity"])
        if "ssl_ca" not in url.query:
            url = url.update_query_dict({"ssl_ca": certifi.where()})
    return url


# pre_ping: TiDB Serverless drops idle connections.
engine = create_engine(database_url(config.DATABASE_URL), pool_pre_ping=True)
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


class StoredFile(Base):
    """Copies of the profile and resume: free hosts wipe the disk whenever they go idle."""
    __tablename__ = "stored_files"

    name: Mapped[str] = mapped_column(String(20), primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    data: Mapped[bytes] = mapped_column(LargeBinary(2**24 - 1))


def save_profile(profile: config.Profile) -> dict:
    with Session.begin() as s:
        s.merge(StoredFile(name="profile", filename="profile.json", data=profile.model_dump_json().encode()))
    config.write_profile(profile)
    return config.read_profile()


def save_resume(filename: str, data: bytes) -> dict:
    filename = re.sub(r"[^\w.\- ]", "_", filename)[-100:]
    path = config.DATA / filename
    path.write_bytes(data)
    with Session.begin() as s:
        s.merge(StoredFile(name="resume", filename=filename, data=data))
    return save_profile(config.Profile(**config.read_profile() | {"resume_path": str(path)}))


def restore_files() -> None:
    """Recreates profile.json and the uploaded resume if the disk was wiped. Local files win."""
    with Session() as s:
        stored = {f.name: f for f in s.query(StoredFile)}
    if not config.PROFILE.exists():
        text = stored["profile"].data if "profile" in stored else (config.WORKER / "profile.example.json").read_bytes()
        config.write_profile(config.Profile(**json.loads(text)))
    profile, resume = config.read_profile(), stored.get("resume")
    if resume and not config.resume_file(profile) and re.split(r"[/\\]", profile["resume_path"])[-1] == resume.filename:
        path = config.DATA / resume.filename
        path.write_bytes(resume.data)
        config.write_profile(config.Profile(**profile | {"resume_path": str(path)}))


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
