import logging
import os

import psycopg
from celery import Celery
from opentelemetry import propagate
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg.types.json import Jsonb

from . import store
from .settings import sources, state_dsn
from .workflow import build
from .telemetry import configure, tracer

logger = logging.getLogger(__name__)
celery = Celery("agentflow", broker=os.environ.get("AF_REDIS_URL", "redis://localhost:6379/0"))
celery.conf.update(
    task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True, broker_connection_timeout=2,
    broker_transport_options={"visibility_timeout": 600, "socket_connect_timeout": 2, "socket_timeout": 5},
    task_publish_retry=False, task_ignore_result=True, task_soft_time_limit=300, task_time_limit=330,
    beat_schedule={"reconcile-postgres": {"task": "agentflow.reconcile", "schedule": 12.0}},
)


def dispatch(job_id, delay=0):
    run_job.apply_async((str(job_id),), countdown=delay)


@celery.task(name="agentflow.reconcile")
def reconcile():
    with store.connect() as conn:
        rows = conn.execute("""
            SELECT id FROM jobs WHERE status IN ('queued','running')
            AND updated_at < now() - interval '15 sec' ORDER BY updated_at LIMIT 100
        """).fetchall()
        for row in rows:
            got = conn.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS got", (str(row["id"]),)).fetchone()
            if got["got"]:
                conn.execute("UPDATE jobs SET updated_at=now() WHERE id=%s AND status IN ('queued','running')", (row["id"],))
                dispatch(row["id"])


def finalize(job_id, status, payload):
    with store.connect() as conn:
        row = conn.execute(
            "UPDATE jobs SET status=%s, output=%s, updated_at=now(), decision=NULL WHERE id=%s AND status='running' RETURNING id",
            (status, Jsonb(payload), job_id),
        ).fetchone()
        if row:
            store.event(conn, job_id, status, payload if status != "completed" else {
                "row_count": len(payload["result"]["rows"]), "tokens": payload["tokens"],
                "query_ms": payload["result"]["elapsed_ms"],
            })


def run_graph(job, source):
    job_id = job["id"]
    config = {"configurable": {"thread_id": str(job_id)}, "recursion_limit": 25}

    def cancelled():
        with store.connect() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE id=%s", (job_id,)).fetchone()
            return row is None or row["status"] == "cancelled"
    with PostgresSaver.from_conn_string(state_dsn()) as saver:
        graph = build(source, saver, {item.schema for item in sources().values()}, cancelled=cancelled)
        before = graph.get_state(config)
        decision = job["decision"]
        if before.interrupts:
            current = before.interrupts[0]
            if not decision or current.id != decision["interrupt_id"]:
                finalize(job_id, "waiting", {"interrupt_id": current.id, **current.value})
                return
            inputs = Command(resume={current.id: decision})
        elif before.config.get("configurable", {}).get("checkpoint_id"):
            inputs = None
        else:
            inputs = {"question": job["question"], "mode": job["mode"], "approval_required": job["require_approval"] or job["mode"] == "model",
                      "model_profile": job["model_profile"]}
        if inputs is not None or before.next:
            for update in graph.stream(inputs, config, stream_mode="updates", durability="sync"):
                with store.connect() as conn:
                    active = conn.execute(
                        "UPDATE jobs SET updated_at=now() WHERE id=%s AND status='running' RETURNING id", (job_id,)
                    ).fetchone()
                    if not active:
                        return
                    for node, output in update.items():
                        if node.startswith("__"):
                            continue
                        details = {key: output[key] for key in ("attempts", "tokens", "sql", "error_code", "node_ms", "feedback") if output.get(key)}
                        if output.get("model_calls"):
                            details["model_call"] = output["model_calls"][-1]
                        if output.get("candidates"):
                            details["candidates"] = output["candidates"]
                        if output.get("intent"):
                            details["intent"] = output["intent"]
                        if "linked" in output:
                            details["tables"] = [table["name"] for table in output["linked"]["tables"]]
                        store.event(conn, job_id, "node", {"node": node, **details})
        after = graph.get_state(config)
        state = after.values
        if after.interrupts:
            current = after.interrupts[0]
            finalize(job_id, "waiting", {"interrupt_id": current.id, **current.value})
        elif state.get("cancelled"):
            finalize(job_id, "cancelled", {"message": "The reviewer rejected the query."})
        elif state.get("error_code") or not state.get("verified"):
            finalize(job_id, "failed", {
                "message": state.get("feedback") or "The workflow ended before a result passed verification.",
                "code": state.get("error_code", "incomplete"), "tokens": state.get("tokens", 0),
                "model_calls": state.get("model_calls", []),
            })
        else:
            fields = ("sql", "metric", "result", "report", "verified", "tokens", "intent", "model_calls",
                      "report_facts", "result_fingerprint")
            finalize(job_id, "completed", {key: state[key] for key in fields if key in state})


@celery.task(name="agentflow.run", bind=True, max_retries=3)
def run_job(self, job_id: str):
    try:
        with store.connect() as lock:
            lock.autocommit = True
            if not lock.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0)) AS got", (job_id,)).fetchone()["got"]:
                return
            with lock.transaction():
                job = lock.execute("""
                    UPDATE jobs SET status='running', updated_at=now()
                    WHERE id=%s AND status IN ('queued','running') RETURNING *
                """, (job_id,)).fetchone()
                if not job:
                    return
                store.event(lock, job_id, "running", {"attempt": self.request.retries + 1})
            try:
                configure("worker")
                context = propagate.extract({"traceparent": job["traceparent"]}) if job["traceparent"] else None
                with tracer.start_as_current_span("agentflow.workflow", context=context,
                                                  attributes={"agentflow.job.id": str(job["id"])}):
                    run_graph(job, sources()[job["tenant"]])
            except psycopg.OperationalError:
                if self.request.retries >= self.max_retries:
                    finalize(job_id, "failed", {"message": "Database connection retries were exhausted.", "code": "database_unavailable"})
                    return
                raise
            except Exception:
                logger.exception("Workflow %s failed", job_id)
                finalize(job_id, "failed", {"message": "The workflow encountered a service or model error.", "code": "workflow_error"})
    except psycopg.OperationalError as exc:
        raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 1))


def setup_checkpoints():
    with store.connect() as conn:
        conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS model_profile text")
        conn.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS traceparent text")
    with PostgresSaver.from_conn_string(state_dsn()) as saver:
        saver.setup()


if __name__ == "__main__":
    setup_checkpoints()
