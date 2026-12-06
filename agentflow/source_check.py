"""Verify an operator-registered source without printing its DSN or stored values."""
from argparse import ArgumentParser
import json

from .settings import sources
from .warehouse import catalog, connection_status


def main():
    parser = ArgumentParser()
    parser.add_argument("tenant")
    args = parser.parse_args()
    source = sources().get(args.tenant)
    if not source:
        parser.error("Tenant must be configured in AF_SOURCES.")
    try:
        status = connection_status(source)
        tables = catalog(source)["tables"]
    except Exception as error:
        raise SystemExit(f"Registered source validation failed ({type(error).__name__}).") from None
    print(json.dumps({"tenant": source.tenant, "schema": source.schema, "tables": len(tables), **status}))


if __name__ == "__main__":
    main()
