import asyncio
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select
from starlette.middleware.trustedhost import TrustedHostMiddleware

import config
from browser import run_job
from db import Application, Session, init_db

# Runs whose browser is still open: job_id -> (task, "fill this page" event)
live: dict[str, tuple[asyncio.Task, asyncio.Event]] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield
    tasks = [task for task, _ in live.values()]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="AutoApply Copilot", lifespan=lifespan)
# There is no login: only answer requests addressed to this machine (blocks DNS rebinding).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


class ApplyRequest(BaseModel):
    url: HttpUrl


def find(job_id: str) -> Application:
    with Session() as s:
        row = s.get(Application, job_id)
    if not row:
        raise HTTPException(404, "Unknown job")
    return row


@app.post("/apply", status_code=202)
async def apply(req: ApplyRequest):
    job_id = uuid.uuid4().hex
    with Session.begin() as s:
        s.add(Application(id=job_id, url=str(req.url)))
    event = asyncio.Event()
    task = asyncio.create_task(run_job(job_id, str(req.url), event))
    live[job_id] = (task, event)
    task.add_done_callback(lambda _: live.pop(job_id, None))
    return {"job_id": job_id}


@app.get("/status/{job_id}")
def status(job_id: str):
    row = find(job_id)
    return row.to_dict("screenshot_path") | {
        "has_screenshot": bool(row.screenshot_path),
        "browser_open": job_id in live and not config.HEADLESS,
    }


@app.post("/continue/{job_id}", status_code=202)
async def fill_current_page(job_id: str):
    """Fill whatever page the open browser is on now (next step of a multi-step form)."""
    if job_id not in live or config.HEADLESS:
        raise HTTPException(409, "The browser for this job is no longer open")
    live[job_id][1].set()
    return {"job_id": job_id}


@app.get("/applications")
def applications():
    with Session() as s:
        rows = s.scalars(select(Application).order_by(Application.created_at.desc())).all()
    return [r.to_dict("answers", "job_description", "screenshot_path") for r in rows]


@app.get("/screenshots/{job_id}")
def screenshot(job_id: str):
    path = find(job_id).screenshot_path
    if not path or not Path(path).is_file():
        raise HTTPException(404, "No screenshot")
    return FileResponse(path, media_type="image/png")


@app.get("/profile")
def get_profile():
    return config.read_profile()


@app.put("/profile")
def put_profile(profile: config.Profile):
    config.write_profile(profile)
    return config.read_profile()


@app.get("/setup")
def setup():
    """What the dashboard should warn about."""
    profile = config.read_profile()
    return {
        "headless": config.HEADLESS,
        "groq": bool(config.GROQ_API_KEY),
        "resume_found": config.resume_file(profile) is not None,
        "missing": [k for k in ("email", "phone", "linkedin") if config.is_blank(profile.get(k))],
    }
