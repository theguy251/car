// Talks to the game server. Every failure becomes an Error with a .code the screens can explain.
const TIMEOUT = 12000;

// How far this device's clock is off, from the server's Date header. The countdown and the day number use it.
let offset = 0;
export const now = () => Date.now() + offset;

function fail(code, message, extra = {}) {
  return Object.assign(new Error(message || code), { code }, extra);
}

async function call(path, body) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), TIMEOUT);
  try {
    let res;
    try {
      res = await fetch(path, {
        method: body ? "POST" : "GET",
        headers: body ? { "Content-Type": "application/json" } : undefined,
        body: body ? JSON.stringify(body) : undefined,
        credentials: "same-origin",
        cache: "no-store",
        signal: ctl.signal,
      });
    } catch (err) {
      if (navigator.onLine === false) throw fail("offline");
      throw fail(err.name === "AbortError" ? "timeout" : "network");
    }
    const date = Date.parse(res.headers.get("Date"));
    if (Number.isFinite(date) && Math.abs(date - Date.now()) > 5000) offset = date - Date.now(); // whole seconds, so ignore small gaps
    else if (Number.isFinite(date)) offset = 0;
    let data = null;
    try { data = await res.json(); } catch { /* handled below */ }
    if (!res.ok) {
      const code = res.status === 429 ? "rate_limited" : (data && data.error) || `http_${res.status}`;
      throw fail(code, data && data.message, { status: res.status, retryAfter: Number(res.headers.get("Retry-After")) || 0 });
    }
    if (!data) throw fail("bad_reply");
    return data;
  } finally {
    clearTimeout(timer);
  }
}

export const startSession = (mode, fresh = false) => call("/api/session", { mode, fresh });
export const pick = (sessionId, pairId, choice, ms) => call("/api/pick", { sessionId, pairId, choice, ms });
export const guess = (sessionId, pairId, guess) => call("/api/guess", { sessionId, pairId, guess });
export const stats = () => call("/api/stats");
