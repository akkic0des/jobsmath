const BASE = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export const setToken = (token) => localStorage.setItem("access_token", token);

export async function request(path, options = {}) {
  const token = localStorage.getItem("access_token");
  let res;
  try {
    res = await fetch(BASE + path, {
      ...options,
      headers: { "Content-Type": "application/json", ...(token && { Authorization: `Bearer ${token}` }), ...options.headers },
    });
  } catch {
    throw new Error(`Cannot reach the worker at ${BASE}. Check that it is running and that ALLOWED_ORIGINS includes ${location.origin}.`);
  }
  if (res.ok) return res;
  const detail = (await res.json().catch(() => null))?.detail;
  const message = Array.isArray(detail) ? detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join("; ") : detail;
  throw Object.assign(new Error(message || `The worker returned error ${res.status}`), { status: res.status });
}

export const api = async (path, options) => (await request(path, options)).json();
