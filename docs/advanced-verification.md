# AgentFlow v0.2 independent evaluation and verification

v0.1 remains reproducible at [v0.1.0-rc.1](https://github.com/wjy-Jerry/AgentFlow/releases/tag/v0.1.0-rc.1). Its eight commerce questions and five SQLite BIRD records were audited as historical diagnostic evidence. v0.2 uses six new development questions, twelve frozen enterprise tasks, and thirty PostgreSQL BIRD tasks from three domains. The published scores exclude the earlier diagnostic tasks. [Failure audit](advanced-research.md) · [Frozen protocol](../benchmarks/advanced/protocol.json)

## Findings

All ten BIRD variants scored 0/30 EX on the frozen PostgreSQL slice. SQLCoder's direct arm executed seven queries and its workflow executed six. Every returned result differed from the official reference. The Qwen 7B Retrieve+RetrievalForge arm raised mean required-table recall from 89.08% to 96.11%, an increase of 7.03 percentage points, with no correct result on this sample.

The independently authored enterprise holdout produced one successful clarification in each mode and no correct denotations on the eleven reference SQL tasks. The specialist passed three of six development questions and an independently checked live inventory smoke test. Generalization gains remain unverified.

The workflow trials retained invalid columns and syntax, mismatched metric logic, truncated output, and premature clarifications. SQLCoder's domain-oriented clarification heuristic sometimes requested clarification for a clear non-commerce BIRD question. Repair spent extra model calls without producing a correct result on the measured slice. Those findings motivate further work on the prompt contract, question intent and semantic choice.

## Model selection

| Model (full catalog, with SQLCoder's native prompt) | Correct | Executed | P95 s |
| --- | --- | --- | --- |
| qwen15-vulkan | 0/6 | 0 | 6.128 |
| qwen-coder7-vulkan | 0/6 | 0 | 7.03 |
| sqlcoder7 | 3/6 | 3 | 19.662 |

The paired generalist comparison uses the same metadata prompt with Qwen2.5-1.5B-Instruct and Qwen2.5-Coder-7B-Instruct, Q4_K_M. Both used llama.cpp b13023 on Vulkan on an RTX 4060 Laptop GPU with 8 GiB VRAM, driver 572.83, 4,096 tokens of context, and one inference slot. The predeclared tie-break selected 7B for architecture comparisons. SQLCoder 7B Q4_K_M used llama.cpp with a 3,072-token context and eight CPU threads and qualified for a separate specialist track through development performance. Its raw prompt differs from the generalist prompt. The specialist development and enterprise runs used CPU. The raw CPU BIRD pilot was archived and both formal specialist BIRD arms were restarted on the RTX 4060 with the same model and prompts. Windows process counters measured 4,641 MiB dedicated and 232 MiB shared memory for the Vulkan specialist in one sample. This is a process snapshot rather than peak device usage. [GPU sample](../benchmarks/advanced/results/v02-gpu-process-sample.json)

An exploratory plain-SQL Qwen 7B development probe was kept outside the BIRD score. No paid or school model API was used. PostTrainLab's existing tool-oriented adapter was not compared as SQL SFT. [Model freeze](../benchmarks/advanced/results/v02-frozen-model.json) · [Specialist decision](../benchmarks/advanced/results/v02-specialist-selection.json)

## BIRD Mini-Dev PostgreSQL

| Model | Variant | Official EX | Ran SQL | Table recall | Correct after repair | Reported tokens | Calls / case | P50 / P95 s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| qwen15-vulkan | direct | 0/30 | 2/30 | 1.0 | — | 21389 | 1 | 1.19 / 6.378 |
| qwen15-vulkan | full | 0/30 | 0/30 | 1.0 | — | 23989 | 1 | 1.058 / 6.406 |
| qwen-coder7-vulkan | full | 0/30 | 0/30 | 1.0 | — | 22343 | 1 | 3.308 / 4.203 |
| qwen-coder7-vulkan | retrieval | 0/30 | 0/30 | 0.8908 | — | 17293 | 1 | 3.448 / 4.898 |
| qwen-coder7-vulkan | rf_retrieval | 0/30 | 0/30 | 0.9611 | — | 18678 | 1 | 6.631 / 9.112 |
| qwen-coder7-vulkan | workflow | 0/30 | 1/30 | 0.8778 | 0/6 | 29020 | 1.3 | 7.017 / 11.686 |
| qwen-coder7-vulkan | without_repair | 0/30 | 1/30 | 0.8778 | — | 21147 | 1.033 | 5.752 / 9.528 |
| qwen-coder7-vulkan | single_candidate | 0/30 | 0/30 | 0.8778 | 0/5 | 24323 | 1.2 | 8.077 / 13.161 |
| sqlcoder7-vulkan | sqlcoder | 0/30 | 7/30 | 1.0 | — | 33013 | 1 | 4.962 / 7.665 |
| sqlcoder7-vulkan | workflow | 0/30 | 6/30 | 0.8778 | 0/15 | 31483 | 1.2 | 5.37 / 13.449 |

Cases are the exact IDs in [bird30.json](../benchmarks/advanced/bird30.json). All inference arms received the official question evidence. The test restored the verified PostgreSQL dump and granted each domain a separate restricted read role. The scorer calls the upstream EX set comparison. Three moderate and twenty-seven challenging tasks are included. Scores are for this subset. All 30 references executed and scored 1 against themselves. Twenty-eight of the 30 also round-tripped through the exact production SQL policy and matched their raw reference execution. The policy was kept fixed for the model comparisons. The v0.1 five-case SQLite smoke and the full BIRD leaderboard use different evaluation populations.

Table recall uses physical relation names resolved from the references against each arm's provided schema. Execution success requires the candidate to pass scope checks and execute. Correct after repair counts denotation agreement among cases that made a repair model call, including retries after invalid output. Some requests finished with no provider-reported usage. Latencies include observed queueing, metadata, database work and execution scoring. The CPU specialist and GPU generalist timings use separate runtime configurations and some arms overlapped on the workstation. Use them as observed run timings rather than isolated model-speed estimates.

RetrievalForge takes catalog-only snapshots of each domain and fuses real UniXcoder rankings with lexical rankings. Access remains within the corresponding read role. BIRD predictions, hashes, row counts, per-call latency and errors are published. Official source rows, gold SQL and unredacted results were retained privately for the run.
[Raw results](../benchmarks/advanced/results/) · [Scoring and reproduction](../benchmarks/advanced/README.md)

## Enterprise holdout and live product

| Model | Variant | Task success | Correct SQL results | Ran SQL | Reported tokens | P50 / P95 s |
| --- | --- | --- | --- | --- | --- | --- |
| Guided | guided | 1/12 | 0/11 | 3 | 0 | 0.075 / 0.411 |
| qwen-coder7-vulkan | workflow | 1/12 | 0/11 | 1 | 9557 | 5.794 / 15.545 |
| sqlcoder7 | workflow | 1/12 | 0/11 | 3 | 12920 | 42.601 / 64.698 |

Enterprise results use eleven reference queries and one clarification. The Guided row reflects the frozen holdout run. Three added Guided presets are demonstrated independently. They cover yearly historical revenue, month-one retention and session funnel stages. The product also completed a real SQLCoder analysis behind SQL approval and counted ten products below reorder point. That smoke test is separate from both scored holdouts. [Specialist diagnostics](media/workbench-v02-model.png) · [API evidence](../benchmarks/advanced/results/api-smoke.json)

## Reliability and resource observations

- The isolated v0.2 application completed 24/24 guided jobs for two tenants at client concurrency 8. P50 was 5.05 s and P95 was 5.82 s over 16.61 s total. This was a single Windows host and one Celery solo worker. [Raw load results](../benchmarks/advanced/results/v02-guided-load.json)
- A saved approval survived a Worker termination and restart, then completed exactly once with the expected 2,182 paid order result. A live model request was cancelled before query execution, and its model span recorded the cancellation.
- The API and worker trace context connected request admission, checkpoint-driven execution and model spans where available. The evidence file holds selected redacted trace attributes only. [Trace evidence](../benchmarks/advanced/results/otel-trace-proof.json)
- The release candidate verification covers 25 automated tests, tenant-scoped runs, review, registered-source validation, event replay, a real funnel, and browser result export. The release's GitHub Actions run is linked from the release notes.

## Boundaries

The candidate uses a small benchmark slice. It does not demonstrate production throughput or full BIRD performance. Candidate ranking uses structural evidence before approval, and report verification checks numeric consistency and provenance. Arbitrary metric meaning still requires independent validation. The specialist completion profile uses a deterministic catalog plan and a single proposal per draft. Generalist profiles support a second candidate. SQL safety policies and mandatory Model Mode approval apply before any application execution.

No real users were recruited during development. The repository includes the local experience environment and seven tasks for future participant sessions. Public hosting, institutional APIs, SSO/TLS production deployment and Text-to-SQL adapter training were outside this verified candidate. [User study protocol](advanced-user-study.md)
