# ISSE DEKH AARAV

Pass-on note for **Aarav** — the CUDA/GPU owner on this task.

Read this before touching anything. It records what is already true, what is
still missing, and the exact contract the rest of WarpTrace expects. It is
deliberately blunt about what is *not* done yet.

---
#
## 1. What this task is

Make WarpTrace able to **independently reproduce, measure, propose and verify a
real CUDA fix** for the hand-written multi-scale deformable attention kernel in
`live_tests/msdeform/`.

The architecture does **not** change. The existing pipeline stays exactly as it
is:

- intake / classification / extraction / retrieval
- three-specialist investigation (GPU, ML, code)
- cross-critique, specialist response, consensus
- weight-3 evidence requirement before `PROPOSE_PATCH`
- approval gate
- `git apply` in an isolated worktree
- four deterministic verification gates: `build`, `correctness`, `quality`,
  `performance`
- repair retry limit
- final report

The missing piece is not orchestration. It is **measurement**. The pipeline
already refuses to propose a patch without a real measurement, and it is right
to refuse. Give it a real measurement and the existing patch → approval → apply
→ verify path runs unchanged.

---

## 2. Honest current status

| Item | Status |
| --- | --- |
| Live pipeline run on the kernel | **Done** — `MSDEFORM-LIVE-001` |
| SIE classification / extraction / embeddings / reranking | **Live, real key** |
| Specialists, critique, response, consensus | **Live model** |
| Root cause diagnosed | **Yes** — `H-CODE-1` + `H-CODE-2` |
| Consensus outcome | `QUALIFIED_CONSENSUS`, next action `RECOMMEND` |
| Patch proposed by the pipeline | **No** — correctly refused |
| Verification verdict | **None** — no gates ran |
| Runnable PyTorch/CUDA harness | **Not built yet** |
| Genuine GPU baseline metrics | **Not captured** — this host has no CUDA |
| Manual reference fix | Exists, but it is **not** pipeline output and **not** CUDA-verified |

### Why no patch was produced

`PROPOSE_PATCH` is gated on the root hypothesis carrying at least one
**weight-3 measurement** (see `app/evidence/ledger.py`:
`measurement = 3`, `repository = 2`, `extraction = 1`, `assertion = 0`).

This run had four weight-3 sources and all four were `unavailable`:

| Evidence | Weight | State |
| --- | --- | --- |
| `training.metrics` | 3 | unavailable — no metrics recorded |
| `repro.benchmark` | 3 | unavailable — no training command |
| `gpu.telemetry` | 3 | unavailable — no `nvidia-smi` |
| `gpu.profile` | 3 | unavailable — no profiler |

The host has an **Intel Iris Xe** GPU, **no NVIDIA GPU**, **no CUDA toolkit**,
and **no WSL GPU passthrough**. The consensus therefore downgraded
`PROPOSE_PATCH` to `RECOMMEND` and produced a verification plan instead of a
diff. That is the designed behaviour, not a failure to finish.

**Do not "fix" this by relaxing the gate.** Fix it by producing a measurement on
a machine that can measure.

---

## 3. What the live team concluded (the target of the fix)

Root cause `H-CODE-1` (support weight 6), with `H-CODE-2` as the complementary
growth term. The defects, in the order they matter:

1. **Value addressing is transposed.** The kernel uses
   `(d * num_heads + h) * S_l + y * W + x`; the contract is
   `((level_offset + y * W + x) * num_heads + h) * head_dim + d`.
2. **Output addressing is transposed.** The kernel writes
   `(d * num_heads + h) * num_queries + q`; the contract is
   `(q * num_heads + h) * head_dim + d`.
3. **H and W are swapped.** `spatial_shapes[2*l]` is `H_l`, but it is used as
   the width.
4. **Half-pixel offset missing.** `align_corners=False` needs `x = loc * W - 0.5`
   and `floorf`, not a cast that truncates toward zero.
5. **Edge clamping instead of zero padding.** Out-of-level samples must
   contribute zero.
6. **Attention weight applied twice** — `weight * interp` where `interp`
   already contains `weight`, so contributions scale by `weight²`. This is why
   the error grows with `num_points` while the 1-point case still fails on
   layout alone.
7. **Performance:** uncoalesced d-major gathers, O(levels²) prefix-sum
   recomputation from global memory, a no-op `__powf(1.0f, 2.0f)` per point, and
   two `cudaDeviceSynchronize()` calls per launch.

The throughput half of the report was left explicitly unresolved because there
was no local measurement. **Keep it unresolved until you measure it.**

---

## 4. Repository map

```
live_tests/
  run_msdeform_live.py              live runner used for MSDEFORM-LIVE-001
  msdeform/
    README.md                       run record and reproduction notes
    incident.json                   incident payload
    repo/                           REAL nested git repo under test
      csrc/ms_deform_attn.cu        the broken kernel
      README.md                     tensor contract + known symptoms
    artifacts/MSDEFORM-LIVE-001/    report.json, report.md, events.jsonl,
                                    manifest.json, metrics.json
    live_run/                       transcript.json, stdout.txt, final_report.json
    live_run/attempt1_parse_failure/ first attempt (enum/empty-output bugs)
    reference_fix/                  MANUAL corrected kernel — not pipeline output
    verify_reference_math.py        NumPy check of the index/interpolation maths
```

Important: `live_tests/msdeform/repo/` is its **own git repository**. The outer
WarpTrace repo does not track its contents. Any harness you add to the repo
under test must be committed **inside that nested repo**, because
`app/nodes/apply.py` creates the verification worktree with
`git worktree add --detach <target>` from the committed tree. Uncommitted files
do not appear in the worktree and the verifier will not see them.

---

## 5. What you must build (the actual work)

The user's target layout is below. Put the source of truth in the nested repo
(`live_tests/msdeform/repo/`), because that is what the verifier runs.

```
repo/
  train.py                     # harness entry point the verifier calls
  configs/train.yaml
  reference/pytorch_reference.py
  tests/test_correctness.py
  runs/baseline/metrics.json   # captured BEFORE any patch
  benchmarks/benchmark.py
```

### 5.1 `train.py` contract (do not change the CLI)

`app/verification/verifier.py` invokes exactly:

```
python train.py --config configs/train.yaml --max-steps N --seed 7 --out <artifact path>
```

with `cwd` set to the worktree and a hard timeout of
`settings.verifier_timeout_s` (default 180 s). The tool
`app/tools/gpu_tools.py::run_training_benchmark` instead runs the configured
`training_command` verbatim and then reads `runs/latest/metrics.json`, so
`train.py` must also update that file.

### 5.2 Metrics JSON keys the verifier reads

| Key | Used by | Meaning for a kernel |
| --- | --- | --- |
| `loss` (list, finite) | correctness | control training loss, must be continuous across the patch |
| `grad_norm` (list, finite) | correctness | control gradient norms |
| `val_loss` (float) | quality | kernel-vs-reference mean absolute error |
| `val_accuracy` (float) | quality | elementwise agreement within tolerance |
| `samples_per_second` (float) | performance | measured kernel throughput |
| `median_step_time_ms` (float) | performance | measured per-launch time |
| `peak_vram_mb` (float) | performance | `torch.cuda.max_memory_allocated()` |
| `dataloader_wait_ms` (float) | report | 0 for a kernel benchmark |

Suggested honest mapping (this is the important design decision):

- `loss` / `grad_norm` come from a tiny **control** readout trained on the
  PyTorch reference features, not on the CUDA kernel. The correctness gate
  means "did the patch break the harness or the optimisation loop". A kernel
  patch must not move this number, and with this mapping it cannot.
- `val_loss` / `val_accuracy` are the **kernel vs reference** comparison. The
  quality gate therefore measures the fix: a corrected kernel has lower error
  and higher agreement than the baseline.
- `samples_per_second` / `median_step_time_ms` / `peak_vram_mb` are real
  measurements from CUDA events and `torch.cuda`, never estimates.

Do **not** set `loss` to the kernel error. The correctness gate requires
`|patched_loss - baseline_loss| <= 1e-5` (continuity), so a fix would be
rejected for changing the number. Put correctness in `val_*`, where the quality
gate allows improvement.

### 5.3 Baseline capture (P0, must happen before the patched run)

```
python train.py --config configs/train.yaml --max-steps 25 --seed 7 --out runs/baseline/metrics.json
```

Commit `runs/baseline/metrics.json` in the nested repo. The verifier reads the
baseline from `ctx.repo_root/runs/baseline/metrics.json`, i.e. the live nested
repo, not the worktree.

### 5.4 When CUDA is unavailable

`train.py` must **not** write metrics and must **not** exit 0. Print a
machine-readable record to stderr and exit non-zero, e.g.:

```json
{"status": "blocked", "stage": "cuda", "reason": "torch.cuda.is_available() is False", "measured": false}
```

Suggested exit codes: `3` blocked by host, `4` compile failure, `5` non-finite
output. The verifier will then record the blocked stage as a failed gate with a
clear detail instead of a fake pass.

### 5.5 Reference implementation

`reference/pytorch_reference.py` must implement the published contract exactly:
batch size 1, `value[S][H][D]`, `spatial_shapes[L][2] = (H, W)`,
`sampling_loc[Q][H][L][P][2]` normalised `(x, y)`, `attn_weight[Q][H][L][P]`,
bilinear `align_corners=False`, zero outside the level. A vectorised gather
implementation is fine and preferable to `grid_sample` because the edge
semantics are explicit.

### 5.6 Correctness test

`tests/test_correctness.py` should:

- skip cleanly when CUDA is unavailable (never silently pass);
- compile the kernel and compare against the reference on at least three shapes:
  `L=1, P=1` (layout-only failure), `L=2, P=2`, `L=3, P=4`;
- assert max absolute error below a stated tolerance;
- assert finite output everywhere.

### 5.7 Benchmark

`benchmarks/benchmark.py` should report kernel latency and throughput for the
incident shape (`Q=20000, H=8, D=32, L=4, P=4`) plus at least one small shape.
Warm up, then take the median of repeated CUDA-event timings. Never report a
single cold launch as throughput.

---

## 6. How to make the pipeline actually emit the patch

The chain, once measurements exist:

1. Add `"training_command": "python train.py --config configs/train.yaml --max-steps 5 --seed 7"`
   to `live_tests/msdeform/incident.json`.
   The command must match `app/tools/policy.py::_ALLOWED_COMMAND` (plain
   `python <script>.py <args>`; no shell metacharacters, no absolute paths, no
   `..`).
2. Run the live pipeline:
   ```
   .\venv\Scripts\python.exe live_tests\run_msdeform_live.py
   ```
   On a CUDA host, `run_training_benchmark` writes real metrics to
   `runs/latest/metrics.json` and records a weight-3 `measurement` plus the
   weight-2 `repro.baseline` repository fact.
3. The root hypothesis now clears the support floor (3), so the consensus may
   choose `PROPOSE_PATCH`.
4. `app/nodes/patch.py` asks the frontier model for a **minimal diff against an
   existing file** (`.cu` is already in `ALLOWED_EXTENSIONS`).
5. The approval gate runs (set `approval_required` as appropriate).
6. `app/nodes/apply.py` creates a detached worktree at `target_sha or HEAD`,
   validates with `PatchPolicy`, then `git apply --check` and `git apply`
   (one `--recount` repair attempt allowed).
7. `run_verification` runs `build`, `correctness`, `quality`, `performance`
   against the worktree and compares to `runs/baseline/metrics.json`.
8. A `PASS` is only possible when every mandatory gate passed with **live**
   provenance. Fixture data can never produce `PASS`.

### Do not do these

- Do **not** treat `live_tests/msdeform/reference_fix/ms_deform_attn.cu` as an
  accepted solution. It is a human-authored hypothesis, never compiled, never
  run, never gated. At most, use it to sanity-check what the model proposes.
- Do **not** fabricate `runs/baseline/metrics.json`. If you cannot measure,
  leave it absent and report the blocked stage.
- Do **not** use NumPy validation as proof of CUDA correctness.
  `verify_reference_math.py` only validates the index arithmetic; it says
  nothing about the compiled kernel.
- Do **not** relax `SUPPORT_THRESHOLD`, the weight table, or the correctness
  gate to force a patch. That destroys the only thing that makes the result
  meaningful.

---

## 7. Definition of done

- [ ] Harness committed **inside** `live_tests/msdeform/repo/` (the nested repo).
- [ ] `runs/baseline/metrics.json` captured on the broken kernel and committed.
- [ ] Reference implementation matches the published contract and has a test.
- [ ] Correctness test fails on the broken kernel and passes on the fixed one.
- [ ] Benchmark reports the incident shape with medians of repeated timings.
- [ ] Blocked-host path exits non-zero, writes no metrics, and names the stage.
- [ ] Live pipeline run with `training_command` reaches `PROPOSE_PATCH`.
- [ ] The pipeline authors its **own** diff; `git apply` succeeds.
- [ ] All four gates run on live evidence; verdict and reason recorded.
- [ ] `report.json` / `report.md` show before/after numbers and link evidence.
- [ ] A deliberately bad patch is rejected by the gates (failure-path test).
- [ ] `ruff`, `mypy`, and the full `pytest` suite still pass.

---

## 8. Environment notes

- Use `venv\Scripts\python.exe`; the system Python lacks
  `langgraph.checkpoint.sqlite`.
- The live SIE key lives in the gitignored `.env.real-backup`. Never print it,
  never commit it.
- The SIE catalogue requires the full extractor id
  `fastino/gliner2-large-v1`; the live adapter aliases the short fixture name.
- The frontier model is `deepseek-ai/DeepSeek-V4.1-Flash-1017` through
  `https://api.superlinked.com/v1`.
- This host: Intel Iris Xe, no `nvcc`, no `nvidia-smi`, no `torch`. Nothing in
  section 5 can be run here. Get on a CUDA machine.

---

## 9. Product fixes already landed (do not regress)

The first live attempt exposed real robustness gaps; all are fixed and tested:

- `app/models/sie_live.py`: extractor alias `gliner2-large-v1` →
  `fastino/gliner2-large-v1`, used for extract/encode/score; fixtures unchanged.
- `app/models/choices.py` + strict `Literal` validators: near-miss enum labels
  (`DISPUTE` → `DISPUTES`, `ACCEPTED` → `ACCEPT`, lowercase, separators) are
  normalised; an unknown label is still rejected.
- `app/nodes/debate/consensus.py`: one bounded retry when the model returns an
  empty consensus reply.
- `app/tools/policy.py`: `.cu`, `.cuh`, `.c`, `.cc`, `.cpp`, `.h`, `.hpp` are
  inspectable and patchable.

Verification state at hand-off: `ruff` clean, `mypy` 84 files, **162 tests
passed**.

---

## 10. One-line summary

> The pipeline already diagnoses the kernel correctly and already refuses to
> patch without evidence. Your job is to give it real GPU evidence — build the
> harness, capture the baseline, keep the gates honest — and then let it write
> and prove its own fix.
