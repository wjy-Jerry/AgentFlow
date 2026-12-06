# Market and technical research

Employer postings reviewed on 2026-12-06 represent a qualitative sample. Availability and titles can change.

| Direction | Employer signal | AgentFlow evidence |
| --- | --- | --- |
| Data engineering for agents | Appnovation asks for governed data, catalog metadata, data quality and orchestration. | Live catalog, foreign keys, quality checks, metric definitions and warehouse grants. [Posting](https://job-boards.greenhouse.io/appnovation/jobs/8747544002) |
| Data analyst agent | CrossCountry Consulting asks analysts to validate text-to-SQL against known answers and author business definitions or synonyms. | Reference SQL, denotation comparison, lexical schema linking and reports. [Posting](https://jobs.lever.co/crosscountry-consulting/b043ecd7-c72b-43b3-997e-bd787e7f7930) |
| Enterprise agent platform | WorkWave emphasizes grounding over real data and a defensible evaluation loop. | Auditable functions, recorded failures, permission and recovery tests. [Posting](https://jobs.lever.co/workwave/c96d8538-4d6c-410b-b0fe-1b36d29d06ca) |
| AI Agent full stack | Monticello emphasizes React/Python tools and AI-enabled business intelligence. | React workbench, FastAPI, live SSE and SQL review. [Posting](https://job-boards.greenhouse.io/monticelloam/jobs/4418651009) |
| AI Native applications | Artefact covers conversational interfaces over enterprise data, workflow automation and end-to-end evaluation. | Connected product loop with reports, revisions and a model adapter. [Posting](https://job-boards.greenhouse.io/artefactlinkedin/jobs/8826877002) |
| Backend and enterprise orchestration | Gibson Dunn asks for persistent state, retries, checkpointing, human review and safe recovery. | Durable job admission, idempotency, persistent graph state and read-only, replay-safe queries. [Posting](https://job-boards.greenhouse.io/gibsondunn/jobs/4377875009) |

## Technical choices

| Upstream | Scope considered | Decision |
| --- | --- | --- |
| LangGraph | Directed graphs, join barriers, durable state and interrupts keyed by thread. | Use StateGraph, synchronous checkpoint durability, PostgresSaver and Command resume. [Documentation](https://docs.langchain.com/oss/python/langgraph/persistence) · [Source](https://github.com/langchain-ai/langgraph) |
| LangChain | Message format and model provider integration. | Use its ChatOpenAI adapter with a configurable OpenAI-compatible endpoint. [Documentation](https://docs.langchain.com/oss/python/integrations/chat/openai) · [Source](https://github.com/langchain-ai/langchain) |
| Dify | Visual LLM workflows and self-hosted application delivery. | Drawing reference for run inspection. The product needs custom SQL and tenant-aware approvals. [Documentation](https://docs.dify.ai/en/home) · [Source](https://github.com/langgenius/dify) |
| n8n | Business automation with broad integration catalog. | A future system may call the API after external events. Current scope centers on the commerce loop. [Documentation](https://docs.n8n.io/) · [Source](https://github.com/n8n-io/n8n) |
| DB-GPT | Controlled data agents, metadata-to-SQL and inspectable results. | Product and interaction reference. Keep one measurable LangGraph workflow. [Source and documentation links](https://github.com/eosphoros-ai/DB-GPT) |
| Vanna | Database-grounded generation through retrieval and user-aware tools. | Compare catalog grounding as an evaluation baseline. Upstream repository is archived. [Documentation](https://vanna.ai/docs) · [Source](https://github.com/vanna-ai/vanna) |
| Apache Airflow | Scheduled DAGs and batch workflows. | A possible scheduler for periodic catalog checks. Interactive requests use Celery. [Documentation](https://airflow.apache.org/docs/apache-airflow/stable/index.html) · [Source](https://github.com/apache/airflow) |
| Celery | Queue workers, Redis transport and acknowledgement/visibility semantics. | Use for delivery, retries and periodic dispatch; keep workflow truth in PostgreSQL. [Documentation](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html) · [Source](https://github.com/celery/celery) |
| Temporal | Durable distributed workflows, retries, timers and long-lived signals. | Reconsider for cross-service orchestration or stronger production operational requirements. LangGraph owns the current graph state. [Documentation](https://docs.temporal.io/workflows) · [Source](https://github.com/temporalio/temporal) |
| Spider | Cross-domain tasks and official test-suite execution metric. | Keep official Test Suite Accuracy if added. A single SQLite snapshot cannot substitute for test-suite scoring. [Dataset](https://yale-lily.github.io/spider) · [Evaluator](https://github.com/taoyds/test-suite-sql-eval) |
| BIRD | Value-heavy SQL with task evidence and official EX scoring. | Prefer a versioned Mini-Dev database subset with intact questions, evidence, gold SQL and scoring. [Dataset](https://huggingface.co/datasets/birdsql/bird_mini_dev) · [Source](https://github.com/bird-bench/mini_dev) |

FastAPI and Pydantic handle API validation, Psycopg keeps SQL transaction semantics visible, and SQL migrations are numbered for the seed schema. React with Vite supports a same-origin internal UI without SSR. PostgreSQL is the execution engine for the application and its business evaluation. Redis delivers Celery tasks. The Prometheus endpoint exposes tenant-aggregated job counts and completed-run turnaround. OpenTelemetry, a separate analytical engine and a vector index are candidates when instrumentation or retrieval evidence justifies the added runtime.
