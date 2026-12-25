from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "raw"
CLEAN_ORDERS = ROOT / "data" / "clean" / "orders_clean.parquet"
REPORT_FILE = ROOT / "reports" / "economics.md"


CITY_QUERY = """
SELECT
    city,
    count(*) AS orders,
    round(avg(gmv), 2) AS gmv_per_order,
    round(avg(discount), 2) AS discount_per_order,
    round(avg(net_revenue), 2) AS net_revenue_per_order,
    round(avg(rider_cost), 2) AS rider_cost_per_order,
    round(avg(packaging), 2) AS packaging_per_order,
    round(avg(night_store_cost), 2) AS night_store_cost_per_order,
    round(avg(contribution_margin), 2) AS contribution_margin_per_order
FROM order_economics
GROUP BY city
ORDER BY city
"""

CITY_HOUR_QUERY = """
SELECT
    city,
    hour_band,
    count(*) AS orders,
    round(avg(gmv), 2) AS gmv_per_order,
    round(avg(discount), 2) AS discount_per_order,
    round(avg(net_revenue), 2) AS net_revenue_per_order,
    round(avg(rider_cost), 2) AS rider_cost_per_order,
    round(avg(packaging), 2) AS packaging_per_order,
    round(avg(night_store_cost), 2) AS night_store_cost_per_order,
    round(avg(contribution_margin), 2) AS contribution_margin_per_order
FROM order_economics
GROUP BY city, hour_band
ORDER BY city, min(order_hour)
"""

HOUR_BAND_QUERY = """
SELECT
    hour_band,
    count(*) AS orders,
    round(avg(gmv), 2) AS gmv_per_order,
    round(avg(discount), 2) AS discount_per_order,
    round(avg(net_revenue), 2) AS net_revenue_per_order,
    round(avg(rider_cost), 2) AS rider_cost_per_order,
    round(avg(packaging), 2) AS packaging_per_order,
    round(avg(night_store_cost), 2) AS night_store_cost_per_order,
    round(avg(contribution_margin), 2) AS contribution_margin_per_order
FROM order_economics
GROUP BY hour_band
ORDER BY min(order_hour)
"""

BREAK_EVEN_QUERY = """
WITH total_night_store_cost AS (
    SELECT
        cost_sheet.night_store_cost_per_store_per_night_inr
            * (SELECT count(*) FROM stores WHERE night_enabled)
            * 56 AS amount
    FROM cost_sheet
),
night_margin_before_store_cost AS (
    SELECT
        avg(net_revenue - rider_cost - packaging) AS amount,
        count(*) AS actual_night_orders
    FROM order_economics
    WHERE order_hour < 4
)
SELECT
    round(total_night_store_cost.amount, 2) AS total_night_store_cost,
    round(night_margin_before_store_cost.amount, 2)
        AS night_margin_before_store_cost_per_order,
    round(
        total_night_store_cost.amount
            / nullif(night_margin_before_store_cost.amount, 0),
        2
    ) AS break_even_night_orders,
    night_margin_before_store_cost.actual_night_orders,
    round(
        night_margin_before_store_cost.actual_night_orders
            - total_night_store_cost.amount
                / nullif(night_margin_before_store_cost.amount, 0),
        2
    ) AS actual_minus_break_even_orders
FROM total_night_store_cost
CROSS JOIN night_margin_before_store_cost
"""


def format_value(value: object) -> str:
    if isinstance(value, float):
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def markdown_table(headers: list[str], rows: list[tuple]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append(
            "| " + " | ".join(format_value(value) for value in row) + " |"
        )
    return "\n".join(lines)


def main() -> None:
    connection = duckdb.connect()
    try:
        connection.execute(
            "CREATE TEMP TABLE clean_orders AS SELECT * FROM read_parquet(?)",
            [str(CLEAN_ORDERS)],
        )
        connection.execute(
            "CREATE TEMP TABLE stores AS SELECT * FROM read_csv_auto(?)",
            [str(DATA / "stores.csv")],
        )
        connection.execute(
            "CREATE TEMP TABLE rider_costs AS SELECT * FROM read_csv_auto(?)",
            [str(DATA / "cost_rider_by_hour.csv")],
        )
        connection.execute(
            "CREATE TEMP TABLE cost_sheet AS SELECT * FROM read_json_auto(?)",
            [str(DATA / "cost_sheet.json")],
        )

        connection.execute(
            """
            CREATE TEMP TABLE order_economics AS
            WITH launch_orders AS (
                SELECT
                    orders.*,
                    cast(extract(hour FROM orders.created_at_ist) AS INTEGER)
                        AS order_hour,
                    CASE
                        WHEN extract(hour FROM orders.created_at_ist) < 4
                            THEN '00-04'
                        WHEN extract(hour FROM orders.created_at_ist) < 12
                            THEN '04-12'
                        WHEN extract(hour FROM orders.created_at_ist) < 17
                            THEN '12-17'
                        WHEN extract(hour FROM orders.created_at_ist) < 22
                            THEN '17-22'
                        ELSE '22-24'
                    END AS hour_band,
                    rider_costs.rider_cost_per_order AS rider_cost
                FROM clean_orders AS orders
                JOIN rider_costs
                  ON rider_costs.hour = extract(hour FROM orders.created_at_ist)
                WHERE orders.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
            ),
            night_orders_per_city AS (
                SELECT city, count(*) AS night_order_count
                FROM launch_orders
                WHERE order_hour < 4
                GROUP BY city
            ),
            night_enabled_stores_per_city AS (
                SELECT
                    city,
                    count(*) FILTER (WHERE night_enabled) AS store_count
                FROM stores
                GROUP BY city
            ),
            night_store_cost_per_city AS (
                SELECT
                    night_orders_per_city.city,
                    cost_sheet.night_store_cost_per_store_per_night_inr
                        * night_enabled_stores_per_city.store_count
                        * 56
                        / nullif(night_orders_per_city.night_order_count, 0)
                        AS amount
                FROM night_orders_per_city
                JOIN night_enabled_stores_per_city USING (city)
                CROSS JOIN cost_sheet
            )
            SELECT
                launch_orders.city,
                launch_orders.hour_band,
                launch_orders.order_hour,
                launch_orders.gmv,
                launch_orders.discount,
                cost_sheet.gross_margin_on_goods
                    * (launch_orders.gmv - launch_orders.discount)
                    + launch_orders.delivery_fee AS net_revenue,
                launch_orders.rider_cost,
                cost_sheet.packaging_cost_per_order AS packaging,
                CASE WHEN launch_orders.order_hour < 4
                     THEN coalesce(night_store_cost_per_city.amount, 0)
                     ELSE 0 END AS night_store_cost,
                cost_sheet.gross_margin_on_goods
                    * (launch_orders.gmv - launch_orders.discount)
                    + launch_orders.delivery_fee
                    - launch_orders.rider_cost
                    - cost_sheet.packaging_cost_per_order
                    - CASE WHEN launch_orders.order_hour < 4
                           THEN coalesce(night_store_cost_per_city.amount, 0)
                           ELSE 0 END AS contribution_margin
            FROM launch_orders
            CROSS JOIN cost_sheet
            LEFT JOIN night_store_cost_per_city
              ON night_store_cost_per_city.city = launch_orders.city
            """
        )

        metric_headers = [
            "Orders",
            "GMV / order",
            "Discount / order",
            "Net revenue / order",
            "Rider cost / order",
            "Packaging / order",
            "Night store cost / order",
            "Contribution margin / order",
        ]
        city_rows = connection.execute(CITY_QUERY).fetchall()
        city_hour_rows = connection.execute(CITY_HOUR_QUERY).fetchall()
        hour_band_rows = connection.execute(HOUR_BAND_QUERY).fetchall()
        break_even_rows = connection.execute(BREAK_EVEN_QUERY).fetchall()

        city_table = markdown_table(["City", *metric_headers], city_rows)
        city_hour_table = markdown_table(
            ["City", "Hour band", *metric_headers], city_hour_rows
        )
        hour_band_table = markdown_table(["Hour band", *metric_headers], hour_band_rows)
        break_even_table = markdown_table(
            [
                "Total night store cost",
                "Night margin before store cost / order",
                "Break-even night orders",
                "Actual night orders",
                "Actual minus break-even orders",
            ],
            break_even_rows,
        )

        report = "\n".join(
            [
                "# Unit economics since launch",
                "",
                "Per-order values are averages. Net revenue is "
                "`0.22 * (gmv - discount) + delivery_fee`; refunds are not "
                "deducted. Night store cost is allocated per city's night "
                "orders across 56 nights and applies only to 00-04 orders.",
                "",
                "## By city",
                "",
                city_table,
                "",
                "## By hour band",
                "",
                hour_band_table,
                "",
                "## By city and hour band",
                "",
                city_hour_table,
                "",
                "## Night break-even",
                "",
                "Break-even night orders equal total night store cost divided "
                "by average night contribution margin before store cost.",
                "",
                break_even_table,
                "",
            ]
        )
        REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        REPORT_FILE.write_text(report, encoding="utf-8")

        print("By city")
        print(city_table)
        print("\nBy hour band")
        print(hour_band_table)
        print("\nBy city and hour band")
        print(city_hour_table)
        print("\nNight break-even")
        print(break_even_table)
        print(f"\nSaved tables to {REPORT_FILE}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
