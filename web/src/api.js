// Thin client for the FastAPI demo server (server/app.py).

const KEY = "brewbuddy.token";

export const token = {
  get: () => sessionStorage.getItem(KEY),
  set: (t) => sessionStorage.setItem(KEY, t),
  clear: () => sessionStorage.removeItem(KEY),
};

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function fail(res) {
  let detail = `Request failed (${res.status}).`;
  try {
    detail = (await res.json()).detail || detail;
  } catch {
    /* not JSON */
  }
  throw new ApiError(res.status, detail);
}

const headers = (t) => ({
  Authorization: `Bearer ${t ?? token.get()}`,
  "Content-Type": "application/json",
});

export async function login(t) {
  const res = await fetch("/api/login", { method: "POST", headers: headers(t) });
  if (!res.ok) await fail(res);
  return res.json();
}

export async function getStatus() {
  const res = await fetch("/api/status", { headers: headers() });
  if (!res.ok) await fail(res);
  return res.json();
}

// Streams NDJSON lines: {side, result} | {side, error} | {status}.
// switches: {baseline, mine, escalation} booleans (the server caps them).
export async function compare(prompt, switches, onLine) {
  const res = await fetch("/api/compare", {
    method: "POST",
    headers: headers(),
    body: JSON.stringify({ prompt, ...switches }),
  });
  if (!res.ok) await fail(res);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim();
      buf = buf.slice(nl + 1);
      if (line) onLine(JSON.parse(line));
    }
  }
}
