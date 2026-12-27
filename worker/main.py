import asyncio
import secrets
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select

import config
from browser import run_job
from db import Application, Session, init_db, restore_files, save_profile, save_resume

MAX_RESUME = 5 * 1024 * 1024  # TiDB rejects rows over 6 MB

# Runs whose browser is still open: job_id -> (task, "fill this page" event)
live: dict[str, tuple[asyncio.Task, asyncio.Event]] = {}


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    restore_files()
    yield
    tasks = [task for task, _ in live.values()]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="AutoApply Copilot", lifespan=lifespan)


@app.middleware("http")
async def guard(request: Request, call_next):
    """The API exposes personal data, so it needs the token, or must be running on this machine."""
    if request.url.path != "/health":
        if config.ACCESS_TOKEN:
            sent = request.headers.get("Authorization", "").removeprefix("Bearer ")
            if not secrets.compare_digest(sent.encode(), config.ACCESS_TOKEN.encode()):
                return JSONResponse({"detail": "Wrong or missing access token"}, 401)
        elif request.url.hostname not in ("localhost", "127.0.0.1"):  # also blocks DNS rebinding
            return JSONResponse({"detail": "Set ACCESS_TOKEN on the worker to use it from another machine"}, 403)
    return await call_next(request)


# Added last so it wraps guard: preflights carry no token, and 401s need CORS headers too.
app.add_middleware(CORSMiddleware, allow_origins=config.ALLOWED_ORIGINS, allow_methods=["GET", "POST", "PUT"],
                   allow_headers=["Authorization", "Content-Type"])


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
        "has_screenshot": bool(row.screenshot_path) and Path(row.screenshot_path).is_file(),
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
    return save_profile(profile)


@app.post("/profile/resume")
async def upload_resume(filename: str, request: Request):
    """The request body is the PDF itself."""
    if request.headers.get("Content-Type") != "application/pdf" or not filename.lower().endswith(".pdf"):
        raise HTTPException(415, "The resume must be a PDF")
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_RESUME:
            raise HTTPException(413, "The resume must be under 5 MB")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(415, "That file is not a PDF")
    return await asyncio.to_thread(save_resume, filename, data)


@app.get("/health")
def health():
    return {"status": "ok"}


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
