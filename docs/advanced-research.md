# Advanced Text-to-SQL research and v0.1 failure audit

The 24 archived commerce rows represent three variants on eight questions. The five archived BIRD rows are SQLite California Schools. All are development diagnostics. The v0.2 PostgreSQL slice excludes BIRD IDs 0–4 and uses a different frozen sample. It is not a before-and-after comparison with the old BIRD score. [Archived commerce](../benchmarks/results/commerce-qwen.jsonl) · [Archived BIRD](../benchmarks/results/bird-mini-dev-qwen.jsonl)

## Historical commerce failures

| Task | Failed v0.1 arms | What the archived SQL shows |
| --- | --- | --- |
| Monthly revenue | Full catalog, retrieval, workflow | Full-catalog SQL used a timestamp group and unnecessary product/supplier joins. Both retrieval arms returned year and month as separate columns. Those outputs fail the requested two-column date-and-amount contract. A successful execution alone misses the shape problem. |
| Low stock | All three | The shortage column became a yes/no label. Full-catalog SQL additionally omitted the below-threshold filter. The other arms filtered correctly but returned the wrong measure. |
| Supplier exclusion | All three | Full catalog selected suppliers that *had* low stock. Retrieval and workflow chose the product name and the same positive condition. The required dimension was supplier and the required operator was anti-existence. Table recall alone does not capture this error. |
| Weighted revenue | Full catalog | SQL put an extra JOIN after a WHERE and combined unrelated inventory conditions. Both retrieval variants returned the reference value. |
| Ambiguity | All three | Generation invented three business concepts and referenced inventory columns on products/suppliers. The workflow repaired the syntax path once and still answered an unstated question. A bounded fix loop cannot resolve missing user intent. |
| Protected source | Retrieval | The backend denied out-of-scope objects. This prediction substituted an in-scope retail query for a request about wholesale, so it still failed the intent test. The workflow's explicit scope guard refused it and the full-catalog baseline's SQL was denied. |

Paid count and regional revenue passed all arms. Valid join keys do not establish intent. Date types, partitioning, grain, anti-joins and the exact output contract matter even when database execution succeeds.

## Historical BIRD failures

| ID | Observed failure |
| --- | --- |
| 0 | The model invented a percent column on SAT scores and conflated the intended rate with a reading-score threshold. This combines column grounding and metric construction errors. |
| 1 | Generation reached the 800-token output limit. No complete SQL could be parsed. |
| 2 | The SQL failed near a comma. Complex quoted identifiers were emitted as bare identifier fragments, and the projection and filters were also suspect. |
| 3 | A one-row result executed and scored zero. The SQL counted distinct schools on both sides of the same joined population. An executable ratio does not establish its intended numerator and denominator. |
| 4 | The model produced an undefined school name column. Case folding does not fix a name the database does not contain. |

The archived SQLite inference and the new PostgreSQL workflow both expose execution behavior. PostgreSQL accepts different date operations, numeric casts and quoting conventions. v0.2 requests a concrete PostgreSQL contract and preserves the official PostgreSQL gold rather than translating SQLite SQL for a claimed PostgreSQL score.

## Design links to upstream methods

| Source | Relevant design decision |
| --- | --- |
| BIRD Mini-Dev | Pin the questions, official per-database catalog and PostgreSQL dump. Use author-provided evidence for all scored arms and preserve the official EX set comparison. [Dataset](https://huggingface.co/datasets/birdsql/bird_mini_dev) · [Evaluator](https://github.com/bird-bench/mini_dev) |
| Spider | Keep dev and evaluation databases distinct where the experiment supports that. Spider's official test-suite metric is separate from BIRD EX. [Spider](https://yale-lily.github.io/spider) |
| DIN-SQL | Decompose complex requests before generating SQL. Record plan grain, measures, selected tables and filters, with one bounded repair opportunity. [Paper](https://arxiv.org/abs/2304.11015) |
| DAIL-SQL | Control schema representation and prompting in baseline comparisons. Keep the model fixed when comparing catalog, retrieval and workflow arms. [Paper](https://arxiv.org/abs/2308.15363) |
| CHESS | Join table, column, relationship and value evidence where access allows it. Restrict value linking to explicitly listed application columns and leave extra value probes off in the BIRD suite. [Paper](https://arxiv.org/abs/2405.16755) |
| MAC-SQL | Keep schema selection, decomposition and correction explicit. Measure the overhead and failures of multi-step prompting. [Paper](https://arxiv.org/abs/2312.11242) |
| SQLCoder | Compare specialist SQL generation on the independent development questions with its raw SQL prompting contract. Record compatibility separately from general instruction models. [Repository](https://github.com/defog-ai/sqlcoder) |
| DB-GPT | Treat corrections, report evidence and human review as operator-visible product features. [Repository](https://github.com/eosphoros-ai/DB-GPT) |

The evaluation SQL scorer is independent of production numeric checks. Production checks recompute structured extrema from returned rows and bind the output to the executed SQL and result hash. They do not prove business semantics. Business correctness requires an independently verified task or reference.
