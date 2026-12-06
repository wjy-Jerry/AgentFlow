# AgentFlow

AgentFlow is a PostgreSQL data analysis workbench. Ask a commerce question, review the generated SQL, run it under a tenant-scoped read-only role, and inspect the result, report and workflow history. A guided mode uses a small set of built-in queries against real data. Model mode uses a configurable OpenAI-compatible endpoint.

![Completed monthly analysis, with a chart, report and workflow audit trail](docs/media/workbench.png)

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

The default deployment creates two tenants with independent warehouse schemas and read-only database roles. Both use deterministic synthetic 2025 data. Each schema contains customers, suppliers, products, orders, order items and inventory. The retail and wholesale fixtures have 2,400 and 600 orders respectively. Only paid orders count toward recognized revenue. The data catalog displays metadata read from PostgreSQL and exposes metric definitions, foreign keys and quality checks.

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
    G -->|"Structured SQL proposal"| L["OpenAI-compatible model"]
    A -->|"Schema and quality"| P
```

### Workflow

```mermaid
flowchart TD
    S((Start)) --> D["Discover schema"]
    S --> C["Classify task"]
    D --> L["Link schema"]
    C --> L
    L --> Q["Draft SQL and define metric"]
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
    A --> E["Verify result shape"]
    E --> F
```

The graph separates metadata and task classification, lexical schema linking, model decisions, authorization, SQL execution and deterministic delivery. A second draft can see SQL feedback and the full allowed catalog. SQL approval uses the active interrupt ID. Edited approval SQL is validated twice. Pausing a run stops progression at a node boundary and keeps its checkpoint available. Cancelling suppresses final delivery. A query already in progress can run until its statement timeout.

PostgreSQL atomically persists request admission and audit events. An idempotency key is scoped to tenant and submitter. Celery delivery is at least once. A periodic reconciliation task republishes stale eligible jobs, and a PostgreSQL advisory lock prevents simultaneous processing under healthy database connectivity. Recovery can repeat a model call or read-only query when a process stops before its checkpoint. There is no exactly-once guarantee for external calls.

## Evidence and limits

- [Market and stack research](docs/research.md)
- [Verification, performance and known gaps](docs/verification.md)
- [Evaluation cases and runners](benchmarks/)
- [Ecosystem compatibility](docs/integrations.md)
- [User testing protocol](docs/user-study.md)
- [Bilingual résumé bullets and interview questions](docs/career.md)
- [License and acknowledgments](docs/third-party.md)

Static bearer credentials and application-level workflow scoping are intended for this shared demo. Production deployment needs SSO, TLS, a managed secrets and audit policy, connection pooling and independent security validation. The result verifier checks shape and row limits. Execution comparison with reference SQL is the separate business correctness test.
