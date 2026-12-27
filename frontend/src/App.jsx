import { useCallback, useEffect, useState } from "react";
import { api, setToken } from "./api.js";
import Profile from "./Profile.jsx";
import Review from "./Review.jsx";
import Tracker from "./Tracker.jsx";

const TABS = ["Apply", "Profile"];

export default function App() {
  const [tab, setTab] = useState("Apply");
  const [url, setUrl] = useState("");
  const [jobId, setJobId] = useState(null);
  const [job, setJob] = useState(null);
  const [rows, setRows] = useState([]);
  const [setup, setSetup] = useState(null);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const [locked, setLocked] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const [apps, info] = await Promise.all([api("/applications"), api("/setup")]);
      setRows(apps);
      setSetup(info);
      setLocked(false);
      setError("");
    } catch (e) {
      setLocked(e.status === 401);
      setError(e.message);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh, tab, job?.status]);

  // Poll while the run is going, or while its browser is open and the user may move to the next step.
  useEffect(() => {
    if (!jobId) return;
    let timer, stopped = false;
    const poll = async () => {
      let again = true;
      try {
        const next = await api(`/status/${jobId}`);
        if (stopped) return;
        setJob(next);
        setError("");
        again = next.status === "RUNNING" || next.browser_open;
      } catch (e) {
        if (stopped) return;
        setError(e.message);
      }
      if (again) timer = setTimeout(poll, 1000);
    };
    poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [jobId]);

  const start = async (e) => {
    e.preventDefault();
    setStarting(true);
    try {
      const { job_id } = await api("/apply", { method: "POST", body: JSON.stringify({ url: url.trim() }) });
      setJob(null);
      setJobId(job_id);
      setUrl("");
      setError("");
    } catch (err) {
      setError(err.message);
    }
    setStarting(false);
  };

  const open = (id) => {
    if (id !== jobId) setJob(null);
    setJobId(id);
    scrollTo({ top: 0 });
  };

  return (
    <div className="mx-auto max-w-6xl px-4 pb-16">
      <header className="flex flex-wrap items-center justify-between gap-3 py-5">
        <h1 className="text-xl font-semibold">AutoApply Copilot</h1>
        <nav className="flex gap-1">
          {TABS.map((t) => (
            <button key={t} onClick={() => setTab(t)} aria-current={tab === t ? "page" : undefined}
              className={`rounded-md px-3 py-1.5 font-medium ${tab === t ? "bg-stone-200" : "text-stone-600 hover:bg-stone-100"}`}>
              {t}
            </button>
          ))}
        </nav>
      </header>

      {error && <p role="alert" className="mb-4 rounded-md bg-red-100 px-4 py-3 text-red-900">{error}</p>}

      {!setup && !error && <p className="mb-4 text-stone-600">Connecting to the worker. Free hosting can take a minute to wake up.</p>}

      {locked ? <Unlock onSubmit={refresh} /> : tab === "Profile" ? <Profile /> : (
        <main className="space-y-6">
          <form onSubmit={start} className="card">
            <label htmlFor="url" className="mb-2 block font-medium">Job application URL</label>
            <div className="flex flex-col gap-3 sm:flex-row">
              <input id="url" type="url" required value={url} onChange={(e) => setUrl(e.target.value)}
                placeholder="https://jobs.example.com/backend-developer" className="field" />
              <button className="btn shrink-0" disabled={starting || job?.status === "RUNNING"}>Start Auto-Fill</button>
            </div>
            {setup && <Setup {...setup} onProfile={() => setTab("Profile")} />}
          </form>
          {job && <Review key={job.id} job={job} onError={setError} />}
          <Tracker rows={rows} current={jobId} onOpen={open} />
        </main>
      )}
    </div>
  );
}

function Unlock({ onSubmit }) {
  const save = (e) => {
    e.preventDefault();
    setToken(new FormData(e.target).get("token").trim());
    onSubmit();
  };
  return (
    <form onSubmit={save} className="card">
      <label htmlFor="token" className="mb-2 block font-medium">Access token</label>
      <p className="mb-3 text-stone-600">The ACCESS_TOKEN value from your worker's environment settings. It is remembered in this browser.</p>
      <div className="flex flex-col gap-3 sm:flex-row">
        <input id="token" name="token" type="password" required autoComplete="current-password" className="field" />
        <button className="btn shrink-0">Unlock</button>
      </div>
    </form>
  );
}

function Setup({ headless, groq, resume_found, missing, onProfile }) {
  const notes = [
    missing.length > 0 && `Your profile has no ${missing.join(", ")}, so those fields will be left empty.`,
    !resume_found && "Resume PDF not found at the path in your profile.",
    !groq && "GROQ_API_KEY is not set: using simple rules and template answers.",
    headless && "Headless mode: forms are filled and photographed, then closed. Set HEADLESS=false to review and submit in a real browser.",
  ].filter(Boolean);
  if (!notes.length) return null;
  return (
    <div className="mt-4 text-sm text-amber-900">
      <ul className="list-disc space-y-1 pl-5">{notes.map((n) => <li key={n}>{n}</li>)}</ul>
      {(missing.length > 0 || !resume_found) && (
        <button type="button" onClick={onProfile} className="mt-2 font-medium underline">Edit profile</button>
      )}
    </div>
  );
}
