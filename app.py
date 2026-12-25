from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


ROOT = Path(__file__).resolve().parent
DASHBOARD_DATA = ROOT / "data" / "clean" / "dashboard.parquet"
DAY_ORDERS_RESULT = ROOT / "data" / "clean" / "day_orders_result.csv"
FORECAST_DATA = ROOT / "data" / "clean" / "night_orders_forecast.csv"
REPORT_FILES = {
    "CFO memo": ROOT / "reports" / "memo.md",
    "Data quality": ROOT / "reports" / "data_quality.md",
    "Unit economics": ROOT / "reports" / "economics.md",
    "12 questions": ROOT / "reports" / "answers.md",
    "Experiment": ROOT / "reports" / "experiment.md",
    "AI judgment": ROOT / "reports" / "ai_judgment.md",
}
NOVELTY_CHART = ROOT / "reports" / "novelty.png"
HOUR_BANDS = ["00-04", "04-12", "12-17", "17-22", "22-24"]
GROUP_FREE = "free_delivery"
GROUP_CONTROL = "control"
GROUP_LABELS = {
    GROUP_FREE: "Free delivery",
    GROUP_CONTROL: "Control",
    "Unassigned": "Not assigned",
}
GROUP_COLORS = {
    "Free delivery": "#7C5CFC",
    "Control": "#22C1DC",
    "Not assigned": "#A9A5B8",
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
LOSS_COLOR = "#F45B69"
TEAL_COLOR = "#22C1DC"
ORANGE_COLOR = "#FF7A45"
VIOLET_COLOR = "#7C5CFC"
NAVY_COLOR = "#111329"
INDIGO_COLOR = "#282754"
INK_COLOR = "#24243A"
MUTED_COLOR = "#73748A"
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


@st.cache_data(show_spinner=False)
def load_csv_data(path: str, file_version: int) -> pd.DataFrame:
    if Path(path).stat().st_mtime_ns != file_version:
        raise ValueError(f"CSV file changed while loading: {path}")
    return pd.read_csv(path)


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
    return f"{week_start.day} {week_start.strftime('%b')}"


def repeat_rate(frame: pd.DataFrame) -> float:
    if frame.empty:
        return 0.0
    counts = frame.groupby("customer_id").size()
    return float(counts.ge(2).mean() * 100)


def metric_card(
    column,
    label: str,
    value: str,
    icon: str,
    is_loss: bool = False,
    night_value: str = "N/A",
    day_value: str = "N/A",
    difference: str = "N/A",
) -> None:
    value_color = LOSS_COLOR if is_loss else INK_COLOR
    column.markdown(
        f"""
        <div class="metric-card">
          <div class="metric-heading">
            <span class="metric-icon">{icon}</span>
            <div class="metric-label">{label}</div>
          </div>
          <div class="metric-value" style="color: {value_color}">{value}</div>
          <div class="metric-comparison">
            <span class="compare-chip"><span>Night</span><strong>{night_value}</strong></span>
            <span class="compare-chip"><span>Day</span><strong>{day_value}</strong></span>
            <div class="compare-difference">Difference <strong>{difference}</strong></div>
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
        font={"color": INK_COLOR, "family": "Inter, sans-serif"},
        margin={"l": 16, "r": 18, "t": 108, "b": 30},
        hoverlabel={
            "bgcolor": NAVY_COLOR,
            "bordercolor": VIOLET_COLOR,
            "font": {"color": "#FFFFFF", "family": "Inter, sans-serif", "size": 12},
        },
        transition={"duration": 450, "easing": "cubic-in-out"},
        title={"x": 0.02, "y": 0.99, "font": {"size": 17, "color": INK_COLOR}},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 0.91,
            "x": 0,
            "font": {"size": 11},
        },
    )
    fig.update_xaxes(
        tickangle=0,
        showgrid=False,
        linecolor="#DCE5E3",
        automargin=True,
        tickfont={"size": 10},
        ticklabelstandoff=5,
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
        line={"shape": "spline", "width": 2.5},
        fill="tozeroy",
        hovertemplate=(
            "<b>%{fullData.name}</b><br>Week: %{x}<br>"
            f"{y_title}: %{{y:,.2f}}<extra></extra>"
        ),
    )
    for trace in fig.data:
        gradient_color = {
            "Free delivery": "rgba(124,92,252,0.24)",
            "Control": "rgba(34,193,220,0.24)",
            "Not assigned": "rgba(169,165,184,0.2)",
        }.get(trace.name, "rgba(124,92,252,0.22)")
        trace.fillgradient = {
            "type": "vertical",
            "colorscale": [[0, "rgba(255,255,255,0)"], [1, gradient_color]],
        }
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
    fig.update_layout(
        showlegend=False,
        bargap=0.42,
        barcornerradius=6,
        margin={"l": 16, "r": 20, "t": 78, "b": 38},
    )
    fig.update_yaxes(title="Margin per order (INR)", tickformat=",.0f")
    fig.add_hline(y=0, line_color="#A9B6B4", line_width=1)
    fig = style_plot(fig, height=350)
    if x_column == "hour_band_label":
        fig.update_layout(margin={"l": 16, "r": 20, "t": 78, "b": 85})
        fig.update_xaxes(tickangle=-45)
    return fig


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
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Poppins:wght@500;600;700;800&display=swap" rel="stylesheet">
    <style>
    .stApp {
        background: #F3F2F8;
        color: #24243A;
        font-family: "Inter", sans-serif !important;
    }
    [data-testid="stSidebar"] > div:first-child {
        background: linear-gradient(165deg, #111329 0%, #1C1B42 55%, #302665 100%);
        border-right: 1px solid #35325F;
    }
    .block-container {
        max-width: 1500px;
        padding-top: 1.2rem;
        padding-bottom: 2rem;
    }
    h1, h2, h3, h4 {
        color: #24243A !important;
        font-family: "Poppins", sans-serif !important;
        letter-spacing: -0.02em;
    }
    p, label, button, input, [data-testid="stMarkdownContainer"] {
        font-family: "Inter", sans-serif !important;
    }
    [data-testid="stSidebar"] h1,
    [data-testid="stSidebar"] h2,
    [data-testid="stSidebar"] h3,
    [data-testid="stSidebar"] p,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] span,
    [data-testid="stSidebar"] div {
        color: #F7F5FF;
    }
    [data-testid="stSidebar"] [data-testid="stPopoverBody"] {
        background: #252447;
        border: 1px solid #4B4678;
        color: #F7F5FF;
    }
    [data-testid="stSidebar"] [data-testid="stPopoverBody"] input,
    [data-testid="stSidebar"] [data-testid="stPopoverBody"] [role="listbox"],
    [data-testid="stSidebar"] [data-testid="stPopoverBody"] [role="option"] {
        background: #191A35;
        color: #FFFFFF;
    }
    [data-testid="stSidebar"] [data-testid="stPopoverButton"],
    [data-testid="stSidebar"] .st-key-reset_filters_button [data-testid="stBaseButton-secondary"] {
        min-height: 2.5rem;
        background: rgba(255, 255, 255, 0.08) !important;
        border: 1px solid rgba(224, 219, 255, 0.24) !important;
        color: #FFFFFF !important;
    }
    [data-testid="stSidebar"] [data-testid="stPopoverButton"] *,
    [data-testid="stSidebar"] .st-key-reset_filters_button [data-testid="stBaseButton-secondary"] * {
        color: #FFFFFF !important;
    }
    [data-testid="stSidebar"] [data-testid="stPopoverButton"]:hover,
    [data-testid="stSidebar"] [data-testid="stPopoverButton"]:focus,
    [data-testid="stSidebar"] [data-testid="stPopoverButton"]:focus-visible,
    [data-testid="stSidebar"] [data-testid="stPopoverButton"]:active,
    [data-testid="stSidebar"] [data-testid="stPopoverButton"][aria-expanded="true"],
    [data-testid="stSidebar"] .st-key-reset_filters_button [data-testid="stBaseButton-secondary"]:hover,
    [data-testid="stSidebar"] .st-key-reset_filters_button [data-testid="stBaseButton-secondary"]:focus,
    [data-testid="stSidebar"] .st-key-reset_filters_button [data-testid="stBaseButton-secondary"]:focus-visible,
    [data-testid="stSidebar"] .st-key-reset_filters_button [data-testid="stBaseButton-secondary"]:active {
        border-color: #22C1DC !important;
        background: rgba(255, 255, 255, 0.14) !important;
        color: #FFFFFF !important;
    }
    [data-testid="stSidebar"] .st-key-page-navigation [role="radiogroup"] {
        gap: 5px;
    }
    [data-testid="stSidebar"] .st-key-page-navigation [role="radiogroup"] label {
        min-height: 2.5rem;
        padding: 0.55rem 0.75rem;
        border-radius: 8px;
        color: #DDD9F5;
        transition: background 160ms ease, color 160ms ease;
    }
    [data-testid="stSidebar"] .st-key-page-navigation [role="radiogroup"] label:has(input:checked) {
        background: rgba(124, 92, 252, 0.28);
        color: #FFFFFF;
    }
    [data-testid="stSidebar"] .st-key-page-navigation [role="radiogroup"] label:hover {
        background: rgba(255, 255, 255, 0.09);
        color: #FFFFFF;
    }
    .owl-brand {
        display: flex;
        align-items: center;
        gap: 0.7rem;
        margin: 0.15rem 0 1.1rem;
        font-family: "Poppins", sans-serif;
        font-size: 1.15rem;
        font-weight: 700;
        letter-spacing: 0.01em;
    }
    .owl-brand svg {
        width: 40px;
        height: 40px;
        flex: none;
    }
    .sidebar-section-label {
        margin: 1rem 0 0.4rem;
        color: #AAA6CB !important;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
    }
    .hero-banner {
        position: relative;
        display: flex;
        min-height: 176px;
        align-items: center;
        justify-content: space-between;
        overflow: hidden;
        margin: 0.4rem 0 1.25rem;
        padding: 1.5rem 2rem;
        border: 1px solid rgba(255, 255, 255, 0.12);
        border-radius: 18px;
        background: linear-gradient(115deg, #111329 0%, #25234E 56%, #392A72 100%);
        box-shadow: 0 12px 28px rgba(27, 25, 66, 0.17);
        animation: fade-in 420ms ease-out both;
    }
    .hero-copy { position: relative; z-index: 1; max-width: 78%; }
    .hero-eyebrow {
        margin-bottom: 0.35rem;
        color: #AFA9DE;
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.13em;
        text-transform: uppercase;
    }
    .hero-title {
        margin: 0;
        color: #FFFFFF !important;
        font-family: "Poppins", sans-serif !important;
        font-size: clamp(1.55rem, 2.8vw, 2.25rem);
        font-weight: 700;
        letter-spacing: -0.03em;
        line-height: 1.2;
    }
    .hero-title-loss { color: #FF8B91 !important; }
    .hero-subtitle {
        margin: 0.55rem 0 0;
        color: #D5D2E9;
        font-size: 0.92rem;
    }
    .hero-sky {
        position: absolute;
        top: 8px;
        right: 28px;
        width: 178px;
        height: 156px;
        opacity: 0.92;
    }
    .hero-moon { animation: moon-float 7s ease-in-out infinite; transform-origin: 50% 50%; }
    .hero-star { animation: star-glow 3.8s ease-in-out infinite; transform-origin: center; }
    .hero-star:nth-of-type(2) { animation-delay: 0.8s; }
    .hero-star:nth-of-type(3) { animation-delay: 1.4s; }
    .metric-card {
        min-height: 164px;
        padding: 15px 16px;
        border: 1px solid #E6E3EF;
        border-radius: 13px;
        background: #FFFFFF;
        box-shadow: 0 3px 12px rgba(43, 37, 80, 0.055);
        animation: fade-in 360ms ease-out both;
        transition: transform 160ms ease, box-shadow 160ms ease;
    }
    .metric-card:hover, .hero-card:hover {
        transform: translateY(-3px);
        box-shadow: 0 9px 22px rgba(43, 37, 80, 0.12);
    }
    .metric-card:nth-child(2) { animation-delay: 55ms; }
    .metric-card:nth-child(3) { animation-delay: 110ms; }
    .metric-heading { display: flex; align-items: center; gap: 0.65rem; }
    .metric-icon {
        display: inline-flex;
        width: 34px;
        height: 34px;
        flex: none;
        align-items: center;
        justify-content: center;
        border-radius: 50%;
        background: linear-gradient(140deg, #FF7A45, #7C5CFC 58%, #22C1DC);
        color: #FFFFFF;
        font-size: 0.82rem;
        font-weight: 700;
        box-shadow: 0 3px 9px rgba(124, 92, 252, 0.22);
    }
    .metric-label {
        color: #73748A;
        font-size: 0.73rem;
        font-weight: 650;
        letter-spacing: 0.03em;
        text-transform: uppercase;
    }
    .metric-value {
        margin-top: 9px;
        overflow: hidden;
        font-family: "Poppins", sans-serif !important;
        font-size: clamp(1.35rem, 1.9vw, 1.8rem);
        font-weight: 700;
        line-height: 1.25;
        text-overflow: clip;
        white-space: nowrap;
    }
    .metric-comparison {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 9px;
        color: #73748A;
        font-size: 0.72rem;
        line-height: 1.3;
    }
    .compare-chip {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 4px 7px;
        border: 1px solid #E8E5F0;
        border-radius: 999px;
        background: #F8F7FB;
    }
    .compare-chip strong, .compare-difference strong {
        color: #24243A;
        font-weight: 650;
    }
    .compare-difference {
        display: flex;
        width: 100%;
        justify-content: space-between;
        padding: 1px 2px 0;
        color: #73748A;
    }
    .hero-card {
        min-height: 140px;
        padding: 17px 18px;
        border: 1px solid #E6E3EF;
        border-top: 3px solid #7C5CFC;
        border-radius: 13px;
        background: #FFFFFF;
        box-shadow: 0 3px 12px rgba(43, 37, 80, 0.055);
        animation: fade-in 360ms ease-out both;
        transition: transform 160ms ease, box-shadow 160ms ease;
    }
    .day-order-result-card {
        margin: 0.25rem 0 1rem;
        padding: 15px 18px;
        border: 1px solid #E6E3EF;
        border-left: 4px solid #7C5CFC;
        border-radius: 12px;
        background: #FFFFFF;
        box-shadow: 0 3px 12px rgba(43, 37, 80, 0.055);
    }
    .day-order-result-title {
        color: #73748A;
        font-size: 0.73rem;
        font-weight: 650;
        letter-spacing: 0.04em;
        text-transform: uppercase;
    }
    .day-order-result-value {
        margin-top: 5px;
        color: #24243A;
        font-family: "Poppins", sans-serif;
        font-size: 1.25rem;
        font-weight: 700;
    }
    .day-order-result-detail {
        margin-top: 5px;
        color: #73748A;
        font-size: 0.82rem;
        line-height: 1.5;
    }
    .hero-label {
        color: #73748A;
        font-size: 0.72rem;
        font-weight: 650;
        letter-spacing: 0.03em;
        text-transform: uppercase;
    }
    .hero-value {
        margin-top: 10px;
        overflow: hidden;
        font-family: "Poppins", sans-serif !important;
        font-size: clamp(1.4rem, 2vw, 1.8rem);
        font-weight: 700;
        line-height: 1.2;
        white-space: nowrap;
        text-overflow: clip;
    }
    .hero-detail {
        margin-top: 8px;
        color: #73748A;
        font-size: 0.79rem;
    }
    .gauge-label {
        margin: 0.25rem 0 0;
        color: #73748A;
        font-size: 0.73rem;
        font-weight: 650;
        letter-spacing: 0.04em;
        text-transform: uppercase;
    }
    .scenario-status {
        display: flex;
        flex-direction: column;
        gap: 3px;
        margin-top: 0.85rem;
        padding-top: 0.7rem;
        border-top: 1px solid #E9E6F0;
    }
    .scenario-status span {
        color: #73748A;
        font-size: 0.68rem;
        font-weight: 600;
        letter-spacing: 0.05em;
        text-transform: uppercase;
    }
    .scenario-status strong {
        font-family: "Poppins", sans-serif;
        font-size: 1.15rem;
        font-weight: 700;
        white-space: nowrap;
    }
    .scenario-status small {
        color: #73748A;
        font-size: 0.72rem;
    }
    .section-heading {
        margin-top: 1.25rem;
        font-family: "Poppins", sans-serif;
    }
    [data-testid="stDataFrame"], [data-testid="stTable"] {
        border: 1px solid #E6E3EF;
        border-radius: 11px;
        background: #FFFFFF;
    }
    @keyframes fade-in {
        from { opacity: 0; transform: translateY(7px); }
        to { opacity: 1; transform: translateY(0); }
    }
    @keyframes moon-float {
        0%, 100% { transform: translateY(0) rotate(-2deg); }
        50% { transform: translateY(-5px) rotate(2deg); }
    }
    @keyframes star-glow {
        0%, 100% { opacity: 0.65; transform: scale(0.94); }
        50% { opacity: 1; transform: scale(1.08); }
    }
    @media (prefers-reduced-motion: reduce) {
        *, *::before, *::after {
            animation-duration: 0.01ms !important;
            animation-iteration-count: 1 !important;
            scroll-behavior: auto !important;
            transition-duration: 0.01ms !important;
        }
    }
    @media (max-width: 1366px) {
        .metric-card { padding: 13px 12px; }
        .metric-comparison { gap: 4px; font-size: 0.68rem; }
        .compare-chip { gap: 4px; padding: 4px 6px; }
    }
    </style>
    """,
    unsafe_allow_html=True,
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
if "filter_reset_generation" not in st.session_state:
    st.session_state["filter_reset_generation"] = 0


def reset_filters() -> None:
    st.session_state["filter_reset_generation"] += 1


filter_widget_keys = {
    key: f"{key}_{st.session_state['filter_reset_generation']}"
    for key in filter_defaults
}
for key, value in filter_defaults.items():
    widget_key = filter_widget_keys[key]
    if widget_key not in st.session_state:
        st.session_state[widget_key] = list(value)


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
    st.markdown(
        """
        <div class="owl-brand">
          <svg viewBox="0 0 64 64" role="img" aria-label="Night Owl">
            <path d="M13 20 8 8l17 8M51 20l5-12-17 8" fill="none"
              stroke="#22C1DC" stroke-width="4" stroke-linecap="round"
              stroke-linejoin="round"/>
            <path d="M12 29c0-12 9-20 20-20s20 8 20 20v10c0 11-9 17-20 17S12 50 12 39V29Z"
              fill="#7C5CFC" stroke="#E9E5FF" stroke-width="2"/>
            <path d="M14 28c5-7 12-7 18 0-2 8-6 12-9 12s-7-4-9-12Z
                     M50 28c-5-7-12-7-18 0 2 8 6 12 9 12s7-4 9-12Z"
              fill="#FFFFFF" stroke="#DAD4FF" stroke-width="1.5"/>
            <circle cx="23" cy="30" r="3" fill="#111329"/>
            <circle cx="41" cy="30" r="3" fill="#111329"/>
            <path d="m29 40 3-3 3 3-3 3-3-3Z" fill="#FF7A45"/>
            <path d="M20 48c4-3 8-3 12 0 4-3 8-3 12 0" fill="none"
              stroke="#E9E5FF" stroke-width="2" stroke-linecap="round"/>
          </svg>
          <span>Night Owl</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    page_labels = {
        "Overview": "◉  Overview",
        "Unit economics": "▤  Unit economics",
        "Experiment": "↗  Experiment",
        "Forecast": "◷  Forecast",
        "Fix the nights": "◒  Fix the nights",
        "Report": "▥  Report",
    }
    selected_page = st.radio(
        "Navigation",
        options=list(page_labels),
        format_func=page_labels.get,
        key="page-navigation",
        label_visibility="collapsed",
    )
    st.markdown('<p class="sidebar-section-label">Filters</p>', unsafe_allow_html=True)
    with st.popover(
        compact_filter_label(
            st.session_state[filter_widget_keys["filter_cities"]],
            all_cities,
            "city",
            "cities",
        ),
        use_container_width=True,
    ):
        selected_cities = st.multiselect(
            "City",
            options=all_cities,
            key=filter_widget_keys["filter_cities"],
        )
    with st.popover(
        compact_filter_label(
            st.session_state[filter_widget_keys["filter_hour_bands"]],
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
            key=filter_widget_keys["filter_hour_bands"],
        )
    with st.popover(
        compact_filter_label(
            st.session_state[filter_widget_keys["filter_weeks"]],
            all_weeks,
            "week",
            "weeks",
        ),
        use_container_width=True,
    ):
        selected_weeks = st.multiselect(
            "Week",
            options=all_weeks,
            format_func=format_week_label,
            key=filter_widget_keys["filter_weeks"],
        )
    with st.popover(
        compact_filter_label(
            st.session_state[filter_widget_keys["filter_groups"]],
            all_groups,
            "group",
            "groups",
        ),
        use_container_width=True,
    ):
        selected_groups = st.multiselect(
            "Experiment group",
            options=all_groups,
            format_func=lambda group: GROUP_LABELS.get(group, group),
            key=filter_widget_keys["filter_groups"],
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

if selected_page != "Report":
    st.markdown(
        f"""
        <section class="hero-banner">
          <div class="hero-copy">
            <div class="hero-eyebrow">Night operations · India</div>
            <h2 class="{hero_title_class}">{hero_title}</h2>
            <p class="hero-subtitle">{hero_subtitle}</p>
          </div>
          <svg class="hero-sky" viewBox="0 0 180 160" aria-hidden="true">
            <g class="hero-moon">
              <path d="M111 29c-5 19 8 37 28 40-7 8-17 13-29 11-18-3-30-20-27-38 2-11 9-20 19-25 3-1 6 5 9 12Z"
                fill="#FF7A45" opacity=".95"/>
              <path d="M97 38c-4 16 7 31 23 34-6 6-14 9-23 8-15-2-25-16-23-31 1-9 7-16 15-20 3-1 6 4 8 9Z"
                fill="#F4F2FF"/>
            </g>
            <path class="hero-star" d="m48 37 3 8 8 3-8 3-3 8-3-8-8-3 8-3 3-8Z" fill="#22C1DC"/>
            <path class="hero-star" d="m145 91 2.5 6 6 2.5-6 2.5-2.5 6-2.5-6-6-2.5 6-2.5 2.5-6Z" fill="#FF7A45"/>
            <circle class="hero-star" cx="62" cy="112" r="3" fill="#B6A7FF"/>
            <circle cx="143" cy="31" r="2" fill="#F4F2FF" opacity=".8"/>
            <circle cx="34" cy="82" r="2" fill="#F4F2FF" opacity=".65"/>
            <path d="M26 135c29-18 57-19 87-3 18 10 31 11 46 5" fill="none"
              stroke="#7C5CFC" stroke-width="1.5" opacity=".55"/>
          </svg>
        </section>
        """,
        unsafe_allow_html=True,
    )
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
        format_count(int(round(break_even_orders))) if break_even_orders is not None else "N/A",
        (
            f"Actual {format_count(len(selected_night_orders))} / Needed "
            f"{format_count(int(round(break_even_orders)))}"
            if break_even_orders is not None
            else "Pre-store margin must be positive"
        ),
    )
    if break_even_orders is not None:
        gauge_max = max(float(break_even_orders), float(len(selected_night_orders)), 1.0)
        break_even_gauge = go.Figure(
            go.Indicator(
                mode="gauge",
                value=float(len(selected_night_orders)),
                gauge={
                    "axis": {
                        "range": [0, gauge_max],
                        "tickformat": ",.0f",
                        "tickfont": {"color": MUTED_COLOR, "size": 10},
                    },
                    "bar": {"color": VIOLET_COLOR, "thickness": 0.52},
                    "bgcolor": "#F1EFF8",
                    "borderwidth": 0,
                    "steps": [
                        {
                            "range": [
                                0,
                                min(float(len(selected_night_orders)), gauge_max),
                            ],
                            "color": "#D9F5F5",
                        },
                        {
                            "range": [
                                min(float(len(selected_night_orders)), gauge_max),
                                gauge_max,
                            ],
                            "color": "#F2EFFC",
                        },
                    ],
                    "threshold": {
                        "line": {"color": ORANGE_COLOR, "width": 3},
                        "thickness": 0.8,
                        "value": float(break_even_orders),
                    },
                },
            )
        )
        break_even_gauge.update_layout(
            height=100,
            margin={"l": 24, "r": 24, "t": 5, "b": 8},
            paper_bgcolor="#FFFFFF",
        )
        st.markdown(
            '<p class="gauge-label">Night orders progress to break-even</p>',
            unsafe_allow_html=True,
        )
        st.plotly_chart(
            break_even_gauge,
            width="stretch",
            config=PLOTLY_CONFIG,
            key="break-even-progress",
        )

    if len(selected_groups) == 1:
        st.info(
            "Night store cost is shared across both groups, so single-group margin "
            "and break-even are partial."
        )

def render_day_order_result() -> None:
    st.markdown("#### Day orders by night-user segment")
    if not DAY_ORDERS_RESULT.exists():
        st.info("Run src/06_day_orders.py to generate the day-order result.")
        return

    result_frame = load_csv_data(
        str(DAY_ORDERS_RESULT),
        DAY_ORDERS_RESULT.stat().st_mtime_ns,
    )
    required = {
        "night_users",
        "other_users",
        "night_pre_mean",
        "night_post_mean",
        "night_change",
        "other_pre_mean",
        "other_post_mean",
        "other_change",
        "difference_in_change",
        "ci_low",
        "ci_high",
        "p_value",
    }
    missing = required - set(result_frame.columns)
    if missing:
        st.error(
            "Day-order result data is missing columns: "
            + ", ".join(sorted(missing))
        )
        return
    if len(result_frame) != 1:
        st.error("Day-order result data must contain exactly one summary row.")
        return

    result = result_frame.iloc[0]
    p_value_text = (
        "<0.001" if float(result["p_value"]) < 0.001
        else f"{float(result['p_value']):.3g}"
    )
    st.markdown(
        f"""
        <div class="day-order-result-card">
          <div class="day-order-result-title">
            Difference in change · night users minus other assigned users
          </div>
          <div class="day-order-result-value">
            {float(result["difference_in_change"]):+,.3f} day orders / user
          </div>
          <div class="day-order-result-detail">
            95% CI [{float(result["ci_low"]):+,.3f},
            {float(result["ci_high"]):+,.3f}] · Welch p={p_value_text}
          </div>
          <div class="day-order-result-detail">
            Night users ({format_count(int(result["night_users"]))}):
            {float(result["night_pre_mean"]):,.3f} before →
            {float(result["night_post_mean"]):,.3f} since launch
            ({float(result["night_change"]):+,.3f});
            other users ({format_count(int(result["other_users"]))}):
            {float(result["other_pre_mean"]):,.3f} →
            {float(result["other_post_mean"]):,.3f}
            ({float(result["other_change"]):+,.3f}).
            Includes all assigned users, including those with zero orders.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        "This is an observed comparison by post-launch night-user status, not a "
        "randomized estimate of the effect of ordering at night."
    )


def render_overview() -> None:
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
        metric_columns = [*st.columns(3), *st.columns(3)]
        metric_card(
            metric_columns[0],
            "Orders",
            format_count(order_count),
            icon="#",
            **order_comparison,
        )
        metric_card(
            metric_columns[1],
            "GMV",
            format_rupees(total_gmv),
            icon="₹",
            **gmv_comparison,
        )
        metric_card(
            metric_columns[2],
            "AOV",
            format_rupees(average_order_value),
            icon="↗",
            **aov_comparison,
        )
        metric_card(
            metric_columns[3],
            "Margin / order",
            format_rupees(average_margin),
            icon="±",
            is_loss=average_margin < 0,
            **margin_comparison,
        )
        metric_card(
            metric_columns[4],
            "Repeat rate",
            format_percent(selected_repeat_rate),
            icon="↻",
            **repeat_comparison,
        )
        metric_card(
            metric_columns[5],
            "On-time",
            format_percent(on_time_rate),
            icon="✓",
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
    render_day_order_result()

def render_forecast() -> None:
    st.subheader("Four-week night-order forecast by city")
    st.caption(
        "Forecasts use each city's average night orders over the latest four "
        "observed post-launch weeks. Sidebar filters do not change these values."
    )
    if not FORECAST_DATA.exists():
        st.error("Forecast data is missing. Run src/07_forecast.py first.")
        return

    forecast = load_csv_data(
        str(FORECAST_DATA),
        FORECAST_DATA.stat().st_mtime_ns,
    )
    required = {
        "city",
        "forecast_week",
        "week_start",
        "forecast_night_orders",
    }
    missing = required - set(forecast.columns)
    if missing:
        st.error(
            "Forecast data is missing columns: " + ", ".join(sorted(missing))
        )
        return
    if forecast.empty:
        st.info("The forecast file has no city-week rows.")
        return

    forecast["forecast_week"] = forecast["forecast_week"].astype(int)
    forecast["week_start"] = pd.to_datetime(forecast["week_start"])
    forecast["forecast_night_orders"] = pd.to_numeric(
        forecast["forecast_night_orders"],
        errors="raise",
    )
    forecast = forecast.sort_values(["forecast_week", "city"])
    forecast["week_label"] = forecast["week_start"].map(
        lambda value: f"{value.day} {value.strftime('%b')}"
    )
    city_summary = (
        forecast.groupby("city", as_index=False)
        .agg(forecast_night_orders=("forecast_night_orders", "mean"))
        .sort_values("forecast_night_orders")
    )
    forecast_chart = px.bar(
        city_summary,
        x="forecast_night_orders",
        y="city",
        orientation="h",
        text="forecast_night_orders",
        color="city",
        category_orders={"city": city_summary["city"].tolist()},
        color_discrete_sequence=[VIOLET_COLOR, TEAL_COLOR, ORANGE_COLOR, "#6077D9"],
        labels={
            "forecast_night_orders": "Average weekly forecast night orders",
            "city": "City",
        },
        title="Average weekly forecast night orders by city",
    )
    forecast_chart.update_traces(
        texttemplate="%{text:,.2f}",
        textposition="outside",
        cliponaxis=False,
        hovertemplate=(
            "<b>%{y}</b><br>Average weekly forecast: %{x:,.2f}"
            " night orders<extra></extra>"
        ),
    )
    forecast_chart.update_layout(
        showlegend=False,
        bargap=0.38,
        barcornerradius=6,
        margin={"l": 20, "r": 55, "t": 82, "b": 35},
    )
    forecast_chart.update_xaxes(
        title="Average weekly forecast night orders",
        tickformat=",.0f",
    )
    forecast_chart.update_yaxes(title="", categoryorder="total ascending")
    st.plotly_chart(
        style_plot(forecast_chart, height=370),
        width="stretch",
        config=PLOTLY_CONFIG,
        key="forecast-night-orders",
    )
    first_week = int(forecast["forecast_week"].min())
    last_week = int(forecast["forecast_week"].max())
    st.caption(
        f"Takeaway: each city's weekly forecast stays flat by design, using "
        f"the same trailing four-week average. Backtest details are "
        f"in reports/forecast.md (post-launch weeks {first_week}-{last_week} "
        "are forecast periods)."
    )

    table = forecast[["city", "week_label", "forecast_night_orders"]].copy()
    table["forecast_night_orders"] = table["forecast_night_orders"].map(
        lambda value: format_count(float(value))
    )
    table = table.rename(
        columns={
            "city": "City",
            "week_label": "Week starting",
            "forecast_night_orders": "Forecast night orders",
        }
    )
    st.dataframe(table, hide_index=True, width="stretch")


def render_unit_economics() -> None:
    st.subheader("Per-order economics")
    if filtered.empty:
        st.info("No delivered orders match the selected filters.")
    else:
        economics_table = (
            filtered.groupby(["city", "hour_band"], as_index=False)
            .agg(
                orders=("customer_id", "size"),
                night_store_cost_per_order=("night_store_cost", "mean"),
                margin_per_order=("margin", "mean"),
                gmv_per_order=("gmv", "mean"),
                discount_per_order=("discount", "mean"),
                net_revenue_per_order=("net_revenue", "mean"),
                rider_cost_per_order=("rider_cost", "mean"),
                packaging_per_order=("packaging", "mean"),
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

def render_experiment() -> None:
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
            line={"shape": "spline", "width": 2.5},
            fill="tozeroy",
            hovertemplate=(
                "<b>%{fullData.name}</b><br>Week: %{x}"
                "<br>Orders / assigned user: %{y:.4f}"
                "<br>Night orders: %{customdata[0]:,.0f}<extra></extra>"
            ),
        )
        for trace in experiment_chart.data:
            gradient_color = (
                "rgba(124,92,252,0.24)"
                if trace.name == GROUP_LABELS[GROUP_FREE]
                else "rgba(34,193,220,0.24)"
            )
            trace.fillgradient = {
                "type": "vertical",
                "colorscale": [[0, "rgba(255,255,255,0)"], [1, gradient_color]],
            }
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

def render_report() -> None:
    st.subheader("Report")
    tab_labels = [
        "CFO memo",
        "Data quality",
        "Unit economics",
        "12 questions",
        "Experiment",
        "AI judgment",
    ]
    tabs = st.tabs(tab_labels)

    for tab, label in zip(tabs, tab_labels):
        with tab:
            report_file = REPORT_FILES[label]
            if not report_file.exists():
                st.error(f"Report file is missing: {report_file}")
                continue

            try:
                report_text = report_file.read_text(encoding="utf-8")
            except UnicodeDecodeError as error:
                st.error(f"{report_file.name} is not valid UTF-8: {error}")
                continue

            if label == "Experiment":
                report_text = report_text.replace(
                    "\n![Weekly night orders per assigned user](novelty.png)\n",
                    "\n",
                )
            st.markdown(report_text, unsafe_allow_html=True)
            if label == "Experiment" and NOVELTY_CHART.exists():
                st.image(
                    NOVELTY_CHART,
                    caption="Weekly night orders per assigned user",
                    width="stretch",
                )

def render_fix_nights() -> None:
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
        margin_comparison_rows = []
        scenario_columns = st.columns(4)

        for index, city in enumerate(all_cities):
            city_orders = launch_nights.loc[launch_nights["city"] == city]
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
                keys["waiver"]: "Current mix",
                keys["stores"]: default_stores,
                keys["kept"]: 100,
                keys["rider"]: default_rider,
                keys["store_cost"]: 2300.0,
            }
            for key, value in defaults.items():
                if key not in st.session_state:
                    st.session_state[key] = value
            old_waiver_values = {"On": "Current mix", "Off": "No fee waiver"}
            if st.session_state[keys["waiver"]] in old_waiver_values:
                st.session_state[keys["waiver"]] = old_waiver_values[
                    st.session_state[keys["waiver"]]
                ]

            with scenario_columns[index]:
                with st.container(
                    border=True,
                    key=f"scenario-card-{city.lower()}",
                ):
                    st.markdown(f"**{city}**")
                    delivery_option = st.selectbox(
                        "Delivery option",
                        options=["Current mix", "No fee waiver"],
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
                    scenario_status = st.empty()

            total_store_cost = float(store_cost) * stores_open * NIGHTS_SINCE_LAUNCH
            option_inputs = (
                ("Current mix", city_orders, float(len(city_orders))),
                (
                    "No fee waiver",
                    control_orders,
                    float(len(control_orders)) * control_scale,
                ),
            )
            option_results = {}
            for option, source_orders, baseline_orders in option_inputs:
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
                margin_per_order = (
                    margin_before_store_cost - total_store_cost / expected_kept_orders
                    if expected_kept_orders > 0
                    else None
                )
                option_results[option] = {
                    "baseline_orders": baseline_orders,
                    "expected_kept_orders": expected_kept_orders,
                    "margin_before_store_cost": margin_before_store_cost,
                    "margin_per_order": margin_per_order,
                }
                margin_comparison_rows.append(
                    {
                        "City": city,
                        "Option": option,
                        "Margin / order": margin_per_order,
                    }
                )

            selected_result = option_results[delivery_option]
            baseline_orders = selected_result["baseline_orders"]
            expected_kept_orders = selected_result["expected_kept_orders"]
            margin_before_store_cost = selected_result["margin_before_store_cost"]
            margin_per_order = selected_result["margin_per_order"]
            total_margin = (
                margin_before_store_cost * expected_kept_orders - total_store_cost
            )
            break_even_orders = (
                total_store_cost / margin_before_store_cost
                if margin_before_store_cost > 0
                else None
            )
            scenario_is_profitable = (
                margin_per_order is not None and margin_per_order >= 0
            )
            scenario_color = "#24A879" if scenario_is_profitable else LOSS_COLOR
            scenario_status.markdown(
                f"""
                <style>
                .st-key-scenario-card-{city.lower()} {{
                    border-color: {scenario_color} !important;
                    box-shadow: 0 4px 16px {scenario_color}22;
                }}
                </style>
                <div class="scenario-status" style="color:{scenario_color}">
                  <span>Projected margin / order</span>
                  <strong>{format_rupees(margin_per_order) if margin_per_order is not None else "N/A"}</strong>
                  <small>{"Profitable" if scenario_is_profitable else "Loss-making"}</small>
                </div>
                """,
                unsafe_allow_html=True,
            )
            scenario_rows.append(
                {
                    "City": city,
                    "Delivery option": delivery_option,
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
        st.markdown("#### Margin / order by city and option")
        margin_comparison_display = pd.DataFrame(margin_comparison_rows)
        margin_comparison_display["Margin / order"] = margin_comparison_display[
            "Margin / order"
        ].map(
            lambda value: (
                format_rupees(float(value)) if pd.notna(value) else "N/A"
            )
        )
        st.dataframe(margin_comparison_display, hide_index=True, width="stretch")
        st.caption(
            "Break-even orders are retained orders needed to cover fixed store cost; "
            "a non-positive margin before store cost cannot break even."
        )
        st.markdown("#### Assumptions")
        st.caption(
            f"Current mix uses all Free delivery and Control night orders since "
            f"28 Sep 2026, including their GMV, discount, and delivery fee. "
            f"No fee waiver uses Control night orders scaled by all assigned users / "
            f"Control users "
            f"({format_count(all_assigned_users)} / {format_count(control_users)}). "
            "GMV, discount, and delivery fee are averaged over each option's source "
            "orders. "
            "Night store cost is the selected cost per store-night × stores open × "
            f"{NIGHTS_SINCE_LAUNCH} nights. Rider cost is set per city; packaging "
            "is fixed at ₹7/order. Orders kept scales the baseline before fixed "
            "store cost is allocated."
        )


if selected_page == "Overview":
    render_overview()
elif selected_page == "Unit economics":
    render_unit_economics()
elif selected_page == "Experiment":
    render_experiment()
elif selected_page == "Forecast":
    render_forecast()
elif selected_page == "Report":
    render_report()
else:
    render_fix_nights()
