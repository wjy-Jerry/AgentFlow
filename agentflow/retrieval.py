from collections import Counter, defaultdict, deque
from math import log
import re

from psycopg import sql

from .warehouse import SYNONYMS

STOP = set("a an as at by can for from how in is me of on or please show that the to was were what which with".split())
METRIC_TERMS = {
    "recognized_revenue": "recognized revenue paid sales net revenue usd gross merchandise 营收 销售",
    "paid_orders": "paid 订单",
    "low_stock": "stock shortage low inventory replenishment 补货 库存",
    "monthly_retention": "retention cohort retained repeat comeback 留存 复购",
    "conversion_funnel": "conversion funnel visitor session cart checkout purchase 转化 漏斗",
    "historical_paid_revenue": "historical history 历史",
}


def terms(text):
    # Keep non-Latin terms as runs and split camelCase and snake_case identifiers.
    split = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text)
    parts = re.findall(r"[^\W_]+", split.casefold())
    return [
        part[:-1] if part.endswith("s") and not part.endswith(("ss", "us")) and len(part) > 4 else part
        for part in parts if part not in STOP
    ]


def bridges(selected, relationships):
    graph = defaultdict(set)
    for edge in relationships:
        a, b = edge["source"], edge["target"]
        graph[a].add(b)
        graph[b].add(a)

    def path(start, goal):
        queue = deque([(start, ())])
        visited = {start}
        while queue:
            node, route = queue.popleft()
            if node == goal:
                return route + (node,)
            for neighbor in sorted(graph[node] - visited):
                visited.add(neighbor)
                queue.append((neighbor, route + (node,)))
        return ()

    included = set(selected)
    for index, left in enumerate(selected):
        for right in selected[index + 1:]:
            candidate = path(left, right)
            if len(candidate) <= 5:
                included.update(candidate)
    return included


def link(question, metadata, limit=5, evidence="", values=None):
    query = set(terms(question + " " + evidence))
    tables = metadata["tables"]
    value_map = values or {}
    documents = {}
    for table in tables:
        name = table["name"]
        columns = table["columns"]
        weighted = Counter(terms(name) * 5)
        weighted.update(terms(table.get("description") or ""))
        if metadata["metrics"]:
            weighted.update(terms(SYNONYMS.get(name, "")) * 2)
        for column in columns:
            weighted.update(terms(column["name"]) * 2)
            weighted.update(terms(column.get("description") or ""))
        for column_values in value_map.get(name, {}).values():
            weighted.update(terms(" ".join(column_values)) * 4)
        documents[name] = weighted
    df = Counter(term for document in documents.values() for term in document)
    ranks = []
    for name, document in documents.items():
        score = sum(
            log(1 + len(tables) / df[term]) * (document[term] / (document[term] + 1))
            for term in query & document.keys()
        )
        ranks.append((score, name))
    ranked = [name for score, name in sorted(ranks, key=lambda pair: (-pair[0], pair[1])) if score > 0]
    if len(tables) <= limit:
        selected = set(documents)
    else:
        selected = bridges(ranked[:limit], metadata["relationships"]) if ranked else set(documents)
    linked = []
    table_order = {name: index for index, name in enumerate(ranked)}
    for table in sorted(tables, key=lambda item: table_order.get(item["name"], len(ranked))):
        if table["name"] in selected:
            columns = sorted(
                table["columns"],
                key=lambda column: -len(query.intersection(terms(column["name"] + " " + (column.get("description") or "")))),
            )
            linked.append({**table, "columns": columns})
    metric_keys = {key for key in metadata["metrics"] if query & set(terms(METRIC_TERMS.get(key, key)))}
    return {
        "tables": linked,
        "relationships": [edge for edge in metadata["relationships"] if {edge["source"], edge["target"]} <= selected],
        "metrics": {key: value for key, value in metadata["metrics"].items() if key in metric_keys},
        "values": {name: columns for name, columns in value_map.items() if name in selected},
        "ranked": ranked,
    }


def render(metadata, descriptions=True, *, quoted=False):
    def identifier(name):
        return sql.Identifier(name).as_string() if quoted else name

    chunks = []
    for table in metadata["tables"]:
        name = table["name"]
        columns = ", ".join(f'{identifier(column["name"])}: {column["type"]}' for column in table["columns"])
        suffix = ""
        if quoted and table.get("primary_key"):
            suffix = " PK (" + ", ".join(map(identifier, table["primary_key"])) + ")"
        chunks.append(f"{identifier(name)}({columns}){suffix}")
        if descriptions:
            explanations = [
                f'{column["name"]}: {column["description"][:180]}' for column in table["columns"] if column.get("description")
            ]
            if table.get("description"):
                explanations.insert(0, table["description"][:240])
            if explanations:
                chunks.append("  " + " | ".join(explanations))
    if descriptions:
        chunks.extend(f'FK {edge["source"]} -> {edge["target"]}: {edge["definition"]}' for edge in metadata["relationships"])
        chunks.extend(f"Metric {key}: {value}" for key, value in metadata["metrics"].items())
        for table, columns in metadata.get("values", {}).items():
            chunks.extend(f"Observed {table}.{column}: {', '.join(values)}" for column, values in columns.items())
    return "\n".join(chunks)


def ddl(metadata):
    statements = []
    for table in metadata["tables"]:
        fields = [
            sql.Identifier(column["name"]).as_string() + " " + column["type"]
            for column in table["columns"]
        ]
        if table.get("primary_key"):
            fields.append("PRIMARY KEY (" + ", ".join(sql.Identifier(name).as_string() for name in table["primary_key"]) + ")")
        fields.extend(edge["definition"] for edge in metadata["relationships"] if edge["source"] == table["name"])
        columns = ",\n    ".join(fields)
        statements.append("CREATE TABLE " + sql.Identifier(table["name"]).as_string() + " (\n    " + columns + "\n);")
    return "\n".join(statements)


def business_context(metadata):
    lines = [f"{key}: {value}" for key, value in metadata["metrics"].items()]
    for table in metadata["tables"]:
        name = table["name"]
        if table.get("description"):
            lines.append(f'{name}: {table["description"][:160]}')
        for column in table["columns"]:
            if column.get("description"):
                lines.append(f'{name}.{column["name"]}: {column["description"][:120]}')
    for table, columns in metadata.get("values", {}).items():
        lines.extend(f"{table}.{column}: {', '.join(values)}" for column, values in columns.items())
    return "\n".join(lines)
