// Display helpers: labels for models and routes, rupees, ratios.

export const MODEL_LABEL = {
  "kimi-k3": "Kimi K3",
  "glm-4.7-flash": "GLM-4.7 Flash",
  template: "Template (no LLM)",
  fake: "Fake model",
};

const ROUTE_LABEL = {
  medical: "Medical safety reply",
  order_no_id: "Order question, asks for the ID",
  order_with_id: "Order ID detected",
  decline: "Off-topic, polite decline",
  greeting: "Greeting",
  thanks: "Thanks",
  handoff: "Handoff to a human",
  empty: "Empty message",
};

const ESCALATION_LABEL = {
  angry: "upset customer",
  weak_kb_match: "weak knowledge-base match",
};

const LANG_LABEL = { en: "English", hinglish: "Hinglish", hi: "Hindi", ar: "Arabic", ta: "Tamil" };

export const modelLabel = (m) => MODEL_LABEL[m] || m;
export const langLabel = (l) => LANG_LABEL[l] || l;

// One short line saying how the optimised pipeline answered.
export function routeSummary(r) {
  if (r.model === "template") return `Template · ${ROUTE_LABEL[r.route] || r.route}`;
  if (r.escalated) return `Escalated to ${modelLabel(r.model)} · ${ESCALATION_LABEL[r.escalated] || r.escalated}`;
  return r.kb?.length ? `${modelLabel(r.model)} · top-${r.kb.length} KB entries` : modelLabel(r.model);
}

export function rupees(x) {
  if (x == null) return "–";
  if (x === 0) return "₹0";
  if (x < 0.01) return `₹${x.toFixed(4)}`;
  return `₹${x.toFixed(2)}`;
}

export const per1000 = (x) => (x == null ? "–" : `₹${(x * 1000).toFixed(x * 1000 < 10 ? 2 : 0)}`);

export const num = (n) => (n == null ? "–" : n.toLocaleString("en-IN"));

// "94% cheaper · 2.1× faster" (or slower / costlier, stated plainly).
export function comparison(base, mine) {
  if (!base || !mine) return null;
  const parts = [];
  if (base.cost_inr > 0) {
    const saved = 1 - mine.cost_inr / base.cost_inr;
    parts.push(saved >= 0 ? `${Math.round(saved * 100)}% cheaper` : `${Math.round(-saved * 100)}% costlier`);
  }
  if (base.latency_s > 0 && mine.latency_s > 0) {
    const ratio = base.latency_s / mine.latency_s;
    parts.push(ratio >= 1 ? `${ratio.toFixed(1)}× faster` : `${(1 / ratio).toFixed(1)}× slower`);
  }
  return parts.join(" · ");
}
