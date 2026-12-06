from agentflow import reports, retrieval, sqlagent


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
