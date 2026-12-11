import json
import math
import re
from contextlib import contextmanager
from decimal import Decimal
from time import perf_counter

import psycopg
import sqlglot
from psycopg import sql
from psycopg.rows import dict_row
from sqlglot import exp
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.scope import Scope, traverse_scope

from .settings import Source

ROW_LIMIT = 250
BYTE_LIMIT = 256_000
FUNCTIONS = {
    "ABS", "AND", "AVG", "CAST", "CEIL", "COALESCE", "COUNT", "DATE_PART", "DATE_TRUNC",
    "DENSE_RANK", "EXISTS", "EXTRACT", "FLOOR", "GREATEST", "LAG", "LEAD", "LEAST",
    "LOWER", "MAX", "MIN", "NULLIF", "OR", "RANK", "ROUND", "ROW_NUMBER", "SUM",
    "TIMESTAMP_TRUNC", "UPPER", "CASE", "IF", "CURRENT_DATE", "SUBSTRING", "TRIM",
    "ARRAY_AGG", "CONCAT", "DATE", "DATE_ADD", "FIRST_VALUE", "INTERVAL", "LENGTH", "PERCENT_RANK",
    "POWER", "REPLACE", "SIGN", "STDDEV", "STDDEV_POP", "STRING_AGG", "TO_CHAR", "TIME_TO_STR",
    "VARIANCE", "TO_DATE", "DATE_DIFF", "COUNT_IF", "BOOL_AND", "BOOL_OR", "SPLIT_PART", "REGEXP_LIKE",
    "CUME_DIST", "LAST_VALUE", "NTH_VALUE", "NTILE", "PERCENTILE_CONT", "PERCENTILE_DISC",
    "STDDEV_SAMP", "VAR_POP", "VAR_SAMP", "DATE_BIN", "MAKE_DATE", "AGE", "CHAR_LENGTH",
    "BTRIM", "LTRIM", "RTRIM", "REGEXP_REPLACE", "TO_NUMBER",
}
METRICS = {
    "recognized_revenue": "USD before tax and shipping, sum(order_items.quantity * order_items.unit_price) on paid orders only.",
    "paid_orders": "Count of order headers with status = 'paid'.",
    "low_stock": "Inventory products whose on_hand is below reorder_point.",
}


class PolicyError(ValueError):
    pass


@contextmanager
def reader(source: Source, *, include_schema: bool = True):
    with psycopg.connect(source.dsn, connect_timeout=4) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '3500ms'")
        conn.execute("SET LOCAL lock_timeout = '750ms'")
        conn.execute("SET LOCAL work_mem = '4MB'")
        conn.execute("SET LOCAL max_parallel_workers_per_gather = 0")
        if include_schema:
            conn.execute(sql.SQL("SET LOCAL search_path = pg_catalog, {}, pg_temp").format(sql.Identifier(source.schema)))
        else:
            conn.execute("SET LOCAL search_path = pg_catalog, pg_temp")
        yield conn


def catalog(source: Source) -> dict:
    with reader(source) as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""
            SELECT c.relname AS table_name, obj_description(c.oid) AS description,
                   a.attname AS column_name, format_type(a.atttypid,a.atttypmod) AS type,
                   col_description(c.oid,a.attnum) AS column_description,
                   NOT a.attnotnull AS nullable
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
            WHERE n.nspname=%s AND c.relkind IN ('r', 'p') AND has_table_privilege(c.oid,'SELECT')
            ORDER BY c.relname,a.attnum
        """, (source.schema,))
        tables = {}
        for row in cur.fetchall():
            table = tables.setdefault(row["table_name"], {"name": row["table_name"], "description": row["description"], "columns": []})
            table["columns"].append({
                "name": row["column_name"], "type": row["type"],
                "description": row["column_description"], "nullable": row["nullable"],
            })
        cur.execute("""
            SELECT c.relname AS table_name, array_agg(a.attname ORDER BY k.position) AS columns
            FROM pg_constraint p JOIN pg_class c ON c.oid=p.conrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace
            CROSS JOIN LATERAL unnest(p.conkey) WITH ORDINALITY AS k(attnum, position)
            JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.attnum
            WHERE p.contype='p' AND n.nspname=%s AND has_table_privilege(c.oid, 'SELECT')
            GROUP BY c.relname
        """, (source.schema,))
        for key in cur.fetchall():
            if key["table_name"] in tables:
                tables[key["table_name"]]["primary_key"] = key["columns"]
        cur.execute("""
            SELECT a.relname AS source, b.relname AS target, pg_get_constraintdef(f.oid) AS definition
            FROM pg_constraint f JOIN pg_class a ON a.oid=f.conrelid
            JOIN pg_class b ON b.oid=f.confrelid
            JOIN pg_namespace n ON n.oid=a.relnamespace
            WHERE f.contype='f' AND n.nspname=%s AND a.relnamespace=b.relnamespace
               AND has_table_privilege(a.oid,'SELECT') AND has_table_privilege(b.oid,'SELECT')
            ORDER BY a.relname,b.relname,f.conname
        """, (source.schema,))
        metrics = dict(METRICS) if source.commerce else {}
        if source.commerce and "commerce_events" in tables:
            metrics.update({
                "monthly_retention": "Customer cohort is first paid order month in sales_history. Month-one retained means a paid order in the immediately following calendar month.",
                "conversion_funnel": "Count distinct session_id for view, cart and purchase. Attribute time filters to commerce_events.occurred_on. Each stage is a distinct-session count.",
                "historical_paid_revenue": "Sum sales_history.revenue_usd where status = 'paid'. sales_history spans 2024 and 2025. orders and order_items are the original 2025 checkout facts.",
            })
        relationships = [edge for edge in cur.fetchall() if edge["source"] in tables and edge["target"] in tables]
        return {"tables": list(tables.values()), "relationships": relationships, "metrics": metrics, "dialect": "postgresql"}


def value_hints(source, metadata, question):
    allowed = {table["name"]: {column["name"] for column in table["columns"]} for table in metadata["tables"]}
    columns = [(table, column) for table, names in source.value_columns.items()
               for column in names if column in allowed.get(table, set())][:8]
    if not columns:
        return {}
    lowered = question.casefold()
    hints = {}
    with reader(source) as conn:
        for table, column in columns:
            identifier = sql.Identifier(column)
            qualified = sql.Identifier(source.schema, table)
            rows = conn.execute(sql.SQL("""
                SELECT DISTINCT sample.value FROM (
                    SELECT {}::text AS value FROM {} LIMIT 300
                ) sample
                WHERE char_length(sample.value) BETWEEN 2 AND 64
                ORDER BY 1 LIMIT 24
            """).format(identifier, qualified)).fetchall()
            matched = [value for (value,) in rows if re.search(r"(?<!\w)" + re.escape(value.casefold()) + r"(?!\w)", lowered)]
            if matched:
                hints.setdefault(table, {})[column] = matched
    return hints


def connection_status(source):
    with reader(source) as conn:
        conn.execute("SELECT 1")
        flags = conn.execute("""
            SELECT current_setting('server_version_num'), current_setting('transaction_read_only'),
                   r.rolsuper, r.rolcreaterole, r.rolcreatedb, r.rolbypassrls,
                   has_schema_privilege(%s, 'CREATE'),
                   EXISTS (
                       SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                       WHERE n.nspname=%s AND c.relkind IN ('r','p','v','m','f')
                         AND has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')
                   )
            FROM pg_roles r WHERE r.rolname=current_user
        """, (source.schema, source.schema)).fetchone()
        version, readonly, *privileged = flags
        if readonly != "on" or any(privileged):
            raise PolicyError("Source connection has privileges outside this read-only deployment policy.")
        return {"status": "ready", "dialect": "postgresql", "version": version, "read_only": True}


SYNONYMS = {
    "orders": "sales revenue monthly trend paid order 销售 营收 收入 月度 订单",
    "order_items": "sales revenue quantity lines 销售 营收 收入 明细",
    "products": "product sku category 商品 产品 品类",
    "customers": "customer region segment geography 客户 地区",
    "inventory": "inventory stock replenish reorder 库存 补货",
    "suppliers": "supply supplier vendor country 供应商 供应链",
}


def retrieve(question: str, metadata: dict) -> dict:
    words = set(re.findall(r"[a-z0-9]+", question.lower()))
    scores = {}
    for table in metadata["tables"]:
        name = table["name"]
        aliases = SYNONYMS.get(name, "").split()
        columns = [column["name"] for column in table["columns"]]
        scores[name] = sum(word in words or (not word.isascii() and word in question) for word in aliases)
        scores[name] += 2 * len(words.intersection(columns + [name]))
    selected = {name for name, score in sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:4] if score}
    # Include intermediate relations for the common commerce join paths.
    if selected & {"products", "suppliers"} and selected & {"orders", "order_items", "customers"}:
        selected.update({"orders", "order_items", "products"})
    if selected & {"customers", "order_items"} and "order_items" in selected:
        selected.add("orders")
    if not selected:
        return metadata
    return {
        "tables": [table for table in metadata["tables"] if table["name"] in selected],
        "relationships": [rel for rel in metadata["relationships"] if {rel["source"], rel["target"]} <= selected],
        "metrics": metadata["metrics"],
    }


def validate(query: str, schema: str, tables: set[str]) -> str:
    if len(query) > 12_000:
        raise PolicyError("SQL exceeds the text limit.")
    try:
        statements = [statement for statement in sqlglot.parse(query, read="postgres") if statement]
    except sqlglot.errors.SqlglotError as exc:
        raise PolicyError("SQL could not be parsed as PostgreSQL.") from exc
    if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
        raise PolicyError("Submit exactly one SELECT statement.")
    tree = normalize_identifiers(statements[0], dialect="postgres")
    if any(tree.find(kind) is not None for kind in (exp.DDL, exp.DML, exp.Into, exp.Lock, exp.Command, exp.Parameter, exp.Placeholder)):
        raise PolicyError("Only read-only SELECT expressions are allowed.")
    if any(with_.args.get("recursive") for with_ in tree.find_all(exp.With)):
        raise PolicyError("Recursive CTEs are disabled.")
    if tree.find(exp.Dot):
        raise PolicyError("Qualified function calls and field dereferences are disabled.")
    for function in tree.find_all(exp.Func):
        name = function.name.upper() if isinstance(function, exp.Anonymous) else function.sql_name()
        if name not in FUNCTIONS:
            raise PolicyError(f"Function {name} is outside the approved SQL subset.")
    try:
        scopes = traverse_scope(tree)
        seen = set()
        for scope in scopes:
            for node, relation in scope.selected_sources.values():
                if isinstance(relation, Scope):
                    if isinstance(node, exp.Table):
                        seen.add(id(node))
                    continue
                if not isinstance(relation, exp.Table) or not isinstance(relation.this, exp.Identifier):
                    raise PolicyError("Only catalog tables and derived SELECTs are allowed.")
                seen.add(id(relation))
                if relation.catalog or (relation.db and relation.db != schema) or relation.name not in tables:
                    raise PolicyError("A referenced table is outside the registered data source.")
                relation.set("db", exp.to_identifier(schema, quoted=True))
        if any(id(table) not in seen for table in tree.find_all(exp.Table)):
            raise PolicyError("A table reference could not be resolved.")
        return tree.sql(dialect="postgres", comments=False, unsupported_level=sqlglot.ErrorLevel.RAISE)
    except sqlglot.errors.SqlglotError as exc:
        raise PolicyError("A SQL scope could not be validated.") from exc


def execute(source: Source, query: str, tables: set[str]) -> dict:
    canonical = validate(query, source.schema, tables)
    started = perf_counter()
    with reader(source, include_schema=False) as conn:
        cur = conn.execute(sql.SQL("SELECT * FROM ({}) AS af_result LIMIT {}").format(
            sql.SQL(canonical), sql.Literal(ROW_LIMIT + 1)
        ), prepare=True)
        columns = [column.name for column in cur.description]
        rows = cur.fetchmany(ROW_LIMIT + 1)
    serialized = []
    remaining = BYTE_LIMIT
    for row in rows[:ROW_LIMIT]:
        values = [
            str(value) if isinstance(value, Decimal) or isinstance(value, float) and not math.isfinite(value) else value
            for value in row
        ]
        encoded = json.dumps(values, default=str, ensure_ascii=False)
        remaining -= len(encoded.encode("utf-8")) + 1
        if remaining < 0:
            break
        serialized.append(json.loads(encoded))
    return {
        "columns": columns, "rows": serialized,
        "numeric": [index for index, column in enumerate(cur.description) if column.type_code in {20, 21, 23, 700, 701, 1700}],
        "truncated": len(rows) > len(serialized), "elapsed_ms": round((perf_counter() - started) * 1000, 2),
    }


def quality(source: Source) -> dict:
    with reader(source) as conn:
        row = conn.execute("""
            SELECT (SELECT count(*) FROM orders),
                   (SELECT count(*) FROM orders o WHERE NOT EXISTS
                        (SELECT 1 FROM order_items i WHERE i.order_id=o.id)),
                   (SELECT count(*) FROM products p WHERE NOT EXISTS
                        (SELECT 1 FROM inventory i WHERE i.product_id=p.id)),
                   (SELECT max(ordered_on) FROM orders)
        """).fetchone()
    return {"orders": row[0], "orders_without_lines": row[1], "products_without_inventory": row[2], "latest_order": row[3]}
