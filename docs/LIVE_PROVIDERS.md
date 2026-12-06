# Live providers — SIE and DeepSeek evidence

This document records what was actually served by the live Superlinked SIE
account and what was not. It is evidence, not a plan. Raw transcripts live in
the git-ignored `artifacts/` directory; the numbers below are copied from those
run reports and the 2026-12-02 live test report.

## Configuration

One SIE key serves both the SIE model endpoints and the OpenAI-compatible chat
gateway. The frontier model is DeepSeek running through SIE.

| Setting | Value |
|---|---|
| `SIE_BASE_URL` | `https://api.superlinked.com` |
| `SIE_MODEL_CLASSIFIER` | `fastino/GLiNER2.5-Decide` |
| `SIE_MODEL_EXTRACTOR` | `gliner2-large-v1` → resolved to `fastino/gliner2-large-v1` |
| `SIE_MODEL_EMBEDDING` | `Qwen/Qwen3-Embedding-4B` |
| `SIE_MODEL_RERANKER` | `Qwen/Qwen3-Reranker-4B` |
| `SIE_MODEL_REDACTOR` | `pii-redact` (configured, **not wired**) |
| `FRONTIER_PROVIDER` | `openai` |
| `FRONTIER_BASE_URL` | `https://api.superlinked.com/v1` |
| `FRONTIER_MODEL` | `deepseek-ai/DeepSeek-V4.1-Flash-1017` |
| `FRONTIER_MAX_TOKENS` | `16384` |
| `WARPTRACE_TOOLS` | `live` |

The `FRONTIER_MAX_TOKENS` cap exists because the gateway defaulted to 1024
completion tokens and truncated every structured JSON turn on the first live
run. After the cap was set, 57/57 chat calls across runs 02–05 finished with
`stop` or `tool_calls`; none hit `length`.

## Model boundaries

| Boundary | Model | Call | Evidence |
|---|---|---|---|
| Classification | `fastino/GLiNER2.5-Decide` | `SIE.extract` with `classification_request` | `THROUGHPUT_REGRESSION` at 0.9107 (2026-12-02); 0.95 on the 2026-12-06 adaptive run |
| Extraction | `fastino/gliner2-large-v1` | `SIE.extract` with `extraction_request` / `group_extraction_request` | 12 entities in-run, 16 in preflight (2026-12-02); `symptoms: bottleneck` (2026-12-06) |
| Embeddings | `Qwen/Qwen3-Embedding-4B` | `SIE.encode` | 2560-dimensional dense vectors; cosine retrieval over the history corpus |
| Reranking | `Qwen/Qwen3-Reranker-4B` | `SIE.score` | Preflight scores `d1=0.3610`, `d2=0.00686`, `d3=0.00301` |
| Chat / LLM | `deepseek-ai/DeepSeek-V4.1-Flash-1017` | OpenAI-compatible `POST /v1/chat/completions` | 73 chat calls across the 2026-12-02 runs; tool calling, JSON turns, reasoning tokens |
| Redaction | **local regex**, not SIE | `LiveSIE.redact()` → `redact_text` | The incident text contained no PII, so the live run reported `redacted 0 span(s)`. `superlinked/pii-redact` is configured but its request/response contract was not verified, so the adapter is not wired. |

## 2026-12-02 run matrix

Five full live runs (SIE + LLM + tools live) plus one model-boundary preflight.
Total charged across the five runs: 25,841 credits (the report's settled-spend
figure, including balance deltas, is 25,853 credits — about $0.2585 at
100,000 credits/$1).

| Run | Trigger | Wall | LLM calls | Input tok | Output tok | Credits | Evidence | Verification |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `WT-SIE-01` | CLI, before cap fix | 79.1 s | 16 | 31,905 | 14,238 | 2,672 | 14 | none — `UNRESOLVED` (JSON truncated) |
| `WT-SIE-02` | CLI, after cap fix | 147.8 s | 14 | 63,242 | 35,935 | 6,214 | 19 | **PASS** (4/4 gates) |
| `WT-SIE-03` | HTTP API + real approval endpoint | 107.4 s | 14 | 61,259 | 25,293 | 4,881 | 19 | **PASS** (4/4 gates) |
| `WT-SIE-04` | CLI + MCP server | 159.3 s | 14 | 64,452 | 37,792 | 6,474 | 15 | skipped — malformed hunk count |
| `WT-SIE-05` | CLI, after citation fix | 126.9 s | 15 | 64,529 | 30,475 | 5,600 | 14 | skipped — malformed hunk count |

Reasoning tokens were 79,888 of 143,733 output tokens (55.6%); no reasoning
parameter was set, so the model returned reasoning tokens by default.

Two real defects surfaced and were fixed, both with regression tests:

1. **Explicit completion cap.** The gateway's 1024-token default truncated
   structured JSON. Fixed with `FRONTIER_MAX_TOKENS`.
2. **Evidence-citation normalisation.** The consensus model copied rendered
   catalogue lines (`name | weight 3 | ...`) instead of bare observation names,
   so the ledger resolved zero citations. `EvidenceLedger.resolve` now takes the
   text before the first `|`, ignores a leading `- `, and de-duplicates.

Runs 04 and 05 were stopped by `git apply` because the model wrote a wrong hunk
line count (`@@ -1,9` for an 8-line file). `git apply --check --recount` passes
those patches, proving the only defect was the header count. The failure was
contained; no patch reached the demo tree.

## 2026-12-06 adaptive-pipeline verification

A full live run on a novel incident (`THROUGHPUT_REGRESSION`, SIE confidence
0.95) exercised the adaptive pipeline: `plan_gate` → route → six diagnostics →
debate → `delegate_specialists` → `replan_check` → `recommend` → patch → apply →
multi-seed verify. Layer modes were `{run_mode: live, sie: live, llm: live,
tools: live}`; 20 evidence items; consensus `QUALIFIED_CONSENSUS`.

The deterministic verifier behaved as designed on a host without a usable
throughput measurement: build, correctness, and quality passed live, the
performance gate reported `unavailable`, and the run was `REJECT` — not a
fabricated `PASS`. A separate run on the demo repository with a real CPU
training command produced all four gates live and a `PASS` (see `README.md`).

## How to check the account

```powershell
Invoke-RestMethod -Uri https://api.superlinked.com/v1/health -Headers @{ Authorization = "Bearer $env:SIE_API_KEY" }
Invoke-RestMethod -Uri https://api.superlinked.com/v1/usage  -Headers @{ Authorization = "Bearer $env:SIE_API_KEY" }
```

## Scope note

The *pipeline* is live. The *workload* is WarpTrace's documented synthetic demo
repository (`fixtures/repo`), whose `train.py` is a deterministic CPU-only
stand-in. The tools really execute it, the benchmarks are real subprocess runs,
and the SIE reasoning is real, but this is not a discovery test against an
unknown production training job.
