# E-Commerce Performance & Customer Segmentation Analytics

Python ETL, SQLite analytics, and Power BI-ready star-schema project based on the internship report. The bundled order data is a **1,500-row synthetic sample** for demonstrating the workflow; it is not the 50,000+ transaction dataset or benchmark results described in the report.

Project start date: **1 October 2026**.

## Project layout

```text
data/
  raw/ecommerce_orders_raw.csv
  processed/                 # regenerated clean fact, dimensions and quality report
  ecommerce_analytics.db     # regenerated SQLite analytics database
src/etl_pipeline.py
sql/schema.sql
sql/analytics.sql
powerbi/measures.dax
requirements.txt
```

## Run the pipeline

From this directory, install the Python dependencies and run:

```powershell
python -m pip install -r requirements.txt
python src\etl_pipeline.py
```

To process another compatible CSV:

```powershell
python src\etl_pipeline.py --input path\to\orders.csv
```

The pipeline standardizes text and dates, removes duplicate order IDs, removes rows missing required keys/date, imputes missing numeric fields, constrains invalid quantities/discounts, recalculates revenue and profit, and derives customer-level RFM scores from delivered orders. It writes:

- `data/processed/orders_clean.csv`
- `data/processed/fact_orders.csv`
- `data/processed/dim_customer.csv`, `dim_product.csv`, `dim_region.csv`, `dim_date.csv`
- `data/processed/customer_rfm.csv`
- `data/processed/data_quality_report.json`
- `data/ecommerce_analytics.db`

Cancelled and returned orders remain in the fact table for operational analysis, but their recognized net revenue and profit are zero. Customers with no delivered orders are marked Hibernating with no recency date.

## SQLite analytics

The pipeline creates an indexed star schema and the `v_monthly_sales` and `v_customer_spend` views. Example:

```sql
SELECT year, month_name, net_revenue_inr, net_profit_inr, order_count
FROM v_monthly_sales
ORDER BY year, month;
```

## Power BI model

Import the processed CSV tables or connect to `data/ecommerce_analytics.db`. Use `fact_orders` as the central fact table and create single-direction, one-to-many relationships:

- `dim_customer[customer_id]` -> `fact_orders[customer_id]`
- `dim_product[product_id]` -> `fact_orders[product_id]`
- `dim_region[region_id]` -> `fact_orders[region_id]`
- `dim_date[date_key]` -> `fact_orders[date_key]`

RFM features are included in `dim_customer` so segment slicers filter fact measures through the normal one-way star-schema relationship. `customer_rfm.csv` is also exported as a standalone customer-level analysis table; it does not need to be loaded into the Power BI model. Mark `dim_date[date]` as the date table. The DAX measure definitions are in `powerbi/measures.dax`. Suggested report pages: Executive Overview (revenue, profit, margin, AOV and monthly trend), Product & Region (category, product and region comparisons), and Customer Segments (RFM segment mix, champion revenue and at-risk customers). Add slicers for date, region, category and sales channel; enable customer drill-through on the segment page.

The repository includes Power BI model guidance and DAX, not a `.pbix` file; publish the model and configure scheduled refresh from Power BI Desktop/Service.

## Data validation

The ETL stops with a clear error if required columns are absent, order statuses are unsupported, expected product categories are missing, revenue fails reconciliation, or fact rows contain orphan dimension keys. The generated JSON report summarizes row removals, imputations, categories, revenue, profit and customer segments.
