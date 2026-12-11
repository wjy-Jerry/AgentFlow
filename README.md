# AgentFlow

**Recommended release** [v0.2.0-rc.1](https://github.com/wjy-Jerry/AgentFlow/releases/tag/v0.2.0-rc.1) · [v0.1 archive](https://github.com/wjy-Jerry/AgentFlow/releases/tag/v0.1.0-rc.1)

AgentFlow is a PostgreSQL data analysis workbench. Ask a commerce question, review the generated SQL, run it under a tenant-scoped read-only role, and inspect the result, report and workflow history. v0.2 adds relationship-aware schema linking, query plans for complex tasks, SQL candidate ranking, a bounded repair, numeric report evidence, and model selection.

[Advanced evaluation](docs/advanced-verification.md) · [Versioned experiments](benchmarks/advanced/) · [v0.2 operations](docs/advanced-operations.md) · [Live SQLCoder screenshot](docs/media/workbench-v02-model.png)

The v0.2 frozen PostgreSQL BIRD slice yielded 0/30 EX across the tested variants. That release includes the failed predictions, scoring controls, and raw resource measurements.

The v0.3 evaluation candidate revisits this slice and adds a database-disjoint PostgreSQL holdout, a one-call baseline and module ablations. See the [candidate experiment report](docs/v03-experiment.md) and [operating limits](docs/advanced-operations.md#v03-candidate).

![AgentFlow v0.2 workbench showing a real database result and run history](docs/media/workbench-v02.png)

## Quick start

Requires Python 3.13 and Docker Compose v2.

```bash
python scripts/make_env.py
docker compose up --build -d --wait
```

Open [the local workbench](http://127.0.0.1:8000). Copy the key in `AF_IDENTITIES` from your local `.env` for `retail-reviewer`. Pick **Show monthly paid revenue in 2025**, run the analysis, approve the SQL, and inspect the chart, report and CSV. Use a separate browser session with `retail-analyst` to submit jobs for review or `wholesale-reviewer` to explore the second tenant. API reference is available at [the local Swagger UI](http://127.0.0.1:8000/docs).

```bash
python -m pip install -r requirements-dev.txt
AF_TEST_URL=http://127.0.0.1:8000 python -m pytest -q
python -m benchmarks.load --jobs 24 --concurrency 8 --output load.json
docker compose logs -f worker
docker compose down
```

The last command keeps the demo data volumes. Warehouse SQL and metadata are under [db](db/). For an existing local PostgreSQL and Redis setup, initialize the schema using `db/bootstrap.sh`, load the generated environment and run `python -m agentflow.worker` once to apply checkpoint migrations. Start `python -m agentflow.server`, a Celery worker and a Celery Beat process. Build the bundled UI with `npm ci --prefix web && npm run build --prefix web`. Use the `solo` Celery pool on Windows.

### Real inference

Set `AF_MODEL_URL`, `AF_MODEL_NAME` and, if required, `AF_MODEL_KEY` in `.env`, then recreate the API and worker. The model endpoint must support Chat Completions with JSON output and be reachable from the worker. For a local CPU model, use llama.cpp with the Qwen GGUF documented in the [evaluation report](docs/verification.md). Choose **Model inference** in the workbench. The application starts in guided mode.

### Data and sources

The default deployment creates two tenants with independent warehouse schemas and read-only database roles. The original checkout facts use deterministic synthetic 2025 data. v0.2 adds historical sales for 2024–2025 and session stages for funnel analysis. Each schema contains customers, suppliers, products, orders, order items and inventory. The retail and wholesale fixtures have 2,400 and 600 orders respectively. Only paid orders count toward recognized revenue. The data catalog displays metadata read from PostgreSQL and exposes metric definitions, foreign keys and quality checks.

Register a source by adding a tenant, display name, schema and a scoped read-only DSN to the operator-managed `AF_SOURCES` list and adding workspace identities in `AF_IDENTITIES`. The initial workbench uses one schema per tenant. Built-in guided queries require the commerce schema.

## Architecture

```mermaid
flowchart LR
    U["React workbench"] <-->|"REST and replayable SSE"| A["FastAPI"]
    A --> J[("PostgreSQL state database")]
    A --> R[("Redis broker")]
    B["Celery Beat"] --> R
    R --> W["Celery worker"]
    W --> G["LangGraph"]
    G <--> J
    G -->|"Metadata and validated SELECT"| P[("PostgreSQL warehouse")]
    G -->|"Plan, drafts and limited repair"| L["OpenAI-compatible models"]
    A --> T["OpenTelemetry export"]
    W --> T
    A -->|"Schema and quality"| P
```

### Workflow

```mermaid
flowchart TD
    S((Start)) --> D["Discover schema"]
    S --> C["Classify task"]
    D --> L["Link schema"]
    C --> L
    L -->|"Complex request"| P["Plan grain, join path, filters and measures"]
    P --> Q["Generate and rank candidates"]
    P -->|"Missing detail"| I
    L -->|"Simple request"| Q
    Q -->|"Missing detail"| I["Interrupt for clarification"]
    I -->|"User answers"| L
    Q --> V["Validate SQL AST and scope"]
    V -->|"Policy rejection, retry budget available"| Q
    V -->|"Validated, review required"| H["Interrupt for SQL approval"]
    H -->|"Approve or edit"| X["Validate again and execute read-only"]
    H -->|"Reject"| F((End))
    V -->|"Validated, review optional"| X
    X -->|"Repairable SQL error, retry budget available"| Q
    V -->|"Terminal error"| F
    X -->|"Terminal error"| F
    X --> A["Analyze and build report"]
    A --> E["Verify report facts and result fingerprint"]
    E --> F
```

The graph separates metadata and task classification, lexical schema linking, model decisions, authorization, SQL execution and deterministic delivery. A second draft can see SQL feedback and the full allowed catalog. SQL approval uses the active interrupt ID. Edited approval SQL is validated twice. Pausing a run stops progression at a node boundary and keeps its checkpoint available. Cancelling suppresses final delivery. A query already in progress can run until its statement timeout.

PostgreSQL atomically persists request admission and audit events. An idempotency key is scoped to tenant and submitter. Celery delivery is at least once. A periodic reconciliation task republishes stale eligible jobs, and a PostgreSQL advisory lock prevents simultaneous processing under healthy database connectivity. Recovery can repeat a model call or read-only query when a process stops before its checkpoint. There is no exactly-once guarantee for external calls.

## Evidence and limits

- [Historical failure analysis and advanced research](docs/advanced-research.md)
- [Market and stack research](docs/research.md)
- [v0.2 usage study](docs/advanced-user-study.md)
- [v0.2 career materials and additional interview questions](docs/advanced-career.md)
- [Verification, performance and known gaps](docs/verification.md)
- [Evaluation cases and runners](benchmarks/)
- [Ecosystem compatibility](docs/integrations.md)
- [User testing protocol](docs/user-study.md)
- [Bilingual résumé bullets and interview questions](docs/career.md)
- [License and acknowledgments](docs/third-party.md)

Static bearer credentials and application-level workflow scoping are intended for this shared demo. Production deployment needs SSO, TLS, a managed secrets and audit policy, connection pooling and independent security validation. The verifier checks row shape, limits, reported numeric evidence and the SQL/result fingerprint. Execution comparison with independently authored reference SQL measures business correctness.
