"""Plotly charts of the RackCast app.

Pure functions: data in, figure out, so they can be tested without
Streamlit. The colors are the validated palette of models/plotting.py: a
fixed categorical order, one-hue sequential ramp, a diverging ramp with a
neutral midpoint, and reserved status colors that always come with a label.
"""

from __future__ import annotations

import os

import pandas as pd
import plotly.graph_objects as go

from models.plotting import (
    BRAND_DARK,
    CATEGORICAL,
    DOMAIN_COLORS,
    GRID,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)

SEQUENTIAL_SCALE = ["#cce3fd", "#84b9f3", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
DIVERGING_NEGATIVE = "#c42f30"
DIVERGING_POSITIVE = "#1757ac"
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}
# Risk levels and grid statuses as status colors (always shown with their label).
LEVEL_STATUS = {"low": "good", "medium": "warning", "high": "critical",
                "enough": "good", "limited": "warning", "insufficient": "critical"}
LEVEL_ICON = {"good": "✅", "warning": "⚠️", "serious": "🟠", "critical": "⛔"}
FONT = "DM Sans, Inter, system-ui, sans-serif"
# Base map under the municipalities. "carto-positron" loads light map tiles
# from the Internet; set RACKCAST_MAP_STYLE=white-bg to work offline.
MAP_STYLE = os.environ.get("RACKCAST_MAP_STYLE", "carto-positron")


def status_label(level: str) -> str:
    """Icon and text for a level, so the color never carries it alone."""
    return f"{LEVEL_ICON[LEVEL_STATUS.get(level, 'warning')]} {level}"


def _layout(figure: go.Figure, title: str | None = None, height: int = 380) -> go.Figure:
    figure.update_layout(
        title={"text": title, "font": {"size": 15, "color": TEXT_PRIMARY}, "x": 0, "xanchor": "left"} if title else None,
        font={"family": FONT, "size": 12, "color": TEXT_SECONDARY},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin={"l": 10, "r": 10, "t": 50 if title else 10, "b": 10},
        # Legends sit under the plot, so long series names never cover the title.
        hoverlabel={"bgcolor": "white", "font": {"family": FONT, "color": TEXT_PRIMARY}},
        legend={"orientation": "h", "yanchor": "top", "y": -0.15, "x": 0, "title": None},
    )
    figure.update_xaxes(showgrid=False, linecolor="#c2c2c2", zeroline=False)
    figure.update_yaxes(gridcolor=GRID, zeroline=False, linecolor="#c2c2c2")
    return figure


def score_map(frame: pd.DataFrame, value: str, title: str, highlight: str | None = None,
              value_label: str = "Viability score") -> go.Figure:
    """Municipalities as dots on a map, colored by ``value`` (0-100).

    ``frame`` needs municipality, latitude, longitude and ``value``. Low
    scores are drawn first so the best municipalities stay on top.
    """
    data = frame.dropna(subset=["latitude", "longitude"]).sort_values(value)
    # Most scores sit between 40 and 80: the color scale spans the 1st to
    # 99th percentiles so differences between municipalities stay visible.
    low, high = (float(data[value].quantile(q)) for q in (0.01, 0.99)) if len(data) > 1 else (0.0, 100.0)
    figure = go.Figure(
        go.Scattermap(
            lat=data["latitude"],
            lon=data["longitude"],
            mode="markers",
            marker={"size": 6, "color": data[value], "colorscale": SEQUENTIAL_SCALE, "cmin": low, "cmax": high,
                    "colorbar": {"title": {"text": value_label}, "thickness": 12, "len": 0.6}},
            text=data["municipality"],
            customdata=data[[value]].to_numpy(),
            hovertemplate="<b>%{customdata[0]:.1f}</b> %{text}<extra></extra>",
            name=value_label,
            showlegend=False,
        )
    )
    if highlight is not None and highlight in frame.index:
        row = frame.loc[highlight]
        figure.add_trace(
            go.Scattermap(
                lat=[row["latitude"]], lon=[row["longitude"]], mode="markers+text",
                marker={"size": 16, "color": BRAND_DARK}, text=[row["municipality"]], textposition="top right",
                textfont={"color": TEXT_PRIMARY, "size": 13}, hoverinfo="skip", showlegend=False,
            )
        )
    figure.update_layout(map={"style": MAP_STYLE, "center": {"lat": 39.6, "lon": -4.0}, "zoom": 4.4})
    return _layout(figure, title, height=560)


def domain_bars(scores: pd.Series, labels: dict[str, str], title: str) -> go.Figure:
    """Score (0-100) of each domain, one bar per domain in its own color."""
    domains = list(labels)
    values = [scores[f"{domain}_score"] for domain in domains]
    figure = go.Figure(
        go.Bar(
            x=values, y=[labels[d] for d in domains], orientation="h",
            marker={"color": [DOMAIN_COLORS[d] for d in domains], "cornerradius": 4},
            text=[f"{value:.0f}" for value in values], textposition="outside",
            textfont={"color": TEXT_PRIMARY},
            hovertemplate="<b>%{x:.1f}</b> %{y}<extra></extra>",
        )
    )
    figure.update_xaxes(range=[0, 110], title="Score (0 = worst in Spain, 100 = best)")
    figure.update_yaxes(autorange="reversed", showgrid=False)
    return _layout(figure, title, height=330)


def shap_bars(drivers: pd.DataFrame, title: str, top: int = 10) -> go.Figure:
    """The indicators that move the market-fit probability most (SHAP)."""
    data = drivers[drivers["shap_value"] != 0].head(top).iloc[::-1]
    colors = [DIVERGING_POSITIVE if value > 0 else DIVERGING_NEGATIVE for value in data["shap_value"]]
    figure = go.Figure(
        go.Bar(
            x=data["shap_value"], y=data["label"], orientation="h", marker={"color": colors, "cornerradius": 4},
            customdata=data[["feature_value"]].to_numpy(),
            hovertemplate="<b>%{x:+.3f}</b> log-odds<br>%{y}: %{customdata[0]:,.2f}<extra></extra>",
        )
    )
    figure.add_vline(x=0, line_color="#c2c2c2", line_width=1)
    figure.update_xaxes(title="Effect on the market-fit log-odds")
    figure.update_yaxes(showgrid=False)
    return _layout(figure, title, height=max(220, 40 * len(data) + 90))


def fan_chart(history: pd.Series, forecast: pd.DataFrame, title: str, unit: str, scale: float = 1.0,
              color: str = CATEGORICAL[0]) -> go.Figure:
    """History as a line, the forecast as a dashed median with 80 % and 95 % bands."""
    figure = go.Figure()
    future = forecast.sort_values("period")
    x = list(future["period"])
    for level, opacity in (("95", 0.15), ("80", 0.3)):
        figure.add_trace(
            go.Scatter(
                x=x + x[::-1],
                y=list(future[f"upper_{level}"] / scale) + list(future[f"lower_{level}"] / scale)[::-1],
                fill="toself", fillcolor=_rgba(color, opacity), line={"width": 0}, hoverinfo="skip",
                name=f"{level} % interval",
            )
        )
    figure.add_trace(
        go.Scatter(x=history.index, y=history / scale, mode="lines", line={"color": color, "width": 2},
                   name="Observed", hovertemplate=f"<b>%{{y:,.2f}}</b> {unit}<br>%{{x|%Y-%m}}<extra></extra>")
    )
    figure.add_trace(
        go.Scatter(
            x=x, y=future["value"] / scale, mode="lines", line={"color": color, "width": 2, "dash": "dash"},
            name="Forecast (median)",
            customdata=(future[["lower_95", "upper_95"]] / scale).to_numpy(),
            hovertemplate=(f"<b>%{{y:,.2f}}</b> {unit}<br>95 %: %{{customdata[0]:,.2f}}-%{{customdata[1]:,.2f}}"
                           "<br>%{x|%Y-%m}<extra></extra>"),
        )
    )
    figure.update_yaxes(title=unit)
    figure.update_layout(hovermode="x unified")
    return _layout(figure, title)


def cost_range_chart(outlook: pd.DataFrame, title: str) -> go.Figure:
    """Yearly operating cost (million EUR): electricity with its 80 % range, staff and other costs."""
    years = list(outlook.index)
    low = (outlook["electricity_cost_low_eur"] + outlook["staff_cost_eur"] + outlook["other_cost_eur"]) / 1e6
    high = (outlook["electricity_cost_high_eur"] + outlook["staff_cost_eur"] + outlook["other_cost_eur"]) / 1e6
    figure = go.Figure()
    figure.add_trace(go.Scatter(x=years + years[::-1], y=list(high) + list(low)[::-1], fill="toself",
                                fillcolor=_rgba(CATEGORICAL[1], 0.2), line={"width": 0}, hoverinfo="skip",
                                name="80 % price range"))
    figure.add_trace(go.Scatter(x=years, y=outlook["operating_cost_eur"] / 1e6, mode="lines+markers",
                                line={"color": CATEGORICAL[1], "width": 2}, marker={"size": 8},
                                name="Operating cost",
                                hovertemplate="<b>%{y:,.1f}</b> M EUR<br>%{x}<extra></extra>"))
    figure.add_trace(go.Scatter(x=years, y=outlook["revenue_eur"] / 1e6, mode="lines",
                                line={"color": CATEGORICAL[2], "width": 2}, name="Revenue",
                                hovertemplate="<b>%{y:,.1f}</b> M EUR<br>%{x}<extra></extra>"))
    _mark_extrapolated(figure, outlook)
    figure.update_yaxes(title="Million EUR per year", rangemode="tozero")
    figure.update_layout(hovermode="x unified")
    return _layout(figure, title)


def emissions_chart(outlook: pd.DataFrame, title: str) -> go.Figure:
    """Yearly carbon footprint (market-based) with its 80 % range, and indirect emissions."""
    years = list(outlook.index)
    figure = go.Figure()
    figure.add_trace(go.Scatter(x=years + years[::-1],
                                y=list(outlook["carbon_footprint_high_t"]) + list(outlook["carbon_footprint_low_t"])[::-1],
                                fill="toself", fillcolor=_rgba(CATEGORICAL[3], 0.25), line={"width": 0},
                                hoverinfo="skip", name="80 % range"))
    figure.add_trace(go.Scatter(x=years, y=outlook["carbon_footprint_t"], mode="lines+markers",
                                line={"color": CATEGORICAL[3], "width": 2}, marker={"size": 8},
                                name="Carbon footprint (after renewable purchases)",
                                hovertemplate="<b>%{y:,.0f}</b> t CO2-eq<br>%{x}<extra></extra>"))
    figure.add_trace(go.Scatter(x=years, y=outlook["indirect_emissions_t"], mode="lines",
                                line={"color": CATEGORICAL[0], "width": 2},
                                name="Indirect emissions (all grid energy)",
                                hovertemplate="<b>%{y:,.0f}</b> t CO2-eq<br>%{x}<extra></extra>"))
    _mark_extrapolated(figure, outlook)
    figure.update_yaxes(title="t CO2-eq per year", rangemode="tozero")
    figure.update_layout(hovermode="x unified")
    return _layout(figure, title)


def accuracy_bars(accuracy: pd.DataFrame, title: str) -> go.Figure:
    """Backtest MAPE of every method; the selected one in the brand color."""
    data = accuracy.sort_values("mape_pct", ascending=False)
    figure = go.Figure(
        go.Bar(
            x=data["mape_pct"], y=data["method"], orientation="h",
            marker={"color": [CATEGORICAL[0] if chosen else "#b0b8bc" for chosen in data["selected"]],
                    "cornerradius": 4},
            text=[f"{value:.2f} %" + (" (selected)" if chosen else "")
                  for value, chosen in zip(data["mape_pct"], data["selected"], strict=True)],
            textposition="outside", textfont={"color": TEXT_PRIMARY},
            hovertemplate="<b>%{x:.2f} %</b> MAPE<br>%{y}<extra></extra>",
        )
    )
    figure.update_xaxes(title="Backtest MAPE (%)", range=[0, data["mape_pct"].max() * 1.7])
    figure.update_yaxes(showgrid=False)
    return _layout(figure, title, height=80 + 45 * len(data))


def _mark_extrapolated(figure: go.Figure, outlook: pd.DataFrame) -> None:
    """Shade the years after the forecast horizon, where values are held."""
    held = outlook.index[outlook["extrapolated"]]
    if len(held):
        figure.add_vrect(x0=held[0] - 0.5, x1=held[-1] + 0.5, fillcolor="#efefef", opacity=0.6, line_width=0,
                         annotation_text="beyond the forecast: last year held", annotation_position="top left",
                         annotation_font={"size": 11, "color": TEXT_SECONDARY}, layer="below")


def _rgba(hex_color: str, alpha: float) -> str:
    hex_color = hex_color.lstrip("#")
    red, green, blue = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({red},{green},{blue},{alpha})"
