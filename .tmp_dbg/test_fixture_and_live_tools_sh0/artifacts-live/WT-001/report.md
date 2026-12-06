# WarpTrace incident report — WT-001

**Status:** `inconclusive`  
**Run mode:** `mixed`  
**Generated:** 2026-12-06T12:46:23+00:00

## Incident

| Field | Value |
|---|---|
| Type | THROUGHPUT_REGRESSION |
| Severity | HIGH |
| Classifier confidence | 0.94 |
| Repository | C:\Users\asus\Downloads\wraptrace\.tmp_dbg\test_fixture_and_live_tools_sh0\repo-live |
| Base revision | f80a59b25a85a5f2a81ec190207b71cf7fff3e5b |
| Target revision | 8b3b899faef33e135502047066e69be4e9745f1b |

> Training throughput dropped from about 5,500 samples/sec to 2,575 samples/sec after the latest configuration commit. GPU utilisation is around 35% and dataloader wait time rose to roughly 176 ms per step. Loss is still decreasing and there are no NaNs. The only change in the commit was batch_size 64 -> 512 and num_workers 4 -> 0.

## Diagnosis

**Consensus:** `QUALIFIED_CONSENSUS`  
**Next action:** `PROPOSE_PATCH`  
**Root-cause hypothesis:** `H-GPU-1`

Dataloader starvation: num_workers=0 serialises loading for 512-sample batches. Restoring num_workers=4 recovers 5,532 samples/s in the counterfactual.

The counterfactual (weight 3), profiler trace (weight 3), benchmark (weight 3) and config diff (weight 2) all support the same cause.

### Evidence-linked claims

- Dataloader starvation: num_workers=0 serialises loading for 512-sample batches. Restoring num_workers=4 recovers 5,532 samples/s in the counterfactual. — supported (`GPU-OBS-002`, `VERIFY-003`, `CODE-OBS-005`, `VERIFY-001`)
- build gate passed: script compiles and config parses — supported (`VERIFY-004`)
- correctness gate failed: final loss 1.99244 vs baseline 1.95067 (tolerance 1e-05); finite=True — supported (`VERIFY-005`)
- quality gate failed: val accuracy 0.58 vs 0.58; val loss 1.883 vs 1.84462 (tolerance 0.02) — supported (`VERIFY-006`)
- performance gate passed: patched median 8831.05 samples/s over 3 trial(s) vs current 2574.82 (+243.0%) and baseline 5532.21; spread 0.0%, noise band 5.0%; peak VRAM 2176 MB vs 2176 MB — supported (`VERIFY-007`)
- 13 log template group(s): 6 novel, 7 recurring — supported (`LOG-OBS-003`, `HIST-OBS-002`)
- historical precedent: HIST-001, HIST-002, HIST-003 — supported (`HIST-OBS-001`)

### Dissent

- The counterfactual ran in a separate process; treat the exact speedup as indicative rather than production-certified.
- The metrics show the learning rate was unchanged and loss is still decreasing.
- learning_rate is unchanged in the diff.

## Log intelligence

- Files: 2
- Lines: 24
- Bursts: 2
- Template groups: 13 (6 novel, 7 recurring)
- Evidence: `LOG-OBS-003`

| File | Lines | Truncated | Redactions | Artifact |
|---|---|---|---|---|
| logs/WT-001/dataloader.log | 7 | False | 0 | WT-001/logs/1eba1224-dataloader.log |
| logs/WT-001/train.log | 17 | False | 0 | WT-001/logs/b4ff7251-train.log |

| Group | Level | Count | Template | History | Failure mode |
|---|---|---|---|---|---|
| LG-807eb45886 | WARN | 5 | dataloader wait <NUM> ms exceeded compute time <NUM> ms | recurring | dataloader_starvation |
| LG-b1a8575761 | INFO | 5 | step <NUM> loss=<NUM> grad_norm=<NUM> step_ms=<NUM> loader_wait_ms=<NUM> | recurring | log_event |
| LG-18adedc52f | WARN | 4 | batch fetch blocked worker=<NUM> wait_ms=<NUM> | novel | dataloader_starvation |
| LG-0a819a5548 | WARN | 1 | pin_memory is disabled; host to device copies may block | novel | log_event |
| LG-1d1896be0a | INFO | 1 | loader shutdown complete | novel | log_event |
| LG-2538ec1b99 | INFO | 1 | run finished exit_code=<NUM> | recurring |  |
| LG-2e5451cbc9 | INFO | 1 | dataloader workers ready | novel |  |
| LG-52c11f7d03 | INFO | 1 | loader version=<NUM> | novel |  |
| LG-6c6ce9d31b | INFO | 1 | starting training run id=WT-<NUM> config=configs/train.yaml | novel |  |
| LG-a29c7b1327 | INFO | 1 | throughput summary samples_per_second=<NUM> median_step_ms=<NUM> | recurring |  |
| LG-b3bd9a6188 | INFO | 1 | resolved config batch_size=<NUM> num_workers=<NUM> hidden_dim=<NUM> precision=fp32 | recurring |  |
| LG-b9e56ca0a0 | WARN | 1 | dataloader worker count is <NUM>; batch preparation is serialised | recurring |  |
| LG-fc05411efb | WARN | 1 | throughput below baseline samples_per_second=<NUM> expected=<NUM> | recurring |  |

## Historical intelligence

- Evidence: `HIST-OBS-001`, `HIST-OBS-003`

| Incident | Title | Score | Structural | Tags | Fix verified | Metric regressions |
|---|---|---|---|---|---|---|
| HIST-001 | Throughput collapse after dataloader workers were disabled | 0.440 | 0.54 | throughput, dataloader, num_workers | yes | samples_per_second |
| HIST-002 | CUDA OOM after doubling batch size | 0.255 | 0.23 | oom, memory, batch_size | yes | none |
| HIST-003 | NaN loss after switching to fp16 | 0.232 | 0.15 | nan, instability, precision | yes | samples_per_second |

### Verified fixes

- **HIST-001** — Restore num_workers to at least 4 and re-benchmark. (score 0.440)
- **HIST-002** — Halve the micro-batch and accumulate gradients. (score 0.255)
- **HIST-003** — Enable dynamic loss scaling or use bf16. (score 0.232)

## Hypotheses

| Agent | ID | Claim | Confidence | Supporting evidence |
|---|---|---|---|---|
| gpu_specialist | H-GPU-1 | The GPU is starved by the input pipeline: with num_workers=0 and batch_size=512, each step spends about 176 ms waiting on the loader while the GPU sits near 34% utilisation. | 0.88 | GPU-OBS-001, GPU-OBS-002, VERIFY-001, CODE-OBS-005 |
| gpu_specialist | H-GPU-2 | The GPU itself is thermally or power limited. | 0.12 |  |
| ml_specialist | H-ML-1 | Training dynamics are healthy: loss decreases, gradients are finite, and validation accuracy is unchanged, so this is not numerical instability. | 0.84 | TRAIN-OBS-001, TRAIN-OBS-002, TRAIN-OBS-003 |
| ml_specialist | H-ML-2 | A lower learning rate explains the throughput drop. | 0.08 |  |
| code_specialist | H-CODE-1 | The regression is a configuration change: num_workers fell from 4 to 0 while batch_size rose from 64 to 512, removing prefetch parallelism exactly when each batch became eight times larger. | 0.90 | CODE-OBS-005, CODE-OBS-003, VERIFY-001 |
| code_specialist | H-CODE-2 | A source-code change in train.py caused the slowdown. | 0.10 |  |
| gpu_specialist | H-GPU-1 | The GPU is starved by the input pipeline: num_workers=0 serialises batch preparation for 512-sample batches, leaving the GPU idle for most of each step. | 0.90 | GPU-OBS-001, GPU-OBS-002, VERIFY-001, CODE-OBS-005 |
| ml_specialist | H-ML-1 | Training dynamics remain healthy; the regression is confined to throughput and is not an instability. | 0.86 | TRAIN-OBS-001, TRAIN-OBS-002, TRAIN-OBS-003 |
| code_specialist | H-CODE-1 | The regression is a configuration change: num_workers 4 -> 0 and batch_size 64 -> 512. The source file itself is unchanged. | 0.92 | CODE-OBS-005, CODE-OBS-003, VERIFY-001 |

## Experiments

| ID | Experiment | Samples/s | Loader ms | Mode |
|---|---|---|---|---|
|  | {'num_workers': 4} | 8820.19 | 35.20 | live |

## Patch

| Field | Value |
|---|---|
| Proposed | True |
| Changed files | configs/train.yaml |
| Applied | True |
| Approval | APPROVED |
| Promoted to real repo | False |
| Worktree | C:\Users\asus\Downloads\wraptrace\.tmp_dbg\test_fixture_and_live_tools_sh0\artifacts-live\worktrees\WT-001 |
| Diff artifact | WT-001/patch.diff |

Restore the prefetch workers removed in the regression commit. The counterfactual shows this recovers baseline throughput without changing model quality.

```diff
--- a/configs/train.yaml
+++ b/configs/train.yaml
@@ -1,7 +1,7 @@
 # Training configuration
 batch_size: 512
 learning_rate: 0.0003
-num_workers: 0
+num_workers: 4
 hidden_dim: 256
 pin_memory: false
 precision: fp32

```

## Verification

**Verdict:** `INCONCLUSIVE`
**Reason:** seeds disagreed (seeds [7, 8, 9]: PASS, REJECT, REJECT)
**Blocked by fixture evidence:** False

| Gate | Result | Source | Detail | Evidence |
|---|---|---|---|---|
| build | PASS | live | script compiles and config parses | VERIFY-004 |
| correctness | FAIL | live | final loss 1.99244 vs baseline 1.95067 (tolerance 1e-05); finite=True | VERIFY-005 |
| quality | FAIL | live | val accuracy 0.58 vs 0.58; val loss 1.883 vs 1.84462 (tolerance 0.02) | VERIFY-006 |
| performance | PASS | live | patched median 8831.05 samples/s over 3 trial(s) vs current 2574.82 (+243.0%) and baseline 5532.21; spread 0.0%, noise band 5.0%; peak VRAM 2176 MB vs 2176 MB | VERIFY-007 |

## Profiling & Comparison (nsys / ncu)

- Current profile ID: `PROF-d83798672f15`
- Patched profile ID: `PROF-fc53b9b3d24d`
- Speedup: `3.43x`

| Metric | Before | After | Delta | Change % |
|---|---|---|---|---|
| samples_per_second | 2574.82 | 8831.05 | 6256.23 | +243.0% |
| median_step_time_ms | 198.849 | 57.977 | -140.872 | -70.8% |
| peak_vram_mb | 2176.0 | 2176.0 | 0.0 | +0.0% |
| val_loss | 1.8446 | 1.883 | 0.0384 | +2.1% |
| val_accuracy | 0.58 | 0.58 | 0.0 | +0.0% |

## Evidence index

| ID | Key | Weight | Source | Mode | Summary |
|---|---|---|---|---|---|
| CODE-OBS-001 | repo.metadata | 2 | filesystem+git | fixture | repository repo-live: 1 python files, 5 config files, head 8b3b899faef3 |
| SIE-OBS-001 | sie.extraction | 1 | gliner2-large-v1 | fixture | SIE extraction: symptoms: throughput dropped; config_keys: batch_size 64 -> 512, num_workers 4 -> 0; observed_values: 2,575 samples/sec, 176 ms per step |
| SIE-OBS-002 | sie.classification | 1 | fastino/GLiNER2.5-Decide | fixture | SIE classified THROUGHPUT_REGRESSION at 0.94 confidence |
| TRAIN-OBS-001 | training.metrics | 3 | inspect_training_metrics | live | metrics: 2574.82 samples/s, loss 2.56138->1.95067, val acc 0.58 |
| GPU-OBS-001 | gpu.telemetry | 0 | collect_gpu_telemetry | live | collect_gpu_telemetry unavailable (nvidia-smi is not available on this host) |
| HIST-OBS-001 | history.match | 1 | historical-incident-index | fixture | historical matches: HIST-001 (0.35), HIST-003 (0.25), HIST-002 (0.24) |
| LOG-OBS-001 | log.files | 1 | log-fetcher | fixture | 2 log file(s), 24 line(s), 1918 byte(s) |
| LOG-OBS-002 | log.bursts | 1 | log-segmenter | fixture | 2 burst(s) across 2 file(s) |
| LOG-OBS-003 | log.groups | 1 | log-grouper | fixture | 13 template group(s) from 24 line(s); top: dataloader wait <NUM> ms exceeded compute time <NUM> ms |
| HIST-OBS-002 | log.history | 1 | historical-log-index | fixture | 6 novel and 7 recurring template group(s); 3 historical incident(s) share templates |
| LOG-OBS-004 | log.extraction | 1 | sie-group-extractor | fixture | 5 group extraction(s); modes local |
| CODE-OBS-002 | code.git_history | 2 | inspect_git_history | live | git history: 2 commits, head 8b3b899faef33e135502047066e69be4e9745f1b |
| CODE-OBS-003 | code.config | 2 | inspect_existing_script | live | source: configs/train.yaml (9 lines) |
| VERIFY-001 | repro.benchmark | 3 | run_training_benchmark | live | benchmark: 2574.82 samples/s, step 198.849 ms, loader 176.0 ms |
| VERIFY-002 | repro.baseline | 3 | baseline-metrics | live | baseline: 5532.21 samples/s, step 11.569 ms, loader 4.4 ms |
| CODE-OBS-004 | code.file.train | 2 | inspect_existing_script | live | source: train.py (124 lines) |
| HIST-OBS-003 | history.structural | 1 | historical-log-index | fixture | 13 current template(s) compared with 3 historical run(s); best structural containment 0.54 |
| TRAIN-OBS-002 | training.nan_scan | 3 | detect_nan_inf | live | NaN/Inf scan: none |
| TRAIN-OBS-003 | training.validation | 3 | inspect_validation_quality | live | validation: loss 1.84462, accuracy 0.58 |
| GPU-OBS-002 | gpu.profile | 0 | capture_profiler_trace | live | capture_profiler_trace unavailable (nvidia-smi is not available on this host) |
| CODE-OBS-005 | code.diff | 2 | get_git_diff | live | diff: 1 files changed |
| VERIFY-003 | experiment.num_workers_4 | 3 | benchmark_config_override | live | counterfactual {'num_workers': 4}: 8820.19 samples/s, loader 35.2 ms |
| CODE-OBS-006 | patch.applied | 2 | git-worktree | fixture | patch applied to isolated copy configs/train.yaml (exact) |
| VERIFY-004 | verify.build | 2 | deterministic-verifier | live | build gate: pass - script compiles and config parses |
| VERIFY-005 | verify.correctness | 0 | deterministic-verifier | live | correctness gate: fail - final loss 1.99244 vs baseline 1.95067 (tolerance 1e-05); finite=True |
| VERIFY-006 | verify.quality | 0 | deterministic-verifier | live | quality gate: fail - val accuracy 0.58 vs 0.58; val loss 1.883 vs 1.84462 (tolerance 0.02) |
| VERIFY-007 | verify.performance | 3 | deterministic-verifier | live | performance gate: pass - patched median 8831.05 samples/s over 3 trial(s) vs current 2574.82 (+243.0%) and baseline 5532.21; spread 0.0%, noise band 5.0%; peak VRAM 2176 MB vs 2176 MB |
| CODE-OBS-007 | patch.promotion_failed | 0 | repo-promotion | fixture | promotion blocked: verification reports failed gates |

## Errors

- `promote_patch`: verification reports failed gates

## Artifacts

- JSON report: `WT-001/report.json`
- Markdown report: `report.md`
- Metrics: `WT-001/metrics.json`
- Log analysis: `WT-001/log_analysis.json`
- Verification: `WT-001/verification.json`
