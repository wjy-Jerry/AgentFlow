# AgentFlow v0.2 résumé and interview notes

Use the [verification report](advanced-verification.md) for numbers, model versions and experiment boundaries. v0.1 interview material remains available in [the original career guide](career.md).

| Direction | 中文 | English |
| --- | --- | --- |
| AI Agent | 基于 LangGraph 实现复杂问题规划、SQL 候选排序和有界修复，复用持久检查点与审批中断，记录候选、失败及恢复轨迹。 | Implemented query planning, candidate ranking and bounded repair in LangGraph, using durable checkpoints and approval interrupts with prediction and failure traces. |
| AI Agent 全栈 | 在 React 工作台接入模型配置选择、查询计划审批、SQL 诊断和来源指纹，通过 FastAPI 与 SSE 展示实际运行状态。 | Extended a React workbench with configured model selection, plan and SQL review, run diagnostics and evidence fingerprints, backed by FastAPI and replayable SSE. |
| DataEngineer Agent | 为历史订单和会话事件建立独立合成事实表，依据 PostgreSQL 列、外键、业务口径和授权值做 Schema Linking，并按来源授予只读权限。 | Built reproducible historical-sales and session-event facts, linked PostgreSQL columns and foreign keys with business metrics and scoped value hints, and evaluated with source-specific read-only roles. |
| Data Analyst Agent | 设计同比、环比、留存与转化漏斗评测，使用实际 SQL 结果核对口径、列形状和报告数值，并保留失败证据。 | Designed commerce holdouts for growth, retention and funnel analysis, comparing live SQL results and checking numeric report claims with traceable evidence. |
| AI Native | 搭建模型与工作流独立对照，固定 BIRD PostgreSQL 样本、数据和评分器，在本地推理下记录结果准确率、延迟、Token 和失败类别。 | Separated model and workflow effects with frozen BIRD PostgreSQL samples, pinned data and scoring code, and measured denotation, latency, tokens and failure categories from local inference. |
| 后端 | 为 FastAPI、Celery 与 LangGraph 增加 OpenTelemetry 关联、模型调用取消传播、操作方注册连接验证和数值证据完整性检查。 | Added OpenTelemetry correlation across FastAPI, Celery and LangGraph, propagated cancellation to the streaming model request, and verified registered read-only sources and report evidence. |

## Source interview questions

1. In `retrieval.py`, why weight normalized column identifiers differently from prose descriptions?
2. Which failure occurs when the endpoints of a join are retrieved and the linking relation is missing? How does the bridge search address it?
3. How would a schema change alter the immutable snapshot used by the RetrievalForge adapter?
4. Why are value hints restricted to operator-selected columns and question-matched terms?
5. How does the pipeline distinguish an ambiguous request from a syntactically failed draft?
6. Which aspects of a candidate can be ranked before execution and approval?
7. What checks protect a SQL repair that adds a relation outside the originally retrieved catalog?
8. How can the result fingerprint remain identical when the report renderer changes?
9. Which claims are verified by `reports.verify`, and what semantic errors require gold execution or human review?
10. How does a cancelling API transaction cause a worker to close its upstream HTTP stream?
11. How does an API trace context survive Redis redelivery and asynchronous execution?
12. Which benchmark variants isolate model size, full vs retrieved metadata, repair and candidate count?
13. Why does v0.2 report 30-question PostgreSQL EX separately from the five-question historical SQLite smoke test?
14. Why must exact SQL execution success, EX correctness and end-to-end task success have distinct denominators?
15. How would you extend connection checks and candidate validation for a registry with multiple gated data sources per tenant?
16. Why does a syntactically correct revenue query still need explicit event time, grouping and distinct-key rules?
17. How would you isolate a model request timeout from a database statement timeout during operational diagnosis?
18. What remains uncertain when a local quantized model is evaluated on only three public domains?
