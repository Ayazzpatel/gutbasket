import { useCallback, useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { ApiError, compare, getStatus, login, token } from "./api.js";
import { comparison, langLabel, modelLabel, num, per1000, routeSummary, rupees } from "./format.js";

const SAMPLES = [
  "How do I make cold brew at home?",
  "cold brew khulne ke baad kitne din chalega?",
  "Is it okay to drink coffee during pregnancy?",
  "This is ridiculous!!! I paid ₹540 and two bottles were leaking. Worst service ever.",
  "Do you have a store in Pune where I can buy directly?",
  "Is shipping free? And do you have cash on delivery?",
  "Who won the IPL?",
];

const SIDES = {
  baseline: {
    title: "Baseline",
    subtitle: "Kimi K3 · whole knowledge base in every prompt",
  },
  mine: {
    title: "Optimised",
    subtitle: "Router → template or GLM-4.7 Flash with top-5 KB → Kimi K3 only when needed",
    subtitleNoEscalation: "Router → template or GLM-4.7 Flash with top-5 KB (Kimi K3 escalation off)",
  },
};

export default function App() {
  const [status, setStatus] = useState(null);
  const [checking, setChecking] = useState(Boolean(token.get()));

  const logout = useCallback(() => {
    token.clear();
    setStatus(null);
  }, []);

  useEffect(() => {
    if (!token.get()) return;
    getStatus()
      .then(setStatus)
      .catch(() => token.clear())
      .finally(() => setChecking(false));
  }, []);

  if (checking) return <div className="center muted">Loading…</div>;
  if (!status) return <Login onLogin={setStatus} />;
  return <Demo status={status} setStatus={setStatus} logout={logout} />;
}

function Login({ onLogin }) {
  const [value, setValue] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const s = await login(value.trim());
      token.set(value.trim());
      onLogin(s);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="center">
      <form className="card login" onSubmit={submit}>
        <div className="brand">
          <span className="logo">☕</span>
          <div>
            <h1>Brew Buddy</h1>
            <p className="muted">Baseline vs optimised assistant</p>
          </div>
        </div>
        <label htmlFor="token">Access token</label>
        <input
          id="token"
          type="password"
          autoComplete="current-password"
          autoFocus
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        {error && <p className="error">{error}</p>}
        <button className="primary" disabled={busy || !value.trim()}>
          {busy ? "Checking…" : "Continue"}
        </button>
      </form>
    </div>
  );
}

// Model switches, remembered in this browser. Default: Kimi K3 off (cheapest).
const SWITCH_KEY = "brewbuddy.switches";
const DEFAULT_SWITCHES = { baseline: false, mine: true, escalation: false };

function useSwitches() {
  const [value, setValue] = useState(() => {
    try {
      return { ...DEFAULT_SWITCHES, ...JSON.parse(localStorage.getItem(SWITCH_KEY) || "{}") };
    } catch {
      return DEFAULT_SWITCHES;
    }
  });
  const set = (key, on) =>
    setValue((v) => {
      const next = { ...v, [key]: on };
      localStorage.setItem(SWITCH_KEY, JSON.stringify(next));
      return next;
    });
  return [value, set];
}

function Demo({ status, setStatus, logout }) {
  const [switches, setSwitch] = useSwitches();
  const [runs, setRuns] = useState([]);
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const nextId = useRef(1);

  // Keep "prompts left" fresh as the one-minute window slides.
  useEffect(() => {
    const t = setInterval(() => getStatus().then(setStatus).catch(() => {}), 10000);
    return () => clearInterval(t);
  }, [setStatus]);

  const update = (id, side, value) =>
    setRuns((rs) => rs.map((r) => (r.id === id ? { ...r, [side]: value } : r)));

  async function submit(text) {
    const q = (text ?? prompt).trim();
    if (!q || busy) return;
    setBusy(true);
    setError("");
    const id = nextId.current++;
    // Remember which versions this run used, so history renders the same later.
    const run = { id, prompt: q, sides: active.sides, escalation: active.escalation };
    active.sides.forEach((s) => (run[s] = { loading: true }));
    setRuns((rs) => [run, ...rs]);
    try {
      const body = {
        baseline: active.sides.includes("baseline"),
        mine: active.sides.includes("mine"),
        escalation: active.escalation,
      };
      await compare(q, body, (line) => {
        if (line.status) setStatus(line.status);
        else update(id, line.side, line.error ? { error: line.error } : { result: line.result });
      });
      setPrompt("");
    } catch (err) {
      setRuns((rs) => rs.filter((r) => r.id !== id));
      if (err instanceof ApiError && err.status === 401) return logout();
      setError(err.message);
      getStatus().then(setStatus).catch(() => {});
    } finally {
      setBusy(false);
    }
  }

  // What the server allows (env caps) combined with the switches.
  const allowBaseline = (status.sides || ["baseline", "mine"]).includes("baseline");
  const allowEscalation = status.escalation !== false;
  const active = {
    sides: [allowBaseline && switches.baseline && "baseline", switches.mine && "mine"].filter(Boolean),
    escalation: allowEscalation && switches.mine && switches.escalation,
  };
  const noneSelected = active.sides.length === 0;

  const over = prompt.length > status.max_chars;
  const blocked = status.prompts_left <= 0 || status.spent_inr >= status.budget_inr;

  return (
    <div className="page">
      <header className="topbar">
        <div className="brand">
          <span className="logo">☕</span>
          <div>
            <h1>Brew Buddy</h1>
            <p className="muted">
              Same question, two assistants: cost, speed and answer side by side
            </p>
          </div>
        </div>
        <div className="meters">
          <Meter label="Spent today" value={`${rupees(status.spent_inr)} / ₹${status.budget_inr}`} />
          <Meter label="Prompts left this minute" value={`${status.prompts_left} / ${status.prompts_per_min}`} />
          <button className="ghost" onClick={logout}>
            Sign out
          </button>
        </div>
      </header>

      <section className="card composer">
        <textarea
          placeholder="Ask anything a Daily Brew customer might ask…"
          value={prompt}
          rows={3}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
          }}
        />
        <div className="switches" role="group" aria-label="Models">
          <Switch
            label="Baseline"
            detail="Kimi K3"
            on={allowBaseline && switches.baseline}
            disabled={!allowBaseline || busy}
            title={allowBaseline ? "Run the baseline: Kimi K3 with the whole knowledge base" : "Switched off on the server"}
            onChange={(on) => setSwitch("baseline", on)}
          />
          <Switch
            label="Optimised"
            detail="GLM-4.7 Flash"
            on={switches.mine}
            disabled={busy}
            title="Run the optimised pipeline: templates or GLM-4.7 Flash with the top-5 KB entries"
            onChange={(on) => setSwitch("mine", on)}
          />
          <Switch
            label="Escalate to Kimi K3"
            detail="upset customer or weak KB match"
            on={active.escalation}
            disabled={!allowEscalation || !switches.mine || busy}
            title={
              !allowEscalation
                ? "Switched off on the server"
                : "Let the optimised pipeline hand hard questions to Kimi K3"
            }
            onChange={(on) => setSwitch("escalation", on)}
          />
        </div>
        <div className="composer-row">
          <div className="samples">
            {SAMPLES.map((s) => (
              <button key={s} className="chip" disabled={busy} onClick={() => setPrompt(s)} title={s}>
                {s.length > 42 ? `${s.slice(0, 40)}…` : s}
              </button>
            ))}
          </div>
          <div className="send">
            <span className={over ? "count error" : "count muted"}>
              {prompt.length} / {status.max_chars}
            </span>
            <button
              className="primary"
              disabled={busy || !prompt.trim() || over || blocked || noneSelected}
              onClick={() => submit()}
            >
              {busy ? "Running…" : active.sides.length > 1 ? "Compare" : "Ask"}
            </button>
          </div>
        </div>
        {error && <p className="error">{error}</p>}
        {!error && noneSelected && <p className="muted small">Turn on at least one version.</p>}
        {!error && blocked && (
          <p className="muted small">
            {status.prompts_left <= 0
              ? "Rate limit reached. A new prompt becomes available within a minute."
              : "Today's demo budget is used up."}
          </p>
        )}
      </section>

      {runs.length > 0 && <Totals runs={runs} />}

      {runs.length === 0 && (
        <p className="empty muted">Pick a sample question or type your own. Ctrl + Enter sends it.</p>
      )}

      {runs.map((r) => (
        <Run key={r.id} run={r} />
      ))}

      <footer className="muted small">
        Costs are computed from the provider's own token counts at Amazon Bedrock on-demand prices. Limits: {status.prompts_per_min}{" "}
        prompts a minute, ₹{status.budget_inr} a day, {status.max_chars} characters a prompt.
      </footer>
    </div>
  );
}

function Meter({ label, value }) {
  return (
    <div className="meter">
      <span className="muted small">{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function Totals({ runs }) {
  const sum = (side) => runs.reduce((a, r) => a + (r[side]?.result?.cost_inr || 0), 0);
  const b = sum("baseline");
  const m = sum("mine");
  const withBaseline = runs.some((r) => r.sides.includes("baseline"));
  const done = runs.filter((r) => r.sides.every((s) => r[s].result || r[s].error)).length;
  return (
    <div className="totals">
      <span>
        This session ({done} {done === 1 ? "question" : "questions"}):{" "}
        {withBaseline && (
          <>
            baseline <strong>{rupees(b)}</strong> ·{" "}
          </>
        )}
        optimised <strong>{rupees(m)}</strong>
      </span>
      {withBaseline && b > 0 && <span className="good">{Math.round((1 - m / b) * 100)}% less</span>}
    </div>
  );
}

function Run({ run }) {
  const summary = comparison(run.baseline?.result, run.mine?.result);
  return (
    <section className="run">
      <div className="question">
        <span className="muted small">Question</span>
        <p>{run.prompt}</p>
      </div>
      <div className={run.sides.length > 1 ? "pair" : "pair single"}>
        {run.sides.map((s) => (
          <Answer key={s} side={s} state={run[s]} escalation={run.escalation} />
        ))}
      </div>
      {summary && <p className="summary">Optimised: {summary}</p>}
    </section>
  );
}

function Answer({ side, state, escalation }) {
  const { title } = SIDES[side];
  const subtitle = !escalation && SIDES[side].subtitleNoEscalation ? SIDES[side].subtitleNoEscalation : SIDES[side].subtitle;
  const r = state.result;
  return (
    <article className={`card answer ${side}`}>
      <header>
        <h2>{title}</h2>
        <p className="muted small">{subtitle}</p>
      </header>

      <div className="body">
        {state.loading && (
          <div className="loading">
            <span className="spinner" /> <span className="muted">Waiting for the answer…</span>
          </div>
        )}
        {state.error && <p className="error">{state.error}</p>}
        {r && (
          <div className="markdown">
            <Markdown>{r.answer}</Markdown>
          </div>
        )}
      </div>

      {r && side === "mine" && <Trace r={r} />}

      {r && (
        <dl className="metrics">
          <Metric label="Model" value={modelLabel(r.model)} />
          <Metric
            label="Tokens in / out"
            value={`${num(r.input_tokens)} / ${num(r.output_tokens)}`}
            hint={r.cache_read_tokens ? `${num(r.cache_read_tokens)} input tokens read from the provider cache` : null}
          />
          <Metric label="Cost" value={rupees(r.cost_inr)} hint={`${per1000(r.cost_inr)} per 1,000 such questions`} />
          <Metric label="Latency" value={`${r.latency_s.toFixed(2)} s`} />
        </dl>
      )}
    </article>
  );
}

function Trace({ r }) {
  return (
    <div className="trace">
      <span className={`tag ${r.model === "template" ? "tag-free" : r.escalated ? "tag-warn" : ""}`}>
        {routeSummary(r)}
      </span>
      <span className="tag">{langLabel(r.lang)}</span>
      {r.angry && <span className="tag tag-warn">Upset tone detected</span>}
      {r.model !== "template" && r.kb?.length > 0 && (
        <span className="tag" title={r.kb.map((k) => `${k.id} (${k.topic})`).join(", ")}>
          KB used: {[...new Set(r.kb.map((k) => k.topic))].join(", ")}
        </span>
      )}
    </div>
  );
}

function Metric({ label, value, hint }) {
  return (
    <div title={hint || undefined}>
      <dt>{label}</dt>
      <dd>
        {value}
        {hint && <span className="hint">{hint}</span>}
      </dd>
    </div>
  );
}

function Switch({ label, detail, on, disabled, title, onChange }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      className={`switch ${on ? "on" : ""}`}
      disabled={disabled}
      title={title}
      onClick={() => onChange(!on)}
    >
      <span className="track" aria-hidden="true">
        <span className="thumb" />
      </span>
      <span className="switch-label">
        {label} <span className="muted">· {detail}</span>
      </span>
    </button>
  );
}
