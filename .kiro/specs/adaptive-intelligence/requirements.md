# Requirements Document

## Introduction

Adaptive Intelligence extends the existing Wraptrace LangGraph backend (Python) and React/TypeScript frontend with these capabilities, in priority order: (1) hardened verification, budget, cancellation and subprocess handling; (2) a four-category SQLite FTS5 memory store with project-aware selection and influence explanation; (3) repository intelligence with a change map; (4) an adaptive planner with replanning; (5) a capability-driven agent registry with bounded delegation; (6) structured aggregation, a consistent hypothesis lifecycle and an evidence-based learning loop; (7) frontend views driven by the single existing run state and SSE stream; (8) end-to-end acceptance scenarios; (9) minimal settings.

The target is a technically ambitious hackathon demo, not production scale. The system is single-user and local. It uses SQLite FTS5 only (no vector database), no distributed scheduler, no multi-tenant features and no unbounded agent swarm. The existing graph is extended, not replaced.

## Glossary

- **Wraptrace**: The existing application consisting of the Python backend and the React frontend.
- **Graph**: The existing LangGraph graph that executes a run.
- **Orchestrator**: The master Graph node set that owns approvals, delegation, aggregation, patch approval and memory writes. The Orchestrator is at Delegation_Depth 0.
- **Run**: One execution of the Graph for a user request, identified by a run ID.
- **Run_Store**: The existing frontend RunStore and its SSE stream, which hold the state of a Run.
- **Verifier**: The component that executes verification commands in subprocesses and reports a Verdict.
- **Seed**: One independent verification execution with a distinct random seed value.
- **Verdict**: One of PASS, FAIL or INCONCLUSIVE, produced by the Verifier for a Run.
- **Manifest**: The per-Run record of configuration, including seed count and seed values.
- **Budget**: The hard limits for a Run on LLM calls, estimated tokens, tool calls, elapsed time and Sub_Agent count.
- **Secret**: Any `.env` file content, API key, token or credential value.
- **Safe_Environment**: The explicit allowlist of environment variables passed to subprocesses (including PATH, CUDA_*, LD_LIBRARY_PATH, SYSTEMROOT and other variables required for Python and CUDA execution) that excludes Secrets.
- **Bounded_Capture**: Reading subprocess stdout and stderr incrementally through a size-capped reader while the process runs.
- **Cancellation**: A user-initiated stop of a Run.
- **Memory_Store**: The SQLite database and its FTS5 index in `app/memory`.
- **Memory_Category**: One of User Intelligence (preferences, working style, constraints), Project Intelligence (architecture, technologies, decisions, limitations), Engineering Knowledge (bugs, verified fixes, failed approaches, performance findings) or Investigation History (runs, hypotheses, decisions, verification results, patches, outcomes).
- **Memory_Entry**: A record in the Memory_Store with id, Memory_Category, content, provenance, verification status, associated project, conditions or limitations, created timestamp, updated timestamp and last-used timestamp.
- **Verification_Status**: One of user_approved (a preference approved by the user), observed (observed context), verified (a verified engineering fact) or failed (a failed approach with supporting evidence).
- **Project**: A workspace repository identified by a project ID to which Memory_Entries and a Repo_Index belong.
- **Active_Project**: The Project selected for a Run, by explicit user selection or by automatic identification.
- **Memory_Influence_Record**: The per-Run record stating how each retrieved Memory_Entry influenced the Plan, specialist selection or avoided experiments.
- **Repo_Index**: The repository intelligence data derived from the workspace.
- **Change_Map**: The per-request output of repository analysis listing likely relevant files, dependent modules, covering tests and risky areas.
- **Context_Builder**: The component that assembles the context passed to a model from the request, Repo_Index and retrieved Memory_Entries.
- **Planner**: The component that produces a Plan from a request.
- **Strategy_Proposal**: An optional LLM-generated proposal containing problem, available context, what to investigate, tools, specialists, parallel subtasks, evidence needed and verification approach.
- **Plan**: An ordered list of steps, each with a description and an assigned specialist.
- **Plan_Revision**: A stored version of a Plan together with the reason it was superseded.
- **Complex_Run**: A Run for which deterministic rules determine that patching or verification is required, multiple specialists are needed, or the Plan has more than 3 meaningful steps.
- **Simple_Run**: A Run that is not a Complex_Run.
- **Capability_Registry**: The registry listing each agent, its capabilities, permitted tools and delegation permission.
- **Sub_Agent**: An agent started by the Orchestrator or by another Sub_Agent.
- **Delegation_Depth**: The number of delegation levels between an agent and the Orchestrator. The Orchestrator has Delegation_Depth 0, a Sub_Agent started by the Orchestrator has Delegation_Depth 1, and a Sub_Agent started by a Delegation_Depth 1 Sub_Agent has Delegation_Depth 2. The maximum Delegation_Depth is 2.
- **Parallel_Cap**: The configurable maximum number of Sub_Agents running concurrently in one Run. The default is 3.
- **Agent_Lifecycle_Record**: The per-agent record of why spawned, who spawned, objective, tools, discoveries, usefulness, and why finished or failed.
- **Task_Context**: The task-specific context given to a Sub_Agent, excluding the full conversation, full repository and full memory.
- **Agent_Result**: A structured output from a Sub_Agent containing status, findings, evidence references and memory candidates.
- **Hypothesis**: A model-generated claim about a cause or fix, stored in the Hypothesis_Ledger.
- **Hypothesis_Ledger**: The per-Run and persisted record of Hypotheses with status proposed, confirmed, failed or unresolved.
- **Learning_Loop**: The process that promotes outcomes supported by evidence into Memory_Entries.
- **Evidence_Renderer**: A deterministic frontend component that renders a typed evidence item interactively.
- **Memory_Intelligence_View**: The frontend view for browsing and managing Memory_Entries and showing per-Run retrieved, influence, newly learned and provenance information.
- **Plan_View**: The frontend view that shows and edits a Plan and its Plan_Revisions.
- **Agent_Tree_View**: The frontend view that shows the agent orchestration tree for a Run.
- **Evidence_View**: The frontend view that shows evidence and verification results for a Run.

## Requirements

### Requirement 1: Multi-seed verification

**User Story:** As a user, I want verification to run across several independent seeds, so that a flaky fix is not reported as passing.

#### Acceptance Criteria

1. THE Verifier SHALL execute 3 Seeds per verification by default.
2. WHERE the seed count is set in Settings, THE Verifier SHALL execute the configured number of Seeds.
3. WHEN verification starts, THE Verifier SHALL record the seed count and each seed value in the Manifest.
4. THE Verifier SHALL execute each Seed as an independent subprocess with a distinct seed value.
5. WHEN every Seed passes, THE Verifier SHALL report the Verdict PASS.
6. WHEN every Seed fails, THE Verifier SHALL report the Verdict FAIL.
7. IF the Seeds produce differing outcomes, THEN THE Verifier SHALL report the Verdict INCONCLUSIVE.
8. IF the configured seed count is less than 1, THEN THE Verifier SHALL reject the setting and retain the previous value.

### Requirement 2: Budget enforcement and cancellation

**User Story:** As a user, I want runs to stop at configured limits or when I cancel them, so that a run cannot consume unbounded resources or continue unnoticed.

#### Acceptance Criteria

1. WHILE a Run is executing, THE Orchestrator SHALL track consumption of LLM calls, estimated tokens, tool calls, elapsed time and Sub_Agent count against the Budget.
2. THE Orchestrator SHALL count Sub_Agent LLM calls, estimated tokens and tool calls toward the parent Run Budget.
3. IF any Budget limit is reached, THEN THE Orchestrator SHALL start no new work and mark the Run as budget_exhausted.
4. IF a Budget limit is reached, THEN THE Orchestrator SHALL terminate active Sub_Agents and Verifier subprocesses of the Run within 10 seconds.
5. WHEN the user cancels a Run, THE Orchestrator SHALL terminate all active Sub_Agents and Verifier subprocesses of the Run within 10 seconds and mark the Run as cancelled.
6. WHEN a Run is cancelled, THE Orchestrator SHALL start no new steps and emit a cancelled event on the Run_Store SSE stream.
7. IF a Run is cancelled or budget_exhausted, THEN THE Orchestrator SHALL report the Run as ended and SHALL NOT write learned Memory_Entries from unfinished work.

### Requirement 3: Subprocess safety and secret isolation

**User Story:** As a user, I want verification subprocesses to be contained and secret-free while still able to run Python and CUDA workloads, so that credentials never leak and verification still works.

#### Acceptance Criteria

1. WHEN the Verifier starts a subprocess, THE Verifier SHALL pass the Safe_Environment, constructed from an explicit allowlist of variable names.
2. THE Safe_Environment SHALL include PATH, CUDA_* variables, LD_LIBRARY_PATH, SYSTEMROOT and the other variables required for Python and CUDA execution, and SHALL exclude Secrets.
3. WHEN the Verifier starts a subprocess, THE Verifier SHALL apply a per-command timeout.
4. IF a subprocess exceeds its timeout, THEN THE Verifier SHALL terminate the subprocess and its child processes and record the outcome as a timeout.
5. WHILE a subprocess is running, THE Verifier SHALL read stdout and stderr through Bounded_Capture with a maximum size per stream.
6. IF a stream exceeds the maximum size, THEN THE Verifier SHALL discard further bytes of that stream while continuing to drain the pipe, and SHALL mark the stream as truncated.
7. THE Verifier SHALL redact Secret values from captured output before storage or display.
8. THE Verifier SHALL run subprocesses with the working directory set to the Run workspace.
9. WHEN a Run ends, is cancelled or is budget_exhausted, THE Verifier SHALL leave no subprocess or child process of the Run alive.

### Requirement 4: Four-category memory store

**User Story:** As a user, I want a local searchable memory organised by kind of knowledge, so that past knowledge informs later runs with clear trust levels.

#### Acceptance Criteria

1. THE Memory_Store SHALL persist Memory_Entries in a local SQLite database under `app/memory` and SHALL provide search using SQLite FTS5.
2. THE Memory_Store SHALL assign each Memory_Entry exactly one Memory_Category: User Intelligence, Project Intelligence, Engineering Knowledge or Investigation History.
3. WHEN a Memory_Entry is written, THE Memory_Store SHALL record id, Memory_Category, content, provenance, Verification_Status, associated Project, conditions or limitations, created timestamp and updated timestamp.
4. THE Memory_Store SHALL distinguish the Verification_Status values user_approved, observed, verified and failed.
5. WHEN a Memory_Entry is retrieved for a Run, THE Memory_Store SHALL update the last-used timestamp of the entry.
6. WHEN an update request for a Memory_Entry is received, THE Memory_Store SHALL apply the change and set the updated timestamp.
7. WHEN a delete request for a Memory_Entry is received, THE Memory_Store SHALL remove the entry and its FTS5 index record.
8. IF a Memory_Entry content contains a Secret, THEN THE Memory_Store SHALL reject the write and return an error identifying the rejection reason.
9. WHEN a search query is submitted, THE Memory_Store SHALL return matches ranked by relevance with a maximum result count.
10. THE Memory_Store SHALL accept writes only from the Orchestrator or from an explicit user action.
11. IF the SQLite database cannot be opened, THEN THE Wraptrace SHALL continue the Run without memory and record a warning in the Run log.

### Requirement 5: Project-aware memory selection

**User Story:** As a user, I want memory scoped to the right project, so that knowledge from one repository does not pollute another.

#### Acceptance Criteria

1. WHEN a request is received without an explicit Project selection, THE Wraptrace SHALL identify the Active_Project from the request and the workspace.
2. WHERE the user selects a Project explicitly, THE Wraptrace SHALL use the selected Project as the Active_Project.
3. WHEN the user switches the Active_Project, THE Wraptrace SHALL apply the new Active_Project to subsequent Runs.
4. WHEN memory is retrieved for a Run, THE Memory_Store SHALL return only Memory_Entries associated with the Active_Project and Memory_Entries of the User Intelligence category.
5. IF the Wraptrace cannot identify the Active_Project, THEN THE Wraptrace SHALL retrieve only User Intelligence entries and report that no Project was identified.

### Requirement 6: Memory influence explanation

**User Story:** As a user, I want to know how retrieved memory changed a run, so that I can audit and trust its behavior.

#### Acceptance Criteria

1. WHEN a Run retrieves Memory_Entries, THE Orchestrator SHALL create a Memory_Influence_Record in the Run record.
2. THE Memory_Influence_Record SHALL state, for each retrieved Memory_Entry, whether the entry influenced the Plan, influenced specialist selection, avoided an experiment, or had no influence.
3. WHERE a Memory_Entry influenced the Plan, specialist selection or an avoided experiment, THE Memory_Influence_Record SHALL name the affected step, specialist or experiment.
4. WHEN a Run ends, THE Orchestrator SHALL persist the Memory_Influence_Record and the IDs of all retrieved Memory_Entries.
5. WHEN the Memory_Influence_Record changes, THE Orchestrator SHALL emit the change on the Run_Store SSE stream.

### Requirement 7: Repository intelligence

**User Story:** As a user, I want the system to understand my repository, so that plans and context are grounded in it.

#### Acceptance Criteria

1. WHEN a Run starts, THE Wraptrace SHALL build or refresh the Repo_Index for the Run workspace.
2. THE Repo_Index SHALL include structure, detected languages, dependency manifests, entry points, important classes and functions, API routes, existing tests, configuration files, git status, recent commits and architecture documents.
3. THE Repo_Index SHALL exclude Secrets, generated files, virtual environments, build directories and files matched by `.gitignore`.
4. WHEN files change since the last index, THE Wraptrace SHALL re-index only the changed files.
5. IF a file cannot be parsed, THEN THE Wraptrace SHALL record the file as unparsed and continue indexing.
6. IF the workspace is not a git repository, THEN THE Wraptrace SHALL omit git status and recent commits and continue indexing.

### Requirement 8: Repository change map

**User Story:** As a user, I want to know which files and tests a request touches, so that investigations and patches are scoped.

#### Acceptance Criteria

1. WHEN a request involves code investigation or modification, THE Wraptrace SHALL produce a Change_Map for the request.
2. THE Change_Map SHALL list likely relevant files, dependent modules, covering tests and risky areas.
3. THE Wraptrace SHALL derive dependent modules and covering tests from the Repo_Index.
4. WHEN the Change_Map is produced, THE Wraptrace SHALL provide the Change_Map to the Planner and the Context_Builder.

### Requirement 9: Context builder

**User Story:** As a user, I want relevant context assembled automatically, so that the model sees what matters within limits.

#### Acceptance Criteria

1. WHEN a model call is prepared, THE Context_Builder SHALL combine the request, relevant Repo_Index entries, the Change_Map and retrieved Memory_Entries.
2. THE Context_Builder SHALL keep the assembled context within the configured token limit.
3. WHEN context items exceed the token limit, THE Context_Builder SHALL drop items in ascending relevance order.
4. THE Context_Builder SHALL label each included Memory_Entry with its Verification_Status and conditions.
5. THE Context_Builder SHALL exclude Secrets from the assembled context.
6. THE Context_Builder SHALL record the IDs of included Memory_Entries in the Run record.

### Requirement 10: Adaptive planner and approval gate

**User Story:** As a user, I want a plan sized to the task, so that simple tasks run fast and complex ones are reviewed.

#### Acceptance Criteria

1. WHEN a request is received, THE Planner SHALL classify safety and complexity using deterministic rules.
2. THE Planner SHALL classify a Run as a Complex_Run IF patching is required, verification is required, multiple specialists are needed, or the Plan has more than 3 meaningful steps.
3. WHERE an LLM is available, THE Orchestrator SHALL request a Strategy_Proposal containing problem, available context, what to investigate, tools, specialists, parallel subtasks, evidence needed and verification approach.
4. THE Planner SHALL apply the deterministic classification to every Strategy_Proposal, and a Strategy_Proposal SHALL NOT change a classification from Complex_Run to Simple_Run.
5. WHEN a Run is a Simple_Run, THE Orchestrator SHALL start execution without waiting for approval.
6. WHEN a Run is a Complex_Run, THE Orchestrator SHALL present an editable Plan and wait for user approval before executing any step.
7. IF a Complex_Run awaits approval, THEN THE Orchestrator SHALL execute no Plan steps until the user approval is received.
8. WHEN the user edits a Plan, THE Orchestrator SHALL execute the edited Plan after approval.
9. WHEN a Plan is approved or edited, THE Orchestrator SHALL record the final Plan and the user edits in the Run record.

### Requirement 11: Adaptive replanning

**User Story:** As a user, I want the plan to adapt when evidence contradicts the approach, so that the run does not follow a dead end.

#### Acceptance Criteria

1. WHEN new evidence invalidates the current approach, THE Orchestrator SHALL revise the Plan.
2. WHEN the Orchestrator revises a Plan, THE Orchestrator SHALL preserve the previous Plan as a Plan_Revision and record the reason for the revision.
3. THE Orchestrator SHALL apply the deterministic safety and complexity rules of Requirement 10 to every revised Plan.
4. WHEN a revised Plan of a Complex_Run adds or changes steps, THE Orchestrator SHALL wait for user approval before executing the added or changed steps.
5. WHEN the Plan is revised, THE Orchestrator SHALL emit the Plan_Revision on the Run_Store SSE stream.

### Requirement 12: Capability registry and delegation

**User Story:** As a user, I want a declared list of agents and their abilities with bounded delegation, so that work parallelizes predictably.

#### Acceptance Criteria

1. THE Capability_Registry SHALL list each agent with its name, capabilities, permitted tools and delegation permission.
2. WHEN the Planner assigns a step, THE Planner SHALL select an agent whose registered capabilities match the step.
3. IF no registered agent matches a step, THEN THE Planner SHALL assign the step to the Orchestrator.
4. WHEN an agent runs, THE Orchestrator SHALL limit the agent to its permitted tools.
5. WHEN a Sub_Agent reports a capability gap, THE Orchestrator SHALL evaluate the request for another specialist against the delegation policy and start the specialist if the policy permits.
6. THE Orchestrator SHALL permit a maximum Delegation_Depth of 2.
7. IF an agent at Delegation_Depth 2 requests delegation, THEN THE Orchestrator SHALL reject the request and return an error to the requesting agent.
8. THE Orchestrator SHALL run no more Sub_Agents concurrently than the Parallel_Cap, with a default of 3.
9. WHERE the Parallel_Cap is set in Settings, THE Orchestrator SHALL apply the configured value.
10. WHEN the number of requested Sub_Agents exceeds the Parallel_Cap, THE Orchestrator SHALL queue the excess requests.
11. WHEN the Orchestrator starts a Sub_Agent, THE Orchestrator SHALL provide only the Task_Context of that Sub_Agent.
12. THE Orchestrator SHALL charge every Sub_Agent against the shared Run Budget.
13. THE Orchestrator SHALL retain sole authority for final aggregation, patch approval and Memory_Store writes, and SHALL reject such requests from Sub_Agents.

### Requirement 13: Agent lifecycle tracking

**User Story:** As a user, I want to know why each agent existed and what it contributed, so that delegation is auditable.

#### Acceptance Criteria

1. WHEN a Sub_Agent is started, THE Orchestrator SHALL create an Agent_Lifecycle_Record containing why spawned, who spawned, objective and tools.
2. WHEN a Sub_Agent reports a discovery, THE Orchestrator SHALL append the discovery to the Agent_Lifecycle_Record.
3. WHEN a Sub_Agent ends, THE Orchestrator SHALL record why the Sub_Agent finished or failed and the usefulness of the Sub_Agent.
4. WHEN an Agent_Lifecycle_Record changes, THE Orchestrator SHALL emit the change on the Run_Store SSE stream.

### Requirement 14: Structured aggregation and agent failure handling

**User Story:** As a user, I want sub-agent outputs combined in a structured way, so that results are traceable and failures never become fake findings.

#### Acceptance Criteria

1. WHEN a Sub_Agent finishes, THE Sub_Agent SHALL return an Agent_Result in the defined schema.
2. IF an Agent_Result fails schema validation, THEN THE Orchestrator SHALL mark the result invalid and exclude the result from aggregation.
3. WHEN all Sub_Agents of a step finish, THE Orchestrator SHALL aggregate the valid Agent_Results into one record that retains each source agent and evidence reference.
4. IF Agent_Results conflict, THEN THE Orchestrator SHALL list the conflicting findings in the aggregate record.
5. IF a Sub_Agent fails, times out or returns an invalid result, THEN THE Orchestrator SHALL continue with the remaining valid results or a fallback to the Orchestrator and SHALL record the failure.
6. IF a Sub_Agent fails, THEN THE Orchestrator SHALL create no finding from that Sub_Agent.

### Requirement 15: Hypothesis lifecycle

**User Story:** As a user, I want hypotheses tracked separately from facts with a consistent lifecycle, so that guesses are never treated as knowledge.

#### Acceptance Criteria

1. WHEN a model proposes a Hypothesis, THE Orchestrator SHALL record the Hypothesis in the Hypothesis_Ledger with status proposed.
2. THE Orchestrator SHALL write no Hypothesis with status proposed to the Memory_Store as a fact.
3. WHEN verification of a Hypothesis yields the Verdict PASS, THE Orchestrator SHALL set the Hypothesis status to confirmed.
4. WHEN verification of a Hypothesis yields the Verdict FAIL, THE Orchestrator SHALL set the Hypothesis status to failed and record the conditions of the experiment.
5. WHEN verification of a Hypothesis yields the Verdict INCONCLUSIVE, THE Orchestrator SHALL set the Hypothesis status to unresolved.
6. THE Orchestrator SHALL write no Hypothesis with status unresolved to the Memory_Store as a fact.

### Requirement 16: Evidence-based learning loop

**User Story:** As a user, I want only evidence-supported outcomes remembered, so that memory stays trustworthy.

#### Acceptance Criteria

1. WHEN a Hypothesis has status confirmed, THE Learning_Loop SHALL create a Memory_Entry candidate with Verification_Status verified from that Hypothesis.
2. THE Learning_Loop SHALL promote a Memory_Entry candidate only if the candidate has its own supporting evidence, regardless of the Run Verdict.
3. IF an Agent_Result memory candidate has no supporting evidence, THEN THE Learning_Loop SHALL discard the candidate.
4. WHEN a Hypothesis has status failed and evidence supports the failure, THE Learning_Loop SHALL store a Memory_Entry with Verification_Status failed and the recorded conditions.
5. THE Learning_Loop SHALL store no Memory_Entry from a Hypothesis with status unresolved.
6. THE Learning_Loop SHALL attach the source Run IDs and evidence provenance to each Memory_Entry.
7. WHEN a candidate Memory_Entry matches an existing entry, THE Learning_Loop SHALL update the existing entry, merge the source Run IDs and evidence provenance, and create no duplicate.

### Requirement 17: Frontend views on a single run state

**User Story:** As a user, I want one coherent interface showing conversation, plan, agents, memory and evidence, so that I can follow and steer a run.

#### Acceptance Criteria

1. THE Wraptrace frontend SHALL drive the conversation, Plan_View, Agent_Tree_View, Memory_Intelligence_View and Evidence_View from the Run_Store state and its single SSE stream.
2. WHEN a Complex_Run awaits approval, THE Plan_View SHALL display the Plan with Approve and Edit controls, and SHALL allow the user to add, remove, reorder and edit steps.
3. WHEN the user selects Approve, THE Plan_View SHALL send the final Plan to the backend.
4. THE Plan_View SHALL display the status of each Plan step and the Plan_Revisions with their reasons.
5. WHILE a Run is executing, THE Agent_Tree_View SHALL display each agent as a tree by Delegation_Depth with its status, Agent_Lifecycle_Record and Agent_Result.
6. THE Memory_Intelligence_View SHALL display retrieved Memory_Entries, the Memory_Influence_Record, newly learned Memory_Entries and their provenance.
7. WHEN the user enters a search query, THE Memory_Intelligence_View SHALL display FTS5 search results, and WHEN the user updates or deletes a Memory_Entry, THE Memory_Intelligence_View SHALL send the request and reflect the result on success.
8. IF a memory search, update or delete request fails, THEN THE Memory_Intelligence_View SHALL display the error message.
9. THE Evidence_View SHALL render each typed evidence item with a deterministic Evidence_Renderer and SHALL NOT display raw JSON as the primary representation.
10. WHEN a user selects an Evidence_Renderer item, THE Evidence_View SHALL display the interactive detail of the item.
11. WHILE the user's system setting requests reduced motion, THE Wraptrace frontend SHALL disable non-essential animation.
12. THE Wraptrace frontend SHALL preserve the existing visual identity.
13. WHEN the user requests Cancellation, THE Wraptrace frontend SHALL send the cancel request and display the cancelled state of the Run.

### Requirement 18: End-to-end acceptance scenarios

**User Story:** As a user, I want the full adaptive loop to work end to end, so that the system demonstrably learns and improves.

#### Acceptance Criteria

1. WHEN a user submits a simple question, THE Wraptrace SHALL execute the Run immediately without presenting a Plan for approval.
2. WHEN a user submits a complex investigation, THE Wraptrace SHALL present an editable Plan, wait for approval and then execute the approved Plan.
3. WHEN a Run dynamically spawns multiple Sub_Agents, THE Orchestrator SHALL aggregate their valid Agent_Results into one record.
4. WHEN a prior Memory_Entry is relevant to a request, THE Orchestrator SHALL reflect the influence on specialist selection or strategy in the Memory_Influence_Record.
5. WHEN a Hypothesis fails and evidence supports the failure, THE Learning_Loop SHALL retain the failed approach with conditions, and a later Run on the same Project SHALL retrieve the failed approach.
6. WHEN verification confirms a finding, THE Learning_Loop SHALL promote the finding to a verified Memory_Entry.
7. WHEN a Sub_Agent fails, THE Orchestrator SHALL complete the Run with a graceful fallback and fabricate no findings.
8. WHEN a Run completes the cycle of memory retrieval, planning, delegation, aggregation, verification and learning, THE Wraptrace SHALL make the learned Memory_Entries available to a later investigation on the same Project, and the later investigation SHALL use them as recorded in its Memory_Influence_Record.

### Requirement 19: Minimal settings

**User Story:** As a user, I want to configure only the key limits, so that behavior matches my machine without extra configuration surface.

#### Acceptance Criteria

1. THE Wraptrace SHALL provide settings endpoints and a settings UI limited to seed count, Parallel_Cap and Budget limits.
2. WHEN a Settings value is saved, THE Wraptrace SHALL apply the value to subsequent Runs.
3. IF a Settings value is outside its valid range, THEN THE Wraptrace SHALL reject the value and display the valid range.
