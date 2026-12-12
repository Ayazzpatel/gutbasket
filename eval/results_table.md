| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (/15) |
|---|---|---|---|---|---|
| Baseline (Kimi K3, whole KB) | 1,194 | 315 | 533.8 | 2.04 | not scored (0/15) |
| + Small model (GLM Flash, whole KB) | 1,131 | 51 | 9.5 | 1.24 | not scored (0/15) |
| + Router, templates, top-5 KB, short answers | 233 | 21 | 2.3 | 0.80 | not scored (0/15) |
| + Escalation to Kimi K3 (final) | 244 | 58 | 92.0 | 1.07 | not scored (0/15) |

Cost formula: (uncached input × input price + cache read × cache-read price + cache write × cache-write price + output × output price) / 1,000,000 × 95.0 ₹/USD (rate date 2026-12-12); per 1,000 = mean cost per question × 1000, template answers count as ₹0. Prices: config/models.yaml (2026-12-12).
