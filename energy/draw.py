"""Draw a chart as a picture. The numbers come from the Excel tables, never from the AI."""

import hashlib
import re
import textwrap
from dataclasses import dataclass, replace
from pathlib import Path

from matplotlib.figure import Figure

from energy.documents import DATA_DIR

CHART_DIR = DATA_DIR / "charts"

# These colours were checked: people with colour blindness can tell neighbours apart.
COLORS = [
    "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647",
]
# Each fuel always has the same colour, in every chart.
FUELS = [
    "Nuclear", "Gas/Oil|Natural Gas", "Hydroelectric", "Wind|Non-Hydro Renewables", "Solar",
    "Bioenergy", "Imports|Firm Imports", "Storage",
]
DARK = "#191919"
GREY = "#666666"
GRID = "#e7e7e7"
# More bars than this are too thin to read, so lines are used.
MOST_BARS = 40


@dataclass(frozen=True)
class Series:
    name: str
    values: list[float | None]


@dataclass(frozen=True)
class Chart:
    kind: str  # "line", "bar" or "stacked"
    title: str
    unit: str
    columns: list[str]
    series: list[Series]
    source: str
    note: str = ""  # what the reader must know to read the chart right
    x_name: str = ""


def show_number(value: float) -> str:
    """Write a number the way a person would: 9.27, 152.5 or 13,320."""
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    text = f"{value:.1f}" if abs(value) >= 100 else f"{value:.2f}"
    text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def is_total(name: str) -> bool:
    return name.startswith("Total")


def get_colors(names: list[str]) -> list[str]:
    fuels = {fuel: color for both, color in zip(FUELS, COLORS) for fuel in both.split("|")}
    if all(name in fuels or is_total(name) for name in names):
        return [fuels.get(name, DARK) for name in names]
    return COLORS[: len(names)] if len(names) <= len(COLORS) else COLORS + [DARK]


def start_at_zero(axes, chart: Chart) -> None:
    """Start the axis at zero, so differences do not look bigger than they are."""
    if min((v for s in chart.series for v in s.values if v is not None), default=0) >= 0:
        axes.set_ylim(bottom=0)
    else:
        axes.axhline(0, color=GREY, linewidth=1)


def draw_lines(axes, chart: Chart, colors: list[str]) -> None:
    places = range(len(chart.columns))
    for series, color in zip(chart.series, colors):
        values = [float("nan") if v is None else v for v in series.values]
        axes.plot(places, values, color=color, linewidth=2, label=series.name,
                  solid_capstyle="round", solid_joinstyle="round")

    start_at_zero(axes, chart)
    # Write the last value of each line, if the numbers do not touch each other.
    ends = []
    for series in chart.series:
        last = max(i for i, v in enumerate(series.values) if v is not None)
        ends.append((last, series.values[last]))
    low, high = axes.get_ylim()
    heights = sorted(value for _, value in ends)
    far_apart = all(b - a > (high - low) * 0.035 for a, b in zip(heights, heights[1:]))
    for (place, value), color in zip(ends, colors):
        axes.plot([place], [value], "o", color=color, markersize=7,
                  markeredgecolor="white", markeredgewidth=1.5, zorder=3)
        if far_apart:
            axes.annotate(show_number(value), (place, value), xytext=(9, 0),
                          textcoords="offset points", va="center", color=DARK)


def draw_stack(axes, chart: Chart, colors: list[str]) -> None:
    places = range(len(chart.columns))
    bottom = [0.0] * len(chart.columns)
    for series, color in zip(chart.series, colors):
        values = [v or 0.0 for v in series.values]
        if is_total(series.name):
            axes.plot(places, values, color=color, linewidth=2, label=series.name, zorder=3)
            continue
        axes.bar(places, values, bottom=bottom, width=0.75, color=color, label=series.name,
                 edgecolor="white", linewidth=0.8)
        bottom = [b + v for b, v in zip(bottom, values)]


def draw_bars(axes, chart: Chart, colors: list[str]) -> None:
    width = 0.8 / len(chart.series)
    for number, (series, color) in enumerate(zip(chart.series, colors)):
        left = [i + (number - (len(chart.series) - 1) / 2) * width
                for i in range(len(chart.columns))]
        bars = axes.bar(left, [v or 0.0 for v in series.values], width=min(width, 0.6),
                        color=color, label=series.name, edgecolor="white", linewidth=1)
        if len(chart.columns) * len(chart.series) <= 16:
            labels = ["" if v is None else show_number(v) for v in series.values]
            axes.bar_label(bars, labels, padding=3, color=DARK, fontsize=9)


def draw(chart: Chart) -> Path:
    """Save the chart as a PNG picture and return its place."""
    kind = chart.kind
    if kind == "bar" and len(chart.columns) * len(chart.series) > MOST_BARS:
        kind = "line"
    if kind == "line" and len(chart.columns) == 1:
        kind = "bar"
    if kind == "stacked":  # an all-zero part cannot be seen, so leave it out of the legend
        seen = [s for s in chart.series if any(s.values)]
        chart = replace(chart, series=seen or chart.series)

    figure = Figure(figsize=(10, 6), dpi=160, facecolor="white", layout="constrained")
    axes = figure.subplots()
    colors = get_colors([series.name for series in chart.series])
    {"line": draw_lines, "stacked": draw_stack, "bar": draw_bars}[kind](axes, chart, colors)

    if kind != "line":
        start_at_zero(axes, chart)
    step = max(1, -(-len(chart.columns) // 13))
    shown = range(0, len(chart.columns), step)
    axes.set_xticks(list(shown), [chart.columns[i] for i in shown])
    if max(map(len, chart.columns)) > 7 and len(chart.columns) > 5:
        axes.tick_params(axis="x", labelrotation=30)
    axes.set_xlabel(chart.x_name, color=GREY)
    axes.set_ylabel(chart.unit, color=GREY)
    axes.yaxis.set_major_formatter(lambda value, _: show_number(value))
    axes.yaxis.grid(True, color=GRID, linewidth=0.8)
    axes.set_axisbelow(True)
    axes.tick_params(colors=GREY, length=0)
    for side in ("top", "right", "left"):
        axes.spines[side].set_visible(False)
    axes.spines["bottom"].set_color("#c2c2c2")

    figure.suptitle(chart.title, x=0.02, ha="left", color=DARK, fontsize=14, weight="bold")
    if len(chart.series) > 1:
        columns = 4 if max(len(s.name) for s in chart.series) < 25 else 2
        figure.legend(loc="outside lower left", ncols=columns, frameon=False, labelcolor=DARK)
    small = [line for text in (chart.source, chart.note) for line in textwrap.wrap(text, 130)]
    axes.set_title("\n".join(small), loc="left", color=GREY, fontsize=9, pad=12)

    CHART_DIR.mkdir(parents=True, exist_ok=True)
    words = "-".join(re.findall(r"[a-z0-9]+", chart.title.lower())[:8])
    code = hashlib.sha256(repr(chart).encode()).hexdigest()[:6]
    path = CHART_DIR / f"{words}-{code}.png"
    figure.savefig(path)
    return path
