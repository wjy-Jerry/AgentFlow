import asyncio
import json
import logging
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from prometheus_client.core import GaugeMetricFamily
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from redis import Redis
from opentelemetry import propagate

from . import planning, providers, store, warehouse
from .telemetry import configure, tracer
from .settings import Identity, identities, sources, state_dsn
from .worker import celery, dispatch

configure("api")
app = FastAPI(title="AgentFlow", version="0.2.0")
logger = logging.getLogger(__name__)
auth = HTTPBearer(auto_error=False)
TERMINAL = ("completed", "failed", "cancelled")


@app.middleware("http")
async def trace_request(request, call_next):
    with tracer.start_as_current_span("agentflow.http", attributes={"http.request.method": request.method}) as span:
        response = await call_next(request)
        route = request.scope.get("route")
        if route:
            span.set_attribute("http.route", route.path)
        span.set_attribute("http.response.status_code", response.status_code)
        return response


def authenticate(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(auth)]) -> Identity:
    identity = identities().get(credentials.credentials) if credentials else None
    if not identity or identity.tenant not in sources() or identity.role not in {"analyst", "approver"}:
        raise HTTPException(401, "A valid workspace token is required.", headers={"WWW-Authenticate": "Bearer"})
    return identity


User = Annotated[Identity, Depends(authenticate)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Text
    mode: Literal["guided", "model"] = "guided"
    require_approval: bool = True
    model_profile: str | None = Field(default=None, min_length=1, max_length=64)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interrupt_id: str = Field(min_length=1, max_length=128)
    action: Literal["approve", "reject", "answer"]
    sql: str | None = Field(default=None, max_length=12_000)
    answer: Text | None = None


def publish(job_id):
    try:
        dispatch(job_id)
    except Exception:
        logger.warning("Job dispatch deferred for %s", job_id)


def job_for(conn, identity, job_id, lock=False):
    predicate, params = store.visible(identity)
    suffix = " FOR UPDATE" if lock else ""
    job = conn.execute(f"SELECT * FROM jobs WHERE id=%s AND {predicate}{suffix}", (job_id, *params)).fetchone()
    if not job:
        raise HTTPException(404, "Run does not exist.")
    return job


def public_job(job):
    return {key: value for key, value in job.items() if key not in {"decision", "request_key", "traceparent"}}


@app.get("/api/me")
def me(user: User):
    source = sources()[user.tenant]
    registry = providers.models()
    return {"tenant": user.tenant, "role": user.role, "user": user.user, "source": source.name,
            "model_enabled": bool(registry), "models": [{"id": alias, "name": model.name} for alias, model in registry.items()],
            "prompts": planning.PROMPTS}


@app.get("/api/catalog")
def source_catalog(user: User):
    source = sources()[user.tenant]
    return {"source": source.name, "schema": source.schema, **warehouse.catalog(source)}


@app.post("/api/catalog/validate")
def validate_source(user: User):
    try:
        return warehouse.connection_status(sources()[user.tenant])
    except (psycopg.Error, warehouse.PolicyError) as exc:
        raise HTTPException(503, "The registered source failed read-only connection validation.") from exc


@app.get("/api/catalog/quality")
def source_quality(user: User):
    return warehouse.quality(sources()[user.tenant])


@app.get("/api/evaluations")
def evaluations(user: User):
    comparisons = []
    for name in ("evaluation_v03.json", "evaluation_summary.json"):
        path = Path(__file__).with_name(name)
        if path.is_file():
            comparisons.extend(json.loads(path.read_text(encoding="utf-8"))["comparisons"])
    return {"comparisons": comparisons}


@app.get("/api/jobs")
def history(user: User):
    where, params = store.visible(user)
    with store.connect() as conn:
        return conn.execute(
            f"""SELECT id,question,status,mode,model_profile,owner_id,created_at,updated_at,output->>'type' AS waiting_type
            FROM jobs WHERE {where} ORDER BY created_at DESC,id DESC LIMIT 100""", params,
        ).fetchall()


@app.post("/api/jobs", status_code=202)
def start(body: Start, user: User, key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=100)]):
    require_approval = body.require_approval or body.mode == "model" or user.role != "approver"
    registry = providers.models() if body.mode == "model" else {}
    profile = body.model_profile or ("default" if "default" in registry else next(iter(registry), None))
    if body.mode == "guided" and body.model_profile:
        raise HTTPException(422, "Model profiles are only used with model inference.")
    carrier = {}
    propagate.inject(carrier)
    with store.connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (user.tenant,))
        job = conn.execute("""
            SELECT * FROM jobs WHERE tenant=%s AND owner_id=%s AND request_key=%s
        """, (user.tenant, user.user, key)).fetchone()
        if job:
            comparison_profile = profile if body.model_profile else job["model_profile"]
            previous_approval = job["require_approval"] or job["mode"] == "model"
            previous = (job["question"], job["mode"], previous_approval, job["model_profile"] or comparison_profile)
            if previous != (body.question, body.mode, require_approval, comparison_profile):
                raise HTTPException(409, "The idempotency key already refers to a different run.")
        else:
            if body.mode == "model" and profile not in registry:
                raise HTTPException(409, "The model profile is not configured.")
            queued = conn.execute("""
                SELECT count(*) AS size FROM jobs WHERE tenant=%s AND status IN ('queued','running')
            """, (user.tenant,)).fetchone()
            if queued["size"] >= 30:
                raise HTTPException(429, "The workspace queue is full. Try again after a pending run finishes.")
            job = conn.execute("""
                INSERT INTO jobs (id,tenant,owner_id,request_key,question,mode,require_approval,model_profile,traceparent)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
            """, (uuid4(), user.tenant, user.user, key, body.question, body.mode, require_approval,
                  profile, carrier.get("traceparent"))).fetchone()
            store.event(conn, job["id"], "queued", {"actor": user.user, "mode": body.mode})
    if job["status"] == "queued":
        publish(job["id"])
    return public_job(job)


@app.get("/api/jobs/{job_id}")
def detail(job_id: UUID, user: User):
    with store.connect() as conn:
        return public_job(job_for(conn, user, job_id))


@app.post("/api/jobs/{job_id}/decision", status_code=202)
def decide(job_id: UUID, body: Decision, user: User):
    with store.connect() as conn:
        job = job_for(conn, user, job_id, lock=True)
        current = job["output"] or {}
        if job["status"] != "waiting" or current.get("interrupt_id") != body.interrupt_id:
            raise HTTPException(409, "This workflow is no longer waiting at that step.")
        if body.action in {"approve", "reject"} and user.role != "approver":
            raise HTTPException(403, "An approver must review the SQL.")
        is_approval = current["type"] == "approval"
        if is_approval == (body.action == "answer") or (body.action == "answer" and not body.answer):
            raise HTTPException(422, "The decision does not match the pending step.")
        if body.sql is not None:
            if body.action != "approve":
                raise HTTPException(422, "SQL edits require approval.")
            source = sources()[user.tenant]
            names = {table["name"] for table in warehouse.catalog(source)["tables"]}
            try:
                warehouse.validate(body.sql, source.schema, names)
            except warehouse.PolicyError as exc:
                raise HTTPException(422, str(exc)) from exc
        conn.execute("UPDATE jobs SET status='queued',decision=%s,output=NULL,updated_at=now() WHERE id=%s",
                     (Jsonb(body.model_dump()), job_id))
        store.event(conn, job_id, "decision", {"actor": user.user, "action": body.action,
                                              "interrupt_id": body.interrupt_id, "edited": body.sql is not None})
    publish(job_id)
    return {"status": "queued"}


@app.post("/api/jobs/{job_id}/pause")
def pause(job_id: UUID, user: User):
    with store.connect() as conn:
        job = job_for(conn, user, job_id, lock=True)
        if job["status"] not in {"queued", "running"}:
            raise HTTPException(409, "Only a queued or running workflow can be paused.")
        output = {"type": "paused", "message": "The run is paused. Resume to continue from its checkpoint."}
        conn.execute("UPDATE jobs SET status='waiting', output=%s, updated_at=now() WHERE id=%s",
                     (Jsonb(output), job_id))
        store.event(conn, job_id, "paused", {"actor": user.user})
    return {"status": "waiting"}


@app.post("/api/jobs/{job_id}/resume", status_code=202)
def unpause(job_id: UUID, user: User):
    with store.connect() as conn:
        job = job_for(conn, user, job_id, lock=True)
        if job["status"] != "waiting" or (job["output"] or {}).get("type") != "paused":
            raise HTTPException(409, "Only a manually paused workflow can be resumed here.")
        conn.execute("UPDATE jobs SET status='queued', output=NULL, updated_at=now() WHERE id=%s", (job_id,))
        store.event(conn, job_id, "resumed", {"actor": user.user})
    publish(job_id)
    return {"status": "queued"}


@app.post("/api/jobs/{job_id}/cancel")
def cancel(job_id: UUID, user: User):
    with store.connect() as conn:
        job = job_for(conn, user, job_id, lock=True)
        if job["status"] in TERMINAL:
            raise HTTPException(409, "This run already ended.")
        output = {"message": "The run was cancelled by the workspace user."}
        conn.execute("UPDATE jobs SET status='cancelled', output=%s, decision=NULL, updated_at=now() WHERE id=%s",
                     (Jsonb(output), job_id))
        store.event(conn, job_id, "cancelled", {**output, "actor": user.user})
    return {"status": "cancelled"}


@app.get("/api/jobs/{job_id}/events")
async def events(job_id: UUID, user: User, request: Request, after: int = 0):
    predicate, params = store.visible(user)
    async with await psycopg.AsyncConnection.connect(state_dsn(), row_factory=dict_row, connect_timeout=4) as conn:
        existing = await (await conn.execute(
            f"SELECT id FROM jobs WHERE id=%s AND {predicate}", (job_id, *params)
        )).fetchone()
    if not existing:
        raise HTTPException(404, "Run does not exist.")
    try:
        cursor = max(int(request.headers.get("Last-Event-ID", after)), 0)
    except ValueError as exc:
        raise HTTPException(400, "Invalid event cursor.") from exc

    async def stream():
        nonlocal cursor
        async with await psycopg.AsyncConnection.connect(
            state_dsn(), row_factory=dict_row, connect_timeout=4, autocommit=True
        ) as conn:
            yield "retry: 1000\n\n"
            while not await request.is_disconnected():
                batch = await (await conn.execute("""
                    SELECT id,kind,payload,created_at FROM events
                    WHERE job_id=%s AND id>%s ORDER BY id LIMIT 100
                """, (job_id, cursor))).fetchall()
                for event in batch:
                    cursor = event["id"]
                    yield f"id: {cursor}\ndata: {json.dumps(jsonable_encoder(event), ensure_ascii=False)}\n\n"
                    if event["kind"] in TERMINAL:
                        return
                if len(batch) < 100:
                    state = await (await conn.execute("SELECT status FROM jobs WHERE id=%s", (job_id,))).fetchone()
                    if state["status"] in TERMINAL:
                        # An event might have committed after the batch read.
                        pending = await (await conn.execute(
                            "SELECT 1 FROM events WHERE job_id=%s AND id>%s LIMIT 1", (job_id, cursor)
                        )).fetchone()
                        if not pending:
                            return
                    yield ": heartbeat\n\n"
                    await asyncio.sleep(0.5)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/healthz")
def health():
    try:
        with store.connect() as conn:
            conn.execute("SELECT 1 FROM jobs LIMIT 1")
        with Redis.from_url(celery.conf.broker_url, socket_connect_timeout=2, socket_timeout=2) as redis:
            redis.ping()
    except Exception as exc:
        raise HTTPException(503, "State database or queue broker is unavailable.") from exc
    return {"status": "ok"}


class WorkflowMetrics:
    def __init__(self, tenant):
        self.tenant = tenant

    def collect(self):
        with store.connect() as conn:
            counts = conn.execute("SELECT status, count(*) AS n FROM jobs WHERE tenant=%s GROUP BY status", (self.tenant,)).fetchall()
            timings = conn.execute("""
                SELECT percentile_cont(0.50) WITHIN GROUP(ORDER BY extract(epoch FROM updated_at-created_at)) AS p50,
                       percentile_cont(0.95) WITHIN GROUP(ORDER BY extract(epoch FROM updated_at-created_at)) AS p95
                FROM jobs WHERE status='completed' AND tenant=%s
            """, (self.tenant,)).fetchone()
        jobs = GaugeMetricFamily("agentflow_jobs", "Durable job counts", labels=["status"])
        for row in counts:
            jobs.add_metric([row["status"]], row["n"])
        yield jobs
        latency = GaugeMetricFamily("agentflow_job_turnaround_seconds", "Completed runs, including review wait", labels=["quantile"])
        for quantile, value in (("0.5", timings["p50"]), ("0.95", timings["p95"])):
            if value is not None:
                latency.add_metric([quantile], value)
        yield latency


@app.get("/metrics", include_in_schema=False)
def metrics(user: User):
    if user.role != "approver":
        raise HTTPException(403, "Monitoring requires an approver token.")
    registry = CollectorRegistry()
    registry.register(WorkflowMetrics(user.tenant))
    return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
if dist.is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(dist / "index.html")
