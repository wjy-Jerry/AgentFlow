"""Provision test-only, source-scoped reader identities after restoring the official dump."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

MANIFEST = json.loads((Path(__file__).parent / "bird30.json").read_text(encoding="utf-8"))


def catalog_names(schema_text):
    return sorted(set(re.findall(r'^CREATE TABLE "([^"]+)"\s*\(', schema_text, re.MULTILINE)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--all-domains", action="store_true")
    args = parser.parse_args()
    raw = args.schemas.read_bytes()
    if sha256(raw).hexdigest() != MANIFEST["schema_manifest_sha256"]:
        raise ValueError("Use the pinned official PostgreSQL schema manifest.")
    schema_specs = json.loads(raw)
    admin = os.environ["AF_BIRD_ADMIN_DSN"]
    connection = conninfo_to_dict(admin)
    if connection.get("dbname") != "af_bird_v2":
        raise ValueError("Restore into a dedicated af_bird_v2 database before granting roles.")
    profiles = {}
    with psycopg.connect(admin) as conn:
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        datasets = sorted(schema_specs) if args.all_domains else MANIFEST["db_ids"]
        for dataset in datasets:
            tables = catalog_names(schema_specs[dataset])
            if not tables:
                raise ValueError("No official tables found for " + dataset)
            role, password = f"af_bird_read_{dataset}", secrets.token_hex(24)
            name = sql.Identifier(role)
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(name, sql.Literal(password)))
            conn.execute(sql.SQL("GRANT CONNECT ON DATABASE af_bird_v2 TO {}").format(name))
            conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(name))
            conn.execute(sql.SQL("ALTER ROLE {} IN DATABASE af_bird_v2 SET default_transaction_read_only=on").format(name))
            conn.execute(sql.SQL("ALTER ROLE {} IN DATABASE af_bird_v2 SET temp_file_limit='64MB'").format(name))
            for table in tables:
                conn.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier("public", table), name))
            dsn = make_conninfo(**{**connection, "user": role, "password": password})
            profiles[dataset] = {"tenant": dataset, "name": dataset, "schema": "public", "dsn": dsn}
            print(dataset, len(tables), "read-only tables", flush=True)
        with args.output.open("x", encoding="utf-8") as output:
            output.write("AF_BIRD_SOURCES=" + json.dumps(profiles, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
