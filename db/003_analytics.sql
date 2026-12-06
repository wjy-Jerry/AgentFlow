CREATE TABLE IF NOT EXISTS sales_history (
    id bigint PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers(id),
    ordered_on date NOT NULL,
    status text NOT NULL CHECK (status IN ('paid', 'cancelled')),
    revenue_usd numeric(12,2) NOT NULL CHECK (revenue_usd >= 0)
);
CREATE INDEX IF NOT EXISTS sales_history_date_customer_idx ON sales_history(ordered_on, customer_id);
COMMENT ON TABLE sales_history IS 'Synthetic order-level historical sales fact for calendar years 2024 and 2025. Count paid history orders by id or sum paid revenue_usd. Do not join this fact to order_items.';
COMMENT ON COLUMN sales_history.revenue_usd IS 'Order-level net sales amount in USD before tax and shipping, already extended.';

CREATE TABLE IF NOT EXISTS commerce_events (
    session_id bigint NOT NULL,
    customer_id integer NOT NULL REFERENCES customers(id),
    occurred_on date NOT NULL,
    channel text NOT NULL,
    stage text NOT NULL CHECK (stage IN ('view', 'cart', 'purchase')),
    PRIMARY KEY (session_id, stage)
);
CREATE INDEX IF NOT EXISTS commerce_events_date_idx ON commerce_events(occurred_on);
COMMENT ON TABLE commerce_events IS 'Synthetic session-level events. Use a distinct session count per stage. A purchase session includes cart and view events.';
COMMENT ON COLUMN commerce_events.channel IS 'Attribution channel, one of email, organic, partner, or search.';

INSERT INTO sales_history
SELECT f.id + 100000 * y.k, f.customer_id, make_date(2024+y.k,1,1) + (17*f.id+71*y.k)%365,
       CASE WHEN (f.id+y.k)%9=0 THEN 'cancelled' ELSE 'paid' END,
       (60 + (f.id*137 + y.k*17)%960 + y.k*25)::numeric(12,2)
FROM (SELECT * FROM orders ORDER BY id LIMIT 1500) f CROSS JOIN (VALUES (0),(1)) y(k)
ON CONFLICT DO NOTHING;

INSERT INTO commerce_events
SELECT o.id, o.customer_id, o.ordered_on,
       (ARRAY['email','organic','partner','search'])[1+o.id%4],
       (ARRAY['view','cart','purchase'])[s.step]
FROM orders o CROSS JOIN (VALUES (1),(2),(3)) s(step)
WHERE s.step=1 OR (s.step=2 AND o.id%5<3) OR (s.step=3 AND o.id%5=0 AND o.status='paid')
ON CONFLICT DO NOTHING;

ANALYZE sales_history;
ANALYZE commerce_events;
