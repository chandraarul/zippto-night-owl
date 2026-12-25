from pathlib import Path

import duckdb
import matplotlib
import numpy as np
from scipy import stats

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "raw"
CLEAN_ORDERS = ROOT / "data" / "clean" / "orders_clean.parquet"
REPORT_FILE = ROOT / "reports" / "experiment.md"
CHART_FILE = ROOT / "reports" / "novelty.png"
GROUP_FREE = "free_delivery"
GROUP_CONTROL = "control"


ASSIGNED_USER_SUMMARY_SQL = """
CREATE TEMP TABLE assigned_user_outcomes AS
WITH order_economics AS (
    SELECT
        orders.customer_id,
        orders.gmv,
        cast(extract(hour FROM orders.created_at_ist) AS INTEGER) AS order_hour,
        cost_sheet.gross_margin_on_goods
            * (orders.gmv - orders.discount)
            + orders.delivery_fee
            - rider_costs.rider_cost_per_order
            - cost_sheet.packaging_cost_per_order AS margin_before_store_cost
    FROM clean_orders AS orders
    JOIN rider_costs
      ON rider_costs.hour = extract(hour FROM orders.created_at_ist)
    CROSS JOIN cost_sheet
    WHERE orders.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
),
post_launch_summary AS (
    SELECT
        customer_id,
        count(*) FILTER (WHERE order_hour < 4) AS night_order_count,
        avg(gmv) FILTER (WHERE order_hour < 4) AS night_aov,
        sum(margin_before_store_cost)
            FILTER (WHERE order_hour < 4) AS night_margin,
        sum(margin_before_store_cost) AS total_margin
    FROM order_economics
    GROUP BY customer_id
),
pre_launch_summary AS (
    SELECT customer_id, count(*) AS pre_launch_order_count
    FROM clean_orders
    WHERE created_at_ist < TIMESTAMP '2026-09-28 00:00:00'
    GROUP BY customer_id
)
SELECT
    assignments.customer_id,
    assignments.experiment_group,
    customers.city,
    coalesce(pre_launch_summary.pre_launch_order_count, 0)
        AS pre_launch_order_count,
    coalesce(post_launch_summary.night_order_count, 0) AS night_order_count,
    CASE WHEN coalesce(post_launch_summary.night_order_count, 0) > 0
         THEN 1 ELSE 0 END AS night_conversion,
    post_launch_summary.night_aov,
    coalesce(post_launch_summary.night_margin, 0) AS night_margin,
    coalesce(post_launch_summary.total_margin, 0) AS total_margin
FROM assignments
JOIN customers USING (customer_id)
LEFT JOIN pre_launch_summary USING (customer_id)
LEFT JOIN post_launch_summary USING (customer_id)
"""

WEEKLY_USER_ORDERS_SQL = """
CREATE TEMP TABLE weekly_user_orders AS
WITH week_counts AS (
    SELECT
        customer_id,
        cast(floor(
            date_diff('day', DATE '2026-09-28', created_at_ist::DATE) / 7
        ) AS INTEGER) + 1 AS experiment_week,
        count(*) AS night_order_count
    FROM clean_orders
    WHERE created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND created_at_ist < TIMESTAMP '2026-09-28 00:00:00' + INTERVAL '56 days'
      AND extract(hour FROM created_at_ist) < 4
    GROUP BY customer_id, experiment_week
)
SELECT
    assigned_user_outcomes.customer_id,
    assigned_user_outcomes.experiment_group,
    weeks.week AS experiment_week,
    coalesce(week_counts.night_order_count, 0) AS night_order_count
FROM assigned_user_outcomes
CROSS JOIN range(1, 9) AS weeks(week)
LEFT JOIN week_counts
  ON week_counts.customer_id = assigned_user_outcomes.customer_id
 AND week_counts.experiment_week = weeks.week
"""


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def format_number(value: float, digits: int = 3) -> str:
    return f"{value:,.{digits}f}"


def format_p_value(value: float) -> str:
    return f"{value:.4g}"


def welch_comparison(
    free_values: np.ndarray, control_values: np.ndarray
) -> tuple[float, float, float, float, float, float]:
    free_mean = float(np.mean(free_values))
    control_mean = float(np.mean(control_values))
    difference = free_mean - control_mean
    free_variance = float(np.var(free_values, ddof=1))
    control_variance = float(np.var(control_values, ddof=1))
    free_term = free_variance / len(free_values)
    control_term = control_variance / len(control_values)
    standard_error = float(np.sqrt(free_term + control_term))
    degrees_of_freedom = (free_term + control_term) ** 2 / (
        free_term**2 / (len(free_values) - 1)
        + control_term**2 / (len(control_values) - 1)
    )
    critical_value = float(stats.t.ppf(0.975, degrees_of_freedom))
    result = stats.ttest_ind(free_values, control_values, equal_var=False)
    return (
        free_mean,
        control_mean,
        difference,
        difference - critical_value * standard_error,
        difference + critical_value * standard_error,
        float(result.pvalue),
    )


def user_metric_table(
    outcomes: list[tuple],
    metric_name: str,
    value_index: int,
    scale: float = 1.0,
) -> tuple[list[str], str]:
    free_values = np.asarray(
        [
            float(row[value_index])
            for row in outcomes
            if row[1] == GROUP_FREE and row[value_index] is not None
        ],
        dtype=float,
    )
    control_values = np.asarray(
        [
            float(row[value_index])
            for row in outcomes
            if row[1] == GROUP_CONTROL and row[value_index] is not None
        ],
        dtype=float,
    )
    free_mean, control_mean, difference, low, high, p_value = welch_comparison(
        free_values, control_values
    )
    table_row = [
        metric_name,
        format_number(free_mean * scale),
        format_number(control_mean * scale),
        format_number(difference * scale),
        f"[{format_number(low * scale)}, {format_number(high * scale)}]",
        format_p_value(p_value),
    ]
    explanation = (
        f"- **{metric_name}:** Welch's t-test compares assigned-user values "
        "between groups without assuming equal variances."
    )
    return table_row, explanation


def weekly_lift(
    free_values: np.ndarray, control_values: np.ndarray
) -> tuple[float, float, float, float, float]:
    free_mean = float(np.mean(free_values))
    control_mean = float(np.mean(control_values))
    if free_mean <= 0 or control_mean <= 0:
        raise ValueError("Weekly lift CI requires positive means in both groups.")

    log_ratio = float(np.log(free_mean / control_mean))
    log_ratio_se = float(
        np.sqrt(
            np.var(free_values, ddof=1)
            / (len(free_values) * free_mean**2)
            + np.var(control_values, ddof=1)
            / (len(control_values) * control_mean**2)
        )
    )
    critical_value = float(stats.norm.ppf(0.975))
    lift = (np.exp(log_ratio) - 1) * 100
    low = (np.exp(log_ratio - critical_value * log_ratio_se) - 1) * 100
    high = (np.exp(log_ratio + critical_value * log_ratio_se) - 1) * 100
    return free_mean, control_mean, float(lift), float(low), float(high)


def main() -> None:
    connection = duckdb.connect()
    try:
        connection.execute(
            "CREATE TEMP TABLE clean_orders AS SELECT * FROM read_parquet(?)",
            [str(CLEAN_ORDERS)],
        )
        connection.execute(
            "CREATE TEMP TABLE assignments AS SELECT * FROM read_csv_auto(?)",
            [str(DATA / "experiment_assignment.csv")],
        )
        connection.execute(
            "CREATE TEMP TABLE customers AS SELECT * FROM read_csv_auto(?)",
            [str(DATA / "customers.csv")],
        )
        connection.execute(
            "CREATE TEMP TABLE rider_costs AS SELECT * FROM read_csv_auto(?)",
            [str(DATA / "cost_rider_by_hour.csv")],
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
        customer_count, unique_customer_count = connection.execute(
            "SELECT count(*), count(DISTINCT customer_id) FROM customers"
        ).fetchone()
        if customer_count != unique_customer_count:
            raise ValueError("Customer records contain duplicate customer IDs.")
        unmatched_customers = connection.execute(
            """
            SELECT count(*)
            FROM assignments
            LEFT JOIN customers USING (customer_id)
            WHERE customers.customer_id IS NULL
            """
        ).fetchone()[0]
        if unmatched_customers:
            raise ValueError(
                f"{unmatched_customers} assigned users have no customer city."
            )

        connection.execute(ASSIGNED_USER_SUMMARY_SQL)
        outcome_count = connection.execute(
            "SELECT count(*) FROM assigned_user_outcomes"
        ).fetchone()[0]
        if outcome_count != assignment_count:
            raise ValueError(
                f"Expected {assignment_count} assigned-user rows, got {outcome_count}."
            )
        connection.execute(WEEKLY_USER_ORDERS_SQL)

        outcomes = connection.execute(
            """
            SELECT
                customer_id,
                experiment_group,
                city,
                pre_launch_order_count,
                night_order_count,
                night_conversion,
                night_aov,
                night_margin,
                total_margin
            FROM assigned_user_outcomes
            """
        ).fetchall()
        groups = {row[1] for row in outcomes}
        if groups != {GROUP_FREE, GROUP_CONTROL}:
            raise ValueError(f"Unexpected experiment groups: {sorted(groups)}")

        group_counts = connection.execute(
            """
            SELECT experiment_group, count(*)
            FROM assigned_user_outcomes
            GROUP BY experiment_group
            ORDER BY experiment_group
            """
        ).fetchall()
        count_by_group = dict(group_counts)
        split_test = stats.chisquare(
            [count_by_group[GROUP_FREE], count_by_group[GROUP_CONTROL]],
            f_exp=[assignment_count / 2, assignment_count / 2],
        )
        group_split_rows = [
            [
                group,
                f"{count_by_group[group]:,}",
                format_number(100 * count_by_group[group] / assignment_count, 2),
            ]
            for group in (GROUP_FREE, GROUP_CONTROL)
        ]
        group_split_table = markdown_table(
            ["Group", "Assigned users", "Share (%)"], group_split_rows
        )
        group_split_result = (
            f"Chi-square={format_number(float(split_test.statistic), 3)}, "
            f"df=1, p={format_p_value(float(split_test.pvalue))}"
        )

        city_counts = connection.execute(
            """
            SELECT city, experiment_group, count(*)
            FROM assigned_user_outcomes
            GROUP BY city, experiment_group
            """
        ).fetchall()
        cities = sorted({row[0] for row in city_counts})
        city_count_map = {
            (city, group): count for city, group, count in city_counts
        }
        city_contingency = np.asarray(
            [
                [
                    city_count_map.get((city, GROUP_FREE), 0),
                    city_count_map.get((city, GROUP_CONTROL), 0),
                ]
                for city in cities
            ],
            dtype=int,
        )
        city_test = stats.chi2_contingency(city_contingency, correction=False)
        city_rows = [
            [
                city,
                f"{city_count_map.get((city, GROUP_FREE), 0):,}",
                f"{city_count_map.get((city, GROUP_CONTROL), 0):,}",
                f"{sum(city_count_map.get((city, group), 0) for group in (GROUP_FREE, GROUP_CONTROL)):,}",
            ]
            for city in cities
        ]
        city_table = markdown_table(
            ["Customer city", "Free delivery", "Control", "Total"],
            city_rows,
        )
        city_test_result = (
            f"Chi-square={format_number(float(city_test.statistic), 3)}, "
            f"df={int(city_test.dof)}, p={format_p_value(float(city_test.pvalue))}"
        )

        prelaunch_row, prelaunch_explanation = user_metric_table(
            outcomes,
            "Pre-launch delivered orders per assigned user",
            3,
        )
        prelaunch_table = markdown_table(
            [
                "Measure",
                "Free delivery mean",
                "Control mean",
                "Difference",
                "95% CI (difference)",
                "Welch p-value",
            ],
            [prelaunch_row],
        )

        metric_definitions = [
            ("Conversion (% with at least 1 night order)", 5, 100.0),
            ("Night orders per assigned user", 4, 1.0),
            ("Mean night GMV per user with night orders (INR)", 6, 1.0),
            ("Night margin per assigned user (INR)", 7, 1.0),
            ("Total margin per assigned user (INR)", 8, 1.0),
        ]
        outcome_rows = []
        outcome_explanations = []
        for metric_name, value_index, scale in metric_definitions:
            row, explanation = user_metric_table(
                outcomes, metric_name, value_index, scale
            )
            outcome_rows.append(row)
            outcome_explanations.append(explanation)
        outcome_table = markdown_table(
            [
                "Measure",
                "Free delivery mean",
                "Control mean",
                "Difference",
                "95% CI (difference)",
                "Welch p-value",
            ],
            outcome_rows,
        )

        weekly_rows = connection.execute(
            """
            SELECT experiment_week, experiment_group, night_order_count
            FROM weekly_user_orders
            ORDER BY experiment_week, experiment_group
            """
        ).fetchall()
        weekly_values: dict[tuple[int, str], list[int]] = {}
        for week, group, night_order_count in weekly_rows:
            weekly_values.setdefault((week, group), []).append(night_order_count)

        week_numbers = list(range(1, 9))
        free_means = []
        control_means = []
        lift_values = []
        lift_lows = []
        lift_highs = []
        weekly_table_rows = []
        for week in week_numbers:
            free_week = np.asarray(
                weekly_values[(week, GROUP_FREE)], dtype=float
            )
            control_week = np.asarray(
                weekly_values[(week, GROUP_CONTROL)], dtype=float
            )
            (
                free_mean,
                control_mean,
                lift,
                lift_low,
                lift_high,
            ) = weekly_lift(free_week, control_week)
            free_means.append(free_mean)
            control_means.append(control_mean)
            lift_values.append(lift)
            lift_lows.append(lift_low)
            lift_highs.append(lift_high)
            weekly_table_rows.append(
                [
                    str(week),
                    format_number(free_mean, 4),
                    format_number(control_mean, 4),
                    format_number(lift, 2),
                    f"[{format_number(lift_low, 2)}%, {format_number(lift_high, 2)}%]",
                ]
            )
        weekly_table = markdown_table(
            [
                "Experiment week",
                "Free delivery night orders / user",
                "Control night orders / user",
                "Lift (%)",
                "95% CI for lift",
            ],
            weekly_table_rows,
        )

        figure, axis = plt.subplots(figsize=(9, 5.5), constrained_layout=True)
        positions = np.asarray(week_numbers)
        axis.plot(
            positions,
            free_means,
            marker="o",
            linewidth=2,
            label="Free delivery",
            color="#2374AB",
        )
        axis.plot(
            positions,
            control_means,
            marker="o",
            linewidth=2,
            label="Control",
            color="#E07A2D",
        )
        axis.set_xlabel("Experiment week")
        axis.set_ylabel("Night orders per assigned user")
        axis.set_xticks(positions)
        axis.set_title("Weekly night orders per assigned user")
        axis.grid(axis="y", alpha=0.25)
        axis.legend(loc="upper left")

        lift_axis = axis.twinx()
        lift_errors = np.asarray(
            [
                np.asarray(lift_values) - np.asarray(lift_lows),
                np.asarray(lift_highs) - np.asarray(lift_values),
            ]
        )
        lift_axis.errorbar(
            positions,
            lift_values,
            yerr=lift_errors,
            marker="s",
            linestyle="--",
            capsize=3,
            label="Free-delivery lift (95% CI)",
            color="#5B8E3E",
        )
        lift_axis.set_ylabel("Free-delivery lift (%)")
        lift_axis.axhline(0, color="#5B8E3E", linewidth=0.8, alpha=0.5)
        lift_axis.legend(loc="upper right")

        REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(CHART_FILE, dpi=160)
        plt.close(figure)

        report_lines = [
            "# Experiment results since launch",
            "",
            "All group outcomes use one row per assigned user; zero-order users "
            "remain in conversion, frequency, margin, and weekly-order analyses. "
            "AOV includes only users with at least one night order. Margins use "
            "the cost-sheet net revenue and are before night store cost.",
            "",
            "## Balance checks",
            "",
            "### Group split",
            "",
            group_split_table,
            "",
            f"**Result:** {group_split_result}.",
            "",
            "**Test:** Chi-square goodness-of-fit checks the observed group "
            "counts against a 50/50 split.",
            "",
            "### Customer city",
            "",
            city_table,
            "",
            f"**Result:** {city_test_result}.",
            "",
            "**Test:** Chi-square independence checks whether customer-city "
            "distribution differs between experiment groups.",
            "",
            "### Pre-launch orders",
            "",
            prelaunch_table,
            "",
            prelaunch_explanation,
            "",
            "## Since-launch outcomes",
            "",
            outcome_table,
            "",
            "Conversion differences and confidence intervals are in percentage "
            "points; margin and GMV values are INR per user.",
            "",
            *outcome_explanations,
            "",
            "## Weekly night orders per user",
            "",
            weekly_table,
            "",
            "**Interval:** Weekly lift confidence intervals use a delta-method "
            "95% CI for the free-delivery/control ratio of mean orders per user.",
            "",
            "![Weekly night orders per assigned user](novelty.png)",
            "",
        ]
        report = "\n".join(report_lines)
        REPORT_FILE.write_text(report, encoding="utf-8")

        print("Group split")
        print(group_split_table)
        print(group_split_result)
        print("\nCustomer city balance")
        print(city_table)
        print(city_test_result)
        print("\nPre-launch orders per user")
        print(prelaunch_table)
        print("\nSince-launch outcomes")
        print(outcome_table)
        print("\nWeekly night orders per user")
        print(weekly_table)
        print(f"\nSaved tables to {REPORT_FILE}")
        print(f"Saved chart to {CHART_FILE}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
