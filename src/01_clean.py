from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[1]
INPUT_CSV = ROOT / "data" / "raw" / "orders.csv"
OUTPUT_PARQUET = ROOT / "data" / "clean" / "orders_clean.parquet"


def row_count(connection: duckdb.DuckDBPyConnection, table_name: str) -> int:
    return connection.execute(
        f"SELECT COUNT(*) FROM {table_name}"
    ).fetchone()[0]


def print_step_counts(
    connection: duckdb.DuckDBPyConnection,
    step: int,
    step_name: str,
    before_table: str,
    after_table: str,
) -> None:
    print(f"Step {step} ({step_name}) before: {row_count(connection, before_table):,}")
    print(f"Step {step} ({step_name}) after:  {row_count(connection, after_table):,}")


def main() -> None:
    connection = duckdb.connect()
    try:
        # Keep created_at as text so timestamp parsing is explicit; infer the
        # types of the other CSV fields normally.
        connection.execute(
            """
            CREATE TEMP TABLE raw_orders AS
            SELECT *
            FROM read_csv_auto(?, types = {'created_at': 'VARCHAR'})
            """,
            [str(INPUT_CSV)],
        )

        raw_count = row_count(connection, "raw_orders")
        utc_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM raw_orders
            WHERE source_system = 'legacy_pos'
              AND ends_with(created_at, 'Z')
            """
        ).fetchone()[0]
        print(f"Raw rows: {raw_count:,}")
        print(f"UTC rows (legacy_pos timestamps ending in Z): {utc_count:,}")

        # SQL explanation: parse UTC-marked legacy timestamps and shift them
        # forward by 5 hours 30 minutes; parse all other timestamps as IST.
        connection.execute(
            """
            CREATE TEMP TABLE timestamps_normalized AS
            SELECT
                *,
                CASE
                    WHEN source_system = 'legacy_pos'
                         AND ends_with(created_at, 'Z')
                    THEN try_cast(replace(created_at, 'Z', '') AS TIMESTAMP)
                         + INTERVAL '5 hours 30 minutes'
                    ELSE try_cast(created_at AS TIMESTAMP)
                END AS created_at_ist
            FROM raw_orders
            """
        )
        print_step_counts(
            connection, 1, "normalize timestamps", "raw_orders",
            "timestamps_normalized"
        )

        # SQL explanation: normalize known city aliases, case, and whitespace.
        connection.execute(
            """
            CREATE TEMP TABLE cities_normalized AS
            SELECT * REPLACE (
                CASE lower(trim(city))
                    WHEN 'blr' THEN 'Bengaluru'
                    WHEN 'bangalore' THEN 'Bengaluru'
                    WHEN 'bengaluru' THEN 'Bengaluru'
                    WHEN 'bombay' THEN 'Mumbai'
                    WHEN 'mumbai' THEN 'Mumbai'
                    WHEN 'gurgaon' THEN 'Gurugram'
                    WHEN 'gurugram' THEN 'Gurugram'
                    WHEN 'hyd' THEN 'Hyderabad'
                    WHEN 'hyderabad' THEN 'Hyderabad'
                    ELSE city
                END AS city
            )
            FROM timestamps_normalized
            """
        )
        print_step_counts(
            connection, 2, "normalize city spellings", "timestamps_normalized",
            "cities_normalized"
        )

        # SQL explanation: rank each order/status group with app records first,
        # then keep only the highest-ranked row.
        connection.execute(
            """
            CREATE TEMP TABLE deduplicated_orders AS
            SELECT * EXCLUDE (duplicate_rank)
            FROM (
                SELECT
                    *,
                    row_number() OVER (
                        PARTITION BY order_id, status
                        ORDER BY CASE WHEN source_system = 'app' THEN 0 ELSE 1 END
                    ) AS duplicate_rank
                FROM cities_normalized
            )
            WHERE duplicate_rank = 1
            """
        )
        print_step_counts(
            connection, 3, "deduplicate order/status", "cities_normalized",
            "deduplicated_orders"
        )

        # SQL explanation: remove rows whose is_test field is true.
        connection.execute(
            """
            CREATE TEMP TABLE non_test_orders AS
            SELECT *
            FROM deduplicated_orders
            WHERE NOT is_test
            """
        )
        print_step_counts(
            connection, 4, "remove test rows", "deduplicated_orders",
            "non_test_orders"
        )

        # SQL explanation: sum the negative refund GMV by the original order
        # ID, then left-join those amounts onto delivered orders.
        connection.execute(
            """
            CREATE TEMP TABLE orders_clean AS
            WITH refund_totals AS (
                SELECT
                    regexp_replace(order_id, '-R$', '') AS order_id,
                    sum(gmv) AS refund_amount
                FROM non_test_orders
                WHERE status = 'REFUNDED'
                  AND ends_with(order_id, '-R')
                GROUP BY 1
            )
            SELECT
                delivered.*,
                coalesce(refund_totals.refund_amount, 0.0) AS refund_amount
            FROM non_test_orders AS delivered
            LEFT JOIN refund_totals USING (order_id)
            WHERE delivered.status = 'DELIVERED'
            """
        )
        print_step_counts(
            connection, 5, "join refunds to delivered orders", "non_test_orders",
            "orders_clean"
        )

        OUTPUT_PARQUET.parent.mkdir(parents=True, exist_ok=True)
        connection.execute(
            "COPY orders_clean TO ? (FORMAT PARQUET, COMPRESSION ZSTD)",
            [str(OUTPUT_PARQUET)],
        )
        print(f"Saved {row_count(connection, 'orders_clean'):,} rows to {OUTPUT_PARQUET}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
