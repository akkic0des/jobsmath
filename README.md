# AutoApply Copilot

Paste a job application URL. A browser opens it, reads the form, maps your profile to the fields with Groq, attaches your resume, and stops. **You review and click Submit yourself**: the code never does.

```
worker/     FastAPI + Playwright + Groq (port 8000)
frontend/   React + Vite + Tailwind dashboard (port 5173)
tests/      mock job form and end-to-end smoke test
```

## Setup on your own machine

Needs Python 3.10+ and Node 22.12+. Run from the repo root.

macOS / Linux:

```bash
python3 -m venv worker/.venv
worker/.venv/bin/pip install -r worker/requirements.txt
worker/.venv/bin/playwright install chromium
cp .env.example .env
cp worker/profile.example.json worker/profile.json
npm --prefix frontend install
```

Windows (PowerShell):

```powershell
py -m venv worker\.venv
worker\.venv\Scripts\pip install -r worker\requirements.txt
worker\.venv\Scripts\playwright install chromium
copy .env.example .env
copy worker\profile.example.json worker\profile.json
npm --prefix frontend install
```

Then:

1. Put `GROQ_API_KEY` in `.env`.
2. Copy your resume to `Akshat_Sharma_SDE_resume.pdf` in the repo root, or change `resume_path`.
3. Fill in `email`, `phone` and `linkedin` in `worker/profile.json` or the Profile tab.

`.env`, `worker/profile.json`, PDFs and `worker/data/` are git-ignored, so your details are not committed.

## Run

Terminal 1 (Windows: `cd worker`, then `.venv\Scripts\uvicorn main:app --port 8000`):

```bash
cd worker && .venv/bin/uvicorn main:app --port 8000
```

Terminal 2:

```bash
npm --prefix frontend run dev
```

Open http://localhost:5173. Restart the worker after editing `.env`. Do not add `--reload` on Windows: Playwright cannot start under it.

## GitHub Codespaces

Same as macOS / Linux, except install the browser with its system libraries:

```bash
worker/.venv/bin/playwright install --with-deps chromium
```

and turn on headless mode:

```bash
sed -i 's/^HEADLESS=.*/HEADLESS=true/' .env
```

Open port 5173 from the Ports tab and keep both ports **private**: there is no login. A Codespace has no screen, so you get the drafted answers and a screenshot but cannot submit from there. Use your own machine for real applications.

## How a run works

- **A form is found:** it is filled, and the browser window stays open. Review, solve any CAPTCHA, submit, then close the window.
- **Several steps:** click the site's Next button, then **Fill current page** in the dashboard. Text you have already typed is kept.
- **No form yet (login wall, unusual button):** log in or open the form in the browser window. It is filled as soon as it appears.

| Status | Meaning |
|---|---|
| `RUNNING` | In progress |
| `FILLED` | Every required field on the last page is filled. Not submitted by the tool |
| `NEEDS_REVIEW` | A required field, CAPTCHA, missing resume or Groq error needs you |
| `FAILED` | The page could not be opened, or the browser was closed mid-run |

Always left for you: consent boxes, demographic questions, current salary, passwords, and other people's contact details. Work authorization, sponsorship, notice period, expected salary and relocation are answered only if you fill them in your profile. Write them as full statements, such as "Authorized to work in India; not in other countries".

Your profile (without the resume file) and the job page text are sent to Groq. Without a key, simple rules and a template answer are used instead.

## TiDB / MySQL

Create the database, then set in `.env`:

```
DATABASE_URL=mysql+pymysql://USER:PASSWORD@HOST:4000/autoapply?ssl_ca=/path/to/ca.pem&ssl_verify_cert=true&ssl_verify_identity=true
```

URL-encode special characters in the password. To get a CA file path that works on any OS:

```bash
worker/.venv/bin/python -c "import certifi; print(certifi.where())"
```

The table is created on first start.

## API

| Endpoint | Purpose |
|---|---|
| `POST /apply` `{"url": "..."}` | Start a run, returns `job_id` |
| `GET /status/{job_id}` | Step, status, answers |
| `POST /continue/{job_id}` | Fill the page the open browser is on now |
| `GET /applications` | All attempts |
| `GET /screenshots/{job_id}` | Filled form image |
| `GET` / `PUT /profile` | Read or replace `profile.json` |
| `GET /setup` | What is still missing from your setup |

## Test

Uses a temporary database and profile, a local mock site and a fake Groq server:

```bash
worker/.venv/bin/python -m pytest tests
```

## Known limits

Works with native inputs, open shadow DOM, iframes and `role="combobox"` dropdowns. Fully custom widgets (for example Workday's button dropdowns) are not detected; fill those in the browser. Each run starts signed out.
