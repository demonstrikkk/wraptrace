# Live test — MSDeformAttn CUDA kernel

> **2026-12-06 note.** `MSDEFORM-LIVE-001` predates the adaptive pipeline
> (`plan_gate`, `delegate_specialists`, `replan_check`/`replan`). The recorded
> run is still valid evidence for the SIE/LLM/tool boundaries, but it did not
> traverse the planner or delegation stages. It cannot be rerun here without a
> CUDA GPU, so it is kept as a historical probe, not a current-pipeline run.

A complete, live run of the WarpTrace pipeline against a hand-written CUDA
multi-scale deformable attention kernel that is both incorrect and slow.

- **Run id:** `MSDEFORM-LIVE-001`
- **Date:** 2026-12-02
- **Modes:** `{'run_mode': 'live', 'sie': 'live', 'llm': 'live', 'tools': 'live'}`
- **SIE:** classification, extraction, embeddings, reranking
- **LLM:** `deepseek-ai/DeepSeek-V4.1-Flash-1017` through SIE's OpenAI-compatible endpoint
- **Tools:** live (GPU/telemetry tools report `unavailable`; there is no NVIDIA GPU on this host)
- **Approval:** auto-approved for the probe; never reached because no patch was proposed

## Result

```
status: completed
consensus: QUALIFIED_CONSENSUS
root cause: H-CODE-1
next action: RECOMMEND
patch proposed: false
verification verdict: none
evidence items: 13
```

The run did **not** emit corrected code. That is the pipeline working as designed,
not a failure to finish.

## Why no patch

The consensus gate permits `PROPOSE_PATCH` only when the root hypothesis is
supported by at least one **weight-3 measurement** and at least one repository
fact. This run contained no weight-3 evidence:

| Evidence | Weight | State |
| --- | --- | --- |
| `training.metrics` | 3 | unavailable (no metrics recorded) |
| `repro.benchmark` | 3 | unavailable (no training command) |
| `gpu.telemetry` | 3 | unavailable (no `nvidia-smi`) |
| `gpu.profile` | 3 | unavailable (no profiler) |

The consensus therefore downgraded `PROPOSE_PATCH` to `RECOMMEND` and produced a
verification plan instead of a diff. This host has an Intel Iris Xe GPU, no CUDA
toolkit and no WSL GPU passthrough, so a kernel measurement was not possible.

## What the live team found

Root cause `H-CODE-1` (support weight 6, confidence 0.82), with `H-CODE-2` as the
complementary growth term:

1. **Transposed value addressing.** `value` is indexed as
   `((d * num_heads + h) * S_l + y * W + x)` instead of
   `((level_offset + y * W + x) * num_heads + h) * head_dim + d`.
2. **Transposed output addressing.** Written as `(d * num_heads + h) * num_queries + q`
   instead of `(q * num_heads + h) * head_dim + d`.
3. **H/W swapped.** `spatial_shapes[2*l]` is `H_l`, but it is used as width.
4. **Missing half-pixel offset.** No `-0.5` for `align_corners=False`, and `(int)`
   truncates toward zero instead of `floorf`.
5. **Edge clamping instead of zero padding** for out-of-range samples.
6. **Attention weight applied twice** (`weight * interp` where `interp` already
   contains `weight`), so contributions scale by `weight^2`.
7. **Performance:** uncoalesced d-major gathers, O(levels²) prefix-sum
   recomputation from global memory, a no-op `__powf` per point, and two
   `cudaDeviceSynchronize()` calls per launch.

The throughput half stayed explicitly unresolved: the reported 5× A100 gap has no
local measurement, and the team refused to attribute it.

## Files

| Path | Contents |
| --- | --- |
| `incident.json` | incident submitted to the pipeline |
| `repo/` | real git repository containing the kernel (`csrc/ms_deform_attn.cu`) |
| `run_msdeform_live.py` | live runner (SIE key is read from `.env.real-backup`, never written) |
| `artifacts/MSDEFORM-LIVE-001/` | `report.json`, `report.md`, `events.jsonl`, `manifest.json`, `metrics.json` |
| `live_run/transcript.json` | events, report, tool results, elapsed time |
| `live_run/stdout.txt` | console transcript of the successful run |
| `live_run/final_report.json` | copy of the JSON report |
| `live_run/attempt1_parse_failure/` | first attempt, stopped by two live-output parsing issues |
| `reference_fix/` | **manual** corrected kernel, not pipeline output |
| `verify_reference_math.py` | NumPy check: broken maths fails at 1 level/1 point; corrected maths matches the reference exactly |

## Live-mode defects found and fixed during the probe

The first attempt exposed two real robustness gaps, both fixed in the product
code and covered by tests:

- `sie_model_extractor = "gliner2-large-v1"` is rejected by the live catalogue
  (`MODEL_NOT_FOUND`). `LiveSIE` now resolves the short fixture name to
  `fastino/gliner2-large-v1`; fixtures keep their recorded keys.
- Live models return near-miss enum labels (`DISPUTE` for `DISPUTES`,
  `ACCEPTED` for `ACCEPT`). `app/models/choices.py` normalises case, separators
  and declared aliases before the strict `Literal` check. An unknown label is
  still rejected.
- An empty consensus reply now gets one bounded retry instead of ending the run.
- `.cu`, `.cuh`, `.c`, `.cc`, `.cpp`, `.h` and `.hpp` are now inspectable and
  patchable, so a GPU source file is not blocked by the extension policy.

## How to make the pipeline author and verify its own patch

Supply a harness the deterministic verifier can run:

- `train.py --config configs/train.yaml --max-steps N --seed S --out metrics.json`
- `configs/train.yaml`
- `runs/baseline/metrics.json`
- `metrics.json` fields: `samples_per_second`, `val_loss`, `val_accuracy`,
  `peak_vram_mb`

On a CUDA host, `train.py` can compile `csrc/ms_deform_attn.cu` and benchmark it.
Once the four gates produce a real measurement, the consensus gate can authorize
`PROPOSE_PATCH`, and the existing patch → approval → apply → verify path runs.

## Reproduce

```powershell
.\venv\Scripts\python.exe live_tests\run_msdeform_live.py
```
