"""Clean e-commerce orders and publish star-schema CSV and SQLite outputs."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "data" / "raw" / "ecommerce_orders_raw.csv"
OUTPUT_DIR = ROOT / "data" / "processed"
DATABASE = ROOT / "data" / "ecommerce_analytics.db"
VALID_STATUSES = {"Delivered", "Returned", "Cancelled"}
EXPECTED_CATEGORIES = {
    "Electronics",
    "Fashion",
    "Home & Kitchen",
    "Beauty & Personal Care",
    "Sports & Outdoors",
}


def _read_orders(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Input CSV was not found: {path}")
    frame = pd.read_csv(path, dtype={"postal_code": "string"})
    required = {
        "order_id", "order_date", "customer_id", "customer_name", "email",
        "customer_age", "gender", "city", "state", "region", "postal_code",
        "product_id", "product_name", "category", "unit_price_inr", "quantity",
        "discount_pct", "unit_cost_inr", "payment_method", "sales_channel",
        "order_status",
    }
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"Input CSV is missing required columns: {', '.join(sorted(missing))}")
    return frame


def clean_orders(source: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Normalize source rows, recalculate financials, and derive customer RFM fields."""
    frame = source.copy()
    initial_rows = len(frame)
    frame.columns = [str(column).strip().lower() for column in frame.columns]
    stale_rfm_fields = [
        "recency_days", "frequency_orders", "monetary_value_inr", "recency_score",
        "frequency_score", "monetary_score", "rfm_score", "customer_segment",
    ]
    frame = frame.drop(columns=stale_rfm_fields, errors="ignore")

    text_columns = [
        "order_id", "customer_id", "customer_name", "email", "gender", "city",
        "state", "region", "postal_code", "product_id", "product_name",
        "category", "payment_method", "sales_channel", "order_status",
    ]
    for column in text_columns:
        frame[column] = frame[column].astype("string").str.strip().replace("", pd.NA)

    frame["email"] = frame["email"].str.lower()
    frame["order_status"] = frame["order_status"].str.title()
    frame["order_date"] = pd.to_datetime(frame["order_date"], errors="coerce")

    deduplicated = frame.drop_duplicates(subset=["order_id"], keep="first").copy()
    duplicate_rows = len(frame) - len(deduplicated)
    frame = deduplicated

    required_fields = ["order_id", "order_date", "customer_id", "product_id"]
    missing_required = frame[required_fields].isna().any(axis=1)
    dropped_required = int(missing_required.sum())
    frame = frame.loc[~missing_required].copy()
    if frame.empty:
        raise ValueError("No valid order rows remain after removing missing required fields.")

    numeric_columns = [
        "customer_age", "unit_price_inr", "quantity", "discount_pct", "unit_cost_inr",
    ]
    imputed_values = 0
    for column in numeric_columns:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
        missing_count = int(frame[column].isna().sum())
        if missing_count:
            if column in {"unit_price_inr", "unit_cost_inr"}:
                product_median = frame.groupby("product_id")[column].transform("median")
                frame[column] = frame[column].fillna(product_median).fillna(frame[column].median())
            elif column == "customer_age":
                frame[column] = frame[column].fillna(frame[column].median())
            elif column == "quantity":
                frame[column] = frame[column].fillna(1)
            else:
                frame[column] = frame[column].fillna(0)
            imputed_values += missing_count

    frame["customer_age"] = frame["customer_age"].clip(18, 100).round().astype("int64")
    frame["quantity"] = frame["quantity"].clip(lower=1).round().astype("int64")
    frame["discount_pct"] = frame["discount_pct"].clip(0, 100)
    frame["unit_price_inr"] = frame["unit_price_inr"].clip(lower=0).round(2)
    frame["unit_cost_inr"] = frame["unit_cost_inr"].clip(lower=0).round(2)

    for column in ["customer_name", "gender", "city", "state", "region", "product_name",
                   "category", "payment_method", "sales_channel"]:
        frame[column] = frame[column].fillna("Unknown")
    frame["email"] = frame["email"].fillna("")
    frame["postal_code"] = frame["postal_code"].fillna("")
    frame["order_status"] = frame["order_status"].fillna("Unknown")
    invalid_statuses = sorted(set(frame["order_status"].dropna()) - VALID_STATUSES)
    if invalid_statuses:
        raise ValueError(f"Unsupported order status values: {', '.join(invalid_statuses)}")

    frame["gross_revenue_inr"] = (frame["unit_price_inr"] * frame["quantity"]).round(2)
    delivered = frame["order_status"].eq("Delivered")
    frame["net_revenue_inr"] = np.where(
        delivered,
        frame["gross_revenue_inr"] * (1 - frame["discount_pct"] / 100),
        0,
    ).round(2)
    frame["net_profit_inr"] = np.where(
        delivered,
        frame["net_revenue_inr"] - frame["unit_cost_inr"] * frame["quantity"],
        0,
    ).round(2)

    delivered_orders = frame.loc[delivered]
    snapshot_date = frame["order_date"].max().normalize() + pd.Timedelta(days=1)
    rfm = delivered_orders.groupby("customer_id").agg(
        last_order_date=("order_date", "max"),
        frequency_orders=("order_id", "nunique"),
        monetary_value_inr=("net_revenue_inr", "sum"),
    )
    rfm["recency_days"] = (snapshot_date - rfm["last_order_date"].dt.normalize()).dt.days
    rfm["recency_score"] = (
        np.ceil(rfm["recency_days"].rank(method="first", ascending=False, pct=True) * 5)
        .clip(1, 5).astype("int64")
    )
    for source_column, score_column in [
        ("frequency_orders", "frequency_score"),
        ("monetary_value_inr", "monetary_score"),
    ]:
        rfm[score_column] = (
            np.ceil(rfm[source_column].rank(method="first", pct=True) * 5)
            .clip(1, 5).astype("int64")
        )
    rfm["rfm_score"] = rfm[["recency_score", "frequency_score", "monetary_score"]].sum(axis=1)
    rfm["customer_segment"] = np.select(
        [
            rfm["rfm_score"] >= 13,
            rfm["rfm_score"] >= 10,
            rfm["rfm_score"] >= 8,
            rfm["rfm_score"] >= 6,
        ],
        ["Champions", "Loyal Customers", "Potential Loyalists", "At-Risk"],
        default="Hibernating",
    )
    rfm["monetary_value_inr"] = rfm["monetary_value_inr"].round(2)

    frame = frame.merge(
        rfm[[
            "recency_days", "frequency_orders", "monetary_value_inr",
            "recency_score", "frequency_score", "monetary_score", "rfm_score",
            "customer_segment",
        ]],
        how="left",
        left_on="customer_id",
        right_index=True,
        validate="many_to_one",
    )
    no_purchase = frame["frequency_orders"].isna()
    frame.loc[no_purchase, ["recency_days", "frequency_orders", "monetary_value_inr"]] = [
        pd.NA, 0, 0,
    ]
    for column in ["recency_score", "frequency_score", "monetary_score", "rfm_score"]:
        frame[column] = frame[column].fillna(1).astype("int64")
    frame["frequency_orders"] = frame["frequency_orders"].astype("int64")
    frame["monetary_value_inr"] = frame["monetary_value_inr"].fillna(0).round(2)
    frame["customer_segment"] = frame["customer_segment"].fillna("Hibernating")
    frame["order_date"] = frame["order_date"].dt.strftime("%Y-%m-%d")

    quality = {
        "input_rows": initial_rows,
        "duplicate_orders_removed": duplicate_rows,
        "rows_missing_required_fields_removed": dropped_required,
        "numeric_values_imputed": imputed_values,
        "output_rows": len(frame),
    }
    return frame.reset_index(drop=True), quality


def build_dimensions(orders: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    regions = orders[["city", "state", "region"]].drop_duplicates().sort_values(
        ["region", "state", "city"]
    ).reset_index(drop=True)
    regions.insert(0, "region_id", [f"REG{i:04d}" for i in range(1, len(regions) + 1)])

    customers = orders[
        ["customer_id", "customer_name", "email", "customer_age", "gender", "postal_code",
         "city", "state", "region", "recency_days", "frequency_orders",
         "monetary_value_inr", "recency_score", "frequency_score", "monetary_score",
         "rfm_score", "customer_segment"]
    ].drop_duplicates("customer_id").copy()
    customers = customers.merge(regions, on=["city", "state", "region"], validate="many_to_one")
    customers = customers.drop(columns=["city", "state", "region"])

    products = orders[
        ["product_id", "product_name", "category", "unit_price_inr", "unit_cost_inr"]
    ].drop_duplicates("product_id").sort_values("product_id").reset_index(drop=True)
    products["product_margin_pct"] = np.where(
        products["unit_price_inr"].gt(0),
        ((products["unit_price_inr"] - products["unit_cost_inr"])
         / products["unit_price_inr"] * 100).round(2),
        0,
    )

    dates = pd.date_range(orders["order_date"].min(), orders["order_date"].max(), freq="D")
    date_dimension = pd.DataFrame({
        "date_key": dates.strftime("%Y%m%d").astype("int64"),
        "date": dates.strftime("%Y-%m-%d"),
        "year": dates.year,
        "quarter": dates.quarter,
        "month": dates.month,
        "month_name": dates.strftime("%B"),
        "day": dates.day,
        "day_of_week": dates.day_name(),
    })
    rfm = orders[
        ["customer_id", "recency_days", "frequency_orders", "monetary_value_inr",
         "recency_score", "frequency_score", "monetary_score", "rfm_score",
         "customer_segment"]
    ].drop_duplicates("customer_id").reset_index(drop=True)
    return {
        "dim_region": regions,
        "dim_customer": customers,
        "dim_product": products,
        "dim_date": date_dimension,
        "customer_rfm": rfm,
    }, regions


def build_fact(orders: pd.DataFrame, regions: pd.DataFrame) -> pd.DataFrame:
    fact = orders.merge(
        regions, on=["city", "state", "region"], how="left", validate="many_to_one"
    )
    fact["date_key"] = pd.to_datetime(fact["order_date"]).dt.strftime("%Y%m%d").astype("int64")
    columns = [
        "order_id", "date_key", "customer_id", "product_id", "region_id", "quantity",
        "unit_price_inr", "discount_pct", "gross_revenue_inr", "net_revenue_inr",
        "unit_cost_inr", "net_profit_inr", "order_status", "payment_method", "sales_channel",
    ]
    return fact[columns].copy()


def validate_outputs(
    orders: pd.DataFrame, dimensions: dict[str, pd.DataFrame], fact: pd.DataFrame
) -> None:
    if orders["order_id"].duplicated().any():
        raise ValueError("Data quality check failed: duplicate order IDs remain.")
    if set(orders["category"].unique()) != EXPECTED_CATEGORIES:
        raise ValueError("Data quality check failed: expected exactly five product categories.")
    customer_ids = set(dimensions["dim_customer"]["customer_id"])
    product_ids = set(dimensions["dim_product"]["product_id"])
    region_ids = set(dimensions["dim_region"]["region_id"])
    date_keys = set(dimensions["dim_date"]["date_key"])
    if not set(fact["customer_id"]).issubset(customer_ids):
        raise ValueError("Data quality check failed: orphan customer key in fact table.")
    if not set(fact["product_id"]).issubset(product_ids):
        raise ValueError("Data quality check failed: orphan product key in fact table.")
    if not set(fact["region_id"]).issubset(region_ids):
        raise ValueError("Data quality check failed: orphan region key in fact table.")
    if not set(fact["date_key"]).issubset(date_keys):
        raise ValueError("Data quality check failed: orphan date key in fact table.")
    expected_revenue = np.where(
        orders["order_status"].eq("Delivered"),
        orders["gross_revenue_inr"] * (1 - orders["discount_pct"] / 100),
        0,
    )
    if not np.allclose(orders["net_revenue_inr"], expected_revenue, atol=0.011):
        raise ValueError("Data quality check failed: net revenue reconciliation failed.")


def run_pipeline(input_path: Path = DEFAULT_INPUT) -> dict[str, object]:
    source = _read_orders(input_path)
    orders, quality = clean_orders(source)
    dimensions, regions = build_dimensions(orders)
    fact = build_fact(orders, regions)
    validate_outputs(orders, dimensions, fact)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    orders.to_csv(OUTPUT_DIR / "orders_clean.csv", index=False, encoding="utf-8-sig")
    fact.to_csv(OUTPUT_DIR / "fact_orders.csv", index=False, encoding="utf-8-sig")
    for name, table in dimensions.items():
        table.to_csv(OUTPUT_DIR / f"{name}.csv", index=False, encoding="utf-8-sig")

    schema_path = ROOT / "sql" / "schema.sql"
    with sqlite3.connect(DATABASE) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(schema_path.read_text(encoding="utf-8"))
        for name, table in dimensions.items():
            table.to_sql(name, connection, if_exists="append", index=False)
        fact.to_sql("fact_orders", connection, if_exists="append", index=False)
        connection.executescript((ROOT / "sql" / "analytics.sql").read_text(encoding="utf-8"))

    report: dict[str, object] = {
        **quality,
        "unique_customers": int(dimensions["dim_customer"]["customer_id"].nunique()),
        "unique_products": int(dimensions["dim_product"]["product_id"].nunique()),
        "product_categories": sorted(orders["category"].unique().tolist()),
        "delivered_net_revenue_inr": round(float(orders["net_revenue_inr"].sum()), 2),
        "net_profit_inr": round(float(orders["net_profit_inr"].sum()), 2),
        "customer_segments": {
            str(key): int(value)
            for key, value in dimensions["customer_rfm"]["customer_segment"]
            .value_counts().sort_index().items()
        },
        "database": str(DATABASE.relative_to(ROOT)),
    }
    (OUTPUT_DIR / "data_quality_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Raw orders CSV path")
    args = parser.parse_args()
    result = run_pipeline(args.input)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
