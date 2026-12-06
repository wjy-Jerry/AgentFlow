CREATE TABLE IF NOT EXISTS jobs (
    id uuid PRIMARY KEY,
    tenant text NOT NULL,
    owner_id text NOT NULL,
    request_key text NOT NULL,
    question text NOT NULL,
    mode text NOT NULL CHECK (mode IN ('guided','model')),
    require_approval boolean NOT NULL,
    status text NOT NULL DEFAULT 'queued'
       CHECK (status IN ('queued','running','waiting','completed','failed','cancelled')),
    decision jsonb,
    output jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tenant, owner_id, request_key)
);

CREATE TABLE IF NOT EXISTS events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id uuid NOT NULL REFERENCES jobs(id),
    kind text NOT NULL,
    payload jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS events_job_id_idx ON events (job_id, id);
CREATE INDEX IF NOT EXISTS jobs_dispatch_idx ON jobs (updated_at) WHERE status IN ('queued','running');
CREATE INDEX IF NOT EXISTS jobs_history_idx ON jobs (tenant, owner_id, created_at DESC);
