# Reproduce the evaluations

Run the commerce suite from the repository root with Python 3.13, PostgreSQL and the same OpenAI-compatible model configured for the CLI and worker. Model weights stay local.

```bash
python -m benchmarks.commerce --env .env --url http://127.0.0.1:8000 --output commerce.jsonl
python -m benchmarks.load --env .env --url http://127.0.0.1:8000 --jobs 24 --concurrency 8 --output load.json
```

For model-mode comparisons, `prompt` supplies the whole authorized catalog in one call. `retrieval` supplies its lexical subset in one call. `workflow` uses LangGraph, that same initial schema retrieval, deterministic policy enforcement, and a maximum of one additional draft after a repairable failure. Its latency includes queueing and result polling. Each case retains candidate SQL when available. Correctness is based on PostgreSQL rows, with order required for time series and multiset comparison elsewhere. The guided branch is evaluated separately via integration and load tests.

## BIRD Mini-Dev

Subset is California Schools SQLite question IDs 0–4 inclusive from the canonical `Mini-Dev 1024` data revision `5b256b5a9c17478f06ed6912612e9a14d17065c8`. Keep question, evidence, reference SQL, difficulty and database unchanged. Use the canonical question JSONL and California Schools SQLite file at `minidev/MINIDEV/dev_databases/california_schools/california_schools.sqlite` in the upstream `minidev_0703.zip` package. Obtain the official evaluator from commit `1c49a375e76c471e218564da3f4617513d33e371`. [Questions and data card](https://huggingface.co/datasets/birdsql/bird_mini_dev/tree/5b256b5a9c17478f06ed6912612e9a14d17065c8) · [Database archive](https://drive.google.com/file/d/13VLWIwpw5E3d5DUkMvzw7hvHE67a4XkG/view) · [Scorer](https://github.com/bird-bench/mini_dev/blob/1c49a375e76c471e218564da3f4617513d33e371/evaluation/evaluation_ex.py)

```bash
python -m pip install func-timeout==4.3.5 psycopg2-binary==2.9.11 PyMySQL==1.1.2
python -m benchmarks.bird --env .env --database california_schools.sqlite \
  --questions mini_dev_sqlite.jsonl --scorer /path/to/mini_dev/evaluation --output bird.jsonl
```

AgentFlow uses the official `calculate_ex` for set comparison on the reference and predicted rows. The wrapper provides inference, read-only execution and a 30-second per-statement deadline. Public records contain question IDs, model predictions, diagnostic summaries and scores. The five-question slice measures basic transfer to one dataset and gives no estimate of full BIRD performance.
