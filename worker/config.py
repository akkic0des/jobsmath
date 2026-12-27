"""Environment, paths and profile.json access."""
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field

WORKER = Path(__file__).resolve().parent
ROOT = WORKER.parent
load_dotenv(ROOT / ".env")

DATA = Path(os.getenv("DATA_DIR") or WORKER / "data")
SCREENSHOTS = DATA / "screenshots"
SCREENSHOTS.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{(DATA / 'applications.db').as_posix()}"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"
HEADLESS = os.getenv("HEADLESS", "false").strip().lower() in ("1", "true", "yes")

PROFILE = Path(os.getenv("PROFILE_PATH") or WORKER / "profile.json")

ALLOWED_ORIGINS = [
    o.strip().rstrip("/")
    for o in (os.getenv("ALLOWED_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()
]
# Required when hosted: without it the API only answers requests addressed to localhost.
ACCESS_TOKEN = os.getenv("ACCESS_TOKEN", "").strip()


class Profile(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str = Field(min_length=1)
    email: str = ""
    phone: str = ""
    linkedin: str = ""
    github: str = ""
    location: str = ""
    resume_path: str = ""
    skills: list[str] = []
    education: list[dict] = []
    experience: list[dict] = []
    projects: list[dict] = []


def is_blank(value) -> bool:
    return not value or (isinstance(value, str) and value.startswith("YOUR_"))


def read_profile() -> dict:
    return Profile.model_validate_json(PROFILE.read_text(encoding="utf-8")).model_dump()


def write_profile(profile: Profile) -> None:
    # Replace atomically so a crash mid-write cannot lose the profile.
    tmp = PROFILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(profile.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(PROFILE)


def resume_file(profile: dict) -> Path | None:
    """The resume PDF, or None if it is missing. Relative paths start at the repo root."""
    path = ROOT / Path(profile.get("resume_path") or "").expanduser()
    return path if path.suffix.lower() == ".pdf" and path.is_file() else None
