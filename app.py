from pathlib import Path

import altair as alt
import duckdb
import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parent
DASHBOARD_DATA = ROOT / "data" / "clean" / "dashboard.parquet"
HOUR_BANDS = ["00-04", "04-12", "12-17", "17-22", "22-24"]
GROUP_FREE = "free_delivery"
GROUP_CONTROL = "control"
GROUP_COLORS = {
    GROUP_FREE: "#0F766E",
    GROUP_CONTROL: "#607775",
    "Unassigned": "#A9B6B4",
}
LOSS_COLOR = "#B42318"
INK_COLOR = "#18312F"
MUTED_COLOR = "#627571"


@st.cache_data(show_spinner="Loading dashboard data...")
def load_dashboard_data(path: str) -> pd.DataFrame:
    connection = duckdb.connect()
    try:
        return connection.execute(
            "SELECT * FROM read_parquet(?)",
            [path],
        ).fetchdf()
    finally:
        connection.close()


def indian_grouping(value: float, decimals: int = 2) -> str:
    negative = value < 0
    absolute_value = abs(value)
    formatted = f"{absolute_value:.{decimals}f}"
    whole, _, fractional = formatted.partition(".")
    if len(whole) > 3:
        grouped = whole[-3:]
        remaining = whole[:-3]
        pairs = []
        while remaining:
            pairs.insert(0, remaining[-2:])
            remaining = remaining[:-2]
        whole = ",".join([*pairs, grouped])
    sign = "-" if negative else ""
    if decimals == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{fractional}"


def format_count(value: int) -> str:
    return indian_grouping(float(value), decimals=0)


def format_rupees(value: float) -> str:
    sign = "-₹" if value < 0 else "₹"
    absolute_value = abs(value)
    if absolute_value >= 10_000_000:
        return f"{sign}{absolute_value / 10_000_000:.2f} Cr"
    if absolute_value >= 100_000:
        return f"{sign}{absolute_value / 100_000:.2f} lakh"
    return f"{sign}{indian_grouping(absolute_value)}"


def format_percent(value: float) -> str:
    return f"{value:.1f}%"


def metric_card(column, label: str, value: str, is_loss: bool = False) -> None:
    value_color = LOSS_COLOR if is_loss else INK_COLOR
    column.markdown(
        f"""
        <div class="metric-card">
          <div class="metric-label">{label}</div>
          <div class="metric-value" style="color: {value_color}">{value}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def apply_money_display(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    display_frame = frame.copy()
    for column in columns:
        if column in display_frame:
            display_frame[column] = display_frame[column].map(
                lambda value: format_rupees(float(value))
            )
    if "orders" in display_frame:
        display_frame["orders"] = display_frame["orders"].map(
            lambda value: format_count(int(value))
        )
    return display_frame


def make_line_chart(
    frame: pd.DataFrame,
    value_column: str,
    title: str,
    y_title: str,
    selected_groups: list[str],
) -> alt.Chart:
    colors = [GROUP_COLORS[group] for group in selected_groups]
    return (
        alt.Chart(frame)
        .mark_line(point=True, strokeWidth=2.5)
        .encode(
            x=alt.X("week:O", title="Week", sort="ascending"),
            y=alt.Y(
                f"{value_column}:Q",
                title=y_title,
                axis=alt.Axis(format=",.0f"),
            ),
            color=alt.Color(
                "experiment_group:N",
                title="Group",
                scale=alt.Scale(domain=selected_groups, range=colors),
            ),
            tooltip=[
                alt.Tooltip("week:O", title="Week"),
                alt.Tooltip("experiment_group:N", title="Group"),
                alt.Tooltip(f"{value_column}:Q", format=",.2f", title=y_title),
            ],
        )
        .properties(title=title, height=280)
    )


def make_margin_chart(
    frame: pd.DataFrame,
    x_column: str,
    x_title: str,
    title: str,
    sort_order: list[str] | None = None,
) -> alt.Chart:
    return (
        alt.Chart(frame)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X(
                f"{x_column}:N",
                title=x_title,
                sort=sort_order,
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y(
                "margin_per_order:Q",
                title="Margin per order (INR)",
                axis=alt.Axis(format=",.0f"),
            ),
            color=alt.condition(
                alt.datum.margin_per_order < 0,
                alt.value(LOSS_COLOR),
                alt.value("#0F766E"),
            ),
            tooltip=[
                alt.Tooltip(f"{x_column}:N", title=x_title),
                alt.Tooltip(
                    "margin_per_order:Q",
                    format=",.2f",
                    title="Margin per order (INR)",
                ),
                alt.Tooltip("orders:Q", format=",.0f", title="Orders"),
            ],
        )
        .properties(title=title, height=300)
    )


st.set_page_config(
    page_title="Zippto | Night Operations",
    page_icon=None,
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(
    """
    <style>
    .stApp {
        background: #FFFFFF;
        color: #18312F;
    }
    [data-testid="stSidebar"] {
        background: #F4F7F7;
        border-right: 1px solid #DCE5E3;
    }
    .block-container {
        max-width: 1440px;
        padding-top: 1.8rem;
        padding-bottom: 2rem;
    }
    .metric-card {
        min-height: 92px;
        padding: 14px 16px;
        border: 1px solid #DCE5E3;
        border-top: 3px solid #0F766E;
        border-radius: 6px;
        background: #FFFFFF;
    }
    .metric-label {
        color: #627571;
        font-size: 0.78rem;
        letter-spacing: 0.03em;
        text-transform: uppercase;
    }
    .metric-value {
        margin-top: 8px;
        font-size: 1.35rem;
        font-weight: 650;
        line-height: 1.25;
    }
    h1, h2, h3, p, label {
        color: #18312F;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Zippto | Night Operations")
st.caption(
    "Delivered-order performance across the 16-week dataset. "
    "All timestamps use IST."
)

if not DASHBOARD_DATA.exists():
    st.error("Dashboard data is missing. Run src/05_dashboard_data.py first.")
    st.stop()

dashboard = load_dashboard_data(str(DASHBOARD_DATA))
required_columns = {
    "city",
    "store_id",
    "week",
    "hour",
    "hour_band",
    "experiment_group",
    "customer_id",
    "gmv",
    "net_revenue",
    "rider_cost",
    "packaging",
    "night_store_cost",
    "margin",
    "on_time",
    "assigned_user_count",
}
missing_columns = required_columns - set(dashboard.columns)
if missing_columns:
    st.error(f"Dashboard data is missing columns: {', '.join(sorted(missing_columns))}")
    st.stop()

dashboard["week"] = dashboard["week"].astype(int)
dashboard["hour"] = dashboard["hour"].astype(int)

all_cities = sorted(dashboard["city"].dropna().unique().tolist())
all_weeks = sorted(dashboard["week"].dropna().unique().tolist())
all_groups = sorted(dashboard["experiment_group"].dropna().unique().tolist())
default_groups = [
    group for group in (GROUP_COLORS) if group in all_groups and group != "Unassigned"
]
default_weeks = [week for week in all_weeks if 9 <= week <= 16]
if not default_weeks:
    default_weeks = all_weeks

st.sidebar.title("Filters")
selected_cities = st.sidebar.multiselect(
    "City",
    options=all_cities,
    default=all_cities,
)
selected_hour_bands = st.sidebar.multiselect(
    "Hour band",
    options=HOUR_BANDS,
    default=HOUR_BANDS,
)
selected_weeks = st.sidebar.multiselect(
    "Week",
    options=all_weeks,
    default=default_weeks,
)
selected_groups = st.sidebar.multiselect(
    "Experiment group",
    options=all_groups,
    default=default_groups or all_groups,
)

filtered = dashboard.loc[
    dashboard["city"].isin(selected_cities)
    & dashboard["hour_band"].isin(selected_hour_bands)
    & dashboard["week"].isin(selected_weeks)
    & dashboard["experiment_group"].isin(selected_groups)
].copy()

tabs = st.tabs(["Overview", "Unit economics", "Experiment"])
overview_tab, economics_tab, experiment_tab = tabs

with overview_tab:
    st.subheader("Selected performance")
    if filtered.empty:
        st.info("No delivered orders match the selected filters.")
    else:
        order_count = len(filtered)
        total_gmv = float(filtered["gmv"].sum())
        average_order_value = total_gmv / order_count
        average_margin = float(filtered["margin"].mean())
        customer_order_counts = filtered.groupby("customer_id").size()
        repeat_rate = float(
            (customer_order_counts.ge(2).sum() / len(customer_order_counts)) * 100
        )
        on_time_rate = float(filtered["on_time"].mean() * 100)

        metric_columns = st.columns(6)
        metric_card(metric_columns[0], "Orders", format_count(order_count))
        metric_card(metric_columns[1], "GMV", format_rupees(total_gmv))
        metric_card(metric_columns[2], "AOV", format_rupees(average_order_value))
        metric_card(
            metric_columns[3],
            "Margin / order",
            format_rupees(average_margin),
            is_loss=average_margin < 0,
        )
        metric_card(metric_columns[4], "Repeat rate", format_percent(repeat_rate))
        metric_card(metric_columns[5], "On-time", format_percent(on_time_rate))

        takeaway_color = LOSS_COLOR if average_margin < 0 else INK_COLOR
        st.markdown(
            f"<p style='margin-top: 18px; color: {takeaway_color}'>"
            f"Current selection: {format_count(order_count)} orders, "
            f"{format_rupees(average_margin)} average margin per order, and "
            f"{format_percent(on_time_rate)} on time.</p>",
            unsafe_allow_html=True,
        )

        weekly_orders = (
            filtered.groupby(["week", "experiment_group"], as_index=False)
            .agg(orders=("customer_id", "size"))
        )
        weekly_margin = (
            filtered.groupby(["week", "experiment_group"], as_index=False)
            .agg(margin_per_order=("margin", "mean"))
        )

        first_row = st.columns(2)
        with first_row[0]:
            st.altair_chart(
                make_line_chart(
                    weekly_orders,
                    "orders",
                    "Weekly orders",
                    "Orders",
                    selected_groups,
                ),
                width="stretch",
            )
        with first_row[1]:
            st.altair_chart(
                make_line_chart(
                    weekly_margin,
                    "margin_per_order",
                    "Weekly margin per order",
                    "INR per order",
                    selected_groups,
                ),
                width="stretch",
            )

        margin_by_band = (
            filtered.groupby("hour_band", as_index=False)
            .agg(
                margin_per_order=("margin", "mean"),
                orders=("customer_id", "size"),
            )
        )
        margin_by_band["hour_band"] = pd.Categorical(
            margin_by_band["hour_band"],
            categories=HOUR_BANDS,
            ordered=True,
        )
        margin_by_band = margin_by_band.sort_values("hour_band")
        margin_by_city = (
            filtered.groupby("city", as_index=False)
            .agg(
                margin_per_order=("margin", "mean"),
                orders=("customer_id", "size"),
            )
            .sort_values("margin_per_order")
        )

        second_row = st.columns(2)
        with second_row[0]:
            st.altair_chart(
                make_margin_chart(
                    margin_by_band,
                    "hour_band",
                    "Hour band",
                    "Average margin by hour band",
                    HOUR_BANDS,
                ),
                width="stretch",
            )
        with second_row[1]:
            st.altair_chart(
                make_margin_chart(
                    margin_by_city,
                    "city",
                    "City",
                    "Average margin by city",
                ),
                width="stretch",
            )

        st.subheader("Drill-down: city > store > hour")
        drill_cities = sorted(filtered["city"].dropna().unique().tolist())
        if drill_cities:
            drill_city = st.selectbox("Drill-down city", drill_cities)
            drill_stores = sorted(
                filtered.loc[filtered["city"] == drill_city, "store_id"]
                .dropna()
                .unique()
                .tolist()
            )
            if drill_stores:
                drill_store = st.selectbox("Drill-down store", drill_stores)
                hour_table = (
                    filtered.loc[
                        (filtered["city"] == drill_city)
                        & (filtered["store_id"] == drill_store)
                    ]
                    .groupby("hour", as_index=False)
                    .agg(
                        orders=("customer_id", "size"),
                        gmv=("gmv", "sum"),
                        margin_per_order=("margin", "mean"),
                        on_time_percent=("on_time", "mean"),
                    )
                    .sort_values("hour")
                )
                hour_table["gmv"] = hour_table["gmv"].map(
                    lambda value: format_rupees(float(value))
                )
                hour_table["margin_per_order"] = hour_table[
                    "margin_per_order"
                ].map(lambda value: format_rupees(float(value)))
                hour_table["on_time_percent"] = hour_table[
                    "on_time_percent"
                ].map(lambda value: format_percent(float(value) * 100))
                hour_table["orders"] = hour_table["orders"].map(
                    lambda value: format_count(int(value))
                )
                st.dataframe(hour_table, hide_index=True, width="stretch")
            else:
                st.info("No stores match this city and the current filters.")
        else:
            st.info("No cities match the current filters.")

with economics_tab:
    st.subheader("Per-order economics")
    if filtered.empty:
        st.info("No delivered orders match the selected filters.")
    else:
        economics_table = (
            filtered.groupby(["city", "hour_band"], as_index=False)
            .agg(
                orders=("customer_id", "size"),
                gmv_per_order=("gmv", "mean"),
                net_revenue_per_order=("net_revenue", "mean"),
                rider_cost_per_order=("rider_cost", "mean"),
                packaging_per_order=("packaging", "mean"),
                night_store_cost_per_order=("night_store_cost", "mean"),
                margin_per_order=("margin", "mean"),
            )
        )
        economics_table["hour_band"] = pd.Categorical(
            economics_table["hour_band"],
            categories=HOUR_BANDS,
            ordered=True,
        )
        economics_table = economics_table.sort_values(["city", "hour_band"])
        economics_table = economics_table.rename(
            columns={
                "city": "City",
                "hour_band": "Hour band",
                "orders": "Orders",
                "gmv_per_order": "GMV / order",
                "discount_per_order": "Discount / order",
                "net_revenue_per_order": "Net revenue / order",
                "rider_cost_per_order": "Rider cost / order",
                "packaging_per_order": "Packaging / order",
                "night_store_cost_per_order": "Night store cost / order",
                "margin_per_order": "Margin / order",
            }
        )
        economics_table = apply_money_display(
            economics_table,
            [
                "GMV / order",
                "Discount / order",
                "Net revenue / order",
                "Rider cost / order",
                "Packaging / order",
                "Night store cost / order",
                "Margin / order",
            ],
        )
        st.dataframe(economics_table, hide_index=True, width="stretch")
        st.caption(
            "Net revenue uses 22% of (GMV less discount) plus delivery fee. "
            "Night store cost is allocated per store-night to hours 00-03."
        )

with experiment_tab:
    st.subheader("Experiment lift by week")
    st.caption(
        "Night-order rates use the full assigned-user count for each group, "
        "including users with no orders. City filters limit numerator orders; "
        "the group denominator remains the full assigned cohort."
    )
    experiment_weeks = [week for week in selected_weeks if 9 <= week <= 16]
    if "00-04" not in selected_hour_bands:
        st.info("Select hour band 00-04 to view the night-order experiment.")
    elif GROUP_FREE not in selected_groups or GROUP_CONTROL not in selected_groups:
        st.info("Select both Free delivery and Control groups to calculate lift.")
    elif not experiment_weeks:
        st.info("The experiment runs in weeks 9-16. Select at least one of those weeks.")
    else:
        night_orders = filtered.loc[filtered["hour_band"] == "00-04"]
        counts = (
            night_orders.groupby(["week", "experiment_group"])
            .size()
            .to_dict()
        )
        assigned_users = (
            dashboard.loc[
                dashboard["experiment_group"].isin([GROUP_FREE, GROUP_CONTROL])
            ]
            .groupby("experiment_group")["assigned_user_count"]
            .max()
            .to_dict()
        )
        experiment_rows = []
        for week in experiment_weeks:
            free_count = int(counts.get((week, GROUP_FREE), 0))
            control_count = int(counts.get((week, GROUP_CONTROL), 0))
            free_rate = free_count / int(assigned_users[GROUP_FREE])
            control_rate = control_count / int(assigned_users[GROUP_CONTROL])
            lift = (
                (free_rate / control_rate - 1) * 100
                if control_rate > 0
                else float("nan")
            )
            experiment_rows.append(
                {
                    "week": week,
                    "free_delivery_orders_per_user": free_rate,
                    "control_orders_per_user": control_rate,
                    "lift_percent": lift,
                    "free_delivery_orders": free_count,
                    "control_orders": control_count,
                }
            )
        experiment_frame = pd.DataFrame(experiment_rows)
        lift_table = experiment_frame[
            [
                "week",
                "free_delivery_orders",
                "free_delivery_orders_per_user",
                "control_orders",
                "control_orders_per_user",
                "lift_percent",
            ]
        ].copy()
        lift_table.columns = [
            "Week",
            "Free delivery orders",
            "Free delivery orders / user",
            "Control orders",
            "Control orders / user",
            "Lift (%)",
        ]
        lift_table["Free delivery orders"] = lift_table[
            "Free delivery orders"
        ].map(lambda value: format_count(int(value)))
        lift_table["Control orders"] = lift_table["Control orders"].map(
            lambda value: format_count(int(value))
        )
        for column in [
            "Free delivery orders / user",
            "Control orders / user",
        ]:
            lift_table[column] = lift_table[column].map(
                lambda value: f"{value:.4f}"
            )
        lift_table["Lift (%)"] = lift_table["Lift (%)"].map(
            lambda value: f"{value:.2f}%" if pd.notna(value) else "N/A"
        )
        st.dataframe(lift_table, hide_index=True, width="stretch")

        experiment_chart_data = experiment_frame.melt(
            id_vars=["week"],
            value_vars=[
                "free_delivery_orders_per_user",
                "control_orders_per_user",
            ],
            var_name="experiment_group",
            value_name="orders_per_user",
        )
        experiment_chart_data["experiment_group"] = (
            experiment_chart_data["experiment_group"]
            .map(
                {
                    "free_delivery_orders_per_user": GROUP_FREE,
                    "control_orders_per_user": GROUP_CONTROL,
                }
            )
        )
        experiment_chart = (
            alt.Chart(experiment_chart_data)
            .mark_line(point=True, strokeWidth=2.5)
            .encode(
                x=alt.X("week:O", title="Experiment week", sort="ascending"),
                y=alt.Y(
                    "orders_per_user:Q",
                    title="Night orders per assigned user",
                    axis=alt.Axis(format=",.3f"),
                ),
                color=alt.Color(
                    "experiment_group:N",
                    title="Group",
                    scale=alt.Scale(
                        domain=[GROUP_FREE, GROUP_CONTROL],
                        range=[
                            GROUP_COLORS[GROUP_FREE],
                            GROUP_COLORS[GROUP_CONTROL],
                        ],
                    ),
                ),
                tooltip=[
                    alt.Tooltip("week:O", title="Week"),
                    alt.Tooltip("experiment_group:N", title="Group"),
                    alt.Tooltip(
                        "orders_per_user:Q",
                        format=",.4f",
                        title="Orders / assigned user",
                    ),
                ],
            )
            .properties(title="Night orders per assigned user by week", height=330)
        )
        st.altair_chart(experiment_chart, width="stretch")
