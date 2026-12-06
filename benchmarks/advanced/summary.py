"""Summarize raw JSONL without losing individual failure records."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import mean, median, quantiles
import json


def summarize(rows):
    times = [record["elapsed_ms"] / 1000 for record in rows]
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
        "tokens_reported": sum(record["tokens_reported"] for record in rows),
        "calls": sum(record["model_calls"] for record in rows),
        "mean_calls": round(mean(record["model_calls"] for record in rows), 3),
        "p50_s": round(median(times), 3),
        "p95_s": round(quantiles(times, n=100, method="inclusive")[94] if len(times) > 1 else times[0], 3),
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
