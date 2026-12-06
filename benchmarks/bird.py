"""Inference on BIRD Mini-Dev using the untouched upstream EX scoring function."""
import argparse
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from time import monotonic

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from benchmarks.commerce import load_env

QUESTION_SHA256 = "926af2a0d1b47e5d0d15a7aa8a34d4721007f4550a881555b6a89496b54a2606"
DATABASE_SHA256 = "c0903eec662e63068fd1d14403d3d6c1d473287fc10c4356333ea58f878db983"
QUESTION_IDS = {0, 1, 2, 3, 4}
SCORER_COMMIT = "1c49a375e76c471e218564da3f4617513d33e371"


class SQLPrediction(BaseModel):
    sql: str


def schema(conn):
    return conn.execute(
        "SELECT sql FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()


def execute(conn, statement):
    started = monotonic()
    conn.set_progress_handler(lambda: int(monotonic() - started > 30), 1000)
    return conn.execute(statement).fetchall()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", type=Path, default=Path(".env"))
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--scorer", type=Path, required=True, help="Official repository's evaluation directory")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_env(args.env)
    actual_commit = subprocess.check_output(
        ["git", "-C", str(args.scorer), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual_commit != SCORER_COMMIT:
        raise ValueError("Check out the pinned BIRD scorer commit.")
    with args.database.open("rb") as database:
        if file_digest(database, "sha256").hexdigest() != DATABASE_SHA256:
            raise ValueError("Database file does not match the pinned Mini-Dev fixture.")
    sys.path.insert(0, str(args.scorer.resolve()))
    from evaluation_ex import calculate_ex

    raw = args.questions.read_bytes()
    if sha256(raw).hexdigest() != QUESTION_SHA256:
        raise ValueError("Question file does not match the pinned Mini-Dev release.")
    cases = [case for case in map(json.loads, raw.splitlines()) if case["question_id"] in QUESTION_IDS]
    if {case["question_id"] for case in cases} != QUESTION_IDS or any(case["db_id"] != "california_schools" for case in cases):
        raise ValueError("The selected Mini-Dev questions must use California Schools.")
    llm = ChatOpenAI(model=os.environ["AF_MODEL_NAME"], base_url=os.environ["AF_MODEL_URL"],
                     api_key=os.environ.get("AF_MODEL_KEY") or "local", temperature=0,
                     max_retries=0, max_tokens=800, timeout=120)
    uri = args.database.resolve().as_uri() + "?mode=ro&immutable=1"
    with sqlite3.connect(uri, uri=True) as conn, args.output.open("x", encoding="utf-8") as output:
        conn.execute("PRAGMA query_only=ON")
        catalog = [row[0] for row in schema(conn)]
        allowed = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
        def authorize(action, arg1, arg2, database, context):
            if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in {"load_extension", "readfile", "writefile"}:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY
        conn.set_authorizer(authorize)
        for case in cases:
            reference = execute(conn, case["SQL"])
            started = monotonic()
            result = {
                "question_id": case["question_id"], "db_id": case["db_id"], "difficulty": case["difficulty"],
                "scorer_commit": SCORER_COMMIT, "model": os.environ["AF_MODEL_NAME"], "ex": 0,
            }
            try:
                response = llm.invoke([
                    ("system", "Translate the question into one read-only SQLite SELECT using the schema and evidence. Return only a JSON object with a string key sql."),
                    ("human", json.dumps({"schema": catalog, "question": case["question"], "evidence": case["evidence"]})),
                ], response_format={"type": "json_object"})
                prediction = SQLPrediction.model_validate_json(response.content)
                result["prediction"] = prediction.sql
                result["tokens"] = (response.usage_metadata or {}).get("total_tokens")
                predicted = execute(conn, prediction.sql)
                result["predicted_rows"] = len(predicted)
                result["reference_rows"] = len(reference)
                result["ex"] = calculate_ex(predicted, reference)
            except Exception as error:
                result["error"] = type(error).__name__ + ": " + str(error)
            result["elapsed_ms"] = round((monotonic() - started) * 1000, 2)
            output.write(json.dumps(result, ensure_ascii=False) + "\n")
            output.flush()
            print(case["question_id"], result["ex"], result["elapsed_ms"], flush=True)


if __name__ == "__main__":
    main()
