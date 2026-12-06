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

## 50 questions grounded in the source

### 业务数据和元数据

`db/002_commerce.sql · agentflow/warehouse.py`

1. 零售和批发数据如何保证可复现？两者数据有何差异？
2. 订单头与订单行分别是什么粒度？联表后如何避免重复计数？
3. 销售额为什么只有 paid 订单？退款、税费和运费如何扩展？
4. Schema Discovery 如何读取 PostgreSQL 列注释和外键？
5. 目录查询为什么检查 has_table_privilege？
6. 外键定义里的 schema 前缀如何影响 Schema Linking？
7. retrieve 如何评分？词法检索会漏掉哪些提问？
8. 为什么第二次模型生成使用完整租户目录？
9. 怎样为新仓库注册数据源并验证最小权限？
10. 当前质量检查能识别哪些缺陷？如何增加 freshness SLO？

### LangGraph 和模型

`agentflow/workflow.py · agentflow/planning.py`

11. classify 与 discover 如何在并行分支结束后聚合？
12. 哪些节点调用模型？哪些业务规则应由确定性步骤负责？
13. State 中哪些字段跨 Worker 重启保留？
14. Thread ID 为何使用持久化的 job UUID？
15. 为什么 interrupt 恢复时节点会重新运行？该节点允许什么副作用？
16. 当模型同时返回 SQL 和解释时，解析层如何处理？
17. SQL 错误反馈如何进入第二次模型请求？
18. 审批后 SQL 失败触发修复时，为什么需要再次审批？
19. 结构验证与业务正确性评估如何配合？
20. 如何在不改业务 graph 的情况下切换推理服务？

### 安全和分布式可靠性

`agentflow/api.py · agentflow/worker.py · agentflow/warehouse.py`

21. 幂等键的作用域是什么？同键不同参数如何处理？
22. 事务提交成功但 Redis 发布失败后，哪个路径恢复任务？
23. 为什么任务派发仍是 at least once？举一个会重复推理的时序。
24. 为什么 Worker 需要 advisory lock？数据库连接断开会影响什么？
25. 审批时怎样防止旧表单批准新一轮 SQL？
26. SSE 如何确认当前用户有权看 job 和历史事件？
27. 语法树如何区分 CTE 与真正的物理表？
28. AST 校验、数据库权限和事务只读分别拦截什么？
29. 为何要同时限制行数、字节数、锁等待和查询时间？
30. 取消 running job 时，正在执行的 SQL 与最终报告分别会怎样？

### 全栈和运维

`web/src/main.tsx · web/src/api.ts · compose.yaml`

31. 为什么前端使用带 Authorization 的 fetch 流读取 SSE？
32. 服务端与浏览器怎样维护 Last-Event-ID？
33. 完成事件产生与 SSE 查询之间可能出现什么竞争？
34. Report、Table 和 Chart 共享哪份查询结果？
35. 导出 CSV 时怎样处理可能被电子表格当成公式的文本？
36. 历史列表选中旧 run 时怎样避免回到另一任务的状态？
37. 为什么默认 HTTP 端口只绑定到回环地址？
38. Docker Compose 接入初始化脚本和迁移服务的顺序是什么？
39. 监控中的 turnaround 是哪个时间范围？人工等待计入吗？
40. 接入公司 SSO 需要替换哪个边界，哪些授权规则仍应保留？

### 评测和架构权衡

`benchmarks/ · tests/ · docs/verification.md`

41. 如何区分 SQL 可执行率、结果准确率和端到端成功率？
42. 商业评测为何有的题保留排序，有的用多重集？
43. BIRD Mini-Dev 为什么使用官方 EX 评分函数？
44. 如何固定 BIRD 子集并验证数据库数据来源？
45. 怎样用 Schema Retrieval Recall 解释检索与生成错误？
46. 执行反馈修复率的分母应是所有错误，还是尝试修复的错误？
47. 为什么本地推理延迟会受上下文大小和缓存影响？
48. Worker 被杀后，如何证明结果是恢复完成的而非重复创建？
49. 怎样从单机负载验证扩展到真实集群容量与故障域实验？
50. 如果接入 PostTrainLab Adapter，怎样确认任务、模板、样本和指标可比？
