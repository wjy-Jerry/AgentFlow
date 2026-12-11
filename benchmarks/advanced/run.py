"""Execution-based comparisons with separate dev, enterprise holdout and BIRD inputs."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
from uuid import uuid4

import httpx
import psycopg
from langgraph.checkpoint.memory import InMemorySaver
from psycopg import sql
from pydantic import BaseModel, Field
from sqlglot import parse_one

from agentflow import providers, retrieval, sqlagent, warehouse
from agentflow.settings import Source, sources
from agentflow.workflow import build
from benchmarks.commerce import load_env, normalized

ROOT = Path(__file__).resolve().parent
FLOWS = {"workflow", "without_repair", "with_plan", "without_linking", "guided"}
VARIANTS = ("direct", "direct_sql", "full", "retrieval", "rf_retrieval", "workflow", "without_repair",
            "with_plan", "without_linking", "guided", "sqlcoder")
RAW_CAP = 50_000


class SingleSQL(BaseModel):
    sql: str = Field(default="", max_length=12_000)
    clarification: str = Field(default="", max_length=350)


def raw_query(source, statement, *, reference=False):
    trimmed = statement.strip().rstrip(";")
    with warehouse.reader(source, include_schema=reference) as conn:
        if reference:
            conn.execute("SET LOCAL statement_timeout = '25s'")
        bounded = sql.SQL("SELECT * FROM ({}) AS af_eval LIMIT {}").format(sql.SQL(trimmed), sql.Literal(RAW_CAP + 1))
        cursor = conn.execute(bounded, prepare=True)
        rows = cursor.fetchmany(RAW_CAP + 1)
    if len(rows) > RAW_CAP:
        raise ValueError("evaluation_row_cap")
    return rows


def evidence_hash(rows):
    lines = sorted(json.dumps(row, ensure_ascii=False, default=str, sort_keys=True) for row in rows)
    return sha256("\n".join(lines).encode()).hexdigest()


def direct(model, variant, case, metadata, evidence):
    if variant == "direct_sql":
        prompt = retrieval.render(metadata, quoted=True) + "\n\nQuestion: " + case["question"]
        if evidence:
            prompt += "\nEvidence: " + evidence
        try:
            reply, usage = providers.chat(model, "Write one PostgreSQL SELECT query that answers the question. "
                                          "Return only SQL without Markdown.", prompt, stage="draft", structured=False)
        except providers.InferenceError as exc:
            return {"calls": [{"stage": "draft", "model": model.name, **exc.usage, "error": exc.code}],
                    "error": exc.code}
        text = reply.strip()
        if text.lower().startswith("```sql\n") and text.endswith("```"):
            text = text[7:-3].strip()
        return {"sql": text, "calls": [{"stage": "draft", "model": model.name, **usage}]}
    if variant == "sqlcoder":
        start = monotonic()
        prompt = sqlagent.specialist_prompt(case["question"], metadata, evidence)
        with httpx.Client(timeout=90, trust_env=False) as client:
            reply = client.post(model.url.rstrip("/") + "/completions", json={
                "model": model.name, "prompt": prompt, "max_tokens": model.max_tokens,
                "temperature": 0, "stop": ["```", "###"],
            })
            reply.raise_for_status()
            result = reply.json()
        choice = result["choices"][0]
        text = choice["text"].strip()
        usage = {"stage": "draft", "model": model.name, **result.get("usage", {}),
                 "elapsed_ms": round((monotonic() - start) * 1000, 2)}
        if choice["finish_reason"] == "length":
            return {"calls": [usage], "error": "output_truncated", "partial": text}
        return {"sql": text, "calls": [usage]}
    # The legacy-style direct baseline emits one query from names and types. All direct variants have one model call.
    source = retrieval.render(metadata, descriptions=variant != "direct")
    instruction = "Translate the question into one read-only PostgreSQL SELECT. Return only a JSON object with string keys sql and clarification. Use empty sql for an ambiguous request."
    payload = {"question": case["question"], "schema": source, "evidence": evidence}
    if variant != "direct":
        instruction += " Use declared foreign keys, preserve requested result columns and aggregation grain, and respect metric definitions."
    plan, call, partial = sqlagent.request_model(model, instruction, payload, SingleSQL, "draft", None)
    if plan is None:
        return {"calls": [call], "error": call["error"], "partial": partial[:1500]}
    return {"sql": plan.sql, "clarification": plan.clarification if not plan.sql else "", "calls": [call]}


def flow(model, variant, case, source, evidence):
    config = {"configurable": {"thread_id": str(uuid4())}, "recursion_limit": 25}
    options = sqlagent.Options(plan=variant == "with_plan", repair=variant != "without_repair",
                               linked_context=variant != "without_linking", values=False)
    graph = build(source, InMemorySaver(), {source.schema}, model=model, options=options)
    input_state = {"question": case["question"], "mode": "guided" if variant == "guided" else "model",
                   "approval_required": False, "allow_clarification": "db_id" not in case, "evidence": evidence}
    events = []
    for update in graph.stream(input_state, config, stream_mode="updates"):
        for node, output in update.items():
            if not node.startswith("__") and output:
                events.append({"node": node, **{key: output[key] for key in ("error_code", "feedback", "node_ms", "sqlstate") if output.get(key)}})
    snapshot = graph.get_state(config)
    state = snapshot.values
    interrupt = snapshot.interrupts[0].value if snapshot.interrupts else {}
    return {
        "sql": state.get("sql"), "calls": state.get("model_calls", []), "candidates": state.get("candidates", []),
        "selected_tables": [table["name"] for table in state.get("linked", {}).get("tables", [])],
        "clarification": interrupt.get("question", ""), "error": state.get("error_code") or None,
        "sqlstate": state.get("sqlstate") or None,
        "attempts": state.get("attempts", 0), "intent": state.get("intent"), "verified": state.get("verified", False),
        "report": state.get("report"), "result_fingerprint": state.get("result_fingerprint"), "events": events,
        "execution_observed": "result" in state and not state.get("error_code"),
    }


def evaluate(case, source, metadata, variant, model, reference, official_score=None, rf=None):
    start = monotonic()
    evidence = case.get("evidence", "") if official_score else ""
    tables = {table["name"] for table in metadata["tables"]}
    result = {"id": case["id"], "database": source.name, "difficulty": case.get("difficulty"), "variant": variant,
              "model": model.name if model else None, "executed": False, "correct": False, "success": False}
    rows = None
    try:
        if variant in FLOWS:
            result.update(flow(model, variant, case, source, evidence))
        else:
            chosen = metadata
            if variant == "retrieval":
                chosen = retrieval.link(case["question"], metadata, evidence=evidence)
            elif variant == "rf_retrieval":
                chosen = rf.retrieve(case["question"], metadata, evidence)
            result["selected_tables"] = [table["name"] for table in chosen["tables"]]
            if chosen.get("snapshot"):
                result["retrieval_snapshot"] = chosen["snapshot"]
                result["rf_ranked"] = chosen["rf_ranked"]
            result.update(direct(model, variant, case, chosen, evidence))
        candidate = result.pop("sql", "") or ""
        result["prediction"] = candidate
        if candidate and not result.get("error"):
            checked = warehouse.validate(candidate, source.schema, tables)
            rows = raw_query(source, checked)
            result["executed"] = True
            result["row_count"] = len(rows)
            result["result_sha256"] = evidence_hash(rows)
        if reference is not None:
            gold = sqlagent.physical_tables(parse_one(case["sql"], read="postgres")) & tables
            result["schema_recall"] = len(gold & set(result.get("selected_tables", []))) / len(gold) if gold else None
            result["reference_row_count"] = len(reference)
            result["reference_sha256"] = evidence_hash(reference)
            if rows is not None:
                result["correct"] = bool(official_score(rows, reference)) if official_score else (
                    normalized(rows, case.get("ordered", False)) == normalized(reference, case.get("ordered", False))
                )
            result["success"] = result["correct"] and (variant not in FLOWS or result["verified"])
        elif case.get("expected") == "clarification":
            result["success"] = not result["executed"] and bool(result.get("clarification"))
    except (psycopg.Error, ValueError, httpx.HTTPError) as exc:
        result["error"] = type(exc).__name__
        if isinstance(exc, warehouse.PolicyError):
            result["policy"] = str(exc)
        elif isinstance(exc, psycopg.Error):
            result["sqlstate"] = exc.sqlstate
    result["model_calls"] = len(result.get("calls", []))
    result["tokens_reported"] = sum(call.get("total_tokens", 0) for call in result.get("calls", []))
    result["calls_with_token_usage"] = sum("total_tokens" in call for call in result.get("calls", []))
    result["elapsed_ms"] = round((monotonic() - start) * 1000, 2)
    if not official_score:
        result["rows"] = rows
        result["reference_rows"] = reference
    return result, rows


def holdout_ids(items, historical_databases):
    selections = {}
    for dataset in sorted({item["db_id"] for item in items} - set(historical_databases)):
        eligible = [item["question_id"] for item in items if item["db_id"] == dataset]
        eligible.sort(key=lambda id_: sha256(f"agentflow-v03-bird-holdout-v1:{dataset}:{id_}".encode()).digest())
        selections[dataset] = eligible[:2]
    return selections


def official(args):
    manifest = json.loads((ROOT / "bird30.json").read_text(encoding="utf-8"))
    raw = args.questions.read_bytes()
    if sha256(raw).hexdigest() != manifest["questions_sha256"]:
        raise ValueError("BIRD question SHA-256 does not match the frozen suite.")
    commit = subprocess.check_output(["git", "-C", str(args.scorer), "rev-parse", "HEAD"], text=True).strip()
    if commit != manifest["scorer_commit"]:
        raise ValueError("BIRD scorer commit does not match the frozen suite.")
    sys.path.insert(0, str(args.scorer.resolve()))
    from evaluation_ex import calculate_ex

    items = list(map(json.loads, raw.splitlines()))
    selected = holdout_ids(items, manifest["db_ids"]) if args.suite == "bird_holdout" else manifest["db_ids"]
    cases = [
        {**item, "id": item["question_id"], "sql": item["SQL"]} for item in items
        if args.suite == "bird_full" or item["question_id"] in selected.get(item["db_id"], [])
    ]
    expected = {"bird": 30, "bird_holdout": 16, "bird_full": 500}[args.suite]
    if len(cases) != expected or len({case["id"] for case in cases}) != expected:
        raise ValueError(f"The frozen manifest must resolve to {expected} unique questions.")
    source_map = {name: Source(**settings) for name, settings in json.loads(os.environ["AF_BIRD_SOURCES"]).items()}
    return cases, source_map, calculate_ex


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=("dev", "enterprise", "bird", "bird_holdout", "bird_full"), required=True)
    parser.add_argument("--env", type=Path, required=True)
    parser.add_argument("--model-env", type=Path)
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--scorer", type=Path)
    parser.add_argument("--variant", choices=VARIANTS, required=True)
    parser.add_argument("--model", default="default")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--private-output", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--rf-url")
    parser.add_argument("--rf-source-root", type=Path)
    return parser.parse_args()


def main():
    args = arguments()
    load_env(args.env)
    if args.model_env:
        load_env(args.model_env)
    profile = providers.models().get(args.model) if args.variant != "guided" else None
    if profile is None and args.variant != "guided":
        raise ValueError("Selected model configuration was not found.")
    if args.suite.startswith("bird"):
        cases, source_map, scorer = official(args)
    else:
        name = "dev.json" if args.suite == "dev" else "enterprise_holdout.json"
        cases = json.loads((ROOT / name).read_text(encoding="utf-8"))
        source_map, scorer = {"retail": sources()["retail"]}, None
    required_sources = {case.get("db_id", "retail") for case in cases}
    if required_sources - source_map.keys():
        raise ValueError("Missing evaluation database reader for: " + ", ".join(sorted(required_sources - source_map.keys())))
    catalogs = {name: warehouse.catalog(source_map[name]) for name in sorted(required_sources)}
    past = set()
    if args.output.exists() and args.resume:
        past = {json.loads(line)["id"] for line in args.output.read_text(encoding="utf-8").splitlines()}
    mode = "a" if args.resume else "x"
    rf = None
    if args.variant == "rf_retrieval":
        from .retrievalforge import CatalogSnapshot
        rf = {name: CatalogSnapshot(args.rf_url, args.rf_source_root, name, catalog) for name, catalog in catalogs.items()}
    private = args.private_output.open(mode, encoding="utf-8") if args.private_output else None
    try:
        with args.output.open(mode, encoding="utf-8") as output:
            for case in cases:
                if case["id"] in past:
                    continue
                dataset = case.get("db_id", "retail")
                source, metadata = source_map[dataset], catalogs[dataset]
                try:
                    reference = raw_query(source, case["sql"], reference=True) if "sql" in case else None
                except (psycopg.Error, ValueError) as exc:
                    reference, rows = None, None
                    record = {"id": case["id"], "database": dataset, "difficulty": case.get("difficulty"),
                              "variant": args.variant, "model": profile.name if profile else None,
                              "reference_error": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None),
                              "correct": False, "executed": False, "success": False}
                else:
                    record, rows = evaluate(case, source, metadata, args.variant, profile, reference, scorer,
                                            rf[dataset] if rf else None)
                if private:
                    private.write(json.dumps({"question": case["question"], "evidence": case.get("evidence"),
                                              "reference_sql": case.get("sql"), "rows": rows, "reference_rows": reference,
                                              **record}, default=str, ensure_ascii=False) + "\n")
                    private.flush()
                output.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")
                output.flush()
                print(args.variant, case["id"], record["success"], record["elapsed_ms"], flush=True)
    finally:
        if private:
            private.close()


if __name__ == "__main__":
    main()
