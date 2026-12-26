from html import escape
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "raw"
CLEAN_ORDERS = ROOT / "data" / "clean" / "orders_clean.parquet"
ANSWERS_FILE = ROOT / "reports" / "answers.md"


QUERIES = [
    # Q1: Count the cleaned delivered orders.
    (
        "Q1. How many delivered orders are there after cleaning (all 16 weeks)?",
        """
        SELECT count(*) AS delivered_orders
        FROM clean_orders
        """,
    ),
    # Q2: Sum net GMV by city after launch, then rank cities from highest to lowest.
    (
        "Q2. What is the net GMV by city since launch? Rank the cities.",
        """
        SELECT
            city,
            round(sum(gmv + refund_amount), 2) AS net_gmv
        FROM clean_orders
        WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
        GROUP BY city
        ORDER BY net_gmv DESC
        """,
    ),
    # Q3: Divide launch-period night orders by all launch-period delivered orders.
    (
        "Q3. What share of orders since launch are night orders (%)?",
        """
        SELECT round(
            100.0 * count(*) FILTER (
                WHERE extract(hour FROM created_at_ist) < 4
            ) / count(*),
            2
        ) AS night_order_share_percent
        FROM clean_orders
        WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
        """,
    ),
    # Q4: Average the original GMV for launch-period night and day orders.
    (
        "Q4. What is the average order value (GMV) of night orders and of day orders since launch?",
        """
        SELECT
            CASE WHEN extract(hour FROM created_at_ist) < 4
                 THEN 'Night' ELSE 'Day' END AS period,
            round(avg(gmv), 2) AS average_gmv
        FROM clean_orders
        WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
        GROUP BY period
        ORDER BY period
        """,
    ),
    # Q5: Count orders delivered within their promised minutes in each period.
    (
        "Q5. What is the on-time % for night and day orders since launch?",
        """
        SELECT
            CASE WHEN extract(hour FROM created_at_ist) < 4
                 THEN 'Night' ELSE 'Day' END AS period,
            round(
                100.0 * count(*) FILTER (
                    WHERE delivered_minutes <= promised_minutes
                ) / count(*),
                2
            ) AS on_time_percent
        FROM clean_orders
        WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
        GROUP BY period
        ORDER BY period
        """,
    ),
    # Q6: Apply the cost-sheet net-revenue formula without refunds, and include
    # a separately labeled refund-adjusted comparison.
    (
        "Q6. What is the contribution margin per order for night and day orders since launch?",
        """
        WITH launch_orders AS (
            SELECT
                orders.*,
                rider_costs.rider_cost_per_order,
                extract(hour FROM orders.created_at_ist) AS order_hour
            FROM clean_orders AS orders
            JOIN rider_costs
              ON rider_costs.hour = extract(hour FROM orders.created_at_ist)
            WHERE orders.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
        ),
        night_store_cost_per_order AS (
            SELECT
                cost_sheet.night_store_cost_per_store_per_night_inr
                * (SELECT count(*) FROM stores WHERE night_enabled)
                * date_diff(
                    'day',
                    DATE '2026-09-28',
                    (SELECT max(created_at_ist::DATE) + 1 FROM clean_orders)
                )
                / nullif(
                    (SELECT count(*) FROM launch_orders WHERE order_hour < 4),
                    0
                ) AS amount
            FROM cost_sheet
        ),
        margins_by_order AS (
            SELECT
                CASE WHEN launch_orders.order_hour < 4
                     THEN 'Night' ELSE 'Day' END AS period,
                cost_sheet.gross_margin_on_goods
                    * (launch_orders.gmv - launch_orders.discount)
                    + launch_orders.delivery_fee
                    - launch_orders.rider_cost_per_order
                    - cost_sheet.packaging_cost_per_order
                    - CASE WHEN launch_orders.order_hour < 4
                           THEN night_store_cost_per_order.amount ELSE 0 END
                    AS contribution_margin,
                cost_sheet.gross_margin_on_goods
                    * (launch_orders.gmv + launch_orders.refund_amount
                       - launch_orders.discount)
                    + launch_orders.delivery_fee
                    - launch_orders.rider_cost_per_order
                    - cost_sheet.packaging_cost_per_order
                    - CASE WHEN launch_orders.order_hour < 4
                           THEN night_store_cost_per_order.amount ELSE 0 END
                    AS refund_adjusted_margin
            FROM launch_orders
            CROSS JOIN cost_sheet
            CROSS JOIN night_store_cost_per_order
        )
        SELECT
            period,
            round(avg(contribution_margin), 2)
                AS contribution_margin_per_order,
            round(avg(refund_adjusted_margin), 2)
                AS refund_adjusted_margin_per_order
        FROM margins_by_order
        GROUP BY period
        ORDER BY period
        """,
    ),
    # Q7: Allocate each city's night-enabled store costs across that city's
    # night orders and show the contribution margin for all cities.
    (
        "Q7. Which city has the most negative contribution margin per night order?",
        """
        WITH launch_night_orders AS (
            SELECT
                orders.*,
                rider_costs.rider_cost_per_order,
                extract(hour FROM orders.created_at_ist) AS order_hour
            FROM clean_orders AS orders
            JOIN rider_costs
              ON rider_costs.hour = extract(hour FROM orders.created_at_ist)
            WHERE orders.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
              AND extract(hour FROM orders.created_at_ist) < 4
        ),
        night_orders_per_city AS (
            SELECT
                city,
                count(*) AS night_order_count
            FROM launch_night_orders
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
            launch_night_orders.city,
            round(night_store_cost_per_city.amount, 2)
                AS night_store_cost_per_night_order,
            round(avg(
                cost_sheet.gross_margin_on_goods
                    * (launch_night_orders.gmv - launch_night_orders.discount)
                + launch_night_orders.delivery_fee
                - launch_night_orders.rider_cost_per_order
                - cost_sheet.packaging_cost_per_order
                - night_store_cost_per_city.amount
            ), 2) AS contribution_margin_per_night_order
        FROM launch_night_orders
        CROSS JOIN cost_sheet
        JOIN night_store_cost_per_city
          ON night_store_cost_per_city.city = launch_night_orders.city
        GROUP BY
            launch_night_orders.city,
            night_store_cost_per_city.amount
        ORDER BY contribution_margin_per_night_order
        """,
    ),
    # Q8: Divide repeat night customers by customers with at least one night order.
    (
        "Q8. What is the night repeat rate since launch?",
        """
        WITH night_orders_per_customer AS (
            SELECT customer_id, count(*) AS night_order_count
            FROM clean_orders
            WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
              AND extract(hour FROM created_at_ist) < 4
            GROUP BY customer_id
        )
        SELECT round(
            100.0 * count(*) FILTER (WHERE night_order_count >= 2) / count(*),
            2
        ) AS night_repeat_rate_percent
        FROM night_orders_per_customer
        """,
    ),
    # Q9: Compare the positive value refunded with gross GMV by order-time period.
    (
        "Q9. What is the refund rate (refunded GMV as % of GMV) for night and day orders since launch?",
        """
        SELECT
            CASE WHEN extract(hour FROM created_at_ist) < 4
                 THEN 'Night' ELSE 'Day' END AS period,
            round(100.0 * sum(-refund_amount) / nullif(sum(gmv), 0), 2)
                AS refund_rate_percent
        FROM clean_orders
        WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
        GROUP BY period
        ORDER BY period
        """,
    ),
    # Q10: Count excess raw rows within each order/status group.
    (
        "Q10. How many duplicate order rows did you remove?",
        """
        SELECT coalesce(sum(rows_in_group - 1), 0) AS duplicate_order_rows
        FROM (
            SELECT count(*) AS rows_in_group
            FROM raw_orders
            GROUP BY order_id, status
        )
        """,
    ),
    # Q11: Count raw legacy POS timestamp strings explicitly stamped with Z.
    (
        "Q11. How many raw rows have timestamps stamped in UTC?",
        """
        SELECT count(*) AS utc_stamped_raw_rows
        FROM raw_orders
        WHERE source_system = 'legacy_pos'
          AND ends_with(created_at, 'Z')
        """,
    ),
    # Q12: Keep every assigned user in the per-group average, including zero-order users.
    (
        "Q12. How many night orders per assigned user did the free-delivery and control groups place since launch, and what is the % lift?",
        """
        WITH night_orders_per_user AS (
            SELECT customer_id, count(*) AS night_order_count
            FROM clean_orders
            WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
              AND extract(hour FROM created_at_ist) < 4
            GROUP BY customer_id
        ),
        assigned_user_counts AS (
            SELECT
                assignments.experiment_group,
                assignments.customer_id,
                coalesce(night_orders_per_user.night_order_count, 0)
                    AS night_order_count
            FROM assignments
            LEFT JOIN night_orders_per_user
              ON night_orders_per_user.customer_id = assignments.customer_id
        ),
        group_rates AS (
            SELECT
                experiment_group,
                avg(night_order_count) AS night_orders_per_assigned_user
            FROM assigned_user_counts
            GROUP BY experiment_group
        )
        SELECT
            round(max(night_orders_per_assigned_user) FILTER (
                WHERE experiment_group = 'free_delivery'
            ), 3) AS free_delivery_orders_per_user,
            round(max(night_orders_per_assigned_user) FILTER (
                WHERE experiment_group = 'control'
            ), 3) AS control_orders_per_user,
            round(
                100.0 * (
                    max(night_orders_per_assigned_user) FILTER (
                        WHERE experiment_group = 'free_delivery'
                    ) / nullif(max(night_orders_per_assigned_user) FILTER (
                        WHERE experiment_group = 'control'
                    ), 0) - 1
                ),
                3
            ) AS lift_percent
        FROM group_rates
        """,
    ),
]


def format_value(value: object, decimal_places: int = 2) -> str:
    if isinstance(value, float):
        return f"{value:,.{decimal_places}f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def format_result(
    columns: list[str], rows: list[tuple], decimal_places: int = 2
) -> str:
    return "; ".join(
        ", ".join(
            f"{column}={format_value(value, decimal_places)}"
            for column, value in zip(columns, row)
        )
        for row in rows
    )


def main() -> None:
    connection = duckdb.connect()
    try:
        connection.execute(
            "CREATE TEMP TABLE clean_orders AS SELECT * FROM read_parquet(?)",
            [str(CLEAN_ORDERS)],
        )
        connection.execute(
            """
            CREATE TEMP TABLE raw_orders AS
            SELECT *
            FROM read_csv_auto(?, types = {'created_at': 'VARCHAR'})
            """,
            [str(DATA / "orders.csv")],
        )
        connection.execute(
            "CREATE TEMP TABLE stores AS SELECT * FROM read_csv_auto(?)",
            [str(DATA / "stores.csv")],
        )
        connection.execute(
            """
            CREATE TEMP TABLE rider_costs AS
            SELECT * FROM read_csv_auto(?)
            """,
            [str(DATA / "cost_rider_by_hour.csv")],
        )
        connection.execute(
            """
            CREATE TEMP TABLE cost_sheet AS
            SELECT * FROM read_json_auto(?)
            """,
            [str(DATA / "cost_sheet.json")],
        )
        connection.execute(
            """
            CREATE TEMP TABLE assignments AS
            SELECT * FROM read_csv_auto(?)
            """,
            [str(DATA / "experiment_assignment.csv")],
        )

        report_rows = []
        for question, query in QUERIES:
            cursor = connection.execute(query)
            columns = [description[0] for description in cursor.description]
            rows = cursor.fetchall()
            if question.startswith("Q6."):
                answer = format_result(
                    ["period", "contribution_margin_per_order"],
                    [(row[0], row[1]) for row in rows],
                )
                refund_adjusted_note = format_result(
                    ["period", "refund_adjusted_margin_per_order"],
                    [(row[0], row[2]) for row in rows],
                )
                answer_cell = (
                    f"{escape(answer, quote=False)}"
                    "<br><em>Refund-adjusted margin note: "
                    f"{escape(refund_adjusted_note, quote=False)}</em>"
                )
            else:
                answer = format_result(
                    columns,
                    rows,
                    decimal_places=3 if question.startswith("Q12.") else 2,
                )
                answer_cell = escape(answer, quote=False)
            print(f"{question.split('.', 1)[0]}: {answer}")
            if question.startswith("Q6."):
                print(f"Q6 refund-adjusted margin note: {refund_adjusted_note}")

            query_cell = escape(" ".join(query.split()), quote=False)
            query_cell = query_cell.replace("|", "&#124;")
            query_cell = query_cell.replace("*", "&#42;")
            report_rows.append(
                f"| {question} | {answer_cell} | <code>{query_cell}</code> |"
            )

        ANSWERS_FILE.parent.mkdir(parents=True, exist_ok=True)
        report = [
            "# Answers",
            "",
            "| Question | Answer | Query |",
            "| --- | --- | --- |",
            *report_rows,
            "",
        ]
        ANSWERS_FILE.write_text("\n".join(report), encoding="utf-8")
        print(f"Saved answers to {ANSWERS_FILE}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
