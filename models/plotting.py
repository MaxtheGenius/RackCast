"""Shared chart style and map helpers for the RackCast notebooks (matplotlib)."""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

# Brand colors and the chart palette. Categorical slots follow a fixed order
# validated for color-vision deficiencies; the sequential ramp is one hue,
# light to dark; the diverging ramp has a neutral gray midpoint.
BRAND_DARK = "#0B3C49"
TEXT_PRIMARY = "#191919"
TEXT_SECONDARY = "#666666"
GRID = "#E4E4E4"
CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQUENTIAL = LinearSegmentedColormap.from_list(
    "rackcast_blue", ["#cce3fd", "#84b9f3", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
)
DIVERGING = LinearSegmentedColormap.from_list("rackcast_diverging", ["#1757ac", "#84b9f3", "#efefef", "#f39a9a", "#c42f30"])

DOMAIN_COLORS = dict(
    zip(
        ("energy", "connectivity", "water", "climate", "land", "risk", "socioeconomic", "environmental"),
        CATEGORICAL,
        strict=True,
    )
)

# The Canary Islands are drawn in an inset next to the peninsula, as in
# official maps: shifted east and north by these degrees.
CANARY_SHIFT = (5.5, 7.0)
CANARY_LONGITUDE_LIMIT = -12.0


def apply_style() -> None:
    """Thin marks, recessive grid and axes, readable text."""
    plt.rcParams.update(
        {
            "figure.dpi": 110,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": GRID,
            "axes.labelcolor": TEXT_SECONDARY,
            "axes.titlecolor": TEXT_PRIMARY,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "axes.labelsize": 9,
            "axes.grid": True,
            "axes.grid.axis": "x",
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 0.6,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "xtick.color": TEXT_SECONDARY,
            "ytick.color": TEXT_SECONDARY,
            "xtick.labelsize": 8,
            "ytick.labelsize": 8,
            "legend.frameon": False,
            "legend.fontsize": 8,
            "font.size": 9,
        }
    )


def map_coordinates(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Longitudes and latitudes with the Canary Islands moved into the inset."""
    longitude = frame["longitude"].to_numpy(dtype=float).copy()
    latitude = frame["latitude"].to_numpy(dtype=float).copy()
    canary = longitude < CANARY_LONGITUDE_LIMIT
    longitude[canary] += CANARY_SHIFT[0]
    latitude[canary] += CANARY_SHIFT[1]
    return longitude, latitude


def spain_map(
    ax: plt.Axes,
    frame: pd.DataFrame,
    values: pd.Series | np.ndarray,
    title: str,
    cmap=SEQUENTIAL,
    label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    point_size: float = 3.0,
) -> None:
    """Municipal centroids colored by ``values`` (missing values in light gray)."""
    longitude, latitude = map_coordinates(frame)
    values = np.asarray(values, dtype=float)
    missing = np.isnan(values)
    ax.scatter(longitude[missing], latitude[missing], s=point_size, color="#D9D9D9", linewidths=0)
    order = np.argsort(values[~missing])  # high values drawn on top
    points = ax.scatter(
        longitude[~missing][order],
        latitude[~missing][order],
        c=values[~missing][order],
        s=point_size,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        linewidths=0,
    )
    _frame_map(ax, title)
    colorbar = plt.colorbar(points, ax=ax, shrink=0.7, pad=0.01)
    colorbar.outline.set_visible(False)
    colorbar.ax.tick_params(labelsize=7, colors=TEXT_SECONDARY)
    if label:
        colorbar.set_label(label, fontsize=8, color=TEXT_SECONDARY)


def _frame_map(ax: plt.Axes, title: str) -> None:
    left, bottom = -18.3 + CANARY_SHIFT[0], 27.5 + CANARY_SHIFT[1]
    ax.add_patch(
        plt.Rectangle((left, bottom), 5.0, 2.2, fill=False, edgecolor=GRID, linewidth=0.8)
    )
    ax.set_xlim(-13.0, 4.6)
    ax.set_ylim(34.2, 44.0)
    ax.set_aspect(1.25)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.grid(False)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title(title)


def fan_chart(
    ax: plt.Axes,
    history: pd.Series,
    forecast: pd.DataFrame,
    color: str = CATEGORICAL[0],
    label: str | None = None,
    scale: float = 1.0,
) -> None:
    """History as a solid line, the forecast as a dashed one with its intervals.

    ``forecast`` has the ``period``, ``value`` and ``lower_/upper_80`` and
    ``_95`` columns of ``fact_forecast``; ``scale`` divides every value (for
    example 1e6 to plot MWh as TWh). The 95 % band is lighter than the 80 %
    one; the dashed line starts at the last observation so the two connect.
    """
    forecast = forecast.sort_values("period")
    periods = pd.to_datetime(forecast["period"])
    ax.fill_between(periods, forecast["lower_95"] / scale, forecast["upper_95"] / scale, color=color, alpha=0.12, lw=0)
    ax.fill_between(periods, forecast["lower_80"] / scale, forecast["upper_80"] / scale, color=color, alpha=0.25, lw=0)
    ax.plot(history.index, history.to_numpy() / scale, color=color, lw=2, label=label)
    joined_periods = [history.index[-1], *periods]
    joined_values = [history.iloc[-1] / scale, *(forecast["value"] / scale)]
    ax.plot(joined_periods, joined_values, color=color, lw=2, ls=(0, (4, 2)))
    ax.axvline(history.index[-1], color=GRID, lw=1, zorder=0)
    ax.grid(axis="y")
    ax.grid(axis="x", visible=False)
