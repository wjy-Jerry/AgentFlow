import psycopg
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agentflow import providers, reports, retrieval, sqlagent, warehouse
from agentflow.settings import Source
from agentflow.workflow import build


def test_catalog_linker_adds_foreign_key_bridge():
    catalog = {"tables": [{"name": name, "columns": [], "description": ""} for name in (
        "customers", "purchases", "products", "irrelevant"
    )], "metrics": {}, "relationships": [
        {"source": "purchases", "target": "customers", "definition": "FOREIGN KEY (customer_id) REFERENCES customers(id)"},
        {"source": "purchases", "target": "products", "definition": "FOREIGN KEY (product_id) REFERENCES products(id)"},
    ]}
    selected = retrieval.link("Find products for customers", catalog, limit=2)
    assert {table["name"] for table in selected["tables"]} == {"customers", "purchases", "products"}
    assert len(selected["relationships"]) == 2


def test_candidate_selection_prefers_declared_plan_and_rejects_other_schema():
    best, diagnostics = sqlagent.choose([
        "SELECT COUNT(*) FROM wholesale.orders",
        "SELECT COUNT(*) FROM customers",
    ], "retail", {"customers", "orders"}, {"tables": ["customers"]})
    assert '"retail".customers' in best
    assert [item["status"] for item in diagnostics] == ["rejected", "selected"]


def test_report_verifier_rejects_bad_claim_and_changed_result():
    sql = "SELECT segment, revenue FROM example"
    data = {"columns": ["segment", "revenue"], "rows": [["A", "10.05"], ["B", "15.50"]],
            "truncated": False, "numeric": [1]}
    report, facts = reports.summarize(data)
    fingerprint = reports.snapshot(sql, data)
    assert "15.50 (B)" in report
    assert reports.verify(sql, data, facts, fingerprint)
    assert not reports.verify(sql, data, [{**facts[0], "value": "10.05"}], fingerprint)
    assert not reports.verify(sql, {**data, "rows": [["A", "10.05"]]}, facts, fingerprint)


def test_raw_sql_draft_uses_quoted_schema_and_preserves_clarification_contract(monkeypatch):
    model = providers.Model("http://localhost", "fixture")
    metadata = {"tables": [{"name": "Order Lines", "columns": [{"name": "Unit Price", "type": "numeric"}]}],
                "relationships": [], "metrics": {}}
    replies = iter(['```postgresql\nSELECT "Unit Price" FROM "Order Lines"\n```',
                    "Clarify: I will report the maximum price.", "CLARIFY: Which currency should I use?"])

    def chat(model, system, prompt, **kwargs):
        assert 'CREATE TABLE "Order Lines"' in prompt and '"Unit Price" numeric' in prompt
        assert kwargs["structured"] is False
        return next(replies), {"total_tokens": 10}

    monkeypatch.setattr(providers, "chat", chat)
    first, call, _ = sqlagent.draft(model, "Show the price", metadata)
    assert first.candidates == ['SELECT "Unit Price" FROM "Order Lines"']
    assert call["total_tokens"] == 10
    second, _, _ = sqlagent.draft(model, "Show the price", metadata)
    assert not second.clarification
    third, _, _ = sqlagent.draft(model, "Show the price", metadata)
    assert third.clarification == "Which currency should I use?"


def test_invalid_columns_trigger_two_repairs_and_each_query_requires_approval(monkeypatch):
    model = providers.Model("http://localhost", "fixture")
    source = Source("retail", "shop", "retail", "")
    catalog = {"tables": [{"name": "orders", "columns": [{"name": "id", "type": "integer"}]}],
               "relationships": [], "metrics": {}}
    predictions = iter(["SELECT order FROM orders", "SELECT orders_id FROM orders", "SELECT id FROM orders"])
    actually_executed = []
    repair_prompts = []
    monkeypatch.setattr(warehouse, "connection_status", lambda source: {})
    monkeypatch.setattr(warehouse, "catalog", lambda source: catalog)
    monkeypatch.setattr(warehouse, "value_hints", lambda *args: {})

    def chat(model, system, prompt, *, stage, **kwargs):
        if stage == "repair":
            repair_prompts.append(prompt)
        return next(predictions), {"total_tokens": 1}

    def execute(source, sql, tables):
        actually_executed.append(sql)
        if len(actually_executed) < 3:
            raise psycopg.errors.UndefinedColumn("Requested column is absent")
        return {"rows": [[7]], "columns": ["id"], "numeric": [0], "truncated": False}

    monkeypatch.setattr(providers, "chat", chat)
    monkeypatch.setattr(warehouse, "execute", execute)
    graph = build(source, InMemorySaver(), {source.schema}, model=model)
    config = {"configurable": {"thread_id": "approval-repair"}}
    graph.invoke({"question": "List order IDs", "mode": "model", "approval_required": True}, config=config)
    for count in range(3):
        state = graph.get_state(config)
        assert len(actually_executed) == count
        assert state.interrupts[0].value["type"] == "approval"
        graph.invoke(Command(resume={"action": "approve"}), config=config)
    final = graph.get_state(config).values
    assert final["verified"] and final["result"]["rows"] == [[7]]
    assert len(repair_prompts) == 2
    assert all("SQLSTATE 42703" in prompt for prompt in repair_prompts)


def test_explicit_row_count_for_existing_relation_uses_sql_prompt(monkeypatch):
    model = providers.Model("http://localhost", "fixture")
    metadata = {"tables": [{"name": "shipments", "columns": [{"name": "id", "type": "integer"}]}],
                "relationships": [], "metrics": {}}

    def chat(model, system, prompt, **kwargs):
        assert "CLARIFY" not in system
        return "SELECT COUNT(*) FROM shipments", {}

    monkeypatch.setattr(providers, "chat", chat)
    draft, _, _ = sqlagent.draft(model, "How many records are in shipments?", metadata)
    assert draft.candidates == ["SELECT COUNT(*) FROM shipments"]
