import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .settings import state_dsn


def connect():
    return psycopg.connect(state_dsn(), row_factory=dict_row, connect_timeout=4)


def event(conn, job_id, kind, payload):
    conn.execute("INSERT INTO events (job_id,kind,payload) VALUES (%s,%s,%s)", (job_id, kind, Jsonb(payload)))


def visible(identity):
    return ("tenant = %s", (identity.tenant,)) if identity.role == "approver" else (
        "tenant = %s AND owner_id = %s", (identity.tenant, identity.user)
    )
