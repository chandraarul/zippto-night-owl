from csv import DictWriter
from pathlib import Path

import duckdb
import numpy as np
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
CLEAN_ORDERS = ROOT / "data" / "clean" / "orders_clean.parquet"
ASSIGNMENTS_CSV = ROOT / "data" / "raw" / "experiment_assignment.csv"
REPORT_FILE = ROOT / "reports" / "day_orders.md"
RESULT_CSV = ROOT / "data" / "clean" / "day_orders_result.csv"
LAUNCH_DATE = "2026-09-28 00:00:00"


USER_DAY_ORDERS_SQL = f"""
CREATE TEMP TABLE user_day_orders AS
WITH day_order_counts AS (
    SELECT
        customer_id,
        count(*) FILTER (
            WHERE created_at_ist < TIMESTAMP '{LAUNCH_DATE}'
              AND extract(hour FROM created_at_ist) >= 4
        ) AS pre_launch_day_orders,
        count(*) FILTER (
            WHERE created_at_ist >= TIMESTAMP '{LAUNCH_DATE}'
              AND created_at_ist < TIMESTAMP '{LAUNCH_DATE}' + INTERVAL '56 days'
              AND extract(hour FROM created_at_ist) >= 4
        ) AS since_launch_day_orders
    FROM clean_orders
    WHERE created_at_ist >= TIMESTAMP '{LAUNCH_DATE}' - INTERVAL '56 days'
      AND created_at_ist < TIMESTAMP '{LAUNCH_DATE}' + INTERVAL '56 days'
    GROUP BY customer_id
),
night_users AS (
    SELECT customer_id, count(*) AS night_orders_since_launch
    FROM clean_orders
    WHERE created_at_ist >= TIMESTAMP '{LAUNCH_DATE}'
      AND extract(hour FROM created_at_ist) < 4
    GROUP BY customer_id
)
SELECT
    assignments.customer_id,
    CASE
        WHEN coalesce(night_users.night_orders_since_launch, 0) > 0
            THEN 'Night users'
        ELSE 'Other users'
    END AS user_segment,
    coalesce(day_order_counts.pre_launch_day_orders, 0)
        AS pre_launch_day_orders,
    coalesce(day_order_counts.since_launch_day_orders, 0)
        AS since_launch_day_orders
FROM assignments
LEFT JOIN day_order_counts USING (customer_id)
LEFT JOIN night_users USING (customer_id)
"""


def format_number(value: float) -> str:
    return f"{value:,.3f}"


def format_delta(value: float) -> str:
    return f"{value:+,.3f}"


def format_p_value(value: float) -> str:
    return f"{value:.4g}"


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def main() -> None:
    connection = duckdb.connect()
    try:
        connection.execute(
            "CREATE TEMP TABLE clean_orders AS SELECT * FROM read_parquet(?)",
            [str(CLEAN_ORDERS)],
        )
        connection.execute(
            "CREATE TEMP TABLE assignments AS SELECT * FROM read_csv_auto(?)",
            [str(ASSIGNMENTS_CSV)],
        )

        assignment_count, unique_assignment_count = connection.execute(
            "SELECT count(*), count(DISTINCT customer_id) FROM assignments"
        ).fetchone()
        if assignment_count != unique_assignment_count:
            raise ValueError("Experiment assignments contain duplicate customer IDs.")

        connection.execute(USER_DAY_ORDERS_SQL)
        outcomes = connection.execute(
            """
            SELECT user_segment, pre_launch_day_orders, since_launch_day_orders
            FROM user_day_orders
            ORDER BY user_segment, customer_id
            """
        ).fetchall()
        if not outcomes:
            raise ValueError("No assigned users were available for the comparison.")

        segments = {
            "Night users": [],
            "Other users": [],
        }
        for segment, pre_orders, post_orders in outcomes:
            segments[segment].append(
                (float(pre_orders), float(post_orders), float(post_orders - pre_orders))
            )

        if any(len(values) < 2 for values in segments.values()):
            raise ValueError(
                "At least two assigned users are required in each night-user segment."
            )

        night_changes = np.asarray(
            [row[2] for row in segments["Night users"]],
            dtype=float,
        )
        other_changes = np.asarray(
            [row[2] for row in segments["Other users"]],
            dtype=float,
        )
        night_variance = float(np.var(night_changes, ddof=1))
        other_variance = float(np.var(other_changes, ddof=1))
        standard_error_squared = (
            night_variance / len(night_changes)
            + other_variance / len(other_changes)
        )
        if standard_error_squared <= 0:
            raise ValueError(
                "Welch inference is undefined because both user segments have "
                "zero variance in day-order changes."
            )

        night_term = night_variance / len(night_changes)
        other_term = other_variance / len(other_changes)
        degrees_of_freedom = standard_error_squared**2 / (
            night_term**2 / (len(night_changes) - 1)
            + other_term**2 / (len(other_changes) - 1)
        )
        difference_in_change = float(np.mean(night_changes) - np.mean(other_changes))
        standard_error = float(np.sqrt(standard_error_squared))
        critical_value = float(stats.t.ppf(0.975, degrees_of_freedom))
        ci_low = difference_in_change - critical_value * standard_error
        ci_high = difference_in_change + critical_value * standard_error
        test = stats.ttest_ind(night_changes, other_changes, equal_var=False)
        p_value = float(test.pvalue)

        segment_stats = {}
        for segment, values in segments.items():
            pre_values = np.asarray([row[0] for row in values], dtype=float)
            post_values = np.asarray([row[1] for row in values], dtype=float)
            segment_stats[segment] = {
                "users": len(values),
                "pre_mean": float(np.mean(pre_values)),
                "post_mean": float(np.mean(post_values)),
                "change": float(np.mean(post_values - pre_values)),
            }

        segment_rows = []
        for segment in ("Night users", "Other users"):
            row = segment_stats[segment]
            segment_rows.append(
                [
                    segment,
                    f"{row['users']:,}",
                    format_number(row["pre_mean"]),
                    format_number(row["post_mean"]),
                    format_delta(row["change"]),
                ]
            )
        segment_table = markdown_table(
            [
                "Assigned-user segment",
                "Users",
                "Pre-launch day orders / user",
                "Since-launch day orders / user",
                "Change",
            ],
            segment_rows,
        )
        difference_text = (
            f"{format_delta(difference_in_change)} day orders per assigned user "
            f"(95% CI [{format_delta(ci_low)}, {format_delta(ci_high)}]; "
            f"Welch p={format_p_value(p_value)})"
        )
        result = {
            "night_users": segment_stats["Night users"]["users"],
            "other_users": segment_stats["Other users"]["users"],
            "night_pre_mean": segment_stats["Night users"]["pre_mean"],
            "night_post_mean": segment_stats["Night users"]["post_mean"],
            "night_change": segment_stats["Night users"]["change"],
            "other_pre_mean": segment_stats["Other users"]["pre_mean"],
            "other_post_mean": segment_stats["Other users"]["post_mean"],
            "other_change": segment_stats["Other users"]["change"],
            "difference_in_change": difference_in_change,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "p_value": p_value,
        }

        REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        RESULT_CSV.parent.mkdir(parents=True, exist_ok=True)
        report = "\n".join(
            [
                "# Day orders before and since launch",
                "",
                "Each row represents an assigned user, including users with zero "
                "orders. A night user is an assigned user with at least one "
                "delivered order before 04:00 IST since 28 September 2026; other "
                "assigned users form the comparison segment.",
                "",
                "Day orders are measured in the 56 days before launch and the "
                "56 days starting at launch. The difference in change is the "
                "night-user segment's post-minus-pre change minus the same "
                "change for other users.",
                "",
                segment_table,
                "",
                f"**Difference in change:** {difference_text}.",
                "",
                "**Test:** Welch's two-sample t-test compares per-user day-order "
                "changes between the two observed segments; the confidence "
                "interval uses the Welch-Satterthwaite degrees of freedom.",
                "",
                "Night-user status is based on post-launch behaviour, not random "
                "assignment. This comparison is descriptive and does not establish "
                "that night ordering caused any change in day orders.",
                "",
            ]
        )
        REPORT_FILE.write_text(report, encoding="utf-8")
        with RESULT_CSV.open("w", encoding="utf-8", newline="") as result_file:
            writer = DictWriter(result_file, fieldnames=list(result))
            writer.writeheader()
            writer.writerow(result)

        print(segment_table)
        print(f"Difference in change: {difference_text}")
        print(f"Saved report to {REPORT_FILE}")
        print(f"Saved dashboard result data to {RESULT_CSV}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
