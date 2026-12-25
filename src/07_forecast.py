from csv import DictWriter
from datetime import date, timedelta
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[1]
CLEAN_ORDERS = ROOT / "data" / "clean" / "orders_clean.parquet"
FORECAST_CSV = ROOT / "data" / "clean" / "night_orders_forecast.csv"
REPORT_FILE = ROOT / "reports" / "forecast.md"
LAUNCH_DATE = date(2026, 9, 28)
BACKTEST_TRAIN_WEEKS = range(3, 7)
BACKTEST_PREDICT_WEEKS = (7, 8)
FORECAST_HORIZON = 4


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def format_count(value: float) -> str:
    return f"{value:,.2f}"


def main() -> None:
    connection = duckdb.connect()
    try:
        connection.execute(
            "CREATE TEMP TABLE clean_orders AS SELECT * FROM read_parquet(?)",
            [str(CLEAN_ORDERS)],
        )
        max_week = connection.execute(
            """
            SELECT max(
                cast(floor(
                    date_diff(
                        'day',
                        DATE '2026-09-28',
                        created_at_ist::DATE
                    ) / 7
                ) AS INTEGER) + 1
            )
            FROM clean_orders
            WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
            """
        ).fetchone()[0]
        if max_week is None or max_week < max(BACKTEST_PREDICT_WEEKS):
            raise ValueError(
                "At least eight complete post-launch weeks are required for "
                "the specified backtest."
            )

        connection.execute(
            """
            CREATE TEMP TABLE city_week_orders AS
            WITH actual_orders AS (
                SELECT
                    city,
                    cast(floor(
                        date_diff(
                            'day',
                            DATE '2026-09-28',
                            created_at_ist::DATE
                        ) / 7
                    ) AS INTEGER) + 1 AS experiment_week,
                    count(*) AS night_orders
                FROM clean_orders
                WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
                  AND extract(hour FROM created_at_ist) < 4
                GROUP BY city, experiment_week
            ),
            city_weeks AS (
                SELECT cities.city, weeks.experiment_week
                FROM (
                    SELECT DISTINCT city
                    FROM clean_orders
                    WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
                ) AS cities
                CROSS JOIN range(1, ?) AS weeks(experiment_week)
            )
            SELECT
                city_weeks.city,
                city_weeks.experiment_week,
                coalesce(actual_orders.night_orders, 0) AS night_orders
            FROM city_weeks
            LEFT JOIN actual_orders
              ON actual_orders.city = city_weeks.city
             AND actual_orders.experiment_week = city_weeks.experiment_week
            ORDER BY city_weeks.city, city_weeks.experiment_week
            """,
            [int(max_week) + 1],
        )
        history = connection.execute(
            """
            SELECT city, experiment_week, night_orders
            FROM city_week_orders
            ORDER BY city, experiment_week
            """
        ).fetchall()
        cities = sorted({row[0] for row in history})
        orders_by_city_week = {
            (city, int(week)): int(orders)
            for city, week, orders in history
        }
        if not cities:
            raise ValueError("No post-launch city data was available for forecasting.")

        backtest_rows = []
        all_backtest_errors = []
        city_mape_rows = []
        for city in cities:
            train_mean = sum(
                orders_by_city_week[(city, week)]
                for week in BACKTEST_TRAIN_WEEKS
            ) / len(BACKTEST_TRAIN_WEEKS)
            city_errors = []
            for week in BACKTEST_PREDICT_WEEKS:
                actual = orders_by_city_week[(city, week)]
                if actual <= 0:
                    raise ValueError(
                        f"MAPE is undefined for {city}, post-launch week {week}: "
                        "actual night orders are zero."
                    )
                absolute_percentage_error = abs(train_mean - actual) / actual * 100
                city_errors.append(absolute_percentage_error)
                all_backtest_errors.append(absolute_percentage_error)
                backtest_rows.append(
                    [
                        city,
                        f"{week}",
                        f"{actual:,}",
                        format_count(train_mean),
                        f"{absolute_percentage_error:.2f}%",
                    ]
                )
            city_mape_rows.append(
                [city, f"{sum(city_errors) / len(city_errors):.2f}%"]
            )
        overall_mape = sum(all_backtest_errors) / len(all_backtest_errors)

        latest_weeks = range(int(max_week) - 3, int(max_week) + 1)
        forecast_rows = []
        forecast_report_rows = []
        for city in cities:
            average_orders = sum(
                orders_by_city_week[(city, week)] for week in latest_weeks
            ) / len(latest_weeks)
            for forecast_week in range(
                int(max_week) + 1,
                int(max_week) + FORECAST_HORIZON + 1,
            ):
                week_start = LAUNCH_DATE + timedelta(days=(forecast_week - 1) * 7)
                forecast_rows.append(
                    {
                        "city": city,
                        "forecast_week": forecast_week,
                        "week_start": week_start.isoformat(),
                        "forecast_night_orders": average_orders,
                    }
                )
                forecast_report_rows.append(
                    [
                        city,
                        f"{forecast_week}",
                        week_start.isoformat(),
                        format_count(average_orders),
                    ]
                )

        FORECAST_CSV.parent.mkdir(parents=True, exist_ok=True)
        REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with FORECAST_CSV.open("w", encoding="utf-8", newline="") as forecast_file:
            writer = DictWriter(
                forecast_file,
                fieldnames=[
                    "city",
                    "forecast_week",
                    "week_start",
                    "forecast_night_orders",
                ],
            )
            writer.writeheader()
            writer.writerows(forecast_rows)

        forecast_table = markdown_table(
            ["City", "Post-launch week", "Week starting", "Forecast night orders"],
            forecast_report_rows,
        )
        backtest_table = markdown_table(
            [
                "City",
                "Predicted week",
                "Actual night orders",
                "Prediction (weeks 3-6 average)",
                "Absolute percentage error",
            ],
            backtest_rows,
        )
        mape_table = markdown_table(["City", "MAPE for weeks 7-8"], city_mape_rows)
        report = "\n".join(
            [
                "# Night-order forecast by city",
                "",
                f"Each of the next {FORECAST_HORIZON} post-launch weeks is forecast "
                f"using the mean night-order count for that city over the latest "
                f"four observed post-launch weeks ({int(max_week) - 3}-"
                f"{int(max_week)}). Values are weekly averages, so they may be "
                "fractional.",
                "",
                forecast_table,
                "",
                "## Backtest",
                "",
                "The backtest uses the average from post-launch weeks 3-6 as the "
                "prediction for each city in weeks 7 and 8. The city-week table "
                "shows absolute percentage error; the summary averages those two "
                "errors to give MAPE by city.",
                "",
                backtest_table,
                "",
                mape_table,
                "",
                f"**Overall city-week MAPE:** {overall_mape:.2f}%.",
                "",
            ]
        )
        REPORT_FILE.write_text(report, encoding="utf-8")

        print("Four-week forecast")
        print(forecast_table)
        print("\nBacktest absolute percentage error by city-week")
        print(backtest_table)
        print("\nMAPE by city")
        print(mape_table)
        print(f"\nOverall city-week MAPE: {overall_mape:.2f}%")
        print(f"Saved report to {REPORT_FILE}")
        print(f"Saved forecast data to {FORECAST_CSV}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
