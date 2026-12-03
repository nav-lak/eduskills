DROP VIEW IF EXISTS v_monthly_sales;
DROP VIEW IF EXISTS v_customer_spend;

CREATE VIEW v_monthly_sales AS
SELECT
    d.year,
    d.month,
    d.month_name,
    SUM(f.net_revenue_inr) AS net_revenue_inr,
    SUM(f.net_profit_inr) AS net_profit_inr,
    COUNT(DISTINCT f.order_id) AS order_count,
    COUNT(DISTINCT f.customer_id) AS buying_customers
FROM fact_orders AS f
JOIN dim_date AS d ON d.date_key = f.date_key
GROUP BY d.year, d.month, d.month_name;

CREATE VIEW v_customer_spend AS
WITH customer_orders AS (
    SELECT
        customer_id,
        COUNT(DISTINCT CASE WHEN order_status = 'Delivered' THEN order_id END)
            AS delivered_orders,
        SUM(net_revenue_inr) AS lifetime_revenue_inr,
        MAX(CASE WHEN order_status = 'Delivered' THEN date_key END) AS last_order_date_key
    FROM fact_orders
    GROUP BY customer_id
),
ranked_customers AS (
    SELECT
        customer_id,
        delivered_orders,
        lifetime_revenue_inr,
        last_order_date_key,
        RANK() OVER (ORDER BY lifetime_revenue_inr DESC) AS revenue_rank,
        SUM(lifetime_revenue_inr) OVER (
            ORDER BY lifetime_revenue_inr DESC
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS cumulative_revenue_inr
    FROM customer_orders
)
SELECT * FROM ranked_customers;
