import Badge from "./Badge.jsx";

export default function Tracker({ rows, current, onOpen }) {
  return (
    <section className="card">
      <h2 className="mb-3 text-lg font-semibold">Applications</h2>
      {!rows.length ? <p className="text-stone-600">Nothing yet. Paste a job URL above to start.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="border-b border-stone-300 text-sm text-stone-600">
              <tr>{["Role", "Company", "Status", "Date", "Link"].map((h) => <th key={h} className="py-2 pr-4 font-medium">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-stone-200">
              {rows.map((r) => (
                <tr key={r.id} className={r.id === current ? "bg-stone-50" : ""}>
                  <td className="py-2.5 pr-4">
                    <button onClick={() => onOpen(r.id)} className="text-left font-medium text-teal-800 underline">{r.role || "Untitled"}</button>
                  </td>
                  <td className="py-2.5 pr-4">{r.company || "Unknown"}</td>
                  <td className="py-2.5 pr-4"><Badge status={r.status} /></td>
                  <td className="whitespace-nowrap py-2.5 pr-4">
                    {new Date(r.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                  </td>
                  <td className="py-2.5"><a href={r.url} target="_blank" rel="noreferrer" className="text-teal-800 underline">{new URL(r.url).hostname}</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
