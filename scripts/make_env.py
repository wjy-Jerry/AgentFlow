"""Create per-installation demo credentials. Existing files are preserved."""
import argparse
import json
import secrets
from pathlib import Path


def settings(pg_host, pg_port, redis_url):
    passwords = {key: secrets.token_hex(20) for key in ("ADMIN", "STATE", "RETAIL", "WHOLESALE")}
    identities = {}
    for tenant, user, role in [
        ("retail", "retail-reviewer", "approver"),
        ("retail", "retail-analyst", "analyst"),
        ("wholesale", "wholesale-reviewer", "approver"),
    ]:
        identities[secrets.token_urlsafe(24)] = {"tenant": tenant, "user": user, "role": role}
    values = {f"AF_{key}_PASSWORD": value for key, value in passwords.items()}
    values["AF_STATE_DSN"] = f"postgresql://af_state:{passwords['STATE']}@{pg_host}:{pg_port}/agentflow_state"
    values["AF_REDIS_URL"] = redis_url
    values["AF_IDENTITIES"] = json.dumps(identities, separators=(",", ":"))
    values["AF_SOURCES"] = json.dumps([
        {"tenant": tenant, "name": tenant.title() + " commerce", "schema": tenant, "commerce": True,
         "value_columns": {"orders": ["status"], "customers": ["region", "segment"],
                           "products": ["category"], "commerce_events": ["stage", "channel"]},
         "dsn": f"postgresql://af_{tenant}:{passwords[tenant.upper()]}@{pg_host}:{pg_port}/agentflow_warehouse"}
        for tenant in ("retail", "wholesale")
    ], separators=(",", ":"))
    return values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, default=Path(".env"))
    parser.add_argument("--pg-host", default="postgres")
    parser.add_argument("--pg-port", type=int, default=5432)
    parser.add_argument("--redis", default="redis://redis:6379/0")
    args = parser.parse_args()
    with args.file.open("x", encoding="utf-8") as output:
        for key, value in settings(args.pg_host, args.pg_port, args.redis).items():
            output.write(f"{key}={value}\n")
    print(f"Wrote {args.file}. Workspace tokens are in AF_IDENTITIES.")


if __name__ == "__main__":
    main()
