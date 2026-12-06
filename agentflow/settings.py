import json
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Source:
    tenant: str
    name: str
    schema: str
    dsn: str
    commerce: bool = False
    value_columns: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class Identity:
    tenant: str
    user: str
    role: str


def sources() -> dict[str, Source]:
    return {
        item["tenant"]: Source(**{"commerce": item["tenant"] in {"retail", "wholesale"}, **item})
        for item in json.loads(os.environ["AF_SOURCES"])
    }


def identities() -> dict[str, Identity]:
    return {
        token: Identity(**value)
        for token, value in json.loads(os.environ["AF_IDENTITIES"]).items()
    }


def state_dsn() -> str:
    return os.environ["AF_STATE_DSN"]
