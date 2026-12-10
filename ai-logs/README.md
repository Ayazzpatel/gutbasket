# AI logs

Transcripts of the Claude Code sessions used to build this project, exported from the
local session files (`~/.claude/projects/<project>/<session>.jsonl`) to Markdown.

| File | What |
|---|---|
| `01-main-session.md` | The whole Part B build: design discussion, KB and eval set, normaliser, fast path, embedder/retriever, router, templates, LLM adapter, baseline, pipeline, `run_eval.py`, demo UI, Docker, README. Includes the two context-compaction summaries. |
| `02-normalise-question.md` | A short side session: a question about `normalise.py`. |
| `03-subagent-bedrock-free-tier.md` | A sub-agent the main session started to read the AWS free-tier and Bedrock pricing pages. |

**What was changed in the export:**
- Kept in full: user prompts and assistant replies.
- Shortened: tool calls and tool results, cut to about 1,500 characters each.
- Left out: internal reasoning blocks.
- Redacted: the Bedrock API key, the demo token, the user's email and account IDs. A secret scan of the output found none of them.

The export script is `scripts/export_ai_logs.py`.
