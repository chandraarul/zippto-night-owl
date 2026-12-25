from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "raw"
CLEAN_ORDERS = ROOT / "data" / "clean" / "orders_clean.parquet"
OUTPUT_PARQUET = ROOT / "data" / "clean" / "dashboard.parquet"
REQUIRED_COLUMNS = {
    "city",
    "store_id",
    "week",
    "hour",
    "hour_band",
    "experiment_group",
    "customer_id",
    "gmv",
    "discount",
    "delivery_fee",
    "net_revenue",
    "rider_cost",
    "packaging",
    "night_store_cost",
    "margin",
    "on_time",
    "assigned_user_count",
    "order_date",
    "night_enabled",
    "night_enabled_store_count",
}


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
            "CREATE TEMP TABLE assignments AS SELECT * FROM read_csv_auto(?)",
            [str(DATA / "experiment_assignment.csv")],
        )
        connection.execute(
            "CREATE TEMP TABLE cost_sheet AS SELECT * FROM read_json_auto(?)",
            [str(DATA / "cost_sheet.json")],
        )

        assignment_count, unique_assignment_count = connection.execute(
            "SELECT count(*), count(DISTINCT customer_id) FROM assignments"
        ).fetchone()
        if assignment_count != unique_assignment_count:
            raise ValueError("Experiment assignments contain duplicate customer IDs.")

        connection.execute(
            """
            CREATE TEMP TABLE assigned_user_counts AS
            SELECT experiment_group, count(DISTINCT customer_id) AS user_count
            FROM assignments
            GROUP BY experiment_group
            """
        )
        connection.execute(
            """
            CREATE TEMP TABLE city_night_store_counts AS
            SELECT city, count(*) AS night_enabled_store_count
            FROM stores
            WHERE night_enabled
            GROUP BY city
            """
        )
        connection.execute(
            """
            CREATE TEMP TABLE order_base AS
            SELECT
                orders.*,
                cast(extract(hour FROM orders.created_at_ist) AS INTEGER) AS hour,
                cast(floor(
                    date_diff(
                        'day',
                        DATE '2026-08-03',
                        orders.created_at_ist::DATE
                    ) / 7
                ) AS INTEGER) + 1 AS week,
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
                coalesce(assignments.experiment_group, 'Unassigned')
                    AS experiment_group,
                rider_costs.rider_cost_per_order AS rider_cost,
                cost_sheet.gross_margin_on_goods,
                cost_sheet.packaging_cost_per_order AS packaging,
                cost_sheet.night_store_cost_per_store_per_night_inr
                    AS night_store_cost_per_store_night
            FROM clean_orders AS orders
            LEFT JOIN assignments USING (customer_id)
            LEFT JOIN rider_costs
              ON rider_costs.hour = extract(hour FROM orders.created_at_ist)
            CROSS JOIN cost_sheet
            """
        )
        missing_stores = connection.execute(
            """
            SELECT count(*)
            FROM order_base
            LEFT JOIN stores USING (store_id)
            WHERE stores.store_id IS NULL
            """
        ).fetchone()[0]
        if missing_stores:
            raise ValueError(f"{missing_stores} orders have no matching store.")

        connection.execute(
            """
            CREATE TEMP TABLE store_night_order_counts AS
            SELECT
                store_id,
                created_at_ist::DATE AS night_date,
                count(*) AS order_count
            FROM order_base
            WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
              AND hour < 4
            GROUP BY store_id, night_date
            """
        )
        connection.execute(
            """
            CREATE TEMP TABLE dashboard_rows AS
            SELECT
                order_base.city,
                order_base.store_id,
                order_base.created_at_ist::DATE AS order_date,
                order_base.week,
                order_base.hour,
                order_base.hour_band,
                order_base.experiment_group,
                order_base.customer_id,
                order_base.gmv,
                order_base.discount,
                order_base.delivery_fee,
                order_base.gross_margin_on_goods
                    * (order_base.gmv - order_base.discount)
                    + order_base.delivery_fee AS net_revenue,
                order_base.rider_cost,
                order_base.packaging,
                CASE
                    WHEN order_base.created_at_ist
                             >= TIMESTAMP '2026-09-28 00:00:00'
                         AND order_base.hour < 4
                         AND stores.night_enabled
                    THEN order_base.night_store_cost_per_store_night
                         / store_night_order_counts.order_count
                    ELSE 0.0
                END AS night_store_cost,
                order_base.gross_margin_on_goods
                    * (order_base.gmv - order_base.discount)
                    + order_base.delivery_fee
                    - order_base.rider_cost
                    - order_base.packaging
                    - CASE
                        WHEN order_base.created_at_ist
                                 >= TIMESTAMP '2026-09-28 00:00:00'
                             AND order_base.hour < 4
                             AND stores.night_enabled
                        THEN order_base.night_store_cost_per_store_night
                             / store_night_order_counts.order_count
                        ELSE 0.0
                    END AS margin,
                coalesce(
                    order_base.delivered_minutes <= order_base.promised_minutes,
                    false
                ) AS on_time,
                assigned_user_counts.user_count AS assigned_user_count,
                stores.night_enabled,
                city_night_store_counts.night_enabled_store_count
            FROM order_base
            LEFT JOIN stores USING (store_id)
            LEFT JOIN city_night_store_counts
              ON city_night_store_counts.city = order_base.city
            LEFT JOIN store_night_order_counts
              ON store_night_order_counts.store_id = order_base.store_id
             AND store_night_order_counts.night_date =
                 order_base.created_at_ist::DATE
            LEFT JOIN assigned_user_counts
              ON assigned_user_counts.experiment_group =
                 order_base.experiment_group
            """
        )

        missing_costs = connection.execute(
            """
            SELECT count(*)
            FROM dashboard_rows
            WHERE rider_cost IS NULL
               OR packaging IS NULL
               OR night_store_cost IS NULL
               OR discount IS NULL
               OR delivery_fee IS NULL
               OR night_enabled IS NULL
               OR night_enabled_store_count IS NULL
            """
        ).fetchone()[0]
        if missing_costs:
            raise ValueError(
                f"{missing_costs} orders have missing cost or scenario inputs."
            )

        incorrect_store_nights = connection.execute(
            """
            SELECT count(*)
            FROM (
                SELECT store_id, order_date AS night_date,
                       sum(night_store_cost) AS allocated_cost
                FROM dashboard_rows
                WHERE night_store_cost > 0
                GROUP BY store_id, order_date
                HAVING abs(allocated_cost - 2300.0) > 0.01
            )
            """
        ).fetchone()[0]
        if incorrect_store_nights:
            raise ValueError(
                f"{incorrect_store_nights} store-night allocations do not total 2300."
            )

        connection.execute(
            """
            CREATE TEMP TABLE dashboard_output AS
            SELECT
                city,
                store_id,
                week,
                hour,
                hour_band,
                experiment_group,
                customer_id,
                gmv,
                discount,
                delivery_fee,
                net_revenue,
                rider_cost,
                packaging,
                night_store_cost,
                margin,
                on_time,
                assigned_user_count,
                order_date,
                night_enabled,
                night_enabled_store_count
            FROM dashboard_rows
            """
        )
        actual_columns = {
            row[0]
            for row in connection.execute(
                "DESCRIBE SELECT * FROM dashboard_output"
            ).fetchall()
        }
        missing_columns = REQUIRED_COLUMNS - actual_columns
        if missing_columns:
            raise ValueError(f"Dashboard data is missing columns: {missing_columns}")

        order_count = connection.execute(
            "SELECT count(*) FROM dashboard_output"
        ).fetchone()[0]
        expected_order_count = connection.execute(
            "SELECT count(*) FROM clean_orders"
        ).fetchone()[0]
        if order_count != expected_order_count:
            raise ValueError(
                f"Expected {expected_order_count} rows, got {order_count}."
            )

        OUTPUT_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        connection.execute(
            "COPY dashboard_output TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
            [str(OUTPUT_PARQUET)],
        )
        print(f"Saved {order_count:,} order rows to {OUTPUT_PARQUET}")
        print(
            "The assigned_user_count column retains each experiment group's "
            "full denominator, including users with no orders."
        )
    finally:
        connection.close()


if __name__ == "__main__":
    main()
