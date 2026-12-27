import { useEffect, useState } from "react";
import { api, request } from "./api.js";
import Badge from "./Badge.jsx";

const STEPS = ["Launching Browser", "Parsing Form", "Mapping with Groq", "Filling Fields", "Ready for Review"];
const SOURCE = { profile: "From profile", generated: "Drafted", resume: "Resume", existing: "Already on page", consent: "Consent" };

export default function Review({ job, onError }) {
  const running = job.status === "RUNNING";
  const missing = job.answers.filter((a) => !a.filled);
  const filled = job.answers.filter((a) => a.filled);

  const fillPage = () => api(`/continue/${job.id}`, { method: "POST" }).catch((e) => onError(e.message));

  return (
    <section className="card space-y-5" aria-label="Current application">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold">{job.role || "Opening job page"}</h2>
          <p className="text-stone-600">{job.company}</p>
          <a href={job.url} target="_blank" rel="noreferrer" className="break-all text-sm text-teal-800 underline">{job.url}</a>
        </div>
        <Badge status={job.status} />
      </div>

      <Steps job={job} />
      <div aria-live="polite">
        {job.message && <p className={job.status === "FAILED" ? "text-red-800" : "text-amber-900"}>{job.message}</p>}
      </div>

      {job.browser_open && !running && (
        <div className="flex flex-wrap items-center gap-4 rounded-md bg-teal-50 p-4">
          <p className="min-w-60 flex-1">
            Check the form in the browser window, then submit it there yourself. If it has another step, click its Next button and fill that page too.
          </p>
          <button className="btn" onClick={fillPage}>Fill current page</button>
        </div>
      )}

      {job.answers.length > 0 && (
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-6">
            <Answers title="Left for you" items={missing} />
            <Answers title="Filled" items={filled} />
          </div>
          {job.has_screenshot && <Screenshot job={job} />}
        </div>
      )}
      {!job.answers.length && job.has_screenshot && <Screenshot job={job} />}

      {job.job_description && (
        <details>
          <summary className="cursor-pointer font-medium">Job description</summary>
          <p className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap text-sm text-stone-700">{job.job_description}</p>
        </details>
      )}
    </section>
  );
}

function Steps({ job }) {
  const at = STEPS.indexOf(job.step);
  const finished = job.step === "Ready for Review" && job.status !== "RUNNING";
  return (
    <>
      <ol className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
        {STEPS.map((step, i) => {
          const done = i < at || finished;
          const now = i === at && !finished;
          return (
            <li key={step} aria-current={now ? "step" : undefined}
              className={`flex items-center gap-2 ${now ? "font-semibold" : done ? "" : "text-stone-500"}`}>
              <span aria-hidden className={`size-2.5 rounded-full ${done ? "bg-teal-700" : now ? (job.status === "FAILED" ? "bg-red-600" : "bg-amber-500 motion-safe:animate-pulse") : "bg-stone-300"}`} />
              {step}
            </li>
          );
        })}
      </ol>
      {at < 0 && <p className="font-semibold">{job.step}</p>}
    </>
  );
}

function Answers({ title, items }) {
  if (!items.length) return null;
  return (
    <div>
      <h3 className="mb-2 font-semibold">{title} ({items.length})</h3>
      <dl className="divide-y divide-stone-200 border-y border-stone-200">
        {items.map((a) => (
          <div key={a.id} className="py-3">
            <dt className="flex justify-between gap-3 text-sm text-stone-600">
              <span className="min-w-0 break-words">{a.label || "(no label)"}{a.required && !/\*\s*$/.test(a.label) && " *"}</span>
              {a.filled && <span className={`shrink-0 ${a.source === "generated" ? "font-medium text-teal-800" : ""}`}>{SOURCE[a.source]}</span>}
            </dt>
            <dd>
              {a.values.length > 0 && <p className="whitespace-pre-wrap break-words">{a.values.join(", ")}</p>}
              {a.note && <p className="text-amber-900">{a.note}</p>}
              {a.source === "generated" && <Copy text={a.values.join("\n")} />}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function Copy({ text }) {
  const [copied, setCopied] = useState(false);
  return (
    <button onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))} className="mt-1 text-sm text-teal-800 underline">
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

function Screenshot({ job }) {
  const [src, setSrc] = useState(null);
  // Fetched rather than linked, because an <img> cannot send the access token.
  useEffect(() => {
    let url, stopped = false;
    request(`/screenshots/${job.id}`).then((r) => r.blob()).then((blob) => {
      if (!stopped) setSrc(url = URL.createObjectURL(blob));
    }, () => {});
    return () => { stopped = true; URL.revokeObjectURL(url); };
  }, [job.id, job.updated_at]);
  if (!src) return null;
  return (
    <a href={src} target="_blank" rel="noreferrer" className="block max-h-[48rem] self-start overflow-auto rounded-md border border-stone-300">
      <img src={src} alt="The filled application form" className="w-full" />
    </a>
  );
}
