# ToolForge — Current Capability and Expansion Roadmap

**Status:** implemented and tested at commit `9500cd2` ("succesfull build 1.0"). Unchanged by the 2026-12-06 adaptive pipeline: the planner, delegation, memory, and replan stages do not alter Toolforge's expression grammar, sandbox, or registration contract.
**Audience:** maintainers and reviewers who need to know what ToolForge does today, what its security model actually is, and what could be added without turning WarpTrace into an unrestricted code-execution agent.

> **Short version:** ToolForge does not generate Python. It generates a small typed arithmetic expression, compiles it through a fixed template, statically scans the result, and runs it in a separate `python -I -S` process. It has no shell, no imports beyond `json`/`math`/`sys`, no filesystem API, no network API, and no package installation. That narrowness is the design, not a missing feature.

---

## 1. What ToolForge is

ToolForge is the dynamic tool-creation stage of the WarpTrace investigation debate. When the consensus orchestrator selects `FORGE_TOOL`, a specialist may propose a helper tool that does not already exist. ToolForge builds, validates, sandbox-tests, registers and executes that helper, then records its output as evidence.

It forges exactly one class of tool: **a pure numeric expression over values that already exist in the run**.

It does **not**:

- write or execute arbitrary Python;
- import third-party packages;
- read or write files;
- open sockets or call HTTP;
- run shell commands;
- accept a path, URL, or command from the model;
- persist across runs (the registry is per run; the source is archived).

---

## 2. File map

| File | Responsibility |
|---|---|
| `app/toolforge/spec.py` | Static gate: validates the proposal, expression tree, schema and bindings. Defines the DSL grammar. |
| `app/toolforge/builder.py` | Emits the generated module from a fixed template; AST-scans the emitted source. |
| `app/toolforge/sandbox.py` | Runs the generated module in a separate process; enforces the timeout and the JSON output contract. |
| `app/toolforge/graph.py` | The seven-stage LangGraph subgraph and per-run registration. |
| `app/models/schemas.py` (`ToolProposal`) | The proposal contract that flows through graph state. |
| `app/tools/registry.py` (`add_generated`) | Registers the forged tool for one agent with a source path and SHA-256. |
| `tests/test_toolforge.py` | Unit and subgraph tests, including rejection and sandbox-failure paths. |

`docs/PLAN.md` §9 still refers to `toolforge/proposal.py`, `validator.py` and `registry.py`. Those files do not exist; the list above is the actual layout.

---

## 3. Pipeline

```
tool_proposal
  → tool_builder
  → tool_validator
  → tool_sandbox
  → tool_register
  → tool_execute
  → tool_evidence
```

| Stage | What it does | On failure |
|---|---|---|
| `tool_proposal` | Reads `consensus_plan.requested_tool`, validates the `ToolProposal`, checks the requesting agent is one of `gpu_specialist` / `ml_specialist` / `code_specialist`, consumes the `forged_tools` budget. | Records rejected evidence and stops later execution stages. |
| `tool_builder` | Static-validates the proposal, compiles the expression, AST-scans the generated source, writes `toolforge/<name>.py` to artifacts. | Rejected with the validation reason. |
| `tool_validator` | Re-reads the source from disk, re-validates, re-scans, and checks the SHA-256 did not change since the build. | Rejected; digest drift is treated as tampering. |
| `tool_sandbox` | Runs two cases: synthetic inputs and actual bound inputs. Both must succeed and agree. | Rejected; sandbox report is archived. |
| `tool_register` | Builds a Pydantic args model from the input schema and registers the tool for the requesting agent only. | Rejected. |
| `tool_execute` | Runs the registered tool with real inputs and checks the result matches the sandbox `actual` case within `1e-9`. | Rejected as non-reproducible. |
| `tool_evidence` | Records trusted evidence with expression, inputs, value, source path and SHA-256. | Records rejection evidence with weight 0. |

The pipeline is linear on purpose. A rejected stage does not throw; later stages become no-ops and the rejection is still written to the evidence ledger, so a failed forge is visible rather than silently skipped.

---

## 4. Proposal contract

`ToolProposal` (`app/models/schemas.py`) carries:

| Field | Meaning |
|---|---|
| `proposal_id` | Required non-empty identifier. |
| `requested_by` | Must be `gpu_specialist`, `ml_specialist` or `code_specialist`. |
| `name` | `^[a-z][a-z0-9_]{2,40}$`. |
| `purpose` | At least 10 characters; becomes the tool description. |
| `input_schema` | JSON object schema; every property must be `number` or `integer`. |
| `output_schema` | Must be exactly `{"type":"object","properties":{"value":{"type":"number"}},"required":["value"],"additionalProperties":false}`. |
| `risk_level` | Must be `low`. |
| `execution_type` | Must be `pure`. |
| `expression` | The DSL tree. |
| `input_bindings` | One dotted state selector per input. |

---

## 5. Expression DSL (v1)

| Op | Children | Result |
|---|---|---|
| `input` | `name` | The bound numeric value. |
| `const` | `value` | A finite numeric literal. |
| `add` | `left`, `right` | `left + right` |
| `sub` | `left`, `right` | `left - right` |
| `mul` | `left`, `right` | `left * right` |
| `div` | `left`, `right` | `left / right`, or a controlled failure when `right == 0` |

Limits:

- maximum **32 expression nodes** (`_MAX_NODES`);
- maximum depth **8** by default (`toolforge_max_expression_depth`);
- only finite ints/floats; booleans are rejected;
- every declared input must be used by the expression, and every referenced input must be declared.

Bindings must be dotted selectors whose root is one of:

```
reproduction_result
incident_metadata
specialist_decision
verification_result
```

`os`, `__builtins__`, filesystem paths and arbitrary state roots are rejected before anything is written or executed.

---

## 6. Static validation rules

From `validate_toolforge_proposal`:

1. Name matches the identifier regex.
2. `risk_level == "low"`.
3. `execution_type == "pure"`.
4. Purpose has at least 10 characters.
5. `proposal_id` is non-empty.
6. Input schema is an object with non-empty `properties`.
7. Every property is `number` or `integer`.
8. `required` equals the set of declared properties.
9. `additionalProperties` is `false`.
10. Output schema is exactly the `{value: number}` shape.
11. Bindings exist for every declared input and no others.
12. Every binding is a dotted selector with an allowed root.
13. Expression is a legal tree within node and depth limits.
14. Expression inputs exactly match declared inputs.

Anything else raises `ToolforgeValidationError` before a file is written or a process is started.

---

## 7. Generated module

`compile_tool` emits a fixed template with three imports (`json`, `math`, `sys`), a numeric coercion helper, straight-line arithmetic, and a stdin/stdout entry point:

```python
def compute(values):
    # straight-line arithmetic emitted from the DSL
    result = float(result)
    if not math.isfinite(result):
        raise ValueError("result is not finite")
    return {"value": result}


def main():
    payload = json.loads(sys.stdin.read())
    if not isinstance(payload, dict):
        raise ValueError("input payload must be an object")
    sys.stdout.write(json.dumps(compute(payload)))
```

`scan_generated_source` then parses the emitted source and rejects:

- imports outside `json`, `math`, `sys`;
- `import from`;
- classes, lambdas, loops, `with`, `yield`, async constructs, `global`, `nonlocal`, `del`;
- function definitions outside `_fail`, `_num`, `compute`, `main`;
- forbidden names including `eval`, `exec`, `open`, `os`, `subprocess`, `__import__`, `getattr`, `globals`, `vars`;
- attribute access outside the reviewed allowlist;
- calls outside the reviewed allowlist.

This is defence in depth. The primary control is that the source was emitted from a fixed template rather than written by a model.

---

## 8. Execution sandbox — what is actually enforced

`run_generated_tool` invokes:

```python
[sys.executable, "-I", "-S", str(source_path)]
```

with JSON on stdin and a strict JSON contract on stdout.

| Control | Implemented | Notes |
|---|---|---|
| Separate OS process | Yes | Direct child of the WarpTrace process. |
| Isolated Python | Yes | `-I` ignores environment/user site; `-S` skips site-packages. |
| Clean environment | Yes | Keeps only `SYSTEMROOT`, `WINDIR`, `PATH`, `PATHEXT`, `COMSPEC`; adds UTF-8 flags. |
| Dedicated working directory | Yes | `artifacts/toolforge/<run_id>/sandbox`; writable, not cleared per execution. |
| Wall-clock timeout | Yes | `toolforge_timeout_s`, default 5 s. |
| Output contract | Yes | Exactly `{"value": <finite number>}`. |
| Memory limit | **No** | Not implemented despite the PLAN claim. |
| CPU-time limit | **No** | Only wall-clock kill. |
| Filesystem restriction | **No** | The child can write in its cwd; only the *generated code* is constrained. |
| Network restriction | **No** | No OS-level network namespace or firewall. |
| Kernel/container isolation | **No** | Explicitly "not a kernel sandbox". |
| Process-tree termination | **No** | Timeout kills the direct child; a grandchild could survive. |
| Separate OS user | **No** | Runs as the WarpTrace process user. |
| Disk quota | **No** | — |

**Accurate claim:** ToolForge combines a modest process boundary with construction-time constraints. The small grammar is what makes it safe; the sandbox is the second line of defence, not containment.

---

## 9. Security model

Layered, from the model outward:

1. **The model cannot emit code.** It emits a typed DSL tree, a schema and bindings.
2. **Bindings cannot reach credentials or the filesystem.** Only four state roots are allowed.
3. **Compilation is template-only.** No model-authored syntax reaches the file.
4. **AST scan rejects dangerous constructs** even if the template is ever changed incorrectly.
5. **Subprocess isolation** separates the generated tool from the host process.
6. **Output contract** prevents the tool from returning anything except one finite number.
7. **Digest check** catches source changes between build and validation.
8. **Reproducibility check** compares sandbox and execution values.
9. **Evidence ledger** records both success and rejection.

**Protects against:** model attempts to import `os`, call `eval`, read files, exfiltrate environment variables as *code*, return arbitrary payloads, or smuggle a different source file between stages.

**Does not protect against:** host compromise if the process boundary is escaped through a CPython/OS vulnerability, resource exhaustion, network access from within an allowed stdlib call (there is none by grammar, but no OS-level guarantee), or a malicious WarpTrace process itself. For untrusted repositories or multi-tenant use, see `docs/EXECUTION_SECURITY.md`.

---

## 10. Registration and execution semantics

- The tool is registered with `origin="toolforge"` and `group="generated"`.
- It is exposed only to `proposal.requested_by`, not to other specialists.
- `add_generated` records the artifact path and source SHA-256 in the registry spec.
- Every call consumes `max_generated_tool_calls` (default 20).
- The tool is per-run. At run end it is archived under artifacts, not persisted globally.
- `tool_execute` compares the live value against the sandbox `actual` case and rejects a mismatch larger than `1e-9`.

---

## 11. Test coverage today

`tests/test_toolforge.py` covers:

- a valid proposal built, sandboxed, registered and executed end to end;
- the registered tool working through the same LangChain tool interface the agent receives;
- evidence recorded as trusted with weight 1;
- an unsafe binding (`os.environ.secret_token`) rejected before a process starts;
- a runtime division by zero caught by the sandbox `actual` case;
- undeclared inputs rejected statically;
- high risk and loose `additionalProperties` rejected;
- the AST scanner rejecting `import os` and `os.system`.

Observed suite state on this host:

```
tests/test_toolforge.py + tests/test_policy.py : 47 passed
full suite                                     : 254 passed, 1 skipped
```

The skip is the Nsight/CUDA profile test because `nvcc` is not installed on this host.

These tests establish that the tested behavior works. They are **not** adversarial containment tests. See `docs/EXECUTION_SECURITY.md` for that gap.

---

## 12. Documentation drift to correct

This section exists because a documented-but-unimplemented control is worse than an openly documented limitation.

| `docs/PLAN.md` claim | Actual implementation |
|---|---|
| §9.1 "no network, no writes, 5 s CPU cap, 256 MB" | Timeout and process isolation only. No memory cap, no CPU-time cap, no OS-level network or write restriction. |
| §9.2 imports include `statistics`, `collections`, `itertools`, `re`, `typing` | Actual allowlist is only `json`, `math`, `sys`. |
| §9.2 forbidden names include `os`, `sys`, `subprocess`, `socket`, `requests`, `pathlib`, `shutil` | `sys` is imported by the template; the scanner forbids the *dangerous* names and calls it lists, not every module name. |
| §9.3 "MVP implements Level 0 and Level 1" | ToolForge accepts only `execution_type == "pure"` (Level 0). Repository reads are built-in tools, not forged tools. |
| §9.1 "isolated temp dir" | Workdir is a per-run artifact directory that is created and reused, not a fresh empty temp dir per execution. |
| §5 file layout `toolforge/proposal.py`, `validator.py`, `registry.py` | Actual files are `spec.py`, `builder.py`, `sandbox.py`, `graph.py`. |
| §9.4 demo `compare_memory_snapshots` returning a dict | Not implementable under the current DSL, which returns exactly one finite number. |

Recommended action: either update `PLAN.md` §9 or mark it "design intent, superseded by `docs/TOOLFORGE.md`". Do not leave the stronger claims standing.

---

## 13. Expansion principles

Any capability growth must preserve the property that made ToolForge safe: **the model never authors executable syntax**.

1. Keep the fixed-template compiler.
2. Keep the typed DSL; add operations, not free-form code.
3. Every operation has explicit input and output schemas.
4. Every operation is deterministic; no time, randomness or environment reads.
5. Every operation is bounded in input size, node count and output size.
6. No new imports without a security review; prefer template helpers.
7. Version the contract so old proposals remain valid.
8. Gate new operation families behind a config allowlist.
9. Every operation ships with golden, edge-case and invalid-input tests.
10. The AST scanner remains authoritative for the model-derived region.

---

## 14. Proposed operation families

Each family below is deterministic, pure, and implementable without exposing arbitrary Python.

### A. Safe arithmetic and ratios

| Operation | Inputs | Output | Why |
|---|---|---|---|
| `safe_div` | `num`, `den`, `default?` | number | Explicit zero handling instead of a runtime failure. |
| `clamp` | `value`, `low`, `high` | number | Bound an override or a ratio. |
| `abs` | `value` | number | Error magnitude. |
| `percent_change` | `before`, `after` | number | "Throughput moved −53%". |
| `ratio` | `a`, `b` | number | Speedup / regression factor. |
| `min` / `max` | `a`, `b` | number | Bound comparisons. |

### B. Array aggregation

Input type: array of finite numbers, capped at e.g. 4,096 elements.

| Operation | Output |
|---|---|
| `count` | integer |
| `sum` | number |
| `mean` | number |
| `min` / `max` | number |
| `argmin` / `argmax` | integer index |
| `count_above` / `count_below` | integer |
| `any_above` / `all_at_least` | boolean (typed output needed) |

### C. Statistics

| Operation | Output | Notes |
|---|---|---|
| `variance` | number | Population or sample flag. |
| `stddev` | number | Uses `sqrt(variance)`. |
| `median` | number | Sort + middle. |
| `quantile` | number | Fixed interpolation method, documented. |
| `z_score` | number | `(x − mean) / stddev`, defined only when stddev > 0. |
| `coefficient_of_variation` | number | `stddev / mean`, guarded. |
| `linear_slope` | number | Least-squares slope over an index axis. |
| `moving_average` | array | Bounded window. |

Determinism note: use `math.fsum` for sums and document the floating-point tolerance. Sorting is stable; document NaN rejection before aggregation.

### D. Vector and matrix operations

Input type: array of numbers, or array of arrays capped at e.g. 64 × 64.

| Operation | Output |
|---|---|
| `dot` | number |
| `norm` | number |
| `l2_distance` | number |
| `cosine_similarity` | number (guarded against zero norm) |
| `elementwise_add` / `sub` / `mul` | array |
| `transpose` | matrix |
| `matmul` | matrix (bounded) |
| `sum_axis` | array |

### E. Benchmark metric helpers

These are the highest-value additions because they map directly to what the debate already measures.

| Operation | Inputs | Output |
|---|---|---|
| `samples_per_second` | `steps`, `elapsed_s` or `step_ms` | number |
| `step_time_ms` | `samples_per_second` | number |
| `speedup` | `baseline`, `current` | number |
| `throughput_delta_pct` | `baseline`, `current` | number |
| `memory_headroom_mb` | `total_mb`, `used_mb` | number |
| `idle_fraction` | `utilization_samples`, `threshold_pct` | number |
| `effective_throughput` | `batch_size`, `steps_per_second` | number |
| `noise_band` | `samples`, `sigma` | number |

### F. Tensor shape and dimension math

Pure integer arithmetic; does not import `torch` or `numpy`.

| Operation | Inputs | Output |
|---|---|---|
| `element_count` | `shape` | integer |
| `bytes_estimate` | `shape`, `dtype_bytes` | integer |
| `matmul_compatible` | `a_shape`, `b_shape` | boolean |
| `broadcast_shape` | `a_shape`, `b_shape` | array of integers or `null` |
| `conv_output_shape` | input, kernel, stride, padding, dilation | array |
| `reduction_shape` | `shape`, `axis` | array |
| `heads_dim` | `hidden_dim`, `num_heads` | integer with divisibility validation |

### G. Comparison and tolerances

| Operation | Output |
|---|---|
| `equal_within` | boolean |
| `delta_sign` | -1 / 0 / 1 |
| `threshold_exceeded` | boolean |
| `rank` | integer |
| `percentile_rank` | number |

---

## 15. What has to change to support arrays and typed outputs

This is the real engineering analysis. The current pipeline assumes scalar in, scalar out.

### 15.1 Input schema

`_schema_properties` currently accepts only `number` and `integer`. Array inputs require:

```json
{"type": "array", "items": {"type": "number"}, "minItems": 1, "maxItems": 4096}
```

The validator must enforce the element type, length bounds, and absence of nested non-numeric values.

### 15.2 Bindings

`numeric_binding` returns `float | None` and rejects everything else. Array operations need an `array_binding` that resolves a list, validates every element is finite and numeric, and enforces the length cap.

### 15.3 Output envelope

`validate_output_schema` and `run_generated_tool` hard-code `{"value": number}`. Expansion needs a small closed set of allowed result shapes, for example:

```json
{"value": number}
{"values": [number]}
{"shape": [integer]}
{"ok": boolean, "value": number}
{"mean": number, "median": number, "stddev": number}
```

Each shape must be a discriminated union with a bounded serialized size. Do not accept arbitrary JSON.

### 15.4 Template and AST scan

Array aggregation and statistics need loops or reviewed helpers. Two workable approaches:

- **Template helpers (recommended):** add reviewed functions like `_mean(values)`, `_variance(values)`, `_matmul(a, b)` to the trusted template, and let the emitted expression call them. The model still cannot define functions.
- **Region-aware scan:** keep the full-source scan strict, but treat the fixed template as a hash-pinned trusted prefix and scan only the model-derived body for forbidden constructs.

The current scanner forbids `ast.For` globally, so simply adding a loop to the template would fail validation. This must be handled deliberately, not by loosening the scanner.

### 15.5 Determinism

- Sums use `math.fsum`.
- Aggregations reject NaN/Inf before computing.
- Sorting is stable and documented.
- Comparison uses an explicit tolerance, never exact float equality.
- No randomness, locale, time or environment reads.

### 15.6 Bounds

Proposed hard caps:

| Dimension | Cap |
|---|---|
| Array length | 4,096 elements |
| Matrix | 64 × 64 |
| Output serialized size | 16 KB |
| Expression nodes | 32 (existing) |
| Expression depth | 8 (existing) |
| Execution time | 5 s (existing) |

### 15.7 Backward compatibility

Add `schema_version` to the proposal and generated module. Keep v1 (`{value: number}`) working unchanged. New output shapes are opt-in and versioned.

### 15.8 Operation registry

Introduce a declarative registry so adding an operation is data plus a tested helper, not a new branch scattered across `spec.py`, `builder.py` and `sandbox.py`:

```python
@dataclass(frozen=True)
class Operation:
    name: str
    arity: int
    input_types: tuple[Type, ...]
    output_type: Type
    compile: Callable[[list[str]], str]
    validate: Callable[[list[Any]], list[str]]
    max_cost: int
```

Each operation declares its own validation and emission. The compiler becomes a small interpreter over that registry.

---

## 16. Per-operation acceptance checklist

A new operation is only done when all of these exist:

- [ ] Typed input schema and output schema.
- [ ] Validation errors for wrong type, wrong arity, out-of-range, empty and oversized input.
- [ ] Golden example with a hand-computed expected value.
- [ ] Edge cases: zero, negative, single element, maximum size, NaN/Inf rejection.
- [ ] Determinism test: same input twice, identical output.
- [ ] AST scan still returns no violations.
- [ ] Sandbox succeeds and the execution stage reproduces the sandbox value.
- [ ] Documentation updated in this file.
- [ ] Budget and cost accounting defined.
- [ ] No new imports unless explicitly reviewed.

---

## 17. Suggested sequencing

Ordered by value-to-risk, not by ambition:

1. **Safe arithmetic** (`safe_div`, `clamp`, `abs`, `percent_change`, `ratio`) — trivial, immediately useful.
2. **Scalar min/max and threshold helpers** — trivial.
3. **Array aggregation** (`count`, `sum`, `mean`, `min`, `max`, `argmin`, `argmax`) — needs array inputs and template helpers.
4. **Benchmark metric helpers** — highest product value; mostly scalar.
5. **Statistics** (`median`, `variance`, `stddev`, `z_score`, `linear_slope`) — needs array inputs plus determinism care.
6. **Shape math** — pure integers, no arrays of floats; safe and useful for the GPU specialist.
7. **Vector/matrix** — most complexity; keep last and bounded.

Do not start with matrix math. Start with the operations the debate actually needed and did not have.

---

## 18. Explicit non-goals

These are not "future roadmap" items; they are boundaries.

- Arbitrary Python generation.
- Arbitrary imports.
- User-defined functions.
- Filesystem access.
- Network access.
- `pip install` or environment mutation.
- Time, randomness or environment inspection.
- Dynamic module loading.
- `torch` or `numpy` at execution time.
- Returning arbitrary JSON.

If any of these become a real requirement, that is the isolated execution tier (`docs/EXECUTION_SECURITY.md` §7), not a ToolForge DSL expansion.

---

## 19. Decision points for maintainers

1. **Trust model:** is WarpTrace a single-user tool on trusted local repositories, or a service accepting untrusted repositories? The answer changes whether the DSL expansion is enough or whether a container tier is mandatory.
2. **Template helpers vs. scanner relaxation:** prefer adding reviewed helpers to the fixed template. Do not weaken the AST scan to accommodate loops.
3. **Output shape:** accept a closed discriminated union, never arbitrary JSON.
4. **Feature flag:** add a config allowlist of enabled operation families so new ops can ship dark.
5. **Ownership:** who reviews a new operation's semantics and tests? The operation registry should make this a short, auditable diff.
6. **PLAN.md:** correct or supersede §9 so colleagues do not rely on controls that do not exist.

---

## 20. One-paragraph summary for a colleague

ToolForge currently forges pure numeric expressions, not code. A specialist proposes a typed expression tree, the system validates it, compiles it from a fixed template, AST-scans the result, runs it in an isolated `python -I -S` process with a clean environment, a 5-second timeout and a strict `{value: number}` output contract, then registers it for that agent only and records the result as evidence. It has no shell, no imports beyond `json`/`math`/`sys`, no filesystem or network access, and no package installation. The sandbox is a process boundary plus narrow construction, not a kernel sandbox; it has no memory cap, CPU cap, network namespace, process-tree kill or filesystem restriction. The highest-value expansion is typed, deterministic operations for aggregation, benchmark metrics, statistics and shape math, implemented through a reviewed operation registry and trusted template helpers while keeping the model unable to author executable syntax. Anything requiring arbitrary code or libraries belongs in a separate, optional isolated execution tier, not in ToolForge.
