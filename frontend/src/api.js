export async function api(path, options) {
  const res = await fetch(`/api${path}`, options && { headers: { "Content-Type": "application/json" }, ...options });
  const body = await res.json().catch(() => null);
  if (res.ok) return body;
  const detail = body?.detail;
  if (Array.isArray(detail)) throw new Error(detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join("; "));
  throw new Error(detail || "Cannot reach the worker. Is it running on port 8000?");
}
