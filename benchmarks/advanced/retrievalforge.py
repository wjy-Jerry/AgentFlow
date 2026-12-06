"""Experimental adapter for RetrievalForge fca363bc355456aa3294b38c59ea8b25ae053414."""
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from agentflow import retrieval


class CatalogSnapshot:
    def __init__(self, url, root, source, metadata):
        if not url or urlsplit(url).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Catalog snapshots use a local trusted RetrievalForge server.")
        self.base_url = url.rstrip("/")
        digest = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()
        package = re.sub(r"\W", "_", "pg_" + source).lower() + "_" + digest[:12]
        base = Path(root).resolve() / package
        base.mkdir(parents=True, exist_ok=True)
        self.symbols = {}
        for index, table in enumerate(metadata["tables"]):
            name = table["name"]
            symbol = "table_" + re.sub(r"\W", "_", name).lower() + "_" + str(index)
            self.symbols[symbol] = name
            description = retrieval.render({
                **metadata, "tables": [table], "relationships": [
                    edge for edge in metadata["relationships"] if name in {edge["source"], edge["target"]}
                ],
            })
            text = f"def {symbol}():\n    {description!r}\n    return {name!r}\n"
            (base / (symbol + ".py")).write_text(text, encoding="utf-8")
        payload = {"sources": [{"kind": "package", "name": package, "path": package,
                                "import_name": package, "revision": digest}]}
        self.snapshot = self.post("/v1/snapshots", payload)["id"]

    def post(self, route, data):
        with httpx.Client(timeout=120, trust_env=False) as client:
            result = client.post(self.base_url + route, json=data)
            result.raise_for_status()
            return result.json()

    def retrieve(self, question, metadata, evidence=""):
        lexical = retrieval.link(question, metadata, evidence=evidence)
        matches = self.post("/v1/retrieve", {"snapshot": self.snapshot, "query": (question + " " + evidence).strip()[:2000], "top_k": 5})
        ranks = [self.symbols[row["symbol"]] for row in matches["results"] if row["symbol"] in self.symbols]
        if not ranks:
            raise ValueError("RetrievalForge did not return any table evidence.")
        scores = {}
        for ranking in (lexical["ranked"], ranks):
            for index, name in enumerate(ranking):
                scores[name] = scores.get(name, 0) + 1 / (10 + index)
        ranked = sorted(scores, key=lambda name: (-scores[name], name))[:5]
        include = retrieval.bridges(ranked, metadata["relationships"])
        return {
            **lexical,
            "tables": [table for table in metadata["tables"] if table["name"] in include],
            "relationships": [edge for edge in metadata["relationships"] if {edge["source"], edge["target"]} <= include],
            "snapshot": self.snapshot,
            "rf_ranked": ranks,
        }
