CREATE TABLE customers (
    id integer PRIMARY KEY,
    segment text NOT NULL,
    region text NOT NULL
);
CREATE TABLE suppliers (id integer PRIMARY KEY, name text NOT NULL, country text NOT NULL);
CREATE TABLE products (
    id integer PRIMARY KEY,
    supplier_id integer NOT NULL REFERENCES suppliers(id),
    name text NOT NULL,
    category text NOT NULL
);
CREATE TABLE orders (
    id integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES customers(id),
    ordered_on date NOT NULL,
    status text NOT NULL CHECK (status IN ('paid','cancelled'))
);
CREATE TABLE order_items (
    order_id integer REFERENCES orders(id),
    product_id integer REFERENCES products(id),
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price numeric(10,2) NOT NULL CHECK (unit_price >= 0),
    PRIMARY KEY (order_id, product_id)
);
CREATE TABLE inventory (
    product_id integer PRIMARY KEY REFERENCES products(id),
    on_hand integer NOT NULL CHECK (on_hand >= 0),
    reorder_point integer NOT NULL CHECK (reorder_point >= 0)
);
CREATE INDEX ON orders(ordered_on);
CREATE INDEX ON orders(customer_id);
CREATE INDEX ON order_items(product_id);
COMMENT ON TABLE customers IS 'Anonymous synthetic customers grouped by segment and sales region.';
COMMENT ON COLUMN customers.region IS 'Commercial reporting region.';
COMMENT ON TABLE suppliers IS 'Suppliers providing products and their country of origin.';
COMMENT ON TABLE products IS 'Sellable products grouped by category and linked to suppliers.';
COMMENT ON TABLE orders IS 'Order headers. Only paid orders count for recognized revenue.';
COMMENT ON COLUMN orders.ordered_on IS 'Synthetic calendar order date, covering 2025.';
COMMENT ON TABLE order_items IS 'Order lines. quantity multiplied by unit_price gives recognized revenue for paid orders.';
COMMENT ON COLUMN order_items.unit_price IS 'Unit sale price in USD before tax and shipping.';
COMMENT ON TABLE inventory IS 'Current on-hand inventory, with a product-level reorder threshold.';
COMMENT ON COLUMN inventory.reorder_point IS 'A product needs replenishment when on_hand is below this point.';

INSERT INTO suppliers SELECT i, 'Supplier ' || i, (ARRAY['US','DE','JP','CA'])[1+i%4] FROM generate_series(1,12) i;
INSERT INTO products SELECT i, 1+i%12, (ARRAY['Desk','Monitor','Lamp','Chair'])[1+i%4] || ' ' || i,
    (ARRAY['Furniture','Electronics','Lighting','Seating'])[1+i%4] FROM generate_series(1,48) i;
INSERT INTO customers SELECT i, (ARRAY['Enterprise','SMB','Consumer'])[1+i%3],
    (ARRAY['North','South','East','West'])[1+i%4] FROM generate_series(1,240) i;
INSERT INTO orders SELECT i, 1+(i*17)%240, DATE '2025-01-01'+(i*13)%365,
    CASE WHEN i%11=0 THEN 'cancelled' ELSE 'paid' END FROM generate_series(1, :order_count) i;
INSERT INTO order_items
SELECT o.id, 1+(o.id*13+j.n*7)%48, 1+(o.id+j.n)%6, (19.5+(o.id*5+j.n*23)%500)::numeric(10,2)
FROM orders o CROSS JOIN generate_series(1,3) j(n);
INSERT INTO inventory SELECT id, (id*13)%80, 12+id%15 FROM products;
ANALYZE;
