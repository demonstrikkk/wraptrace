# Execution Security Model and Audit

**Status:** audit of commit `9500cd2`. **Partially mitigated 2026-12-06** — see
the status banner below.
**Scope:** every place WarpTrace starts a process, plus the trust boundaries that decide whether that is acceptable.
**Purpose:** support the proposed milestone **WarpTrace 1.1 — Execution Security & Reliability** without starting a container platform prematurely.

> **Status banner (2026-12-06).** `app/verification/subprocess_safety.py`
> (`run_bounded`) now gives the **verifier** and the **CUDA runner's
> training/compile subprocesses** (`app/tools/cuda_runner.py`, the `nvcc` build
> and the compiled-binary run) an allowlisted environment (no
> `*_KEY`/`*_TOKEN`/`*_SECRET` leakage), a byte-capped capture, a timeout, and a
> process-tree kill (`taskkill /T` on Windows, `killpg` on POSIX). This mitigates
> findings 3.1 and 3.3 **on those paths only**. It does **not** cover the
> `nvidia-smi` compute-capability probe or the `vcvars` environment capture in
> `cuda_runner.py`, nor `app/tools/gpu_tools.py`, `app/tools/nsight.py`,
> `app/tools/patch_ops.py`, or `app/toolforge/sandbox.py`, which still call plain
> `subprocess.run`. No OS resource limits (3.4) are implemented. Treat 3.1/3.3
> as **mitigated on verifier + CUDA training/compile, open elsewhere**.

> **Headline finding:** ToolForge is the *least* risky execution surface. The built-in tools that run training scripts and CUDA binaries are the real exposure: they run as the WarpTrace user, inherit the full environment (including provider credentials), execute in the original repository rather than an isolated copy, and have no memory, CPU, PID or disk limits. Documentation currently claims controls that are not implemented.

---

## 1. Trust boundaries

| Level | Asset | Trust | May influence execution? |
|---|---|---|---|
| A | WarpTrace source, fixed templates, verifier | Trusted | Yes, by design. |
| B | The repository under investigation | **Semi-trusted** | Yes: scripts, configs and CUDA sources are executed. |
| C | Model output (LLM/SIE) | **Untrusted** | Only through typed schemas and policy-validated arguments. |
| D | External MCP server | Operator-trusted | Yes, tools are discovered and called. |
| E | Network providers (LLM, SIE) | External | No local execution; returns untrusted text. |

The central rule is correct today: **model output never becomes a command or source file**. The weak link is Level B. WarpTrace executes repository code with the privileges of the WarpTrace process, and the current design assumes Level B is trusted.

If WarpTrace will accept repositories from users you do not trust, the trust model must change before any capability expansion.

---

## 2. Execution surface inventory

| # | Surface | Entry point | Process | cwd | Environment | Timeout | Isolation / limits |
|---|---|---|---|---|---|---|---|
| 1 | Forged tool | `app/toolforge/sandbox.py::run_generated_tool` | `python -I -S <artifact>` | `artifacts/toolforge/<run>/sandbox` | Scrubbed allowlist | 5 s | Separate process; no resource limits; no net/fs restriction. |
| 2 | CUDA compile | `app/tools/cuda_runner.py::compile_cuda` | `nvcc` | repo root | Full env (via `_vcvars_env` merge or inherited) | `cuda_timeout_s` (120 s) | None. |
| 3 | CUDA binary | `app/tools/cuda_runner.py::run_cuda_binary` | compiled `.exe` | repo root | Full env | `cuda_timeout_s` | None. |
| 4 | GPU telemetry | `app/tools/gpu_tools.py::_nvidia_smi` | `nvidia-smi` | inherited | Full env | 10 s | Read-only tool. |
| 5 | Training benchmark | `app/tools/gpu_tools.py::run_training_benchmark` | `sys.executable <script>` | **repo root** | `os.environ.copy()` + `WARTRACE_MAX_STEPS` | `verifier_timeout_s` (180 s) | Command allowlist + path policy; no resource limits. |
| 6 | Config override | `app/tools/gpu_tools.py::benchmark_config_override` | `sys.executable train.py` | **repo root** | Inherited (full) | `verifier_timeout_s` | Allowlisted override keys; writes to artifacts; no resource limits. |
| 7 | Nsight | `app/tools/nsight.py::profile_target` | `nsys` / `ncu` | effective cwd | Inherited (full) | `nsight_timeout_s` (30 s) | Opt-in; none otherwise. |
| 8 | Verifier training | `app/verification/verifier.py::_run_training` | `sys.executable train.py` | isolated worktree | Inherited (full) | `verifier_timeout_s` | Runs in isolated copy; no resource limits. |
| 9 | Verifier build | `app/verification/verifier.py::build_gate` | `python -m py_compile` | isolated worktree | Inherited | 60 s | Runs in isolated copy. |
| 10 | Patch operations | `app/tools/patch_ops.py::_run` | `git worktree/apply/rev-parse` | repo root or worktree | Inherited | 120 s | argv list, no shell; structural patch policy. |
| 11 | MCP server | `app/mcp/access.py` | `python -m <server>` | repo root | Scrubbed allowlist | 30 s | Read-only bundled server; allowlisted tools. |
| 12 | Desktop picker | `app/api/routes/catalog.py` | `powershell -Command` | inherited | Inherited | 120 s | Escaped single-quoted path; disabled when `allowed_repo_roots` is set. |
| 13 | Git metadata | `app/observability.py`, `app/api/routes/catalog.py` | `git rev-parse` | repo root | Inherited | 5 s | Read-only. |

---

## 3. Detailed findings

### 3.1 Environment leakage (highest severity)

> **2026-12-06:** mitigated on the verifier and CUDA training/compile paths via
> `run_bounded`'s allowlisted env. Still open for the `cuda_runner` probes,
> `gpu_tools.py`, `nsight.py`, `patch_ops.py`, and `toolforge/sandbox.py`.

`run_training_benchmark` builds `env = os.environ.copy()`. `benchmark_config_override`, the verifier training run, CUDA compile/run and Nsight inherit the parent environment because no `env=` is passed. On Windows, `_vcvars_env()` explicitly returns `{**os.environ, **captured}`.

Because WarpTrace holds `SIE_API_KEY` and `FRONTIER_API_KEY` in its process environment, **a repository script can read and exfiltrate those credentials**. It can also read any other secret in the host environment.

This is acceptable only if Level B (the repository) is trusted. It is not acceptable for untrusted repositories.

### 3.2 Repository scripts run in the original repository

`run_training_benchmark` and `benchmark_config_override` use `cwd=deps.repo_root`, not an isolated copy. A benchmark script can modify the repository it is being benchmarked against, which undermines the "original repository is read-only during investigation" guarantee. Only the verifier runs in the isolated worktree (`artifact_root/worktrees/<run_id>`).

### 3.3 Timeouts do not reliably kill process trees

> **2026-12-06:** mitigated on the verifier and CUDA training/compile paths via
> `run_bounded` + `kill_process_tree`. Still open for the `cuda_runner` probes,
> `gpu_tools.py`, `nsight.py`, `patch_ops.py`, and `toolforge/sandbox.py`.

All call sites use `subprocess.run(..., timeout=...)`. On timeout, Python kills the direct child and waits. It does not create a process group (`start_new_session=True`) and does not use `taskkill /T` on Windows. A training script or CUDA binary that spawns workers can leave grandchildren running, holding GPU memory or file locks. The timeout is therefore a *parent-only* deadline.

### 3.4 No resource limits

No surface sets `RLIMIT_AS`, `RLIMIT_CPU`, `RLIMIT_NPROC` or `RLIMIT_FSIZE`, and Windows Job Objects are not used. A script can exhaust memory, spawn processes, or fill the disk. `toolforge_timeout_s` is wall-clock only.

### 3.5 Isolated working directories are created but not consistently cleaned

- ToolForge workdir `artifacts/toolforge/<run_id>/sandbox` is created and reused.
- Patch worktree `artifacts/worktrees/<run_id>` is removed only if a new run reuses the same path (`create_isolated_copy` removes a stale one at creation). There is no end-of-run cleanup.
- Over time these accumulate source copies, binaries and artifacts.

### 3.6 Documentation drift

`docs/PLAN.md` §9.1 states: "no network, no writes, 5 s CPU cap, 256 MB". Actual: timeout and process isolation only. See `docs/TOOLFORGE.md` §12 for the full drift table.

A documented control that is not implemented is a false assurance. This should be corrected before any external review.

### 3.7 What is already good

- Model output is schema-validated; it cannot become a command or source file.
- `PathPolicy` rejects absolute paths, `..` traversal, symlink escape (via `resolve()`), and disallowed extensions.
- `PathPolicy.validate_command` rejects shell metacharacters and only allows `python [args] <script>.py` or a `.cu` path. It does **not** allow `python -c` or `python -m`.
- `PatchPolicy` forbids new files, deletions, renames and `/dev/null`; only existing files inside the repository may be modified.
- Patch promotion is backup-first, hash-verified and rollback-capable (`patch_ops.py`).
- ToolForge builds from a fixed template and AST-scans the result.
- The bundled MCP server is read-only and allowlisted; its environment is scrubbed.
- Every run carries `source_mode` and the verifier refuses `PASS` on fixture evidence.

---

## 4. Severity ranking

| Severity | Finding | Affected surfaces |
|---|---|---|
| **P0** | Full environment (credentials) inherited by repository code | Training benchmark, config override, verifier, CUDA, Nsight |
| **P0** | Benchmark scripts run in the original repository | Training benchmark, config override |
| **P0** | Timeouts do not terminate process trees | All subprocess surfaces |
| **P1** | No memory/CPU/PID/disk limits | All subprocess surfaces |
| **P1** | Documented controls not implemented | `PLAN.md` §9, reviewers |
| **P1** | Isolated dirs and worktrees not cleaned per run | ToolForge, patch/verify |
| **P2** | No structured execution audit log | All surfaces |
| **P2** | Desktop picker powershell surface | `catalog.py` (Windows, local-only) |
| **P2** | No explicit trusted/untrusted repository distinction in config | Whole system |

---

## 5. Hardening plan for WarpTrace 1.1

Ordered so each step is independently testable and does not require containers.

### Step 1 — Process lifecycle

- Replace `subprocess.run` timeout handling with `Popen` plus a process group:
  - POSIX: `start_new_session=True`, then `os.killpg(pgid, SIGKILL)` on timeout.
  - Windows: `CREATE_NEW_PROCESS_GROUP`, then `taskkill /PID <pid> /T /F` on timeout.
- A shared helper, e.g. `app/runtime/exec.py::run_bounded`, should be the only way a subprocess is started.
- Return structured termination: `exit_code`, `timed_out`, `duration_s`, `tree_killed`.

### Step 2 — Environment policy

- Define `SAFE_ENV_KEYS` (`SYSTEMROOT`, `WINDIR`, `PATH`, `PATHEXT`, `COMSPEC`, `CUDA_PATH`, `CUDA_HOME`) plus explicit per-run variables.
- Never pass `os.environ` to a repository-controlled process.
- Provide an explicit opt-in `WARPTRACE_INHERIT_ENV=true` for trusted local use, documented as unsafe.
- Audit that no secret name (`*_KEY`, `*_TOKEN`, `*_SECRET`, `*_PASSWORD`) can reach an untrusted process.

### Step 3 — Repository isolation

- Run benchmark and config-override executions in a per-run isolated copy (`artifact_root/worktrees/<run_id>`), not `repo_root`.
- Treat the original repository as read-only during the whole run.
- Apply the same patch policy to the isolated copy.

### Step 4 — Resource limits

- POSIX: `resource.setrlimit` in `preexec_fn`:
  - `RLIMIT_AS` (memory),
  - `RLIMIT_CPU` (CPU seconds),
  - `RLIMIT_NPROC` (process count),
  - `RLIMIT_FSIZE` (output size).
- Windows: Job Object with `JOB_OBJECT_LIMIT_PROCESS_MEMORY`, `JOB_OBJECT_LIMIT_ACTIVE_PROCESS`, `JOB_OBJECT_LIMIT_JOB_MEMORY`. If that is too much for 1.1, document the limitation explicitly and fail closed for untrusted mode.
- Enforce output caps by truncating captured streams rather than relying on the child.

### Step 5 — Audit log

Write one JSONL record per execution to `artifacts/<run_id>/executions.jsonl`:

```json
{
  "execution_id": "...",
  "run_id": "...",
  "tool": "run_training_benchmark",
  "argv": ["python", "train.py", "..."],
  "cwd": "...",
  "env_keys": ["PATH", "SYSTEMROOT"],
  "pid": 1234,
  "started_at": "...",
  "duration_s": 12.4,
  "exit_code": 0,
  "timed_out": false,
  "tree_killed": false,
  "stdout_bytes": 2048,
  "stderr_bytes": 0
}
```

Redact argument values that look like secrets; never log environment values.

### Step 6 — Permission model

- Add an explicit `trusted_repo: bool` (or `execution_profile: "trusted-local" | "untrusted"`) to the run request and settings.
- In `untrusted` mode:
  - require the isolated copy;
  - require the environment allowlist;
  - require resource limits;
  - require approval before any execute/mutate operation;
  - deny network by default (container tier).
- In `trusted-local` mode, preserve current convenience but log the decision.

### Step 7 — Tests

Add the adversarial matrix in §6 as real tests, not manual checks.

---

## 6. Adversarial test matrix

| Area | Case | Expected |
|---|---|---|
| Path | `../../.ssh/id_rsa` | Rejected by `PathPolicy`. |
| Path | Absolute path `/etc/passwd` or `C:\Windows\...` | Rejected. |
| Path | Symlink inside repo pointing outside | Rejected after `resolve()`. |
| Command | `python train.py; curl evil` | Rejected by metacharacter check. |
| Command | `python -c "import os"` | Rejected by allowlist. |
| Command | `python -m http.server` | Rejected by allowlist. |
| Command | `python ../../evil.py` | Rejected by `require_existing`. |
| Forged tool | `import os` / `os.system` | Rejected by AST scan. |
| Forged tool | `open(...)`, `eval`, `__import__`, `__subclasses__` | Rejected. |
| Forged tool | Binding `os.environ.secret` | Rejected before process start. |
| Forged tool | Division by zero in actual case | Sandbox rejects; tool not registered. |
| Forged tool | Timeout with infinite loop | Process killed; tree killed after Step 1. |
| Forged tool | Grandchild process after timeout | No survivor after Step 1. |
| Sandbox | Memory bomb | Bounded after Step 4. |
| Sandbox | Fork bomb | Bounded after Step 4. |
| Sandbox | 10 MB stdout | Truncated; contract still validated. |
| Training | Script reads `FRONTIER_API_KEY` from env | Must be absent after Step 2. |
| Training | Script writes outside repo | Must fail after Step 3/4. |
| Training | Script modifies original repo | Must not happen after Step 3. |
| Patch | New file hunk | Rejected by `PatchPolicy`. |
| Patch | Delete / rename | Rejected. |
| Patch | `/dev/null` header | Rejected. |
| Evidence | Fixture measurement yields PASS | Forced to `INCONCLUSIVE`. |
| MCP | Call a tool not on the allowlist | Rejected by `MCPToolAccess`. |
| MCP | Server advertises no allowed tools | Hard error, not silent. |

---

## 7. Optional isolated execution tier (after 1.1)

Only start this if the trust model requires executing untrusted repositories. Keep it additive: ToolForge keeps its narrow DSL path, and the container tier is used for built-in execution (training, CUDA, profiling).

Minimum bar for a container backend:

- one container or job per execution, never shared;
- CPU, memory, PID and disk quotas;
- network disabled by default, explicit allowlist when needed;
- repository mounted read-only except a designated writable workspace;
- no host environment passed in; dependencies installed from a lockfile, not ad hoc;
- deterministic teardown and artifact extraction;
- human approval for sensitive operations;
- container configuration treated as part of the security boundary (no `--privileged`, no host network, no host PID, no Docker socket mount).

Docker/Podman is the pragmatic first backend. E2B/Firecracker is a later option if managed or stronger isolation is needed. Do not claim a container is a complete security guarantee; mounts, capabilities, user namespace and network policy determine the real boundary.

---

## 8. Acceptance criteria — WarpTrace 1.1

1. `docs/PLAN.md` §9 no longer claims controls that do not exist; this file and `docs/TOOLFORGE.md` are the accurate references.
2. Every subprocess call goes through one audited helper with an explicit policy object (env, cwd, limits, timeout).
3. Timeouts terminate the whole process tree on Windows and POSIX.
4. Repository-controlled processes receive an allowlisted environment with no credentials.
5. Benchmark and config-override execution run in an isolated copy; the original repository is read-only during a run.
6. Resource limits are enforced on at least the primary platform, or the gap is documented and untrusted mode fails closed.
7. Execution audit records exist for every run.
8. The adversarial matrix in §6 passes in CI (fixture mode where needed).
9. The existing suite remains green: 254 passed, 1 skipped (CUDA/Nsight skip on a host without `nvcc`).
10. ToolForge still builds, sandbox-tests, registers and executes a numeric tool with no regression.

Only after these are true should WarpTrace 1.2 add a container-backed execution tier.

---

## 9. What not to do yet

- Do not add arbitrary Python generation.
- Do not add unrestricted terminal access.
- Do not add ad-hoc `pip install`.
- Do not introduce Docker before the P0 items above are fixed; a container around a credential-leaking, process-tree-leaking host path hides the problem rather than solving it.
- Do not weaken the ToolForge AST scan to make new DSL operations easier.
- Do not build a cloud multi-tenant execution platform for a single-user local product.

---

## 10. One-paragraph summary for a colleague

WarpTrace's model-facing path is sound: the model cannot author code or commands, and ToolForge is a narrow fixed-template numeric sandbox. The weak point is host execution of repository code. Training benchmarks and config overrides run in the original repository, as the WarpTrace user, with the full process environment (including provider API keys), and timeouts kill only the direct child with no memory/CPU/PID/disk limits. The 1.1 priority is to centralize subprocess execution behind a policy-controlled helper, scrub the environment, run repository code in an isolated copy, kill process trees on timeout, enforce resource limits where the platform allows, clean per-run directories, and add execution audit logs plus adversarial tests. Documentation must be corrected first so no one relies on controls that are not implemented. A container tier is justified only if WarpTrace will execute untrusted repositories.
