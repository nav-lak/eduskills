PRAGMA foreign_keys = ON;

DROP VIEW IF EXISTS v_monthly_sales;
DROP VIEW IF EXISTS v_customer_spend;
DROP TABLE IF EXISTS fact_orders;
DROP TABLE IF EXISTS customer_rfm;
DROP TABLE IF EXISTS dim_customer;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_region;
DROP TABLE IF EXISTS dim_date;

CREATE TABLE dim_customer (
    customer_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    email TEXT NOT NULL,
    customer_age INTEGER NOT NULL,
    gender TEXT NOT NULL,
    postal_code TEXT NOT NULL,
    region_id TEXT NOT NULL REFERENCES dim_region(region_id),
    recency_days REAL,
    frequency_orders INTEGER NOT NULL,
    monetary_value_inr REAL NOT NULL,
    recency_score INTEGER NOT NULL CHECK (recency_score BETWEEN 1 AND 5),
    frequency_score INTEGER NOT NULL CHECK (frequency_score BETWEEN 1 AND 5),
    monetary_score INTEGER NOT NULL CHECK (monetary_score BETWEEN 1 AND 5),
    rfm_score INTEGER NOT NULL,
    customer_segment TEXT NOT NULL
);

CREATE TABLE dim_product (
    product_id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price_inr REAL NOT NULL,
    unit_cost_inr REAL NOT NULL,
    product_margin_pct REAL NOT NULL
);

CREATE TABLE dim_region (
    region_id TEXT PRIMARY KEY,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    region TEXT NOT NULL
);

CREATE TABLE dim_date (
    date_key INTEGER PRIMARY KEY,
    date TEXT NOT NULL UNIQUE,
    year INTEGER NOT NULL,
    quarter INTEGER NOT NULL,
    month INTEGER NOT NULL,
    month_name TEXT NOT NULL,
    day INTEGER NOT NULL,
    day_of_week TEXT NOT NULL
);

CREATE TABLE customer_rfm (
    customer_id TEXT PRIMARY KEY REFERENCES dim_customer(customer_id),
    recency_days REAL,
    frequency_orders INTEGER NOT NULL,
    monetary_value_inr REAL NOT NULL,
    recency_score INTEGER NOT NULL CHECK (recency_score BETWEEN 1 AND 5),
    frequency_score INTEGER NOT NULL CHECK (frequency_score BETWEEN 1 AND 5),
    monetary_score INTEGER NOT NULL CHECK (monetary_score BETWEEN 1 AND 5),
    rfm_score INTEGER NOT NULL,
    customer_segment TEXT NOT NULL
);

CREATE TABLE fact_orders (
    order_id TEXT PRIMARY KEY,
    date_key INTEGER NOT NULL REFERENCES dim_date(date_key),
    customer_id TEXT NOT NULL REFERENCES dim_customer(customer_id),
    product_id TEXT NOT NULL REFERENCES dim_product(product_id),
    region_id TEXT NOT NULL REFERENCES dim_region(region_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_inr REAL NOT NULL,
    discount_pct REAL NOT NULL CHECK (discount_pct BETWEEN 0 AND 100),
    gross_revenue_inr REAL NOT NULL,
    net_revenue_inr REAL NOT NULL,
    unit_cost_inr REAL NOT NULL,
    net_profit_inr REAL NOT NULL,
    order_status TEXT NOT NULL,
    payment_method TEXT NOT NULL,
    sales_channel TEXT NOT NULL
);

CREATE INDEX idx_fact_orders_date ON fact_orders(date_key);
CREATE INDEX idx_fact_orders_customer ON fact_orders(customer_id);
CREATE INDEX idx_fact_orders_product ON fact_orders(product_id);
CREATE INDEX idx_fact_orders_region ON fact_orders(region_id);
CREATE INDEX idx_customer_rfm_segment ON customer_rfm(customer_segment);
