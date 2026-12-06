"""Submit real guided jobs as two isolated users and record end-to-end latency."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from statistics import median, quantiles
from time import monotonic, sleep
from uuid import uuid4

import httpx

from benchmarks.commerce import load_env


def run(index, url, tokens):
    token, expected = tokens[index % len(tokens)]
    started = monotonic()
    with httpx.Client(base_url=url, timeout=15, headers={"Authorization": "Bearer " + token}) as client:
        try:
            job = client.post("/api/jobs", headers={"Idempotency-Key": str(uuid4())},
                              json={"question": "Count paid orders", "require_approval": False})
            job.raise_for_status()
            identifier = job.json()["id"]
            while monotonic() - started < 90:
                response = client.get(f"/api/jobs/{identifier}")
                response.raise_for_status()
                payload = response.json()
                if payload["status"] == "completed":
                    return {"index": index, "id": identifier, "ms": round((monotonic()-started)*1000, 2),
                            "correct": payload["output"]["result"]["rows"] == [[expected]]}
                if payload["status"] in {"waiting", "failed", "cancelled"}:
                    return {"index": index, "id": identifier, "status": payload["status"], "correct": False}
                sleep(0.1)
            return {"index": index, "id": identifier, "status": "timeout", "correct": False}
        except httpx.HTTPError as error:
            return {"index": index, "status": str(error), "correct": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", type=Path, default=Path(".env"))
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--jobs", type=int, default=24)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--output", type=Path, required=True)
    config = parser.parse_args()
    load_env(config.env)
    tokens = [(token, 2182 if user["tenant"] == "retail" else 546)
              for token, user in json.loads(os.environ["AF_IDENTITIES"]).items() if user["role"] == "approver"]
    start = monotonic()
    with ThreadPoolExecutor(config.concurrency) as pool:
        results = list(pool.map(lambda idx: run(idx, config.url, tokens), range(config.jobs)))
    times = [row["ms"] for row in results if row["correct"]]
    summary = {"jobs": config.jobs, "concurrency": config.concurrency, "success": len(times),
               "p50_ms": median(times) if times else None,
               "p95_ms": quantiles(times, n=100, method="inclusive")[94] if len(times) > 1 else None,
               "total_s": round(monotonic()-start, 3)}
    with config.output.open("x", encoding="utf-8") as output:
        json.dump({"summary": summary, "runs": results}, output, indent=2)
    print(summary)


if __name__ == "__main__":
    main()
