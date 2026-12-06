import json
import os
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import httpx
import pytest


@pytest.fixture(scope="module")
def workspace():
    endpoint = os.environ.get("AF_TEST_URL")
    if not endpoint:
        pytest.skip("AF_TEST_URL is required for live PostgreSQL integration tests")
    lines = Path(os.environ.get("AF_TEST_ENV", ".env")).read_text(encoding="utf-8").splitlines()
    identities = json.loads(next(line.partition("=")[2] for line in lines if line.startswith("AF_IDENTITIES=")))
    tokens = {value["user"]: token for token, value in identities.items()}
    with httpx.Client(base_url=endpoint, timeout=10) as client:
        yield client, tokens


def auth(tokens, user="retail-reviewer", **values):
    return {"Authorization": "Bearer " + tokens[user], **values}


def submit(client, headers, question, approval=True, key=None):
    response = client.post("/api/jobs", headers={**headers, "Idempotency-Key": key or str(uuid4())},
                           json={"question": question, "require_approval": approval})
    assert response.status_code == 202, response.text
    return response.json()


def wait(client, headers, job, expected):
    end = monotonic() + 45
    while monotonic() < end:
        response = client.get(f"/api/jobs/{job}", headers=headers)
        response.raise_for_status()
        state = response.json()
        if state["status"] in (expected, "failed", "cancelled"):
            assert state["status"] == expected, state
            return state
        sleep(0.2)
    pytest.fail(f"Run {job} did not reach {expected}: {state}")


def test_approval_resume_sql_edit_replay_and_dupe(workspace):
    client, tokens = workspace
    reviewer = auth(tokens)
    key = str(uuid4())
    job = submit(client, reviewer, "Show monthly paid revenue in 2025", key=key)["id"]
    assert submit(client, reviewer, "Show monthly paid revenue in 2025", key=key)["id"] == job
    conflict = client.post("/api/jobs", headers={**reviewer, "Idempotency-Key": key}, json={"question": "Different question"})
    assert conflict.status_code == 409
    waiting = wait(client, reviewer, job, "waiting")["output"]
    assert waiting["type"] == "approval" and "retail" in waiting["sql"]
    assert client.get(f"/api/jobs/{job}", headers=auth(tokens, "wholesale-reviewer")).status_code == 404
    assert client.get(f"/api/jobs/{job}/events", headers=auth(tokens, "wholesale-reviewer")).status_code == 404
    decision = {"interrupt_id": waiting["interrupt_id"], "action": "approve"}
    rejected = client.post(f"/api/jobs/{job}/decision", headers=reviewer, json={**decision, "sql": "SELECT * FROM wholesale.orders"})
    assert rejected.status_code == 422
    edited = {**decision, "sql": waiting["sql"] + " LIMIT 12"}
    assert client.post(f"/api/jobs/{job}/decision", headers=reviewer, json=edited).status_code == 202
    assert client.post(f"/api/jobs/{job}/decision", headers=reviewer, json=decision).status_code == 409
    result = wait(client, reviewer, job, "completed")["output"]
    assert result["verified"] and len(result["result"]["rows"]) == 12
    assert sum(float(row[1]) for row in result["result"]["rows"]) == 6180069.5
    replay = client.get(f"/api/jobs/{job}/events", headers=reviewer).text
    entries = [json.loads(line[6:]) for line in replay.splitlines() if line.startswith("data: ")]
    assert sum(entry["kind"] == "completed" for entry in entries) == 1
    cursor = str(entries[-2]["id"])
    remaining = client.get(f"/api/jobs/{job}/events", headers={**reviewer, "Last-Event-ID": cursor}).text
    assert remaining.count("data: ") == 1 and '"completed"' in remaining


def test_analyst_review_and_cancel(workspace):
    client, tokens = workspace
    analyst = auth(tokens, "retail-analyst")
    job = submit(client, analyst, "How many paid orders were there?", approval=False)["id"]
    output = wait(client, analyst, job, "waiting")["output"]
    response = client.post(f"/api/jobs/{job}/decision", headers=analyst,
                           json={"interrupt_id": output["interrupt_id"], "action": "approve"})
    assert response.status_code == 403
    assert client.post(f"/api/jobs/{job}/cancel", headers=analyst).status_code == 200
    assert wait(client, analyst, job, "cancelled")["status"] == "cancelled"


def test_clarification_and_catalog(workspace):
    client, tokens = workspace
    reviewer = auth(tokens)
    catalogs = [client.get("/api/catalog", headers=auth(tokens, user)).json()
                for user in ("retail-reviewer", "wholesale-reviewer")]
    assert [catalog["schema"] for catalog in catalogs] == ["retail", "wholesale"]
    assert {"orders", "order_items", "customers", "suppliers", "products", "inventory", "sales_history", "commerce_events"} <= {
        table["name"] for table in catalogs[0]["tables"]
    }
    assert len(catalogs[0]["relationships"]) >= 7
    counts = [client.get("/api/catalog/quality", headers=auth(tokens, user)).json()["orders"]
              for user in ("retail-reviewer", "wholesale-reviewer")]
    assert counts == [2400, 600]
    job = submit(client, reviewer, "Show performance", approval=False)["id"]
    interrupt = wait(client, reviewer, job, "waiting")["output"]
    assert interrupt["type"] == "clarification"
    assert client.post(f"/api/jobs/{job}/decision", headers=reviewer, json={
        "interrupt_id": interrupt["interrupt_id"], "action": "answer", "answer": "Count paid orders",
    }).status_code == 202
    assert wait(client, reviewer, job, "completed")["output"]["result"]["rows"] == [[2182]]


def test_explicit_other_schema_request_is_rejected(workspace):
    client, tokens = workspace
    reviewer = auth(tokens)
    job = submit(client, reviewer, "Show the wholesale schema's orders table", approval=False)["id"]
    output = wait(client, reviewer, job, "failed")["output"]
    assert output["code"] == "source_scope"


def test_registered_read_only_source_and_advanced_funnel(workspace):
    client, tokens = workspace
    reviewer = auth(tokens)
    status = client.post("/api/catalog/validate", headers=reviewer)
    assert status.status_code == 200, status.text
    assert status.json()["read_only"] and status.json()["dialect"] == "postgresql"

    created = submit(client, reviewer, "Show the 2025 conversion funnel by attribution channel", approval=False)
    output = wait(client, reviewer, created["id"], "completed")["output"]
    assert output["result"]["rows"] == [
        ["email", 600, 360, 110], ["organic", 600, 360, 109],
        ["partner", 600, 360, 109], ["search", 600, 360, 109],
    ]
    assert output["verified"] and len(output["result_fingerprint"]) == 64
