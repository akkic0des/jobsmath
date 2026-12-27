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
2. Copy your resume to `Akshat_Sharma_SDE_resume.pdf` in the repo root, or upload it in the Profile tab.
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

and send API calls through the dev server, because `localhost` in your browser is not the Codespace:

```bash
echo 'VITE_API_URL=/api' > frontend/.env
```

Open port 5173 from the Ports tab and keep both ports **private**. A Codespace has no screen, so you get the drafted answers and a screenshot but cannot submit from there. Use your own machine for real applications.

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
DATABASE_URL=mysql+pymysql://USER:PASSWORD@HOST:4000/autoapply
```

URL-encode special characters in the password. Verified TLS is switched on automatically for remote hosts; add `?ssl_ca=/path/to/ca.pem` only if your server uses a private CA. Tables are created on first start.

## Free-Tier Cloud Deployment

A hosted worker has no screen. It drafts answers and shows a screenshot of the filled form, but **you cannot submit from it**, solve CAPTCHAs or log in to sites. Use it to prepare answers and track applications; run locally to submit.

**1. Database: TiDB Cloud Serverless (Starter)**

1. Create a free cluster at https://tidbcloud.com.
2. In its SQL Editor, run `CREATE DATABASE autoapply;`
3. Click **Connect**, generate a password, and note the host and user (it looks like `abc123.root`).
4. Build the URL without any `?ssl_...` part: `mysql+pymysql://USER:PASSWORD@HOST:4000/autoapply`

**2. Worker: Render**

1. At https://dashboard.render.com choose **New > Blueprint** and select this repo. It reads `render.yaml`.
2. Fill in:

   | Variable | Value |
   |---|---|
   | `GROQ_API_KEY` | Your Groq key |
   | `DATABASE_URL` | The URL from step 1 |
   | `ALLOWED_ORIGINS` | Your frontend URL. Enter `http://localhost:5173` for now |

3. After it deploys, open `https://YOUR-SERVICE.onrender.com/health`. It should show `{"status":"ok"}`.
4. In the service's **Environment** page, copy the generated `ACCESS_TOKEN`.

**3. Frontend: Vercel or Cloudflare Pages**

| Setting | Value |
|---|---|
| Root directory | `frontend` |
| Framework preset | Vite (on Cloudflare: React (Vite)) |
| Build command | `npm run build` |
| Output directory | `dist` |
| `VITE_API_URL` | `https://YOUR-SERVICE.onrender.com` |
| `NODE_VERSION` (Cloudflare only) | `22.12.0` |

Never put the access token or Groq key in a `VITE_` variable: those are public.

**4. Connect them**

1. Set `ALLOWED_ORIGINS` on Render to the exact frontend URL, such as `https://your-app.vercel.app`.
2. Open the frontend, paste the `ACCESS_TOKEN`, then fill in the Profile tab and upload your resume.

Good to know:

- Render's free service sleeps after 15 idle minutes and takes about a minute to wake.
- Its disk is wiped each time. The profile, resume and tracker are kept in TiDB; **screenshots are lost**. With a blank `DATABASE_URL`, everything is lost.
- Chromium is heavy for a free instance. If the service restarts during a run, that run is marked `FAILED`. Run one job at a time.

## API

| Endpoint | Purpose |
|---|---|
| `POST /apply` `{"url": "..."}` | Start a run, returns `job_id` |
| `GET /status/{job_id}` | Step, status, answers |
| `POST /continue/{job_id}` | Fill the page the open browser is on now |
| `GET /applications` | All attempts |
| `GET /screenshots/{job_id}` | Filled form image |
| `GET` / `PUT /profile` | Read or replace `profile.json` |
| `POST /profile/resume?filename=cv.pdf` | Upload the resume; the body is the PDF |
| `GET /health` | Liveness check, no token needed |
| `GET /setup` | What is still missing from your setup |

## Test

Uses a temporary database and profile, a local mock site and a fake Groq server:

```bash
worker/.venv/bin/python -m pytest tests
```

## Known limits

Works with native inputs, open shadow DOM, iframes and `role="combobox"` dropdowns. Fully custom widgets (for example Workday's button dropdowns) are not detected; fill those in the browser. Each run starts signed out.
