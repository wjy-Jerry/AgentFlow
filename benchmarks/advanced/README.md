# Advanced Text-to-SQL evaluation

Use the frozen [protocol](protocol.json). All model calls must use an actual free local endpoint or an explicitly authorized provider. The archived v0.1 questions are separated from the six development questions, twelve enterprise holdout questions, and thirty BIRD PostgreSQL question IDs.

## Development and enterprise

```bash
python -m benchmarks.advanced.run --suite dev --env .env --variant full \
  --model qwen15 --output dev-qwen15.jsonl
python -m benchmarks.advanced.run --suite enterprise --env .env --variant workflow \
  --model qwen7 --output enterprise-workflow.jsonl
python -m benchmarks.advanced.run --suite enterprise --env .env --variant guided \
  --output enterprise-guided.jsonl
```

Match profile identifiers to `AF_MODEL_PROFILES` in your environment. Freeze model files and inference settings independently of the holdout results.

## BIRD PostgreSQL

1. Download the question JSONL and `baseline_inference/schemas/postgresql.json` at the revision pinned in [bird30.json](bird30.json).
2. Extract `minidev/MINIDEV_postgresql/BIRD_dev.sql` from the [official archive](https://drive.google.com/file/d/13VLWIwpw5E3d5DUkMvzw7hvHE67a4XkG/view) and verify the dump hash. Restore to a dedicated PostgreSQL database named `af_bird_v2` with the dump owner, under a trusted test operator. The archive's tables share `public`.
3. Set `AF_BIRD_ADMIN_DSN` to the local test administrator connection for that database and run `python -m benchmarks.advanced.bird_roles --schemas postgresql.json --output bird-readers.env`. The script grants SELECT on each domain's official relation list to its own role. Keep this file local and out of commits.
4. Check out the scorer revision from the frozen manifest. Install its import dependencies as described in [the historical evaluator instructions](../README.md).
5. Run each frozen model and variant. For the RetrievalForge arm, run the pinned service with its source directory and local UniXcoder checkpoint. Pass the same source directory and a loopback URL using `--rf-source-root` and `--rf-url`.

```bash
python -m benchmarks.advanced.run --suite bird --env bird-readers.env \
  --model-env .env --questions mini_dev_postgresql.jsonl --scorer /path/to/mini_dev/evaluation \
  --variant workflow --model qwen7 --private-output /local/path/bird-evidence.jsonl \
  --output bird-workflow.jsonl
python -m benchmarks.advanced.summary bird-workflow.jsonl
```

The runner imports the upstream `calculate_ex` set-comparison function and runs the original reference SQL against PostgreSQL with the reference deadline. Candidate queries retain application AST and database role policy. The offline graph bypasses manual interaction only for its explicitly scoped test roles. It receives the official evidence in every arm, with additional live value probes disabled. The published raw rows retain predictions, diagnostics, counts and hashes. The optional private output carries original questions, evidence, reference SQL and result rows. This keeps redistributable evidence separate from upstream data and any rows containing identifying values.

The v0.2 frozen slice spans California Schools, Debit Card Specializing and Formula 1. It mixes 3 moderate and 27 challenging annotations. Reproduce the historical graph and its ablations from tag `v0.2.0-rc.1`.

## Candidate evaluation on PostgreSQL

Use `--all-domains` when provisioning a fresh role manifest. Use the same pinned input bytes and scorer for all arms. `--suite bird` resolves the 30 earlier case IDs. `--suite bird_holdout` takes the two lowest SHA-256 ranks from each of the eight other databases. The rank input is `agentflow-v03-bird-holdout-v1:<database>:<question_id>`. The holdout therefore contains 16 cases and no database from the previous AgentFlow BIRD results. `--suite bird_full` runs all 500 pinned cases.

Freeze the model on the six commerce development cases. Rank by correct results, then executable results, then fewer reported tokens. Run all holdout arms with the same endpoint, model parameters, author evidence, PostgreSQL snapshot and application SQL policy:

| Variant | Contract |
| --- | --- |
| `workflow` | Relationship-aware schema linking, one SQL draft, up to two repairs, then report verification |
| `direct_sql` | One plain SQL model call with the complete authorized catalog and shared execution policy |
| `without_repair` | Candidate workflow with repair disabled |
| `without_linking` | Candidate workflow with the complete catalog at both draft and repair |
| `with_plan` | Candidate workflow with optional planning on complex prompts |

For example, replace `frozen-profile` with the pinned profile alias:

```bash
python -m benchmarks.advanced.run --suite bird_holdout --env bird-readers.env \
  --model-env .env --questions mini_dev_postgresql.jsonl --scorer /path/to/mini_dev/evaluation \
  --variant workflow --model frozen-profile --output holdout-workflow.jsonl
python -m benchmarks.advanced.summary holdout-workflow.jsonl
```

The runner scores both sets using the upstream PostgreSQL set comparator. It records original case IDs, SQLSTATEs, selected-table recall, execution success, and model-reported tokens. A reference failure keeps its place in the denominator and is also reported separately. Candidate EX requires an independently executed result match. For workflow arms, end-to-end success also requires the report verification check. This verifies that report facts follow from the returned rows. Human review wait is excluded from offline latency. Values matched by live probes are disabled across offline arms. Use a fresh output path for every combination and keep credentials, private result rows and source data outside the repository.
