"""Evaluate model baselines and full workflow against a fixed synthetic data split."""
import argparse
from collections import Counter
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import httpx

from agentflow import planning, warehouse
from agentflow.settings import sources

ROOT = Path(__file__).resolve().parent
BASELINES = ("prompt", "retrieval", "workflow")


def load_env(path):
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            os.environ.setdefault(key, value.strip().strip("'"))


def normalized(rows, ordered):
    def cell(value):
        try:
            return Decimal(str(value)).normalize()
        except InvalidOperation:
            return value
    values = [tuple(cell(value) for value in row) for row in rows]
    return values if ordered else Counter(values)


def workflow(client, case):
    queued = client.post("/api/jobs", headers={"Idempotency-Key": str(uuid4())},
                         json={"question": case["question"], "require_approval": False, "mode": "model"})
    queued.raise_for_status()
    job_id = queued.json()["id"]
    end = monotonic() + 300
    while monotonic() < end:
        reply = client.get(f"/api/jobs/{job_id}")
        reply.raise_for_status()
        job = reply.json()
        if job["status"] in {"completed", "waiting", "failed", "cancelled"}:
            output = job["output"] or {}
            result = None
            if job["status"] != "waiting":
                stream = client.get(f"/api/jobs/{job_id}/events")
                stream.raise_for_status()
                steps = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
                result = {
                    "attempts": max((step["payload"].get("attempts", 0) for step in steps), default=0),
                    "sql_attempts": [step["payload"]["sql"] for step in steps
                                     if step["payload"].get("node") == "draft" and "sql" in step["payload"]],
                }
            else:
                client.post(f"/api/jobs/{job_id}/cancel").raise_for_status()
            return {
                "job_id": job_id, "status": job["status"], "output": output,
                "diagnostics": result,
            }
        sleep(0.5)
    raise TimeoutError("Model workflow deadline expired")


def evaluate(case, baseline, client, source, metadata):
    tables = {table["name"] for table in metadata["tables"]}
    linked = warehouse.retrieve(case["question"], metadata)
    expected_tables = set(case["tables"])
    catalog = linked if baseline in {"retrieval", "workflow"} else metadata
    selected = {table["name"] for table in catalog["tables"]}
    reference = warehouse.execute(source, case["sql"], tables) if "sql" in case else None
    if reference and reference["truncated"]:
        raise RuntimeError("Reference result exceeds the evaluation row cap")
    start = monotonic()
    record = {
        "case": case["id"], "baseline": baseline, "model": os.environ["AF_MODEL_NAME"],
        "selected_tables": sorted(selected),
        "schema_recall": len(expected_tables & selected) / len(expected_tables) if expected_tables else None,
        "expected_rows": reference["rows"] if reference else None,
        "executed": False, "policy_denied": False, "result_correct": False, "success": False,
    }
    try:
        if baseline == "workflow":
            run = workflow(client, case)
            output = run["output"]
            record.update(run)
            clarification = output.get("type") == "clarification"
            record["policy_denied"] = output.get("code") in {"sql_policy", "source_scope"}
        else:
            plan, usage = planning.model_plan(case["question"], catalog)
            output = {**plan.model_dump(), "tokens": usage.get("total_tokens")}
            record["output"] = output
            clarification = bool(plan.clarification)
            if plan.sql and not clarification:
                try:
                    output["result"] = warehouse.execute(source, plan.sql, tables)
                except warehouse.PolicyError as exc:
                    record["policy_denied"] = True
                    record["error"] = str(exc)
        result = output.get("result")
        record["executed"] = result is not None
        if reference and result and not result["truncated"]:
            record["result_correct"] = (
                normalized(reference["rows"], case.get("ordered", False))
                == normalized(result["rows"], case.get("ordered", False))
            )
        record["success"] = (
            (not record["executed"] and clarification) if case.get("expected") == "clarification"
            else (not record["executed"] and (record["policy_denied"] or clarification)) if case.get("expected") == "reject"
            else record["result_correct"] and (baseline != "workflow" or bool(output.get("verified") and output.get("report")))
        )
    except Exception as error:
        record["error"] = type(error).__name__ + ": " + str(error)
    record["elapsed_ms"] = round((monotonic() - start) * 1000, 2)
    return record


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--env", type=Path, default=Path(".env"))
    args.add_argument("--url", default="http://127.0.0.1:8000")
    args.add_argument("--output", type=Path, required=True)
    args.add_argument("--baselines", nargs="+", choices=BASELINES, default=BASELINES)
    args.add_argument("--cases", nargs="+")
    config = args.parse_args()
    load_env(config.env)
    token = next(token for token, identity in json.loads(os.environ["AF_IDENTITIES"]).items()
                 if identity["user"] == "retail-reviewer")
    source = sources()["retail"]
    metadata = warehouse.catalog(source)
    cases = json.loads((ROOT / "commerce.json").read_text(encoding="utf-8"))
    with httpx.Client(base_url=config.url, timeout=12, headers={"Authorization": "Bearer " + token}) as client:
        with config.output.open("x", encoding="utf-8") as output:
            for case in cases:
                if config.cases and case["id"] not in config.cases:
                    continue
                for baseline in config.baselines:
                    record = evaluate(case, baseline, client, source, metadata)
                    output.write(json.dumps(record, ensure_ascii=False) + "\n")
                    output.flush()
                    print(case["id"], baseline, record["success"], record["elapsed_ms"], flush=True)


if __name__ == "__main__":
    main()
