import re
from time import perf_counter
from typing import TypedDict

import psycopg
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from . import planning, providers, reports, retrieval, sqlagent, warehouse
from .settings import Source
from .telemetry import tracer


class State(TypedDict, total=False):
    question: str
    evidence: str
    mode: str
    model_profile: str
    approval_required: bool
    classification: str
    catalog: dict
    linked: dict
    metric: str
    intent: dict
    clarification: str
    sql: str
    feedback: str
    error_code: str
    attempts: int
    tokens: int
    model_calls: list[dict]
    candidates: list[dict]
    cancelled: bool
    result: dict
    report: str
    report_facts: list[dict]
    result_fingerprint: str
    verified: bool
    node_ms: float


def build(source: Source, checkpointer, registered_schemas: set[str], *,
          model: providers.Model | None = None, options: sqlagent.Options = sqlagent.Options(), cancelled=None):
    def chosen(state):
        registry = providers.models()
        profile = state.get("model_profile") or ("default" if "default" in registry else next(iter(registry), ""))
        return model or registry.get(profile)

    def classify(state: State) -> dict:
        return {"classification": "Read-only PostgreSQL analysis", "attempts": 0, "tokens": 0, "model_calls": []}

    def discover(state: State) -> dict:
        warehouse.connection_status(source)
        return {"catalog": warehouse.catalog(source)}

    def link(state: State) -> dict:
        for schema in registered_schemas - {source.schema}:
            name = re.escape(schema)
            pattern = rf"\b{name}(?:\s*\.\s*\w|\s+schema\b)|\bschema\s+[\x22\x27\x60]?{name}\b"
            if re.search(pattern, state["question"], re.IGNORECASE):
                return {"error_code": "source_scope", "feedback": "The requested schema is outside this workspace."}
        values = (
            warehouse.value_hints(source, state["catalog"], state["question"])
            if options.values and state["mode"] == "model" else {}
        )
        context = retrieval.link(state["question"], state["catalog"], evidence=state.get("evidence", ""), values=values)
        return {"linked": context, "intent": {}, "clarification": ""}

    def call_state(state, event):
        return {"model_calls": [*state.get("model_calls", []), event],
                "tokens": state.get("tokens", 0) + event.get("total_tokens", 0)}

    def design(state: State) -> dict:
        profile = chosen(state)
        if not profile:
            return {"error_code": "model_unavailable", "feedback": "The selected model profile is unavailable."}
        if profile.protocol == "sqlcoder":
            context = state["linked"]
            if not re.search(r"\b(revenue|retention|conversion|quantity|orders?|products?|count|average|inventory|total|customers?|suppliers?|sales|compare)\b|营收|留存|订单|库存", state["question"], re.IGNORECASE):
                return {"clarification": "Which business metric and grouping should the report use?"}
            intent = {
                "tables": [table["name"] for table in context["tables"]],
                "measures": list(context["metrics"]),
                "steps": ["Select the requested grain and metric from authorized relations.",
                          *[f'Join {rel["source"]} to {rel["target"]} using {rel["definition"]}'
                            for rel in context["relationships"][:5]],
                          "Validate the drafted SQL and obtain approval before execution."],
            }
            return {"intent": intent}
        intent, call, _ = sqlagent.plan(profile, state["question"], state["linked"], state.get("evidence", ""), cancelled)
        changes = call_state(state, call)
        if call.get("error") == "cancelled":
            return {**changes, "cancelled": True}
        if intent:
            return {**changes, "intent": intent.model_dump(), "clarification": intent.clarification}
        # Generation still has full question and grounded context if planning times out or returns invalid JSON.
        return changes

    def table_names(state: State) -> set[str]:
        return {table["name"] for table in state["catalog"]["tables"]}

    def draft(state: State) -> dict:
        attempts = state.get("attempts", 0) + 1
        base = {"attempts": attempts, "error_code": "", "feedback": "", "clarification": ""}
        if state["mode"] == "guided":
            proposal = planning.guided(state["question"])
            return {**base, **proposal.model_dump()}
        profile = chosen(state)
        if not profile:
            return {**base, "error_code": "model_unavailable", "feedback": "The selected model profile is unavailable."}
        feedback = state.get("feedback", "") if attempts > 1 else ""
        context = state["linked"]
        if attempts > 1:
            context = {**state["catalog"], "values": context.get("values", {})}
        proposal, call, partial = sqlagent.draft(
            profile, state["question"], context, state.get("intent"),
            evidence=state.get("evidence", ""), feedback=feedback, previous_sql=state.get("sql", ""),
            multi=options.multi and attempts == 1 and sqlagent.complex_question(state["question"], context),
            cancelled=cancelled,
        )
        output = {**base, **call_state(state, call)}
        if call.get("error") == "cancelled":
            return {**output, "cancelled": True}
        if proposal is None:
            return {**output, "error_code": "model_output", "feedback": "Model response: " + call["error"],
                    "candidates": [*state.get("candidates", []), {"status": call["error"], "partial": partial[:1500]}]}
        if not proposal.candidates and proposal.clarification:
            return {**output, "clarification": proposal.clarification}
        sql, audit = sqlagent.choose(proposal.candidates, source.schema, table_names(state), state.get("intent"))
        history = [*state.get("candidates", []), *[{**candidate, "attempt": attempts} for candidate in audit]]
        if not sql:
            failure = audit[0].get("error", "No usable SELECT candidate.") if audit else "No SQL candidate was returned."
            return {**output, "candidates": history, "error_code": "sql_policy", "feedback": failure,
                    "sql": audit[0]["sql"] if audit else ""}
        return {**output, "sql": sql, "metric": proposal.metric, "candidates": history}

    def clarify(state: State) -> dict:
        answer = interrupt({"type": "clarification", "question": state["clarification"] or "Which metric and breakdown do you need?"})
        if answer.get("action") != "answer":
            return {"cancelled": True}
        return {"question": answer["answer"], "attempts": 0, "error_code": "", "feedback": ""}

    def validate(state: State) -> dict:
        try:
            canonical = warehouse.validate(state["sql"], source.schema, table_names(state))
            return {"sql": canonical, "feedback": "", "error_code": ""}
        except warehouse.PolicyError as exc:
            return {"feedback": str(exc), "error_code": "sql_policy"}

    def review(state: State) -> dict:
        decision = interrupt({"type": "approval", "sql": state["sql"], "metric": state["metric"], "intent": state.get("intent", {})})
        if decision["action"] != "approve":
            return {"cancelled": True}
        return {"sql": decision.get("sql") or state["sql"]}

    def query(state: State) -> dict:
        try:
            result = warehouse.execute(source, state["sql"], table_names(state))
            return {"result": result, "feedback": "", "error_code": ""}
        except warehouse.PolicyError as exc:
            return {"feedback": str(exc), "error_code": "sql_policy"}
        except (psycopg.ProgrammingError, psycopg.DataError) as exc:
            return {"feedback": exc.diag.message_primary or "PostgreSQL rejected the statement.", "error_code": "sql_execution"}
        except psycopg.errors.QueryCanceled:
            return {"feedback": "The PostgreSQL statement time limit was reached.", "error_code": "query_timeout"}

    def analyze(state: State) -> dict:
        report, facts = reports.summarize(state["result"])
        return {"report": report, "report_facts": facts,
                "result_fingerprint": reports.snapshot(state["sql"], state["result"])}

    def verify(state: State) -> dict:
        digest = reports.snapshot(state["sql"], state["result"])
        valid = reports.verify(state["sql"], state["result"], state.get("report_facts", []),
                               state.get("result_fingerprint", digest))
        return {"verified": valid, "error_code": "" if valid else "result_validation",
                "feedback": "" if valid else "Result evidence did not match the report or result bounds."}

    def retry_or_end(state: State) -> str:
        retryable = state.get("error_code") in {"sql_execution", "sql_policy", "model_output"}
        return "draft" if options.repair and retryable and state["mode"] == "model" and state["attempts"] < 2 else END

    def after_draft(state: State) -> str:
        if state.get("cancelled"):
            return END
        if state.get("error_code"):
            return retry_or_end(state)
        return "clarify" if not state.get("sql") or state.get("clarification") else "validate"

    def after_link(state: State) -> str:
        if state.get("error_code") == "source_scope":
            return END
        if options.plan and state["mode"] == "model" and sqlagent.complex_question(state["question"], state["linked"]):
            return "design"
        return "draft"

    def after_design(state: State) -> str:
        if state.get("cancelled") or state.get("error_code"):
            return END
        return "clarify" if state.get("clarification") else "draft"

    def after_validation(state: State) -> str:
        if state.get("error_code"):
            return retry_or_end(state)
        return "review" if state["approval_required"] else "query"

    def traced(node):
        def run(state):
            with tracer.start_as_current_span("agentflow.node." + node.__name__) as span:
                started = perf_counter()
                update = node(state)
                elapsed = round((perf_counter() - started) * 1000, 2)
                span.set_attribute("agentflow.node.elapsed_ms", elapsed)
                if update.get("error_code"):
                    span.set_attribute("error.type", update["error_code"])
                # Start nodes run concurrently and cannot both update a last-value state channel.
                if node.__name__ not in {"classify", "discover"}:
                    update["node_ms"] = elapsed
                return update
        return run

    graph = StateGraph(State)
    for node in (classify, discover, link, design, draft, clarify, validate, review, query, analyze, verify):
        graph.add_node(node.__name__, traced(node))
    for node in ("classify", "discover"):
        graph.add_edge(START, node)
    graph.add_edge(["classify", "discover"], "link")
    graph.add_conditional_edges("link", after_link, [END, "design", "draft"])
    graph.add_conditional_edges("design", after_design, [END, "clarify", "draft"])
    graph.add_conditional_edges("draft", after_draft, [END, "draft", "clarify", "validate"])
    graph.add_conditional_edges("clarify", lambda s: END if s.get("cancelled") else "link", [END, "link"])
    graph.add_conditional_edges("validate", after_validation, ["draft", "review", "query", END])
    graph.add_conditional_edges("review", lambda s: END if s.get("cancelled") else "query", [END, "query"])
    graph.add_conditional_edges("query", lambda s: retry_or_end(s) if s.get("error_code") else "analyze", ["draft", END, "analyze"])
    graph.add_edge("analyze", "verify")
    graph.add_edge("verify", END)
    return graph.compile(checkpointer=checkpointer)
