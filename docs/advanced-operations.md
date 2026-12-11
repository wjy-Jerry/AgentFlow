# Run v0.2 locally

Use a fresh Compose project for demos while keeping v0.1 volumes available. Generate a unique environment file from the repository root, load it with `--env-file`, and bind the API to a free port if v0.1 is already running.

```bash
python scripts/make_env.py --file .env.v02
docker compose -p agentflow-v02 --env-file .env.v02 up --build -d --wait
```

Use `AF_PORT` in that file to override the default 8000. Guided Mode executes the original preset SQL against the real commerce data. For model inference, supply `AF_MODEL_PROFILES` as an object of named aliases with `url`, `name`, optional `key_env`, `max_tokens`, `json_schema`, and `protocol`. Endpoint credentials stay in environment variables. Enable `json_schema` when the endpoint supports Chat Completions structured output. The legacy `AF_MODEL_URL`, `AF_MODEL_NAME` and `AF_MODEL_KEY` configuration remains supported. The specialist profile sets `protocol` to `sqlcoder` and uses the model's raw OpenAI-compatible completions endpoint. The service URL must be reachable from the worker.

A native profile for a running llama.cpp specialist on the same host is:

```json
{"specialist":{"url":"http://127.0.0.1:58119/v1","name":"sqlcoder7","protocol":"sqlcoder","max_tokens":640}}
```

For a container deployment, use a separately scoped network path to the model. The local test commands and pinned weight identifiers are in the evaluation report.

Use the workbench Data Catalog connection check or run `python -m agentflow.source_check retail` with the application's environment loaded. Only operators register endpoints through `AF_SOURCES`. Explicit `value_columns` can allow at most eight sampled attributes to return terms found in the question. Only grant access to attributes cleared for disclosure to the chosen model endpoint.

For the original bundled warehouses, the image migration adds job profile and trace columns while preserving existing jobs. Run `db/upgrade_warehouse.sql` against the bundled warehouse as its owner to add the new analytics tables and reader grants. This optional fixture upgrade leaves the original tables unchanged. Registered production sources do not receive synthetic migrations.

Set `OTEL_EXPORTER_OTLP_ENDPOINT` to an OTLP/HTTP collector or use `AF_TRACE_CONSOLE=1` to inspect local spans. Application traces carry correlation through PostgreSQL job admission into Celery and LangGraph node/model spans. The tracing code emits timing, token and error-class attributes. Query text, bound data, prompt bodies and credentials are omitted from trace attributes. Use the browser's Diagnostics pane for tenant-authorized SQL history.

Only new Model Mode jobs require final SQL review before execution, including model-generated repairs. Candidate selection ranks EX-free structural signals before SQL review. Cancellation closes the streaming upstream HTTP request when the worker sees the durable cancellation state. Whether the underlying inference engine stops work after disconnect depends on that service. SSE provides transport replay through a durable database cursor.

## v0.3 candidate

Create an independent Compose project and environment so it can run alongside the earlier candidate.

```bash
python scripts/make_env.py --file .env.v03
docker compose -p agentflow-v03 --env-file .env.v03 up --build -d --wait
```

Model Mode uses a plain SQL draft for standard chat profiles and keeps the specialist completion endpoint for SQLCoder. JSON Schema remains available for the experimental planning arm. The workflow sends names, types, primary keys, foreign keys and relevant business definitions. It runs up to two repairs on policy, model-output or PostgreSQL errors. Each valid revised statement returns to the approval gate. A query timeout or lock timeout ends the run with a bounded failure. PostgreSQL data errors send only a SQLSTATE and a generic diagnostic to the model.

Each application query executes in a read-only transaction with a 3.5-second statement timeout, a 750 ms lock timeout, 4 MB work memory per plan operation, and parallel workers disabled. The generated SQL resolves physical tables against the authenticated source catalog and executes with a PostgreSQL catalog search path. The application returns up to 250 rows and 256 KB of serialized row data. For bundled sources, a database administrator applies the 64 MB temporary-file limit in `db/upgrade_warehouse.sql` or during fresh bootstrap. For registered external sources, configure a separate login per tenant and grant SELECT only on its authorized relations. Configure the server-side temporary-file limit for each dedicated login.

The result chart uses a categorical dimension when its displayed labels are unique. Queries with ambiguous labels remain available as tables. An empty result and a result capped before its first row appear as distinct report states.

The supplemental model evaluation used Qwen3.5-9B Q4_K_M with llama.cpp b13023. Run the local model with a 4096 context, one slot and reasoning disabled. Set the path to the exact GGUF identified by the checksum in the candidate evidence.

```bash
llama-server -m /path/to/Qwen3.5-9B-Q4_K_M.gguf --alias qwen3.5-9b \
  --jinja --reasoning off -c 4096 -np 1 --host 127.0.0.1 --port 58114
```

An example standalone profile follows. Point the URL to an address reachable from the Worker in a container deployment.

```json
{"qwen35":{"url":"http://127.0.0.1:58114/v1","name":"qwen3.5-9b","json_schema":true,"max_tokens":640}}
```
