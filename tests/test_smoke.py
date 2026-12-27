"""End to end against tests/mock_job_form.html. No external sites, no Groq key needed."""
import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
TMP = Path(tempfile.mkdtemp())
# Set before importing the worker, so your real .env, database and profile are not touched.
os.environ |= {"DATA_DIR": str(TMP), "PROFILE_PATH": str(TMP / "profile.json"), "HEADLESS": "true",
               "GROQ_API_KEY": "", "ACCESS_TOKEN": "", "ALLOWED_ORIGINS": "",
               "DATABASE_URL": f"sqlite:///{(TMP / 'test.db').as_posix()}"}
sys.path.insert(0, str(TESTS.parent / "worker"))

from fastapi.testclient import TestClient  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

import browser  # noqa: E402
import config  # noqa: E402
import db  # noqa: E402
import mapper  # noqa: E402
from main import app  # noqa: E402

submissions, groq_requests = [], []


def fake_groq(body: dict) -> dict:
    """Answers like a model would, including things the worker must refuse to use."""
    ids = {f["label"]: f["id"] for f in json.loads(body["messages"][1]["content"])["FIELDS"]}
    say = {
        "Why do you want to join Acme Cloud? *": ["Groq-written answer."], "Which skills do you have?": ["Java"],
        "Email *": ["invented@example.com"], "Gender": ["Male"], "I agree to the privacy policy": ["I agree to the privacy policy"],
        "Are you legally authorized to work in India? *": ["Yes"],
    }
    return {"company": "Acme Cloud", "role": "Junior Backend Developer", "resume_field_id": ids["Resume/CV"],
            "answers": [{"id": ids[k], "values": v, "generated": k.startswith("Why")} for k, v in say.items()]}


class Site(BaseHTTPRequestHandler):
    def reply(self, body: bytes, kind: str):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply((TESTS / "mock_job_form.html").read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path != "/openai/v1/chat/completions":
            submissions.append(body)
            return self.reply(b"submitted", "text/plain")
        groq_requests.append(json.loads(body))
        message = {"role": "assistant", "content": json.dumps(fake_groq(groq_requests[-1]))}
        self.reply(json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": "m",
                               "choices": [{"index": 0, "finish_reason": "stop", "message": message}]}).encode(), "application/json")

    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(autouse=True)
def profile():
    seed = json.loads((config.WORKER / "profile.example.json").read_text(encoding="utf-8"))
    resume = TMP / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4\n%%EOF")
    seed |= {"email": "me@example.com", "phone": "+91 9000000000", "resume_path": str(resume)}
    config.PROFILE.write_text(json.dumps(seed), encoding="utf-8")
    submissions.clear()
    return seed


@pytest.fixture
def client():
    with TestClient(app, base_url="http://localhost") as c:
        yield c


def run(client, url) -> tuple[dict, dict]:
    job_id = client.post("/apply", json={"url": url}).json()["job_id"]
    for _ in range(120):
        job = client.get(f"/status/{job_id}").json()
        if job["status"] != "RUNNING":
            return job, {a["label"]: a for a in job["answers"]}
        time.sleep(0.5)
    pytest.fail(f"timed out: {job}")


def test_fallback_end_to_end(client, site):
    job, a = run(client, site)
    assert (job["status"], job["mapper"], job["company"]) == ("NEEDS_REVIEW", "fallback", "Acme Cloud"), job
    assert "Spring Boot microservices" in job["job_description"]
    filled = {k: v["values"] for k, v in a.items() if v["filled"]}
    why = filled.pop("Why do you want to join Acme Cloud? *")
    assert "HireForge AI" in why[0]
    assert filled == {
        "Full name *": ["Akshat Sharma"], "Email *": ["me@example.com"], "Phone": ["+91 9000000000"],
        "GitHub": ["https://github.com/akkic0des"], "CGPA": ["7.61/10"], "College *": ["VIT Bhopal University"],
        "Location": ["Sonipat, Haryana, India"], "Resume/CV": ["resume.pdf"], "Which skills do you have?": ["Java"],
    }
    # Placeholders, other people's details, consent, legal and demographic questions stay empty.
    assert {k for k, v in a.items() if not v["filled"]} == {
        "LinkedIn profile", "Referrer's email", "Gender", "I agree to the privacy policy",
        "Are you legally authorized to work in India? *",
    }  # and the honeypot is not listed at all
    assert client.get(f"/screenshots/{job['id']}").content.startswith(b"\x89PNG")
    assert client.get("/applications").json()[0]["id"] == job["id"]
    assert not submissions


def test_groq_answers_are_used_and_guarded(client, site, monkeypatch):
    monkeypatch.setattr(mapper, "GROQ_API_KEY", "test")
    monkeypatch.setenv("GROQ_BASE_URL", site)
    job, a = run(client, site)
    assert job["mapper"] == "groq", job["message"]
    assert groq_requests[-1]["response_format"]["json_schema"]["strict"] is True
    assert a["Why do you want to join Acme Cloud? *"]["values"] == ["Groq-written answer."]
    assert a["Which skills do you have?"]["values"] == ["Java"] and a["Which skills do you have?"]["filled"]
    assert a["Email *"]["values"] == ["me@example.com"]
    for label in ("Gender", "I agree to the privacy policy", "Are you legally authorized to work in India? *"):
        assert not a[label]["filled"]
    assert not submissions


def test_groq_failure_falls_back_with_a_warning(client, site, monkeypatch):
    monkeypatch.setattr(mapper, "GROQ_API_KEY", "test")
    monkeypatch.setenv("GROQ_BASE_URL", site + "/wrong")
    job, a = run(client, site)
    assert job["mapper"] == "fallback" and "Groq failed" in job["message"]
    assert a["Full name *"]["filled"]


def test_values_reach_the_page_and_next_step_fills(client, site):
    async def go():
        async with async_playwright() as p:
            b = await p.chromium.launch()
            page = await b.new_page()
            await page.goto(site)
            page, _ = await browser.open_form(page)
            job = {"title": "", "description": "", "role": "", "company": ""}
            answers = await browser.fill_page("none", page, 1, job, [])
            seen = await page.evaluate("""() => { const f = Object.fromEntries(new FormData(step1));
                return {...f, resume: f.resume.name, picked: loc.dataset.picked} }""")
            await page.fill("[name=full_name]", "Edited By Me")
            again = await browser.fill_page("none", page, 2, job, answers)
            kept = await page.input_value("[name=full_name]")
            await page.click("#next")
            final = await browser.fill_page("none", page, 3, job, again)
            return seen, kept, again, final, await page.input_value("[name=degree]")

    seen, kept, again, final, degree = asyncio.run(go())
    assert seen["full_name"] == "Akshat Sharma" and seen["phone"] == "+91 9000000000" and seen["cgpa"] == "7.61"
    assert seen["college"] == "1" and seen["skills"] == "java" and seen["resume"] == "resume.pdf" and seen["picked"] == "Sonipat, Haryana, India"
    assert "auth" not in seen and "terms" not in seen and seen["website_trap"] == ""
    assert kept == "Edited By Me"
    assert len({a["label"] for a in again}) == len(again) == len(final) - 1
    assert degree.startswith("B.Tech")
    assert not submissions


def test_unreachable_site_and_bad_input(client):
    job, _ = run(client, "http://127.0.0.1:1/")
    assert job["status"] == "FAILED" and "ERR_" in job["message"]
    assert client.post("/apply", json={"url": "file:///etc/passwd"}).status_code == 422
    assert client.get("/status/nope").status_code == 404
    assert client.get("/profile", headers={"Host": "evil.example"}).status_code == 403


def test_profile_round_trip(client, profile):
    profile["notice_period"] = "15 days"
    assert client.put("/profile", json=profile).json()["notice_period"] == "15 days"
    assert client.put("/profile", json={"name": ""}).status_code == 422
    assert client.get("/profile").json()["notice_period"] == "15 days"


def test_uploaded_resume_and_profile_survive_a_wiped_disk(client):
    pdf = {"Content-Type": "application/pdf"}
    up = lambda name, body, headers=pdf: client.post("/profile/resume", params={"filename": name}, content=body, headers=headers)  # noqa: E731
    assert up("cv.pdf", b"<html>").status_code == 415
    assert up("cv.pdf", b"%PDF-1", {"Content-Type": "text/plain"}).status_code == 415
    assert up("cv.pdf", b"%PDF-" + b"0" * 5 * 1024 * 1024).status_code == 413
    path = Path(up("../../My CV.pdf", b"%PDF-1.4 mine").json()["resume_path"])
    assert path.parent == config.DATA and path.read_bytes() == b"%PDF-1.4 mine"

    path.unlink()
    config.PROFILE.unlink()
    db.restore_files()
    assert config.read_profile()["email"] == "me@example.com"
    assert config.resume_file(config.read_profile()).read_bytes() == b"%PDF-1.4 mine"


def test_access_token_and_cors(client, monkeypatch):
    monkeypatch.setattr(config, "ACCESS_TOKEN", "s3cret")
    remote = {"Host": "x.onrender.com", "Origin": "http://localhost:5173"}
    denied = client.get("/profile", headers=remote)
    assert denied.status_code == 401 and denied.headers["access-control-allow-origin"] == remote["Origin"]
    assert client.get("/profile", headers=remote | {"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.get("/health", headers=remote).json() == {"status": "ok"}
    ask = {"Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "authorization,content-type"}
    assert client.options("/profile", headers=remote | ask).status_code == 200
    assert client.options("/profile", headers=remote | ask | {"Origin": "https://evil.example"}).status_code == 400


def test_database_url_adds_tls_only_for_remote_mysql():
    import ssl

    from pymysql.connections import Connection
    tidb = db.database_url("mysql://u.root:p%40ss@gateway01.tidbcloud.com:4000/autoapply?ssl_verify_cert=true&ssl_verify_identity=true")
    # Build the real driver's TLS context without connecting.
    args = tidb.get_dialect()().create_connect_args(tidb)[1]
    ctx = Connection(**args, defer_connect=True).ctx
    assert ctx.check_hostname and ctx.verify_mode == ssl.CERT_REQUIRED
    assert tidb.drivername == "mysql+pymysql" and tidb.password == "p@ss"
    assert Path(tidb.query["ssl_ca"]).is_file()
    assert db.database_url("mysql+pymysql://u:p@h/d?ssl_ca=/my.pem").query["ssl_ca"] == "/my.pem"
    assert not db.database_url("mysql+pymysql://root@127.0.0.1/d").query
    assert db.database_url("sqlite:///x.db").drivername == "sqlite"


def test_match_option():
    assert mapper.match_option("male", ["Female", "Male"]) == 1
    assert mapper.match_option("India", ["British Indian Ocean", "India (+91)"]) == 1
    assert mapper.match_option("Yes", ["Yes, now", "Yes, later"]) is None
