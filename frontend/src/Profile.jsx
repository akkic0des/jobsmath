import { useEffect, useState } from "react";
import { api } from "./api.js";

const title = (key) => key.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

// Text values get an input; lists are edited as JSON.
export default function Profile() {
  const [profile, setProfile] = useState(null);
  const [lists, setLists] = useState({});
  const [note, setNote] = useState(null);

  const show = (p) => {
    setProfile(p);
    setLists(Object.fromEntries(Object.entries(p).filter(([, v]) => typeof v !== "string").map(([k, v]) => [k, JSON.stringify(v, null, 2)])));
  };
  useEffect(() => { api("/profile").then(show, (e) => setNote({ error: e.message })); }, []);

  const save = async (e) => {
    e.preventDefault();
    const next = { ...profile };
    for (const [key, text] of Object.entries(lists)) {
      try {
        next[key] = JSON.parse(text);
      } catch (err) {
        return setNote({ error: `${title(key)} is not valid JSON: ${err.message}` });
      }
    }
    try {
      show(await api("/profile", { method: "PUT", body: JSON.stringify(next) }));
      setNote({ ok: "Profile saved" });
    } catch (err) {
      setNote({ error: err.message });
    }
  };

  const message = note && <p role="status" className={note.error ? "text-red-800" : "text-emerald-800"}>{note.error || note.ok}</p>;
  if (!profile) return message || <p>Loading profile…</p>;

  return (
    <form onSubmit={save} className="card space-y-5">
      <p className="text-stone-600">Saved to worker/profile.json. Anything left blank, or still starting with YOUR_, is never typed into a form.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        {Object.keys(profile).filter((k) => !(k in lists)).map((key) => (
          <label key={key} className="block">
            <span className="mb-1 block text-sm font-medium">{title(key)}</span>
            <input className="field" value={profile[key]} onChange={(e) => setProfile({ ...profile, [key]: e.target.value })} />
          </label>
        ))}
      </div>
      {Object.keys(lists).map((key) => (
        <label key={key} className="block">
          <span className="mb-1 block text-sm font-medium">{title(key)} (JSON)</span>
          <textarea className="field font-mono text-sm" spellCheck={false} rows={Math.min(14, lists[key].split("\n").length + 1)}
            value={lists[key]} onChange={(e) => setLists({ ...lists, [key]: e.target.value })} />
        </label>
      ))}
      <div className="flex items-center gap-4">
        <button className="btn">Save profile</button>
        {message}
      </div>
    </form>
  );
}
