| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (/15) |
|---|---|---|---|---|---|
| Baseline | 1,194 | 315 | 533.8 | 2.04 |(15/15) |
| Mine | 244 | 58 | 92.0 | 1.07 |(14/15) |

Cost formula: (uncached input × input price + cache read × cache-read price + cache write × cache-write price + output × output price) / 1,000,000 × 95.0 ₹/USD (rate date 2026-12-12); per 1,000 = mean cost per question × 1000, template answers count as ₹0. Prices: config/models.yaml (2026-12-12).
