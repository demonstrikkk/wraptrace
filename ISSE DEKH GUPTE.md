# WarpTrace — Backend, Frontend & CUDA/Nsight Engineering Guide (`ISSE DEKH GUPTE.md`)

Complete summary of all work implemented in this repository along with full **Backend** and **Frontend** setup, architecture, API reference, CUDA profiling (`nsys`/`ncu`), isolated patch verification, and usage instructions.

---
#
## 1. What Was Built & Changed

### A. CUDA Compilation, Profiling & SQLite History Layer
- **SQLite Profile & Comparison Store** ([app/evidence/profile_db.py](app/evidence/profile_db.py)):
  - Stores baseline (`current`), isolated patched (`patched`), and promoted run traces in SQLite tables (`run_profiles`, `run_comparisons`).
  - Computes deterministic before-vs-after comparisons (`compute_profile_comparison`): throughput speedup (`speedup_x`), step latency deltas, peak VRAM, validation metrics, `nsys` kernel time, and `ncu` SM/DRAM throughput & occupancy.
- **NVIDIA Nsight Profiling Integration** ([app/tools/nsight.py](app/tools/nsight.py)):
  - Locates `nsys` and `ncu` automatically, enforces bounded execution (`nsight_timeout_s`), supports executable `target_argv`, parses `nsys` CSV/text summaries and `ncu` CSV metrics, and stores artifacts + structured status even if counters are permission-gated (`ERR_NVGPUCTRPERM`) or unavailable.
- **CUDA Compiler & Benchmark Runner** ([app/tools/cuda_runner.py](app/tools/cuda_runner.py)):
  - Locates `nvcc`, initializes Visual Studio `vcvars64.bat` on Windows when needed, detects GPU compute capability (`nvidia-smi --query-gpu=compute_cap`), compiles `.cu` sources to isolated binaries, runs them cleanly, and parses timings (`CPU average time`, `GPU 1D average time`, `GPU 3D average time`, `samples_per_second`, `median_step_time_ms`, `cuda_correct`).
- **Safe Isolated Patching + Human Approval Gate** ([app/nodes/apply.py](app/nodes/apply.py), [app/nodes/approval.py](app/nodes/approval.py), [app/nodes/verify.py](app/nodes/verify.py), [app/verification/verifier.py](app/verification/verifier.py), [app/graph/builder.py](app/graph/builder.py)):
  - `apply_patch` creates an isolated git worktree (or directory copy) and applies the diff there first — **never touching the original repository** during benchmarking.
  - `verify` recompiles, verifies CUDA/ML correctness, runs multi-trial throughput checks, profiles with `nsys`/`ncu`, records `patched` metrics + before/after comparison in SQLite, and evaluates the `build`, `correctness`, `quality`, and `performance` gates.
  - `approval_gate` pauses the graph (`status: "awaiting_approval"`) and presents the diff + comparison highlights to the user.
  - Only when the user approves (`POST /api/runs/{run_id}/approval` with `approved: true`) does `promote_patch` apply the verified diff to the real repository (`promoted_to_repo: true`).

### B. Web Console, Per-Run Mode Control & Actionable Chat Agent
- **API & Run Manager** ([app/api/main.py](app/api/main.py), [app/api/manager.py](app/api/manager.py)):
  - Added per-run `tools_mode` (`"live" | "fixture" | null`) to `POST /api/runs` (`IncidentBody`) so individual runs can force live compilation/GPU profiling even if `.env` sets `WARPTRACE_TOOLS=fixture`.
  - Persists request metadata (`repo_root`, `training_command`, `existing_script_paths`, `tools_mode`) in `artifacts/<run_id>/session.json`.
  - Added `RunManager.run_and_wait(...)` and upgraded `POST /api/runs/{run_id}/chat` in live mode with a ReAct tool (`run_live_diagnosis_and_optimization`) so asking the chat assistant to diagnose, optimize, compile, profile, or benchmark triggers a real live run on an isolated copy and returns `spawned_run_id`.
- **Frontend Console** ([app/api/console.html](app/api/console.html)):
  - Added the **Tools mode** dropdown (`Auto (.env)`, `live (compile & profile)`, `fixture (recorded)`).
  - Updated **Load demo** (`fixture`) and **Load vector_add_3D** (`live` with `vector_add_3D.cu`) presets.
  - Displays comparison highlights in the approval card and auto-opens `spawned_run_id` when chat triggers a live optimization run so you immediately land on the measured comparison and **Approve and apply to real code** prompt.

### C. Live LLM, CUDA Routing & Thread-Safety Fixes
- [app/nodes/classify.py](app/nodes/classify.py): Routes valid `.cu` targets (`detect_cuda_target`) cleanly instead of aborting to `human_review` when GLiNER classification scores `UNKNOWN` or `< 0.4`.
- [app/nodes/diagnostics.py](app/nodes/diagnostics.py) & [app/prompts.py](file:///c:/coding/wraptrace/app/prompts.py): Preloads `.cu` sources into `code_context.files`, shares `INSPECTED REPOSITORY FILES`, surfaces parsed CUDA timings inside `repro.benchmark` ([app/nodes/common.py](app/nodes/common.py)), and guides `CONSENSUS_SYSTEM` / `PATCH_AUTHOR_SYSTEM` so `PROPOSE_PATCH` proceeds even when hardware counters require elevation (`ERR_NVGPUCTRPERM`).
- [app/nodes/debate/turns.py](app/nodes/debate/turns.py), [app/nodes/debate/consensus.py](app/nodes/debate/consensus.py), [app/nodes/debate/specialist.py](app/nodes/debate/specialist.py), [app/nodes/patch.py](app/nodes/patch.py): Normalized null LLM list/dict fields, wrapped specialist tools with `_safe_tool`, added schema/empty-diff retries, and raised default `frontier_max_tokens` to `16384` ([app/config/settings.py](app/config/settings.py), [.env.example](.env.example)) so reasoning models (`DeepSeek` / OpenAI-compatible gateways) do not truncate before emitting JSON diffs.
- [app/evidence/ledger.py](app/evidence/ledger.py), [app/graph/context.py](app/graph/context.py), [app/observability.py](app/observability.py): Added `threading.RLock()` around shared per-run dictionaries read/written across parallel LangGraph branches.
- Updated graph visualization (`scripts/draw_graph.py`, `docs/graph.png`), markdown reporting (`app/reporting/markdown.py`, `app/nodes/report.py`), path/diff validation (`app/tools/policy.py`), and tests (`tests/test_nsight_and_profile_db.py`, `tests/test_api.py`, `tests/test_debate.py`, `tests/test_e2e_parity.py`, `tests/test_policy.py`, `tests/vector_add_3D.cu`).

---

## 2. Backend Setup & Execution Guide

### Prerequisites
- **Python 3.11+** (verified on Python 3.14)
- **Git** (`git apply`, `git worktree`)
- **For live CUDA execution (Windows/Linux)**:
  - NVIDIA GPU + driver (`nvidia-smi`)
  - CUDA Toolkit (`nvcc`) and Visual Studio C++ Build Tools (`cl.exe` / `vcvars64.bat` on Windows)
  - Optional: NVIDIA Nsight Systems (`nsys`) and Nsight Compute (`ncu`). On Windows, run the server terminal **as Administrator** (or enable NVIDIA GPU Performance Counters for non-admin users) to avoid `ERR_NVGPUCTRPERM` during `ncu` profiling.

### Install Dependencies
```bash
pip install -r requirements.txt
pip install langgraph-checkpoint-sqlite
# Required if using OpenAI-compatible providers (e.g., Superlinked gateway / DeepSeek / OpenAI):
pip install langchain-openai
```

### Environment Variables (`.env`)
Copy `.env.example` to `.env` and fill in your credentials (never commit `.env`):

```dotenv
# Superlinked Intelligence Engine (SIE)
SIE_API_KEY=your-sie-key
SIE_BASE_URL=https://api.superlinked.com

# Frontier / Reasoning LLM (Anthropic or OpenAI-compatible gateway)
FRONTIER_API_KEY=your-frontier-key
FRONTIER_PROVIDER=openai            # "anthropic" or "openai"
FRONTIER_MODEL=deepseek-ai/DeepSeek-V4.1-Flash-1017
FRONTIER_BASE_URL=https://api.superlinked.com/v1
FRONTIER_MAX_TOKENS=16384           # Keeps headroom for reasoning + structured JSON diffs

# Default tool mode ("fixture" or "live"; can be overridden per run in UI / POST /api/runs)
WARPTRACE_TOOLS=live

# Approval gate (must stay true in full live mode)
WARPTRACE_APPROVAL_REQUIRED=true
```

### Start the Backend Server
```bash
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```
For auto-reload during development:
```bash
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000 --reload
```

### Backend HTTP API Reference (`app/api/main.py`)
| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/` | Serves the frontend console (`app/api/console.html`) |
| `GET` | `/api/health` | Runtime health check, provider modes (`sie`, `llm`, `tools`), repo paths |
| `GET` | `/api/incidents/demo` | Returns the demo incident payload fixture |
| `GET` | `/api/runs?limit=20` | Lists active and persisted runs from `artifacts/` |
| `POST` | `/api/runs` | Starts a new run (`incident_id`, `text`, `repo_root`, `training_command`, `existing_script_paths`, `tools_mode`) -> HTTP `202` |
| `GET` | `/api/runs/{run_id}` | Current run snapshot (status, `approval_request`, `final_report`) |
| `GET` | `/api/runs/{run_id}/events` | Server-Sent Events (`hello`, `progress`, `status`, `done`) |
| `POST` | `/api/runs/{run_id}/approval` | Submit approval `{approved, approver, comment}` to promote or reject patch -> HTTP `202` |
| `GET` | `/api/runs/{run_id}/chat` | Read persisted chat transcript (`chat.json`) |
| `POST` | `/api/runs/{run_id}/chat` | Ask questions or trigger a live optimization pass (`{message}`) |
| `GET` | `/api/runs/{run_id}/report` | Structured JSON final report |
| `GET` | `/api/runs/{run_id}/report.md` | Rendered Markdown incident report |
| `GET` | `/api/runs/{run_id}/artifacts/{path}` | Download generated run artifacts (`log_analysis.json`, `patch.diff`, etc.) |

---

## 3. Frontend Guide (`frontend/` React Command Center + Classic `/console`)

After pulling the React frontend (`frontend/`), WarpTrace ships with a full React + Vite + Tailwind + TypeScript workspace served on `/` (with the classic zero-build HTML console still preserved at `/console`).

### Build & Run the React Frontend
```bash
cd frontend
npm install
npm run typecheck
npm run build        # Outputs production bundle to frontend/dist/
```
- **Single-port mode (recommended)**: When `frontend/dist/index.html` exists, starting the FastAPI server (`python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8001`) serves **both** the React Command Center at `/` (plus `/chat`, `/overview`, `/investigations`, `/patches`, `/verification`, `/history`, `/tools`) and the `/api/*` backend routes on the same origin.
- **Dev server mode (HMR)**: Run `cd frontend && npm run dev` (serves at `http://localhost:5173`, proxying `/api` to `WARPTRACE_API_TARGET` or `http://127.0.0.1:8000`). If running the backend on port `8001`, start Vite with:
  ```bash
  WARPTRACE_API_TARGET=http://127.0.0.1:8001 npm run dev
  ```

### Starting an Investigation in React UI
1. Open the React UI (e.g. `http://127.0.0.1:8001/` -> `/chat` or `/overview`).
2. Click `+` / **New investigation** (or type a prompt on `/chat`).
3. Use either preset button inside the form:
   - **Load demo incident**: loads the recorded PyTorch regression fixture (`configs/train.yaml`, `tools_mode = fixture`).
   - **Load vector_add_3D (CUDA)**: populates `repo_root = fixtures/cuda/vector_add_3d`, `existing_script_paths = vector_add_3D.cu`, `training_command = vector_add_3D.cu`, and `tools_mode = live` (also auto-populated if your `/chat` seed prompt mentions `vector_add_3D.cu`).
4. Click **Start investigation**. Watch live SSE events stream into the conversation timeline (`intake` -> `reproduce_incident` -> diagnostics -> debate -> `patch_proposal` -> `apply_patch` -> `verify`).

### Reviewing & Approving Changes
- Once verification completes (`PASS` or `INCONCLUSIVE`), `/chat/:runId`, `/investigations/:runId`, and `/patches/:runId` display the **Approval Request Card** with file list, SQLite before/after highlights, verification verdict, and diff viewer.
- Click **Approve & promote** (verified live passes promote atomically to the real repository after a stale-check and backup) or **Reject patch** (leaves the real repository untouched).

### Using Integrated "Chat with agent" (`/chat/:runId`)
- While viewing any investigation in `/chat/:runId`, use the bottom composer to send messages directly to `POST /api/runs/{runId}/chat` (existing history loads from `GET /api/runs/{runId}/chat`).
- **Press `Enter`** (or `Ctrl+Enter`) to chat with the agent (`Shift+Enter` adds a newline; click `+` to open a separate new-investigation form).
- Ask grounded questions (*"Why did it fail?"*, *"Summarize the speedup"*) or ask the assistant to act (*"Diagnose `vector_add_3D.cu`, optimize on an isolated copy, benchmark it, and show me the improvement"*):
  - In live mode, the backend invokes `run_live_diagnosis_and_optimization`, compiles/runs/benchmarks on an isolated copy, stores profiles in SQLite, returns `spawned_run_id`, and the React workspace automatically opens `/chat/{spawned_run_id}` so you can review and approve the new verified patch immediately.

---

## 4. Verification & Test Commands

Run linter, static types, and test suites from the repository root (`c:\coding\wraptrace`):

```bash
# Lint & static type check
python -m ruff check app scripts tests
python -m mypy

# Unit + integration tests
python -m pytest --ignore=tests/test_api.py --ignore=tests/test_mcp.py -q
python -m pytest tests/test_api.py tests/test_mcp.py -q
```
