"""Summarize raw JSONL without losing individual failure records."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
from statistics import mean, median, quantiles
import json


def outcome(record):
    if record.get("reference_error"):
        return "reference_error"
    if record["correct"]:
        return "correct"
    if record["executed"]:
        return "executed_wrong_result"
    if record.get("clarification"):
        return "clarification"
    if record.get("sqlstate") in {"42703", "42702", "42P01"}:
        return "unknown_or_ambiguous_identifier"
    if record.get("sqlstate") in {"42601", "42883", "42804", "42846"}:
        return "syntax_function_or_type"
    if record.get("sqlstate") in {"42803", "42P20"}:
        return "aggregation_or_window"
    return record.get("error") or "missing_prediction"


def summarize(rows):
    times = [record["elapsed_ms"] / 1000 for record in rows if "elapsed_ms" in record]
    recalls = [record["schema_recall"] for record in rows if record.get("schema_recall") is not None]
    repaired = [record for record in rows if any(call.get("stage") == "repair" for call in record.get("calls", []))]
    return {
        "n": len(rows),
        "ex_or_result_correct": sum(record["correct"] for record in rows),
        "execution_success": sum(record["executed"] for record in rows),
        "end_to_end_success": sum(record["success"] for record in rows),
        "schema_recall": round(mean(recalls), 4) if recalls else None,
        "repair_execution_success": sum(record["executed"] for record in repaired),
        "repair_semantic_success": sum(record["correct"] for record in repaired),
        "repair_attempted": len(repaired),
        "tokens_reported": sum(record.get("tokens_reported", 0) for record in rows),
        "calls": sum(record.get("model_calls", 0) for record in rows),
        "calls_with_token_usage": sum(
            record.get("calls_with_token_usage", sum("total_tokens" in call for call in record.get("calls", [])))
            for record in rows
        ),
        "mean_calls": round(mean(record.get("model_calls", 0) for record in rows), 3) if rows else None,
        "p50_s": round(median(times), 3) if times else None,
        "p95_s": round(quantiles(times, n=100, method="inclusive")[94] if len(times) > 1 else times[0], 3) if times else None,
        "reference_errors": sum(bool(record.get("reference_error")) for record in rows),
        "outcomes": dict(Counter(outcome(record) for record in rows)),
    }


def main():
    parser = ArgumentParser()
    parser.add_argument("records", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.records:
        rows = list(map(json.loads, path.read_text(encoding="utf-8").splitlines()))
        print(json.dumps({"file": path.name, **summarize(rows)}))


if __name__ == "__main__":
    main()
