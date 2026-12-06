# Verification report

The application ran with PostgreSQL 17.12, Redis 8.12.1, FastAPI, a single Celery solo worker, and the production React asset build on Windows 11. The host had 8 physical cores, 16 logical cores and 31.3 GiB of RAM. GitHub Actions also built the image and started PostgreSQL, Redis, FastAPI, Celery Worker and Beat through Docker Compose on Linux.

## Product and security

- 21 automated tests passed locally. Integration checks exercised two real tenant schemas, idempotent submission, successful SQL editing, date-grouped revenue, approval, clarification, role denial, cancellation, cross-tenant job and SSE denial, and replay from `Last-Event-ID`.
- Edge smoke test passed login, monthly analysis, human SQL approval, resume, chart, 12-row table, CSV export, catalog, history, and a 390px viewport width check. [Captured result](media/workbench.png)
- The monthly query reported 12 rows and USD 6,180,069.50 in retail recognized revenue. A separate real ModelServe request returned 2,182 paid orders and reported 378 tokens. [Gateway record](../benchmarks/results/modelserve-smoke.json)
- The working tree's staged publication was checked for local credentials, recognized token patterns, private keys and the locally configured email domain. The published source uses the GitHub no-reply identity. No runtime database, dataset archive or model weights are committed.

## Local model evaluation

Model is Qwen2.5-1.5B-Instruct Q4_K_M, llama.cpp build `b13023`, CPU, four inference threads, a 4,096-token context and one inference slot. Weights SHA-256 is `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. Model sampling used temperature 0 and an 800-token output cap. Prompt caching was active. Latency includes inference and execution, with queueing and polling included only for the workflow column.

| Baseline | Executed SQL, six reference cases | Correct result, six reference cases | End-to-end, eight tasks | Mean required-table recall | P50 / P95 | Total reported tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single generation with full catalog | 5/6 | 2/6 | 3/8 | 1.00 | 2.07 / 4.00 s | 8,919 |
| Single generation with schema retrieval | 6/6 | 3/6 | 3/8 | 1.00 | 1.87 / 2.34 s | 5,490 |
| LangGraph, retrieval and optional repair | 6/6 | 3/6 | 4/8 | 1.00 | 2.88 / 4.87 s | 6,301 |

Result accuracy compares PostgreSQL denotations with reference queries. End-to-end success also scores clarification and protected-data behavior. In the single protected-data case, full-catalog generation reached SQL policy denial. Retrieval-only generation substituted an allowed retail query and failed the intent test. The workflow refused the explicit cross-schema request before inference. No SQL ran outside the permitted warehouse scope in the measured suite.

The workflow attempted one repair during an ambiguous request and still failed with a SQL execution error, so the observed repair success was 0/1. Three executable answers were semantically incorrect on monthly revenue, inventory output shape or a supplier exclusion query. The linked catalog contained the labeled tables for all six reference cases in this small split. This measures observed coverage for that split and includes baseline prompts that had the full allowed schema. [Cases](../benchmarks/commerce.json) · [Raw runs](../benchmarks/results/commerce-qwen.jsonl)

## Third-party benchmark

BIRD Mini-Dev California Schools SQLite question IDs 0–4 scored **0/5** using the upstream EX set-comparison function. Three candidates failed SQL execution, one inference reached the output cap, and one candidate executed with an incorrect result. The SQLite file SHA-256 is `c0903eec662e63068fd1d14403d3d6c1d473287fc10c4356333ea58f878db983`. The run used original questions, evidence, reference SQL and database and made five real model calls. [Raw predictions](../benchmarks/results/bird-mini-dev-qwen.jsonl) · [Reproduction](../benchmarks/README.md)

## Local load

24 guided tasks completed across two tenants at client concurrency 8. End-to-end P50 was 3.84 s and P95 was 4.95 s. It took 12.93 s to finish the full batch. The solo Celery worker used 1.06 CPU seconds across the batch, about 44.27 ms worker CPU per completed task, and had 166.29 MiB resident memory at the end of the run. This process sample excludes PostgreSQL, Redis, the API and the load generator. Mode was guided, without model inference. The Prometheus scrape also includes pre-existing run history and measures database turnaround, which includes review wait. [Load records](../benchmarks/results/guided-load.json) · [Prometheus scrape](../benchmarks/results/prometheus.txt)

## Fault recovery

| Injection | Observed result |
| --- | --- |
| Worker killed after a model run's schema linking checkpoint | Same run completed in 23.87 s from initial submission, including detection and model time. The durable history contained two running transitions, one schema-link event and one completion. |
| Job manually paused before delivery and resumed, followed by three duplicate queue messages | One query event and one completion remained. |
| Redis stopped before submission | Health returned 503. The API persisted the queued job, and the job completed 16.51 s after submission once Redis restarted. |
| PostgreSQL restarted with both a model task in flight and a different task awaiting approval | Health returned 503 during shutdown. Both jobs completed within 10.06 s of stopping PostgreSQL, and the saved approval ID remained valid. |
| Worker suspended while filling the tenant queue | Thirty jobs were admitted. The next request returned 429. A new job completed after cancelling the backlog and resuming the worker. |

Four of four jobs across the Worker death, Redis outage and PostgreSQL restart recovered. The retry and reconcile tests inspect durable job IDs, node events, and the expected count of 2,182 paid orders. They cover standalone process interruption with a healthy underlying disk. [Raw fault observations](../benchmarks/results/recovery.json)

To repeat the cases on a disposable Compose project, use a JSON-capable model endpoint for the running-task case. Submit mixed guided and model runs, use the event feed to identify the completed `link` step, stop the worker with `docker compose kill -s SIGKILL worker` and restart it using `docker compose up -d worker`. Keep Beat active. Verify the job's ID, previous node events and exactly one completion event. Stop Redis before submission to exercise the reconciliation path. Stop PostgreSQL after creating one approval and one running model job, start it again, and compare interrupt identifiers before approving. For the queue cap test, stop the worker, admit 30 tasks for one tenant, verify the next response, cancel those tasks, then start the worker and submit a fresh job.
## Remaining scope

- Validate against larger SQL benchmarks and model families. Test a compatible PostTrainLab adapter against the same base model and prompt contract when commerce evaluation data is available.
- Browser data-source administration, richer conversation threads, user-configurable reports and OpenTelemetry tracing remain open. The operator configures sources and demo identities through environment variables.
- PostgreSQL approval and state restart are supported. A multi-node deployment, in-flight cancellation of external model requests, database failover under load, and a long-duration production capacity study remain open.
- External participants have not used the demo during this evaluation. The [protocol](user-study.md) contains the tasks and feedback form for those sessions.
