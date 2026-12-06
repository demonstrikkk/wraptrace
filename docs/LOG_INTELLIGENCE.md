# Log intelligence and historical retrieval

This document is the upgrade record for the log/history extension. It is written
against the existing pipeline, not as a replacement design: every change is
additive, and the original five diagnostics, debate structure, approval gate and
verification gates keep their contracts.

The checked diagram is [`graph.png`](graph.png), generated from
`scripts/draw_graph.py`; the source of truth for the topology remains
`app/graph/builder.py` and `app/nodes/debate/graph.py`.

## 1. Topology

```mermaid
flowchart TD
    START([START]) --> N01[N01 intake]
    N01 -->|valid| N02[N02 preprocess_logs]
    N01 -->|invalid| N19[N19 final_report]
    N02 --> N03[N03 extract_incident]
    N03 --> N04[N04 classify_incident]
    N04 --> N04b[N04b plan_gate]
    N04b -->|plan approved| N05[N05 route_incident]
    N04b -->|plan rejected| N19
    N05 -->|human review| N12b[N12b human_review]
    N05 -->|diagnostics| N06[N06 retrieve_history]
    N05 --> N07[N07 reproduce_incident]
    N05 --> N08[N08 gpu_diagnostics]
    N05 --> N09[N09 training_diagnostics]
    N05 --> N10[N10 source_inspection]
    N05 --> N10b[N10b analyze_logs]
    N06 --> N11[N11 investigation_debate]
    N07 --> N11
    N08 --> N11
    N09 --> N11
    N10 --> N11
    N10b --> N11
    N11 --> N11a[N11a delegate_specialists]
    N11a --> N11b[N11b replan_check]
    N11b -->|no replan| N12[N12 recommend]
    N11b -->|replan reason| N11c[N11c replan]
    N11c -->|revised plan| N12
    N11c -->|rejected| N19
    N12 -->|PROPOSE_PATCH| N13[N13 patch_proposal]
    N12 -->|no patch| N19
    N13 -->|diff| N14[N14 apply_patch]
    N13 -->|no diff| N19
    N14 -->|applied| N15[N15 verify]
    N14 -->|not applied| N19
    N15 -->|retry| N18[N18 retry_prepare]
    N15 -->|PASS / INCONCLUSIVE| N16[N16 approval_gate]
    N15 -->|budget exhausted| N19
    N16 -->|approved + PASS| N17[N17 promote_patch]
    N16 -->|rejected / inconclusive| N19
    N17 --> N19
    N18 --> N13
    N12b --> N19
    N19 --> END([END])
```

The sixth parallel diagnostic, `analyze_logs`, fans out with the other five and
joins once into `investigation_debate`. The adaptive pipeline inserts
`plan_gate` after classification and `delegate_specialists` / `replan_check` /
`replan` after the debate; the log intelligence branch itself remains additive.
Phase 2 also inserts the isolated apply, verification, approval, and promotion
stages in that order.

> **2026-12-06 note.** A fixture-mode SIE extraction miss is now returned as a
> `call_error` at the node boundary (`sie_extract_resilient`) instead of
> crashing the run (commit `588ce62`); the strict `FixtureSIE` still raises, so
> strictness tests are unchanged. The log branch now runs alongside the
> `plan_gate` and post-debate `delegate`/`replan` stages.

### Node inventory

| ID | Node | Role | Change |
|---|---|---|---|
| N01 | `intake` | validate request, repository and paths | unchanged (reads `log_dir`) |
| N02 | `preprocess_logs` | redact incident/log text | unchanged |
| N03 | `extract_incident` | SIE entity extraction | unchanged |
| N04 | `classify_incident` | SIE classification and routing request | unchanged |
| N04b | `plan_gate` | rule-based plan, optional live-LLM strategy, complex-plan approval | **new (adaptive)** |
| N05 | `route_incident` | deterministic branch selection | sixth branch added |
| N06 | `retrieve_history` | historical incident retrieval | persistent index + legacy fallback |
| N07 | `reproduce_incident` | reproduce current metrics | unchanged outputs, wider metric use |
| N08 | `gpu_diagnostics` | GPU/tool evidence | prompt context extended |
| N09 | `training_diagnostics` | training/config evidence | prompt context extended |
| N10 | `source_inspection` | repository/code evidence | prompt context extended |
| N10b | `analyze_logs` | fetch, segment, group, classify, index-match logs | **new** |
| N11 | `investigation_debate` | three specialists, critique/response, consensus, experiment, Toolforge | enrichment only |
| N11a | `delegate_specialists` | bounded depth-1 sub-agents (one depth-2 specialist) | **new (adaptive)** |
| N11b | `replan_check` | set a replan reason when the debate left the plan in doubt | **new (adaptive)** |
| N11c | `replan` | revise the plan and re-gate added/changed complex steps | **new (adaptive)** |
| N12 | `recommend` | repair decision and rationale | unchanged |
| N12b | `human_review` | routed human hand-off | unchanged |
| N13 | `patch_proposal` | existing-file patch authoring | durable `CANDIDATE_CREATED` lifecycle + repo snapshot |
| N14 | `apply_patch` | isolated worktree application | strict check + one recount repair |
| N15 | `verify` | four deterministic gates | multi-seed, warm-up and repeated trials |
| N16 | `approval_gate` | human approval after verification | candidate identity, verification summary, promotable flag |
| N17 | `promote_patch` | revalidate and promote to the original repo | **new** backup, hash confirmation, rollback |
| N18 | `retry_prepare` | bounded repair context | unchanged category logic |
| N19 | `final_report` | JSON and Markdown report | log/history sections, lifecycle/promotion, memory write-back |

### Debate subgraph (N11)

Unchanged in shape: three specialists (`gpu_specialist`, `ml_specialist`,
`code_specialist`) in round 1, cross-agent critique in round 2, responses aimed
at each specialist's own hypotheses, aggregation with dissent preserved,
consensus support floor, at most one discriminating experiment, and the optional
Toolforge subgraph. The specialists receive additional evidence blocks; their
roles, tools, turn order and exit rules are unchanged.

## 2. State schema changes

All fields are additions to `WarpTraceState` in `app/graph/state.py`. No existing
field was removed or renamed.

| Field | Type | Producer | Consumers |
|---|---|---|---|
| `log_dir` | `str \| None` | API/CLI request | `analyze_logs` |
| `historical_log_dir` | `str \| None` | request/settings | `analyze_logs` |
| `current_run_log_files` | `list[dict]` | `analyze_logs` | prompts, report |
| `historical_run_log_files` | `list[dict]` | `analyze_logs` | prompts, report |
| `log_bursts` | `list[dict]` | `analyze_logs` | prompts, report |
| `burst_metadata` | `dict` | `analyze_logs` | prompts, report |
| `log_fetch_errors` | `Annotated[list, append]` | `analyze_logs` | report |
| `log_groups` | `list[dict]` | `analyze_logs` | specialists, history enrichment, patch prompt, report |
| `group_statistics` | `dict` | `analyze_logs` | specialists, report |
| `novel_log_groups` | `list[dict]` | `analyze_logs` | specialists, report |
| `recurring_log_groups` | `list[dict]` | `analyze_logs` | specialists, report |
| `group_template_hashes` | `list[str]` | `analyze_logs` | historical comparison |
| `log_group_extractions` | `list[dict]` | `analyze_logs` | prompts, report |
| `log_artifacts` | `dict` | `analyze_logs` | report/API |
| `historical_run_matches` | `list[dict]` | `retrieve_history` and debate entry | report |
| `historical_log_groups` | `Annotated[list, merge_by_incident]` | `analyze_logs` and debate entry | report |
| `historical_metric_comparison` | `dict` | debate entry | specialists, report |
| `historical_verified_fixes` | `list[dict]` | retrieval/enrichment | patch prompt, report |
| `historical_retrieval_scores` | `dict` | retrieval/enrichment | report |
| `patch_validation` | `dict` | `apply_patch` | report, retry context |

Two reducers deserve their own note:

- `merge_by_incident` exists because `retrieve_history` and `analyze_logs` run in
  the same superstep and both produce a view of the same historical incident.
  Without it, the second write wins or the superstep raises. It merges on
  `incident_id` and unions fields.
- `log_fetch_errors` uses `append` because each fetch failure is an independent
  event.

`analyze_logs` deliberately does **not** write `current_node`: it runs in
parallel with the other diagnostics, and a plain state key written twice in one
superstep is an `InvalidUpdateError`. Event emission carries the node name.

## 3. Log pipeline contract

Entry: `app/logs/`, orchestrated by `app/nodes/logs.py`.

### Fetch

- Input is a directory, resolved against the repository root, fixture root and
  project root, then required to stay under an approved root.
- Allowed extensions: `.log`, `.txt`, `.out`, `.err`, `.jsonl`.
- Caps: 24 files, 1 MB per file, 4 MB total (settings
  `log_max_files`, `log_max_file_bytes`, `log_max_total_bytes`).
- Text is redacted with the same local redactor used for incident text before
  anything is stored or shown to a model.
- Each file records path, source, run ID, byte size, line count, SHA-256,
  truncation, redaction count and artifact path. Sanitised bodies are written as
  artifacts; raw bodies are not put in graph state.
- Missing or unreadable files become `log_fetch_errors`, not a failed run.

### Segment

- Lines are parsed into timestamp/level/message records.
- A new burst starts on a timestamp gap greater than
  `log_burst_max_gap_s` (default 5 s), a file change, or
  `log_burst_max_lines` (default 200). At most `log_max_bursts` (200) bursts are
  kept; the metadata records truncation.
- Burst IDs are positional (`B-0001`), and each burst records its dominant
  level, counts, duration and a sample.

### Normalize and group

- Numbers become `<NUM>` while metric names, units and identifiers that matter
  for diagnosis are preserved.
- The template hash is derived from the normalised message **and** level, so the
  same text at `INFO` and `ERROR` cannot collapse into one group.
- Grouping is deterministic: the same input lines produce the same group IDs,
  counts and order. Group IDs are `LG-<hash prefix>`.
- Statistics include line count, group count, unique templates, level counts,
  coverage ratio, truncation, top groups, novel/recurring counts and lines.

### Novelty and recurrence

After the historical index is seeded, each current template hash is checked
against the index's template set. A group is `recurring` when at least one
historical incident contains the same hash, and `novel` otherwise. Each group
lists the matching incident IDs. Novelty is a statement about the indexed
corpus, not about the world: an empty or unavailable index marks groups novel
and says so in `group_statistics`.

### Per-group extraction

- Up to `log_group_extraction_limit` (5) groups are sent to SIE with a typed
  request (`app/sie_requests.py`).
- The result records `source_mode`, model, facts and any error.
- Fixture mode only replays exact recorded requests. A new group request
  necessarily misses. Rather than fabricate a model answer, extraction falls
  back to a deterministic local classifier and stamps the result `local`, with
  the fixture miss recorded as the error.
- Live mode reports `live` only when SIE actually answered.

Evidence keys emitted by the branch: `log.files`, `log.bursts`, `log.groups`,
`log.history`, `log.extraction`. Weights follow the existing ledger classes
(measurement 3, repository 2, extraction 1, assertion 0).

## 4. Historical index contract

`app/logs/index.py` uses a separate SQLite database at
`settings.history_index_path`, derived as
`<artifact_root>/history/incidents.sqlite3` unless set explicitly. It is not the
LangGraph checkpointer database.

Tables:

| Table | Contents |
|---|---|
| `meta` | corpus fingerprint and index metadata |
| `incidents` | incident ID, title, summary, root cause, fix, `fix_verified`, tags, metrics, log path, source, update time |
| `incident_embeddings` | incident ID, model name, serialised vector |
| `incident_runs` | per-incident log file records, burst/group counts, fetch errors |
| `incident_log_groups` | template hash, group ID, template, level, count, timestamps, samples, files |
| `incident_log_bursts` | burst ID, file, line range, timestamps, duration, level counts, template hash, signature, samples |

Seeding is idempotent and keyed by a corpus fingerprint. Re-running against the
same corpus performs no work; changing the corpus is visible instead of silently
stale. Historical run directories are fetched with the same bounded fetcher,
segmenter and grouper as current logs, so structural comparison is like-for-like.

### Retrieval scoring

The retrieval branch (`app/nodes/history.py`):

1. embeds the query with the configured embedding model;
2. scores candidates by semantic similarity, structural template overlap and
   metric similarity;
3. optionally reranks the candidate list with the configured reranker;
4. returns the top `historical_retrieval_limit` (3) and a score breakdown.

At the debate entry, after the log branch has joined, the deterministic
enrichment (`app/logs/intelligence.py`) recomputes the ranking with both current
log templates and current metrics available:

```text
score = 0.40 * semantic
      + 0.20 * rerank
      + 0.25 * structural containment
      + 0.15 * metric similarity
```

The result includes `structural_overlap`, `metric_comparison`,
`rank_components`, matching log groups and `historical_verified_fixes`.
Only incidents whose fix is marked verified are offered as verified fixes.

`compare_metrics` classifies shared metrics with a direction: throughput and
accuracy are higher-is-better, loss/memory/time are lower-is-better, and
configuration values such as batch size or worker count are reported as
`changed` rather than given a false better/worse verdict.

## 5. Specialist integration

`app/prompts.py` adds compact blocks to the existing prompts:

- GPU, ML and code specialists receive grouped-log summaries (top templates,
  novel/recurring status, flat facts) and historical matches with metric
  comparisons and verified fixes.
- Critique, response, consensus and patch prompts receive the same evidence
  under their existing instruction structure.
- The specialists keep their original roles, tools and debate order. They may
  cite only evidence names resolved by the ledger; an invented name still
  contributes zero.

## 6. Patch validation and repair

`app/nodes/apply.py` now enforces this sequence inside the isolated worktree:

1. `PatchPolicy` permits existing files only. Create, delete and rename are
   rejected before git runs.
2. `git apply --check <patch>`.
3. On failure, exactly one `git apply --check --recount <patch>` attempt. Recount
   recomputes hunk counts from the diff body; it does not invent content.
4. If the check passes after recount, the real apply uses `--recount` too, so the
   check and the apply use the same interpretation of the patch.
5. If both checks fail, the patch is rejected and the attempts are recorded in
   `patch_validation`.
6. Every attempt (mode, return code, stderr excerpt) is evidence. A rejected
   patch is not silently retried into place.

`patch_validation` is also written into the report and reused by the retry
context.

## 7. Verification trials

The four gates are unchanged: build, correctness, quality, performance.

The performance measurement path in `app/verification/verifier.py` now:

- runs `performance_warmup_steps` (default 1) before measuring;
- runs `performance_repeats` (default 3) measured trials;
- reports the median throughput, min/max spread, spread percentage, standard
  deviation percentage, trial count and median peak VRAM when reported;
- sets the noise band to at least the observed spread, capped at 25%, so a win
  smaller than run-to-run variation cannot be declared;
- keeps the fixed seed (`7`) so correctness and quality remain exactly
  comparable to the baseline.

Fixture mode replays the recorded metric set for the same number of trials and
still cannot produce `PASS`. The verdict matrix is unchanged: any failed
mandatory gate → `REJECT`; all pass but fixture evidence consumed →
`INCONCLUSIVE`; all pass on live evidence → `PASS`.

## 8. Reporting

`app/nodes/report.py` writes both contracts:

- `report.json` remains the machine contract. It gains `log_intelligence`,
  `historical_intelligence`, `patch.validation` and the richer verification
  metrics.
- `report.md` is the human contract, rendered by
  `app/reporting/markdown.py`. Sections include diagnosis, log intelligence,
  historical intelligence, patch and verification, each with the supporting
  evidence IDs and artifact references. Missing evidence is shown as missing
  rather than smoothed over.

Artifacts written under `<artifact_root>/<run_id>/`:

| Artifact | Contents |
|---|---|
| `report.json` | full report |
| `report.md` | evidence-linked Markdown |
| `log_analysis.json` | files, bursts, groups, novelty, extractions |
| `logs/<hash>-<name>` | redacted log copies |
| `verification.json`, `verify_metrics.json`, `verify_warmup.json` | gate evidence |

HTTP surface additions (existing endpoints unchanged):

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/runs/{id}/report.md` | Markdown report, path-checked under the artifact root |
| `GET` | `/api/runs/{id}/artifacts/{path}` | File under this run's artifact directory, path-checked |

The JSON report endpoint is unchanged.

## 9. SIE usage and model mapping

No custom model is trained and no SIE model is fine-tuned. The improvement is in
prompts, typed requests, deterministic post-processing, retrieval and
evaluation.

| Task | Model / setting | Contract |
|---|---|---|
| Incident classification | `sie_model_classifier` = `fastino/GLiNER2.5-Decide` | existing classification schema; label still selects a fixed route table |
| Entity extraction | `sie_model_extractor` = `gliner2-large-v1` | existing extraction schema |
| Per-group fact extraction | same extractor, new typed request | facts are optional enrichment; local fallback is explicit |
| Incident embeddings | `sie_model_embedding` = `Qwen/Qwen3-Embedding-4B` | stored in `incident_embeddings` |
| Reranking | `sie_model_reranker` = `Qwen/Qwen3-Reranker-4B` | reranks the deterministic candidate list |

SIE output remains untrusted input: it is schema-validated, mapped into typed
records, and never grants a capability. The classifier cannot route outside the
existing table, and a model claim cannot become a patch request without the
consensus support floor.

## 10. MCP tool contracts

The existing MCP server is unchanged and remains read-only. It is a real stdio
subprocess launched by the runtime, not an in-process function.

| Tool | Input | Output | Limits |
|---|---|---|---|
| `read_repository_file` | `path` (repository-relative) | status, path, SHA-256, content, truncated | existing text/config file under `PathPolicy`; 12,000 chars |
| `list_repository_files` | `pattern` (repo-relative glob) | status, files, count, truncated | allowed extensions, no `.git`, 200 files |
| `repository_summary` | none | root, HEAD, Python/config file counts | read-only |

Configuration remains `WARPTRACE_MCP_SERVER`, `WARPTRACE_MCP_AGENTS` and
`WARPTRACE_MCP_TOOLS`. Calls consume the `mcp_calls` budget and are timed. A
configured server that cannot start is a hard error.

**Log/history MCP tools were deliberately not added.** The log corpus is
run-owned input with its own approved-root, redaction and byte-cap boundary, and
the historical index is a run artifact. Exposing either over the repository MCP
server would create a second path-policy surface with no demonstrated consumer.
The outputs are exposed instead through `report.json`, `report.md`,
`log_analysis.json` and the `/api/runs/{id}/report.md` and
`/api/runs/{id}/artifacts/{path}` endpoints. This is a
documented descope, not a missing implementation of an existing contract.

## 11. Files

New:

| Path | Purpose |
|---|---|
| `app/logs/models.py` | typed log/file/burst/group/extraction records |
| `app/logs/fetch.py` | approved-root resolution, bounded fetch, redaction, artifacts |
| `app/logs/segment.py` | line parsing, timestamp-gap/line-count bursts |
| `app/logs/normalize.py` | template normalisation and stable hashes |
| `app/logs/grouping.py` | deterministic grouping and structural overlap |
| `app/logs/extract.py` | per-group SIE extraction with local fallback |
| `app/logs/index.py` | SQLite historical index, seeding, retrieval, metric comparison |
| `app/logs/intelligence.py` | post-join historical structural/metric enrichment |
| `app/nodes/logs.py` | `analyze_logs` node |
| `app/reporting/markdown.py` | evidence-linked Markdown renderer |
| `tests/test_logs.py` | log/history/patch/trial/report contracts |
| `fixtures/logs/WT-001/` | multi-file current-run log fixture |
| `fixtures/history/runs/` | historical log directories for HIST-001..003 |
| `docs/LOG_INTELLIGENCE.md` | this record |

Modified:

| Path | Change |
|---|---|
| `app/config/settings.py` | log/history/trial settings, derived paths, directory creation |
| `app/graph/state.py` | log/history/patch-validation fields and `merge_by_incident` |
| `app/graph/builder.py` | `analyze_logs` node and sixth diagnostic edge |
| `app/nodes/route.py` | sixth branch in the fixed fan-out |
| `app/nodes/history.py` | persistent retrieval with legacy fallback |
| `app/nodes/patch.py` | validation fields in the candidate patch |
| `app/nodes/apply.py` | `git apply --check`, one `--recount` repair, evidence |
| `app/nodes/report.py` | Markdown output, log/history sections, verified-fix write-back |
| `app/nodes/debate/consensus.py` | post-join historical enrichment |
| `app/prompts.py` | grouped-log and historical evidence blocks |
| `app/sie_requests.py` | typed group-extraction request |
| `app/verification/verifier.py` | warm-up, repeated trials, median/spread/VRAM |
| `app/api/main.py` | Markdown report and artifact endpoints |
| `.env.example` | log/history/trial tunables |
| `app/runtime.py` | log settings and request wiring |
| `app/evidence/ledger.py` | `LOG-OBS` evidence prefix |
| `scripts/draw_graph.py` | six-diagnostic topology and layout |
| `fixtures/history/incidents.json` | metrics, `fix_verified`, log paths |
| `fixtures/incidents/throughput-regression.json` | demo `log_dir` |
| `fixtures/repo_src/train.py` | peak VRAM metric and stable precision |
| `tests/test_api.py` | Markdown endpoint coverage |
| `tests/test_branches.py` | exact six-branch fan-out |
| `tests/test_e2e_parity.py` | expected node/evidence sets |
| `README.md` | pipeline, trials, patch, layout and test descriptions |

## 12. Verification results

> **2026-12-06 note.** The table below records the checks run when the log
> extension landed, so its test counts, evidence count, and diagram size are
> historical. The current totals are higher (the full suite is **312 passed, 1
> skipped**; the demo produces **28 evidence items**; `graph.png` is
> **2300×2280** and includes the adaptive nodes). See `README.md` for current
> numbers.

Commands run from the repository root with the project virtual environment:

| Command | Result |
|---|---|
| `python -m compileall -q app` | passed |
| `python -m ruff check app scripts tests conftest.py` | all checks passed |
| `python -m mypy` | success, 83 source files |
| `python -m pytest -q -m "not slow"` | 158 passed, 2 deselected |
| `python -m pytest -q` | 160 passed, 9 warnings |
| `python scripts/draw_graph.py` | wrote `docs/graph.png` (2300×2020) |
| `python scripts/run_demo.py --no-approval` | completed, fixture verdict `INCONCLUSIVE` |

The fixture demo observed:

- 2 log files, 24 lines, 2 bursts, 13 groups, coverage 1.0;
- 6 novel groups / 9 lines, 7 recurring groups / 15 lines;
- 3 historical incidents with matching templates;
- top retrieval HIST-001 with a verified fix and a throughput regression;
- 26 evidence items (the pre-extension demo had 20);
- four passing gates, verdict `INCONCLUSIVE` because measured gates consumed
  fixture evidence.

`tests/test_logs.py` covers the new contracts directly: redaction/caps, approved
roots, segmentation limits, deterministic hashes, novelty/recurrence, index
idempotence and ranking, local fallback provenance, parallel branch merging,
`--recount` repair, trial median/spread/noise band, and Markdown evidence links.
The diagram conformance test compiles both graphs and checks the declared
topology exactly.

## 13. Before / after

| Capability | Before | After |
|---|---|---|
| Logs | single optional log path, flattened into incident text | bounded multi-file directory fetch, redacted artifacts, bursts, 13-way template grouping |
| Log novelty | none | stable template hashes compared with the historical corpus; novel vs recurring with incident IDs |
| Log facts | none | per-group SIE extraction, five groups per run, explicit local fallback |
| History | recorded fixture/legacy similarity | persistent SQLite index of incidents, runs, templates and embeddings |
| History ranking | semantic score only | semantic + rerank + structural containment + metric comparison |
| Verified fixes | not distinguished | only `fix_verified` incidents offered as verified fixes |
| Specialist evidence | metrics/config/source | adds grouped logs and historical metric deltas |
| Patch apply | direct `git apply` | policy check, `--check`, one `--recount` repair, matching apply, recorded attempts |
| Performance | one measured run | one warm-up + three trials, median, spread, stdev, peak VRAM, spread-aware noise band |
| Reporting | JSON only | JSON plus evidence-linked Markdown, `report.md` API |
| Diagnostics | five parallel branches | six parallel branches, original five and the join unchanged |

Recorded performance result from the fixture demo (replaying the measured live
metric set): patched median **8820.19 samples/s** over 3 trials versus current
**2574.82 samples/s** (+242.6%) and baseline **5532.21**; spread 0.0%, noise band
5.0%, peak VRAM not reported. All four gates pass. The fixture verdict remains
`INCONCLUSIVE` by design.

A live-tools run (`scripts/run_demo.py --no-approval --tools live`) requires the
real provider keys and live tool environment; it was observed to pass during
implementation, but the exact current live artifact is not committed. The
fixture run, unit tests and recorded measurements are the reproducible evidence
in this repository.

## 14. Blocked and deliberately descoped

| Item | Status | Reason |
|---|---|---|
| SIE fine-tuning / custom model training | not delivered | explicitly out of scope; improvement is prompts, schemas, retrieval and evaluation |
| Training-script generation | not delivered | the allowed path remains diagnose → recommend → patch → apply to copy → verify → approve → promote |
| Log/history MCP tools | descoped | run-owned, redacted input; a second path-policy surface with no consumer |
| Object-store, syslog or streaming log ingestion | not delivered | current contract is a bounded local directory |
| Approximate-nearest-neighbour vector store | not delivered | exact scans over the demo corpus are sufficient; SQLite is the persistence boundary |
| Container image / CI pipeline | not delivered | repository has no Dockerfile or CI configuration; tests run with the local virtual environment |
| Live-provider rerun in this session | not run | requires external credentials and spend; fixture mode and unit tests exercise the same code path |

## 15. Reproduction

```powershell
venv\Scripts\python.exe -m pytest tests\test_logs.py -q
venv\Scripts\python.exe -m pytest -q
venv\Scripts\python.exe -m ruff check app scripts tests conftest.py
venv\Scripts\python.exe -m mypy
venv\Scripts\python.exe scripts\draw_graph.py
venv\Scripts\python.exe scripts\run_demo.py --no-approval
```

The demo reads `fixtures/logs/WT-001/` for current logs and
`fixtures/history/runs/` for the historical corpus. The historical database is
created under `artifacts/history/incidents.sqlite3` and can be deleted to force
a clean reseed.
