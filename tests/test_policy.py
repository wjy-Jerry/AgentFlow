import pytest

from agentflow.warehouse import PolicyError, validate

TABLES = {"orders", "customers", "order_items", "products", "inventory"}


@pytest.mark.parametrize("query", [
    "SELECT COUNT(*) FROM orders WHERE status='paid'",
    "WITH paid AS (SELECT id FROM orders WHERE status='paid') SELECT COUNT(*) FROM paid",
    "SELECT region FROM customers UNION SELECT region FROM customers",
    "SELECT customer_id FROM orders WHERE id IN (SELECT order_id FROM order_items)",
    "SELECT region FROM customers c WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE c.id=o.customer_id AND o.id>10)",
    "SELECT CAST(DATE_TRUNC('month', ordered_on) AS DATE) FROM orders",
    "SELECT COUNT(*) FROM ORDERS",
    "SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY id) FROM orders",
])
def test_supported_read_only_queries(query):
    assert validate(query, "retail", TABLES)


@pytest.mark.parametrize("query", [
    "SELECT id FROM wholesale.orders", "SELECT * FROM information_schema.tables",
    "SELECT * FROM admin_only", "SELECT 1; SELECT 2", "UPDATE orders SET status='paid'",
    "SELECT id INTO saved_orders FROM orders", "SELECT * FROM orders FOR UPDATE",
    "WITH moved AS (DELETE FROM orders RETURNING id) SELECT * FROM moved",
    "SELECT pg_catalog.pg_sleep(5)", "SELECT pg_sleep(5)",
    "WITH RECURSIVE seq AS (SELECT 1 UNION ALL SELECT * FROM seq) SELECT * FROM seq",
])
def test_disallowed_sql_is_blocked_by_policy(query):
    with pytest.raises(PolicyError):
        validate(query, "retail", TABLES)
