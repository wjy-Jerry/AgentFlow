import re
from typing import TypedDict

import psycopg
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import planning, warehouse
from .settings import Source


class State(TypedDict, total=False):
    question: str
    mode: str
    approval_required: bool
    classification: str
    catalog: dict
    linked: dict
    metric: str
    clarification: str
    sql: str
    feedback: str
    error_code: str
    attempts: int
    tokens: int
    cancelled: bool
    result: dict
    report: str
    verified: bool


def build(source: Source, checkpointer, registered_schemas: set[str]):
    def classify(state: State) -> dict:
        return {"classification": "Read-only commerce analysis", "attempts": 0, "tokens": 0}

    def discover(state: State) -> dict:
        return {"catalog": warehouse.catalog(source)}

    def link(state: State) -> dict:
        for schema in registered_schemas - {source.schema}:
            name = re.escape(schema)
            pattern = rf"\b{name}(?:\s*\.\s*\w|\s+schema\b)|\bschema\s+[\x22\x27\x60]?{name}\b"
            if re.search(pattern, state["question"], re.IGNORECASE):
                return {"error_code": "source_scope", "feedback": "The requested schema is outside this workspace."}
        return {"linked": warehouse.retrieve(state["question"], state["catalog"])}

    def draft(state: State) -> dict:
        attempts = state["attempts"] + 1
        if state["mode"] == "guided":
            plan, usage = planning.guided(state["question"]), {}
        else:
            metadata = state["catalog"] if attempts > 1 else state["linked"]
            plan, usage = planning.model_plan(state["question"], metadata, state.get("feedback", ""), state.get("sql", ""))
        return {
            **plan.model_dump(), "attempts": attempts, "error_code": "", "feedback": "",
            "tokens": state.get("tokens", 0) + usage.get("total_tokens", 0),
        }

    def clarify(state: State) -> dict:
        answer = interrupt({"type": "clarification", "question": state["clarification"] or "Which metric and breakdown do you need?"})
        if answer.get("action") != "answer":
            return {"cancelled": True}
        return {"question": answer["answer"], "attempts": 0}

    def table_names(state: State) -> set[str]:
        return {table["name"] for table in state["catalog"]["tables"]}

    def validate(state: State) -> dict:
        try:
            canonical = warehouse.validate(state["sql"], source.schema, table_names(state))
            return {"sql": canonical, "feedback": "", "error_code": ""}
        except warehouse.PolicyError as exc:
            return {"feedback": str(exc), "error_code": "sql_policy"}

    def review(state: State) -> dict:
        decision = interrupt({"type": "approval", "sql": state["sql"], "metric": state["metric"]})
        if decision["action"] != "approve":
            return {"cancelled": True}
        # Edits are covered by the same deterministic validator at execution.
        return {"sql": decision.get("sql") or state["sql"]}

    def query(state: State) -> dict:
        try:
            result = warehouse.execute(source, state["sql"], table_names(state))
            return {"result": result, "feedback": "", "error_code": ""}
        except warehouse.PolicyError as exc:
            return {"feedback": str(exc), "error_code": "sql_policy"}
        except (psycopg.errors.SyntaxError, psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn,
                psycopg.errors.DatatypeMismatch, psycopg.errors.UndefinedFunction, psycopg.errors.GroupingError) as exc:
            return {"feedback": exc.diag.message_primary, "error_code": "sql_execution"}
        except psycopg.errors.QueryCanceled:
            return {"feedback": "The PostgreSQL statement time limit was reached.", "error_code": "query_timeout"}

    def analyze(state: State) -> dict:
        result = state["result"]
        count = len(result["rows"])
        if not count:
            report = "The query returned no results. Check the requested period and filters."
        else:
            report = f"The query returned {count} row{'s' if count != 1 else ''} across {len(result['columns'])} columns."
            if count > 1 and result["numeric"] and 0 not in result["numeric"]:
                index = result["numeric"][0]
                points = [row for row in result["rows"] if row[index] is not None]
                if points:
                    top = max(points, key=lambda row: float(row[index]))
                    report += f" The highest displayed {result['columns'][index].replace('_', ' ')} is {top[index]} ({top[0]})."
        if result["truncated"]:
            report += " The displayed result was capped."
        return {"report": report}

    def verify(state: State) -> dict:
        result = state["result"]
        valid = len(result["rows"]) <= warehouse.ROW_LIMIT and all(
            len(row) == len(result["columns"]) for row in result["rows"]
        )
        return {"verified": valid, "error_code": "" if valid else "result_validation",
                "feedback": "" if valid else "The returned row shape failed verification."}

    def retry_or_end(state: State) -> str:
        return "draft" if state["mode"] == "model" and state["attempts"] < 2 else END

    def after_validation(state: State) -> str:
        if state.get("error_code"):
            return retry_or_end(state)
        return "review" if state["approval_required"] else "query"

    graph = StateGraph(State)
    nodes = (classify, discover, link, draft, clarify, validate, review, query, analyze, verify)
    for node in nodes:
        graph.add_node(node.__name__, node)
    for node in ("classify", "discover"):
        graph.add_edge(START, node)
    graph.add_edge(["classify", "discover"], "link")
    graph.add_conditional_edges("link", lambda s: END if s.get("error_code") == "source_scope" else "draft", [END, "draft"])
    graph.add_conditional_edges("draft", lambda s: "clarify" if s["clarification"] or not s["sql"] else "validate", ["clarify", "validate"])
    graph.add_conditional_edges("clarify", lambda s: END if s.get("cancelled") else "link", [END, "link"])
    graph.add_conditional_edges("validate", after_validation, ["draft", "review", "query", END])
    graph.add_conditional_edges("review", lambda s: END if s.get("cancelled") else "query", [END, "query"])
    graph.add_conditional_edges("query", lambda s: retry_or_end(s) if s.get("error_code") else "analyze", ["draft", END, "analyze"])
    graph.add_edge("analyze", "verify")
    graph.add_edge("verify", END)
    return graph.compile(checkpointer=checkpointer)
