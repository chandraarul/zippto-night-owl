from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


ROOT = Path(__file__).resolve().parent
DASHBOARD_DATA = ROOT / "data" / "clean" / "dashboard.parquet"
HOUR_BANDS = ["00-04", "04-12", "12-17", "17-22", "22-24"]
GROUP_FREE = "free_delivery"
GROUP_CONTROL = "control"
GROUP_LABELS = {
    GROUP_FREE: "Free delivery",
    GROUP_CONTROL: "Control",
    "Unassigned": "Not assigned",
}
GROUP_COLORS = {
    "Free delivery": "#0F766E",
    "Control": "#607775",
    "Not assigned": "#A9B6B4",
}
HOUR_LABELS = {
    "00-04": "Night 00-04",
    "04-12": "Morning 04-12",
    "12-17": "Afternoon 12-17",
    "17-22": "Evening 17-22",
    "22-24": "Late night 22-24",
}
WEEK_ONE_START = date(2026, 8, 3)
LAUNCH_DATE = date(2026, 9, 28)
NIGHTS_SINCE_LAUNCH = 56
LOSS_COLOR = "#B42318"
TEAL_COLOR = "#0F766E"
INK_COLOR = "#18312F"
MUTED_COLOR = "#627571"
PLOTLY_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}


@st.cache_data(show_spinner="Loading dashboard data...")
def load_dashboard_data(path: str, file_version: int) -> pd.DataFrame:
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


def format_week_label(week: int) -> str:
    week_start = WEEK_ONE_START + timedelta(days=(int(week) - 1) * 7)
    return f"Week of {week_start.day} {week_start.strftime('%b')}"


def repeat_rate(frame: pd.DataFrame) -> float:
    if frame.empty:
        return 0.0
    counts = frame.groupby("customer_id").size()
    return float(counts.ge(2).mean() * 100)


def metric_card(
    column,
    label: str,
    value: str,
    is_loss: bool = False,
    night_value: str = "N/A",
    day_value: str = "N/A",
    difference: str = "N/A",
) -> None:
    value_color = LOSS_COLOR if is_loss else INK_COLOR
    column.markdown(
        f"""
        <div class="metric-card">
          <div class="metric-label">{label}</div>
          <div class="metric-value" style="color: {value_color}">{value}</div>
          <div class="metric-comparison">
            <div><span>Night</span><strong>{night_value}</strong></div>
            <div><span>Day</span><strong>{day_value}</strong></div>
            <div><span>Difference</span><strong>{difference}</strong></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def hero_card(
    column,
    label: str,
    value: str,
    detail: str,
    is_loss: bool = False,
) -> None:
    value_color = LOSS_COLOR if is_loss else INK_COLOR
    column.markdown(
        f"""
        <div class="hero-card">
          <div class="hero-label">{label}</div>
          <div class="hero-value" style="color: {value_color}">{value}</div>
          <div class="hero-detail">{detail}</div>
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


def style_plot(fig: go.Figure, height: int = 320) -> go.Figure:
    fig.update_layout(
        height=height,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"color": INK_COLOR, "family": "Arial, sans-serif"},
        margin={"l": 12, "r": 18, "t": 54, "b": 12},
        hoverlabel={"bgcolor": INK_COLOR, "font_color": "#FFFFFF"},
        transition={"duration": 450, "easing": "cubic-in-out"},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
    )
    fig.update_xaxes(
        tickangle=0,
        showgrid=False,
        linecolor="#DCE5E3",
        automargin=True,
    )
    fig.update_yaxes(
        gridcolor="#E9EEEC",
        zerolinecolor="#CBD5D1",
        automargin=True,
    )
    return fig


def make_line_chart(
    frame: pd.DataFrame,
    value_column: str,
    title: str,
    y_title: str,
    selected_groups: list[str],
) -> go.Figure:
    week_order = (
        frame.sort_values("week")["week_label"].drop_duplicates().tolist()
    )
    fig = px.line(
        frame,
        x="week_label",
        y=value_column,
        color="experiment_group",
        markers=True,
        category_orders={
            "week_label": week_order,
            "experiment_group": selected_groups,
        },
        color_discrete_map=GROUP_COLORS,
        labels={
            "week_label": "Week",
            "experiment_group": "Group",
            value_column: y_title,
        },
        title=title,
        custom_data=["week", value_column],
    )
    fig.update_traces(
        marker={"size": 7},
        hovertemplate=(
            "<b>%{fullData.name}</b><br>Week: %{x}<br>"
            f"{y_title}: %{{y:,.2f}}<extra></extra>"
        ),
    )
    fig.update_yaxes(title=y_title, tickformat=",.0f")
    return style_plot(fig, height=320)


def make_margin_chart(
    frame: pd.DataFrame,
    x_column: str,
    x_title: str,
    title: str,
    sort_order: list[str] | None = None,
) -> go.Figure:
    chart_frame = frame.copy()
    chart_frame["margin_color"] = chart_frame["margin_per_order"].map(
        lambda value: "Loss" if value < 0 else "Positive"
    )
    chart_frame["bar_label"] = chart_frame["margin_per_order"].map(
        lambda value: format_rupees(float(value))
    )
    category_order = sort_order or chart_frame[x_column].tolist()
    fig = px.bar(
        chart_frame,
        x=x_column,
        y="margin_per_order",
        color="margin_color",
        text="bar_label",
        custom_data=["orders"],
        category_orders={x_column: category_order},
        color_discrete_map={"Loss": LOSS_COLOR, "Positive": TEAL_COLOR},
        labels={
            x_column: x_title,
            "margin_per_order": "Margin per order (INR)",
            "margin_color": "Result",
        },
        title=title,
    )
    fig.update_traces(
        textposition="outside",
        cliponaxis=False,
        hovertemplate=(
            f"<b>%{{x}}</b><br>Margin per order: ₹%{{y:,.2f}}"
            "<br>Orders: %{customdata[0]:,.0f}<extra></extra>"
        ),
    )
    fig.update_layout(showlegend=False)
    fig.update_yaxes(title="Margin per order (INR)", tickformat=",.0f")
    fig.add_hline(y=0, line_color="#A9B6B4", line_width=1)
    return style_plot(fig, height=350)


def make_heatmap_chart(frame: pd.DataFrame) -> go.Figure:
    band_order = [HOUR_LABELS[band] for band in HOUR_BANDS]
    margin_matrix = frame.pivot(
        index="city",
        columns="hour_band_label",
        values="margin_per_order",
    ).reindex(columns=band_order)
    order_matrix = frame.pivot(
        index="city",
        columns="hour_band_label",
        values="orders",
    ).reindex(index=margin_matrix.index, columns=band_order)
    max_abs_margin = max(float(margin_matrix.abs().max().max()), 1.0)
    cell_labels = margin_matrix.map(
        lambda value: format_rupees(float(value)) if pd.notna(value) else ""
    )
    fig = go.Figure(
        go.Heatmap(
            x=band_order,
            y=margin_matrix.index.tolist(),
            z=margin_matrix.values,
            zmin=-max_abs_margin,
            zmax=max_abs_margin,
            zmid=0,
            colorscale=[
                [0.0, "#E4A49D"],
                [0.5, "#FFFFFF"],
                [1.0, "#A9D1CB"],
            ],
            text=cell_labels.values,
            texttemplate="%{text}",
            textfont={"color": INK_COLOR, "size": 12},
            customdata=order_matrix.values,
            colorbar={"title": "Margin / order", "tickprefix": "₹"},
            hovertemplate=(
                "City: %{y}<br>Hour band: %{x}"
                "<br>Margin / order: ₹%{z:,.2f}"
                "<br>Orders: %{customdata:,.0f}<extra></extra>"
            ),
            xgap=3,
            ygap=3,
        )
    )
    fig.update_layout(title="Margin per order by city and hour band")
    fig.update_xaxes(title="Hour band", categoryorder="array", categoryarray=band_order)
    fig.update_yaxes(title="City", autorange="reversed")
    return style_plot(fig, height=330)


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
        background: #FFFFFF;
        border-right: 1px solid #DCE5E3;
    }
    .block-container {
        max-width: 1440px;
        padding-top: 1.8rem;
        padding-bottom: 2rem;
    }
    .metric-card {
        min-height: 164px;
        padding: 15px 16px;
        border: 1px solid #DCE5E3;
        border-top: 3px solid #0F766E;
        border-radius: 8px;
        background: #FFFFFF;
        box-shadow: 0 2px 8px rgba(24, 49, 47, 0.06);
        animation: fade-in 260ms ease-out both;
        transition: transform 160ms ease, box-shadow 160ms ease;
    }
    .metric-card:hover, .hero-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 5px 14px rgba(24, 49, 47, 0.10);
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
    .metric-comparison {
        display: grid;
        gap: 3px;
        margin-top: 10px;
        color: #627571;
        font-size: 0.76rem;
        line-height: 1.3;
    }
    .metric-comparison div {
        display: flex;
        justify-content: space-between;
        gap: 8px;
    }
    .metric-comparison strong {
        color: #18312F;
        font-weight: 600;
        text-align: right;
    }
    .hero-title {
        margin: 0.2rem 0 0;
        color: #18312F;
        font-size: 2rem;
        font-weight: 700;
        letter-spacing: -0.025em;
    }
    .hero-title-loss {
        color: #B42318;
    }
    .hero-subtitle {
        margin: 0.35rem 0 1rem;
        color: #627571;
    }
    .hero-card {
        min-height: 146px;
        padding: 18px 20px;
        border: 1px solid #DCE5E3;
        border-left: 4px solid #0F766E;
        border-radius: 8px;
        background: #FFFFFF;
        box-shadow: 0 2px 8px rgba(24, 49, 47, 0.06);
        animation: fade-in 320ms ease-out both;
        transition: transform 160ms ease, box-shadow 160ms ease;
    }
    .hero-label {
        color: #627571;
        font-size: 0.78rem;
        letter-spacing: 0.03em;
        text-transform: uppercase;
    }
    .hero-value {
        margin-top: 10px;
        font-size: 1.8rem;
        font-weight: 700;
        line-height: 1.2;
    }
    .hero-detail {
        margin-top: 9px;
        color: #627571;
        font-size: 0.83rem;
    }
    .verdict-banner {
        margin: 0 0 1.1rem;
        padding: 12px 16px;
        border: 1px solid #DCE5E3;
        border-left: 5px solid #0F766E;
        background: #FFFFFF;
        color: #18312F;
        font-weight: 600;
    }
    .verdict-loss {
        border-left-color: #B42318;
        color: #B42318;
    }
    @keyframes fade-in {
        from { opacity: 0; transform: translateY(3px); }
        to { opacity: 1; transform: translateY(0); }
    }
    @media (prefers-reduced-motion: reduce) {
        .metric-card, .hero-card { animation: none; transition: none; }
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

dashboard = load_dashboard_data(
    str(DASHBOARD_DATA),
    DASHBOARD_DATA.stat().st_mtime_ns,
)
required_columns = {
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
missing_columns = required_columns - set(dashboard.columns)
if missing_columns:
    st.error(f"Dashboard data is missing columns: {', '.join(sorted(missing_columns))}")
    st.stop()

dashboard["week"] = dashboard["week"].astype(int)
dashboard["hour"] = dashboard["hour"].astype(int)
dashboard["order_date"] = pd.to_datetime(dashboard["order_date"]).dt.date

all_cities = sorted(dashboard["city"].dropna().unique().tolist())
all_weeks = sorted(dashboard["week"].dropna().unique().tolist())
all_groups = sorted(dashboard["experiment_group"].dropna().unique().tolist())
default_groups = [group for group in (GROUP_FREE, GROUP_CONTROL) if group in all_groups]
default_weeks = [week for week in all_weeks if 9 <= week <= 16]
if not default_weeks:
    default_weeks = all_weeks

filter_defaults = {
    "filter_cities": all_cities,
    "filter_hour_bands": HOUR_BANDS,
    "filter_weeks": default_weeks,
    "filter_groups": default_groups or all_groups,
}
for key, value in filter_defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value


def reset_filters() -> None:
    for key, value in filter_defaults.items():
        st.session_state[key] = value


def compact_filter_label(
    selected: list,
    options: list,
    singular: str,
    plural: str,
) -> str:
    if len(selected) == len(options):
        return f"All {len(options)} {plural}"
    if not selected:
        return f"No {plural}"
    noun = singular if len(selected) == 1 else plural
    return f"{len(selected)} {noun} selected"


with st.sidebar:
    st.header("Filters")
    with st.popover(
        compact_filter_label(
            st.session_state["filter_cities"], all_cities, "city", "cities"
        ),
        use_container_width=True,
    ):
        selected_cities = st.multiselect(
            "City",
            options=all_cities,
            key="filter_cities",
        )
    with st.popover(
        compact_filter_label(
            st.session_state["filter_hour_bands"],
            HOUR_BANDS,
            "hour band",
            "hour bands",
        ),
        use_container_width=True,
    ):
        selected_hour_bands = st.multiselect(
            "Hour band",
            options=HOUR_BANDS,
            format_func=lambda band: HOUR_LABELS.get(band, band),
            key="filter_hour_bands",
        )
    with st.popover(
        compact_filter_label(
            st.session_state["filter_weeks"], all_weeks, "week", "weeks"
        ),
        use_container_width=True,
    ):
        selected_weeks = st.multiselect(
            "Week",
            options=all_weeks,
            format_func=format_week_label,
            key="filter_weeks",
        )
    with st.popover(
        compact_filter_label(
            st.session_state["filter_groups"], all_groups, "group", "groups"
        ),
        use_container_width=True,
    ):
        selected_groups = st.multiselect(
            "Experiment group",
            options=all_groups,
            format_func=lambda group: GROUP_LABELS.get(group, group),
            key="filter_groups",
        )
    st.button(
        "Reset",
        key="reset_filters_button",
        on_click=reset_filters,
        use_container_width=True,
    )

filtered = dashboard.loc[
    dashboard["city"].isin(selected_cities)
    & dashboard["hour_band"].isin(selected_hour_bands)
    & dashboard["week"].isin(selected_weeks)
    & dashboard["experiment_group"].isin(selected_groups)
].copy()

comparison_base = dashboard.loc[
    dashboard["city"].isin(selected_cities)
    & dashboard["week"].isin(selected_weeks)
    & dashboard["experiment_group"].isin(selected_groups)
].copy()

selected_night_orders = filtered.loc[filtered["hour"] < 4]
if selected_night_orders.empty:
    night_margin_total = 0.0
    night_margin_per_order = None
    night_store_cost_total = 0.0
    night_margin_before_store_cost = None
    break_even_orders = None
    hero_title = "No night orders in this selection"
    hero_title_class = "hero-title"
    hero_subtitle = "Adjust the filters to see night delivery economics."
    night_outcome_text = "there are no selected night orders"
else:
    selected_night_margin = float(selected_night_orders["margin"].sum())
    night_margin_total = selected_night_margin
    night_margin_per_order = float(selected_night_orders["margin"].mean())
    night_store_cost_total = float(selected_night_orders["night_store_cost"].sum())
    night_margin_before_store_cost = float(
        (
            selected_night_orders["margin"]
            + selected_night_orders["night_store_cost"]
        ).mean()
    )
    break_even_orders = (
        night_store_cost_total / night_margin_before_store_cost
        if night_margin_before_store_cost > 0
        else None
    )
    if selected_night_margin < 0:
        hero_title = "Night delivery is losing money"
        hero_title_class = "hero-title hero-title-loss"
    elif selected_night_margin > 0:
        hero_title = "Night delivery is making money"
        hero_title_class = "hero-title"
    else:
        hero_title = "Night delivery is at break-even"
        hero_title_class = "hero-title"
    hero_subtitle = (
        f"{format_count(len(selected_night_orders))} selected night orders; "
        f"margin is {format_rupees(night_margin_per_order)} per order."
    )
    if night_margin_total < 0:
        night_outcome_text = f"{format_rupees(abs(night_margin_total))} total night loss"
    elif night_margin_total > 0:
        night_outcome_text = f"{format_rupees(night_margin_total)} total night profit"
    else:
        night_outcome_text = "night contribution is at break-even"

st.markdown(
    f'<h2 class="{hero_title_class}">{hero_title}</h2>',
    unsafe_allow_html=True,
)
st.markdown(f'<p class="hero-subtitle">{hero_subtitle}</p>', unsafe_allow_html=True)
hero_columns = st.columns(3)
if selected_night_orders.empty:
    total_margin_label = "Total night loss / profit"
else:
    if night_margin_total < 0:
        total_margin_label = "Total night loss"
    elif night_margin_total > 0:
        total_margin_label = "Total night profit"
    else:
        total_margin_label = "Total night break-even"
hero_card(
    hero_columns[0],
    "Night margin / order",
    format_rupees(night_margin_per_order) if night_margin_per_order is not None else "N/A",
    "Average contribution after night store cost",
    is_loss=night_margin_per_order is not None and night_margin_per_order < 0,
)
hero_card(
    hero_columns[1],
    total_margin_label,
    format_rupees(abs(night_margin_total)) if not selected_night_orders.empty else "N/A",
    f"{format_count(len(selected_night_orders))} selected night orders",
    is_loss=night_margin_total < 0,
)
hero_card(
    hero_columns[2],
    "Orders needed to break even",
    indian_grouping(break_even_orders) if break_even_orders is not None else "N/A",
    (
        f"Actual: {format_count(len(selected_night_orders))} night orders"
        if break_even_orders is not None
        else "Pre-store margin must be positive"
    ),
)

tabs = st.tabs(["Overview", "Unit economics", "Experiment", "Fix the nights"])
overview_tab, economics_tab, experiment_tab, fix_nights_tab = tabs

with overview_tab:
    st.subheader("Selected performance")
    if filtered.empty:
        st.info("No delivered orders match the selected filters.")
    else:
        order_count = len(filtered)
        total_gmv = float(filtered["gmv"].sum())
        average_order_value = total_gmv / order_count
        average_margin = float(filtered["margin"].mean())
        selected_repeat_rate = repeat_rate(filtered)
        on_time_rate = float(filtered["on_time"].mean() * 100)

        comparison_night = comparison_base.loc[comparison_base["hour"] < 4]
        comparison_day = comparison_base.loc[comparison_base["hour"] >= 4]

        def comparison_values(value_column: str, aggregate: str) -> tuple[float, float]:
            if aggregate == "count":
                return float(len(comparison_night)), float(len(comparison_day))
            if aggregate == "repeat":
                return repeat_rate(comparison_night), repeat_rate(comparison_day)
            if aggregate == "on_time":
                return (
                    float(comparison_night["on_time"].mean() * 100)
                    if not comparison_night.empty
                    else 0.0,
                    float(comparison_day["on_time"].mean() * 100)
                    if not comparison_day.empty
                    else 0.0,
                )
            if aggregate == "mean":
                return (
                    float(comparison_night[value_column].mean())
                    if not comparison_night.empty
                    else 0.0,
                    float(comparison_day[value_column].mean())
                    if not comparison_day.empty
                    else 0.0,
                )
            return (
                float(comparison_night[value_column].sum()),
                float(comparison_day[value_column].sum()),
            )

        def comparison_detail(
            night_value: float,
            day_value: float,
            formatter,
            percent_points: bool = False,
        ) -> dict[str, str]:
            difference = night_value - day_value
            if percent_points:
                difference_text = f"{difference:+.1f} pts"
            elif difference > 0:
                difference_text = f"+{formatter(difference)}"
            elif difference < 0:
                difference_text = f"-{formatter(abs(difference))}"
            else:
                difference_text = formatter(0)
            return {
                "night_value": formatter(night_value),
                "day_value": formatter(day_value),
                "difference": difference_text,
            }

        order_values = comparison_values("customer_id", "count")
        gmv_values = comparison_values("gmv", "sum")
        aov_values = comparison_values("gmv", "mean")
        margin_values = comparison_values("margin", "mean")
        repeat_values = comparison_values("customer_id", "repeat")
        on_time_values = comparison_values("on_time", "on_time")
        order_comparison = comparison_detail(
            *order_values,
            lambda value: format_count(round(value)),
        )
        gmv_comparison = comparison_detail(*gmv_values, format_rupees)
        aov_comparison = comparison_detail(*aov_values, format_rupees)
        margin_comparison = comparison_detail(*margin_values, format_rupees)
        repeat_comparison = comparison_detail(
            *repeat_values,
            format_percent,
            percent_points=True,
        )
        on_time_comparison = comparison_detail(
            *on_time_values,
            format_percent,
            percent_points=True,
        )
        metric_columns = st.columns(6)
        metric_card(
            metric_columns[0],
            "Orders",
            format_count(order_count),
            **order_comparison,
        )
        metric_card(
            metric_columns[1],
            "GMV",
            format_rupees(total_gmv),
            **gmv_comparison,
        )
        metric_card(
            metric_columns[2],
            "AOV",
            format_rupees(average_order_value),
            **aov_comparison,
        )
        metric_card(
            metric_columns[3],
            "Margin / order",
            format_rupees(average_margin),
            is_loss=average_margin < 0,
            **margin_comparison,
        )
        metric_card(
            metric_columns[4],
            "Repeat rate",
            format_percent(selected_repeat_rate),
            **repeat_comparison,
        )
        metric_card(
            metric_columns[5],
            "On-time",
            format_percent(on_time_rate),
            **on_time_comparison,
        )
        st.caption(
            "Night/day comparisons follow the selected city, week, and group filters "
            "and intentionally ignore the hour-band filter."
        )

        weekly_orders = (
            filtered.groupby(["week", "experiment_group"], as_index=False)
            .agg(orders=("customer_id", "size"))
        )
        weekly_orders["week_label"] = weekly_orders["week"].map(format_week_label)
        weekly_orders["experiment_group"] = weekly_orders["experiment_group"].map(
            lambda group: GROUP_LABELS.get(group, group)
        )
        weekly_margin = (
            filtered.groupby(["week", "experiment_group"], as_index=False)
            .agg(margin_per_order=("margin", "mean"))
        )
        weekly_margin["week_label"] = weekly_margin["week"].map(format_week_label)
        weekly_margin["experiment_group"] = weekly_margin["experiment_group"].map(
            lambda group: GROUP_LABELS.get(group, group)
        )
        selected_group_labels = [
            GROUP_LABELS.get(group, group) for group in selected_groups
        ]

        first_row = st.columns(2)
        with first_row[0]:
            st.plotly_chart(
                make_line_chart(
                    weekly_orders,
                    "orders",
                    "Weekly orders",
                    "Orders",
                    selected_group_labels,
                ),
                width="stretch",
                config=PLOTLY_CONFIG,
                key="weekly-orders",
            )
            peak = weekly_orders.loc[weekly_orders["orders"].idxmax()]
            st.caption(
                f"Takeaway: volume peaked at {format_count(int(peak['orders']))} "
                f"orders in {peak['week_label']}; {night_outcome_text}."
            )
        with first_row[1]:
            st.plotly_chart(
                make_line_chart(
                    weekly_margin,
                    "margin_per_order",
                    "Weekly margin per order",
                    "INR per order",
                    selected_group_labels,
                ),
                width="stretch",
                config=PLOTLY_CONFIG,
                key="weekly-margin",
            )
            best_week = weekly_margin.loc[
                weekly_margin["margin_per_order"].idxmax()
            ]
            if not comparison_night.empty and not comparison_day.empty:
                comparison_night_margin = float(comparison_night["margin"].mean())
                comparison_day_margin = float(comparison_day["margin"].mean())
                night_conclusion = (
                    "Night delivery is loss-making"
                    if comparison_night_margin < 0
                    else "Night delivery is profitable"
                )
                night_read = (
                    f"{night_conclusion} at {format_rupees(comparison_night_margin)} "
                    f"per order versus {format_rupees(comparison_day_margin)} by day"
                )
            else:
                night_read = "Night/day comparison is unavailable for this selection"
            st.caption(
                f"Takeaway: {night_read}; the best weekly average was "
                f"{format_rupees(float(best_week['margin_per_order']))} for "
                f"{best_week['experiment_group']} in {best_week['week_label']}."
            )

        margin_by_band = (
            filtered.groupby("hour_band", as_index=False)
            .agg(
                margin_per_order=("margin", "mean"),
                orders=("customer_id", "size"),
            )
        )
        margin_by_band["hour_band_label"] = margin_by_band["hour_band"].map(
            HOUR_LABELS
        )
        margin_by_band["hour_band_label"] = pd.Categorical(
            margin_by_band["hour_band_label"],
            categories=[HOUR_LABELS[band] for band in HOUR_BANDS],
            ordered=True,
        )
        margin_by_band = margin_by_band.sort_values("hour_band_label")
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
            st.plotly_chart(
                make_margin_chart(
                    margin_by_band,
                    "hour_band_label",
                    "Hour band",
                    "Average margin by hour band",
                    [HOUR_LABELS[band] for band in HOUR_BANDS],
                ),
                width="stretch",
                config=PLOTLY_CONFIG,
                key="margin-by-hour",
            )
            selected_night_band = margin_by_band.loc[
                margin_by_band["hour_band"] == "00-04"
            ]
            if selected_night_band.empty:
                st.caption(
                    "Takeaway: Night 00-04 is excluded by the current hour-band filter."
                )
            else:
                night_band_margin = float(
                    selected_night_band.iloc[0]["margin_per_order"]
                )
                st.caption(
                    "Takeaway: Night 00-04 "
                    f"{'loses' if night_band_margin < 0 else 'earns'} "
                    f"{format_rupees(abs(night_band_margin))} per order."
                )
        with second_row[1]:
            st.plotly_chart(
                make_margin_chart(
                    margin_by_city,
                    "city",
                    "City",
                    "Average margin by city",
                ),
                width="stretch",
                config=PLOTLY_CONFIG,
                key="margin-by-city",
            )
            night_by_city = (
                comparison_night.groupby("city", as_index=False)
                .agg(margin_per_order=("margin", "mean"))
                .sort_values("margin_per_order")
            )
            if night_by_city.empty:
                st.caption("Takeaway: no night-city comparison is available.")
            else:
                loss_city_count = int((night_by_city["margin_per_order"] < 0).sum())
                weakest_city = night_by_city.iloc[0]
                st.caption(
                    f"Takeaway: nights lose money in {loss_city_count} of "
                    f"{len(night_by_city)} selected cities; {weakest_city['city']} "
                    f"is lowest at "
                    f"{format_rupees(float(weakest_city['margin_per_order']))} per order."
                )

        city_band_margin = (
            filtered.groupby(["city", "hour_band"], as_index=False)
            .agg(
                margin_per_order=("margin", "mean"),
                orders=("customer_id", "size"),
            )
        )
        city_band_margin["hour_band_label"] = city_band_margin["hour_band"].map(
            HOUR_LABELS
        )
        st.plotly_chart(
            make_heatmap_chart(city_band_margin),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="city-hour-heatmap",
        )
        night_cells = city_band_margin.loc[city_band_margin["hour_band"] == "00-04"]
        if night_cells.empty:
            st.caption(
                "Takeaway: Night 00-04 is excluded by the current hour-band filter."
            )
        else:
            night_losses = int((night_cells["margin_per_order"] < 0).sum())
            weakest_night_cell = night_cells.loc[
                night_cells["margin_per_order"].idxmin()
            ]
            st.caption(
                f"Takeaway: {night_losses} of {len(night_cells)} city-night cells "
                f"lose money; {weakest_night_cell['city']} is lowest at "
                f"{format_rupees(float(weakest_night_cell['margin_per_order']))} per order."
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
                hour_chart_data = hour_table.assign(
                    hour_label=hour_table["hour"].map(
                        lambda hour: f"{int(hour):02d}:00"
                    )
                )
                hour_chart = px.bar(
                    hour_chart_data,
                    x="hour_label",
                    y="orders",
                    text="orders",
                    color_discrete_sequence=[TEAL_COLOR],
                    labels={"hour_label": "Hour", "orders": "Orders"},
                    title="Delivered orders by hour",
                )
                hour_chart.update_traces(
                    texttemplate="%{text:,.0f}",
                    textposition="outside",
                    cliponaxis=False,
                    hovertemplate=(
                        "<b>%{x}</b><br>Orders: %{y:,.0f}<extra></extra>"
                    ),
                )
                hour_chart.update_yaxes(title="Orders", tickformat=",.0f")
                st.plotly_chart(
                    style_plot(hour_chart, height=245),
                    width="stretch",
                    config=PLOTLY_CONFIG,
                    key="store-hour-orders",
                )
                night_store_orders = int(
                    hour_table.loc[hour_table["hour"] < 4, "orders"].sum()
                )
                night_share = night_store_orders / int(hour_table["orders"].sum()) * 100
                st.caption(
                    f"Takeaway: {format_percent(night_share)} of this store's "
                    "selected orders arrive during Night 00-04."
                )
                hour_table["hour"] = hour_table["hour"].map(
                    lambda hour: f"{int(hour):02d}:00"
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
                hour_table = hour_table.rename(
                    columns={
                        "hour": "Hour",
                        "orders": "Orders",
                        "gmv": "GMV",
                        "margin_per_order": "Margin / order",
                        "on_time_percent": "On-time",
                    }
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
                discount_per_order=("discount", "mean"),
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
        economics_table["hour_band"] = economics_table["hour_band"].map(HOUR_LABELS)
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
            "Night store cost is allocated per store-night to Night 00-04 orders."
        )

with experiment_tab:
    st.subheader("Experiment lift by week")
    st.caption(
        "Night-order rates use the full assigned-user count for each group, "
        "including users with no orders. City filters limit numerator orders; "
        "the group denominator remains the full assigned cohort."
    )
    experiment_weeks = [week for week in selected_weeks if 9 <= week <= 16]
    if filtered.empty:
        st.info("No orders match the current filters.")
    elif "00-04" not in selected_hour_bands:
        st.info("Select Night 00-04 to view the night-order experiment.")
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
        experiment_frame["week_label"] = experiment_frame["week"].map(
            format_week_label
        )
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
        lift_table["Week"] = lift_table["Week"].map(format_week_label)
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

        free_delivery_line = experiment_frame.assign(
            experiment_group=GROUP_LABELS[GROUP_FREE],
            night_orders=experiment_frame["free_delivery_orders"],
            orders_per_user=experiment_frame["free_delivery_orders_per_user"],
        )
        control_line = experiment_frame.assign(
            experiment_group=GROUP_LABELS[GROUP_CONTROL],
            night_orders=experiment_frame["control_orders"],
            orders_per_user=experiment_frame["control_orders_per_user"],
        )
        experiment_chart_data = pd.concat(
            [free_delivery_line, control_line],
            ignore_index=True,
        )
        experiment_chart = px.line(
            experiment_chart_data,
            x="week_label",
            y="orders_per_user",
            color="experiment_group",
            markers=True,
            category_orders={
                "week_label": experiment_frame.sort_values("week")[
                    "week_label"
                ].tolist(),
                "experiment_group": [
                    GROUP_LABELS[GROUP_FREE],
                    GROUP_LABELS[GROUP_CONTROL],
                ],
            },
            color_discrete_map=GROUP_COLORS,
            labels={
                "week_label": "Week",
                "orders_per_user": "Night orders per assigned user",
                "experiment_group": "Group",
            },
            title="Night orders per assigned user by week",
            custom_data=["night_orders"],
        )
        experiment_chart.update_traces(
            marker={"size": 7},
            hovertemplate=(
                "<b>%{fullData.name}</b><br>Week: %{x}"
                "<br>Orders / assigned user: %{y:.4f}"
                "<br>Night orders: %{customdata[0]:,.0f}<extra></extra>"
            ),
        )
        experiment_chart.update_yaxes(
            title="Night orders per assigned user",
            tickformat=",.3f",
        )
        st.plotly_chart(
            style_plot(experiment_chart, height=380),
            width="stretch",
            config=PLOTLY_CONFIG,
            key="experiment-night-orders",
        )
        latest_week = experiment_frame.sort_values("week").iloc[-1]
        if pd.isna(latest_week["lift_percent"]):
            experiment_takeaway = (
                f"{latest_week['week_label']}: Control had no night orders for a "
                "lift comparison."
            )
        else:
            rounded_lift = round(float(latest_week["lift_percent"]), 1)
            if rounded_lift > 0:
                experiment_takeaway = (
                    f"{latest_week['week_label']}: Free delivery was "
                    f"{rounded_lift:.1f}% higher than Control in night orders per "
                    "assigned user."
                )
            elif rounded_lift < 0:
                experiment_takeaway = (
                    f"{latest_week['week_label']}: Free delivery was "
                    f"{abs(rounded_lift):.1f}% lower than Control in night orders "
                    "per assigned user."
                )
            else:
                experiment_takeaway = (
                    f"{latest_week['week_label']}: Free delivery and Control were "
                    "about the same in night orders per assigned user."
                )
        st.caption(experiment_takeaway)

with fix_nights_tab:
    st.subheader("City-level night scenarios")
    st.caption(
        "Always uses delivered night orders since 28 Sep 2026; sidebar filters do not apply."
    )
    launch_nights = dashboard.loc[
        (dashboard["order_date"] >= LAUNCH_DATE)
        & (dashboard["hour"] < 4)
        & dashboard["experiment_group"].isin([GROUP_FREE, GROUP_CONTROL])
    ]
    assigned_user_counts = (
        dashboard.loc[
            dashboard["experiment_group"].isin([GROUP_FREE, GROUP_CONTROL])
        ]
        .groupby("experiment_group")["assigned_user_count"]
        .max()
        .dropna()
        .astype(int)
        .to_dict()
    )
    if not all(
        group in assigned_user_counts for group in (GROUP_FREE, GROUP_CONTROL)
    ):
        st.error("Experiment assignment totals are missing from the dashboard data.")
    else:
        all_assigned_users = sum(assigned_user_counts.values())
        control_users = assigned_user_counts[GROUP_CONTROL]
        control_scale = all_assigned_users / control_users
        scenario_rows = []
        scenario_columns = st.columns(4)

        for index, city in enumerate(all_cities):
            city_orders = launch_nights.loc[launch_nights["city"] == city]
            free_orders = city_orders.loc[
                city_orders["experiment_group"] == GROUP_FREE
            ]
            control_orders = city_orders.loc[
                city_orders["experiment_group"] == GROUP_CONTROL
            ]
            enabled_stores = int(
                dashboard.loc[
                    dashboard["city"] == city, "night_enabled_store_count"
                ].max()
            )
            default_stores = max(1, min(4, enabled_stores))
            default_rider = (
                float(city_orders["rider_cost"].mean())
                if not city_orders.empty
                else 0.0
            )
            keys = {
                "waiver": f"scenario_{city}_waiver",
                "stores": f"scenario_{city}_stores",
                "kept": f"scenario_{city}_kept",
                "rider": f"scenario_{city}_rider",
                "store_cost": f"scenario_{city}_store_cost",
            }
            defaults = {
                keys["waiver"]: "On",
                keys["stores"]: default_stores,
                keys["kept"]: 100,
                keys["rider"]: default_rider,
                keys["store_cost"]: 2300.0,
            }
            for key, value in defaults.items():
                if key not in st.session_state:
                    st.session_state[key] = value

            with scenario_columns[index]:
                with st.container(border=True):
                    st.markdown(f"**{city}**")
                    waiver = st.selectbox(
                        "Fee waiver",
                        options=["On", "Off"],
                        key=keys["waiver"],
                    )
                    stores_open = st.slider(
                        "Night stores open",
                        min_value=1,
                        max_value=4,
                        key=keys["stores"],
                    )
                    kept_percent = st.slider(
                        "Orders kept (%)",
                        min_value=0,
                        max_value=100,
                        key=keys["kept"],
                    )
                    rider_cost = st.number_input(
                        "Rider cost / order (₹)",
                        min_value=0.0,
                        max_value=1000.0,
                        step=1.0,
                        key=keys["rider"],
                    )
                    store_cost = st.number_input(
                        "Store cost / night (₹)",
                        min_value=0.0,
                        max_value=1000000.0,
                        step=100.0,
                        key=keys["store_cost"],
                    )

            source_orders = free_orders if waiver == "On" else control_orders
            baseline_orders = (
                float(len(free_orders))
                if waiver == "On"
                else float(len(control_orders)) * control_scale
            )
            if source_orders.empty:
                average_gmv = 0.0
                average_discount = 0.0
                average_fee = 0.0
            else:
                average_gmv = float(source_orders["gmv"].mean())
                average_discount = float(source_orders["discount"].mean())
                average_fee = float(source_orders["delivery_fee"].mean())

            expected_kept_orders = baseline_orders * kept_percent / 100
            margin_before_store_cost = (
                0.22 * (average_gmv - average_discount)
                + average_fee
                - float(rider_cost)
                - 7.0
            )
            total_store_cost = float(store_cost) * stores_open * NIGHTS_SINCE_LAUNCH
            if expected_kept_orders > 0:
                margin_per_order = (
                    margin_before_store_cost
                    - total_store_cost / expected_kept_orders
                )
            else:
                margin_per_order = None
            total_margin = (
                margin_before_store_cost * expected_kept_orders - total_store_cost
            )
            break_even_orders = (
                total_store_cost / margin_before_store_cost
                if margin_before_store_cost > 0
                else None
            )
            scenario_rows.append(
                {
                    "City": city,
                    "Fee waiver": waiver,
                    "Baseline night orders": baseline_orders,
                    "Expected orders kept": expected_kept_orders,
                    "Night stores open": stores_open,
                    "Margin before store cost": margin_before_store_cost,
                    "Fixed store cost": total_store_cost,
                    "Margin / kept order": margin_per_order,
                    "Total margin": total_margin,
                    "Break-even kept orders": break_even_orders,
                }
            )

        st.markdown("#### Scenario results")
        scenario_display = pd.DataFrame(scenario_rows)
        for column in ("Baseline night orders", "Expected orders kept"):
            scenario_display[column] = scenario_display[column].map(
                lambda value: indian_grouping(float(value))
            )
        scenario_display["Margin before store cost"] = scenario_display[
            "Margin before store cost"
        ].map(lambda value: format_rupees(float(value)))
        scenario_display["Fixed store cost"] = scenario_display[
            "Fixed store cost"
        ].map(lambda value: format_rupees(float(value)))
        for column in ("Margin / kept order", "Total margin"):
            scenario_display[column] = scenario_display[column].map(
                lambda value: (
                    format_rupees(float(value)) if pd.notna(value) else "N/A"
                )
            )
        scenario_display["Break-even kept orders"] = scenario_display[
            "Break-even kept orders"
        ].map(
            lambda value: (
                indian_grouping(float(value)) if pd.notna(value) else "Not reached"
            )
        )
        st.dataframe(scenario_display, hide_index=True, width="stretch")
        st.caption(
            "Break-even orders are retained orders needed to cover fixed store cost; "
            "a non-positive margin before store cost cannot break even."
        )
        st.markdown("#### Assumptions")
        st.caption(
            f"Waiver on uses actual Free delivery night orders; waiver off uses "
            f"Control orders scaled by all assigned users / Control users "
            f"({format_count(all_assigned_users)} / {format_count(control_users)}). "
            "GMV, discount, and delivery fee are city-level group averages. "
            "Night store cost is the selected cost per store-night × stores open × "
            f"{NIGHTS_SINCE_LAUNCH} nights. Rider cost is set per city; packaging "
            "is fixed at ₹7/order. Orders kept scales the baseline before fixed "
            "store cost is allocated."
        )
