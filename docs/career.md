# Bilingual résumé descriptions

Use the profile that matches the role. Consult the verification report before quoting metrics.

| Profile | 中文 | English |
| --- | --- | --- |
| AI Agent 开发 | 用 LangGraph 构建数据分析工作流，接入结构化模型输出、Schema Linking、SQL 校验与有限修复，并实现 PostgreSQL Checkpoint 和人工审批恢复。 | Built a LangGraph data agent with structured model output, schema linking, bounded SQL repair, PostgreSQL checkpoints and resumable SQL review. |
| AI Agent 全栈 | 开发 React/TypeScript 分析工作台和 FastAPI 服务，联通问题提交、节点 SSE、SQL 编辑审批、交互图表、CSV 与历史任务。 | Shipped a React/TypeScript workbench backed by FastAPI and SSE for submitting analyses, inspecting run events, editing and reviewing SQL, and exporting results. |
| DataEngineer Agent | 构建合成交易业务数仓，自动发现 PostgreSQL 表、字段与外键，维护指标口径与数据质量检查，并以租户独立角色控制只读查询。 | Built a synthetic commerce warehouse with live PostgreSQL metadata discovery, foreign-key traversal, metric definitions, quality checks and tenant-specific read-only roles. |
| Data Analyst Agent | 实现从自然语言业务问题到 SQL、报表和图表的分析路径，以参考查询的执行结果评估指标口径与任务正确性。 | Delivered a question-to-report workflow for commerce analytics and evaluated metric correctness by comparing query results against reference SQL. |
| AI Native 软件研发 | 将真实推理、业务口径、人工决策和证据追踪收入同一分析产品，支持用户澄清需求并在审批后继续执行。 | Integrated model inference, business definitions, human review and traceable outputs into a data product with clarification and approval workflows. |
| 后端开发 | 用 FastAPI、PostgreSQL、Celery 和 Redis 实现持久化任务、租户隔离、幂等请求、并发执行防重、断点恢复及可重放的 SSE。 | Engineered durable jobs using FastAPI, PostgreSQL, Celery and Redis, with scoped authorization, idempotent admission, advisory locking, recovery and replayable SSE. |

## Technical discussion

- PostgreSQL stores job truth and graph state. Redis and Celery handle dispatch. A committed job can be discovered again after a missed publish, and advisory locks prevent simultaneous processing for a job.
- Model output is an untrusted proposal. AST scope, role grants, read-only transactions and statement limits constrain execution independently of model instructions.
- An approval is bound to the interrupt ID and reviewed SQL. An edit is validated on submission and again at execution. A repaired draft follows the approval edge again.
- Shape checks catch delivery defects. Business correctness is measured with reference queries and clearly sourced public evaluation, because an executable query can still answer the wrong question.
- The local model and a single worker expose modest-model limits and queue timing. Explain the machine, workload and measurement denominator when reporting results.
