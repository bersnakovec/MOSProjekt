"""Figures for the tourism and Alpine weather notebooks."""
import json

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, PercentFormatter
import numpy as np
from shapely.geometry import shape

from .data import AREAS, COLORS, END, REFERENCE, START, annual_totals, seasonal_profile
from .geography import ATTRIBUTION
from .statistics import ALT_BANDS, SCOPE_LABEL, municipal_label, select_official

MONTH_LABELS = ["jan", "feb", "mar", "apr", "maj", "jun", "jul", "avg", "sep", "okt", "nov", "dec"]
INK, MUTED, GRID = "#202D39", "#596875", "#DDE5EB"


def style():
    plt.rcParams.update({
        "figure.dpi": 120, "savefig.dpi": 150, "font.family": "DejaVu Sans", "font.size": 10,
        "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold",
        "axes.titlecolor": INK, "axes.labelcolor": INK, "axes.edgecolor": "#BAC7D1",
        "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "xtick.color": MUTED, "ytick.color": MUTED, "legend.frameon": False, "text.color": INK,
    })


def _millions(value, _):
    return f"{value / 1e6:g}".replace(".", ",")


def _years(ax, first=START, last=END, step=2):
    ax.set_xlim(first, last)
    ax.xaxis.set_major_locator(mdates.YearLocator(step))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))


def _month_ticks(ax):
    ax.set_xticks(range(1, 13), MONTH_LABELS)
    ax.set_xlim(0.75, 12.25)


def _pandemic(ax):
    ax.axvspan(np.datetime64("2020-03-01"), np.datetime64("2021-06-01"),
               color=GRID, alpha=0.65, lw=0, zorder=0)


def overview(official, country, *, scope=None, label=None, color=None):
    series = select_official(official, country, scope)
    if label is None:
        label = AREAS[country]
    if color is None:
        color = COLORS[country]
    start, end = series["date"].min(), series["date"].max()
    months = series.set_index("date").asfreq("MS")
    period_step = 10 if end.year - start.year > 45 else 4
    volume_unit = "mio."
    volume_format = FuncFormatter(_millions)
    if months[["arrivals", "overnights"]].max().max() < 1e6:
        volume_unit = "tisoč"
        volume_format = FuncFormatter(lambda value, _: f"{value / 1000:g}".replace(".", ","))
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 6), sharex=True, layout="constrained")
    fig.suptitle(f"{label} · {SCOPE_LABEL[series['scope'].iat[0]]}\n"
                 f"{start:%m/%Y}–{end:%m/%Y}", x=0.02, ha="left", fontsize=15, fontweight="bold")
    for ax, metric, title, unit in [
        (axes[0, 0], "arrivals", "Prihodi", f"prihodi na mesec ({volume_unit})"),
        (axes[0, 1], "overnights", "Prenočitve", f"prenočitve na mesec ({volume_unit})"),
        (axes[1, 0], "average_stay", "Povprečna dolžina bivanja", "prenočitve na prihod"),
    ]:
        ax.plot(months.index, months[metric], color=color, linewidth=0.8, alpha=0.52)
        ax.plot(months.index, months[metric].rolling(12, min_periods=12).mean(),
                color=color, linewidth=1.65, label="12-mesečno povprečje")
        ax.set_title(title, loc="left")
        ax.set_ylabel(unit)
        ax.set_ylim(bottom=0)
        _years(ax, start, end, period_step)
        if metric != "average_stay":
            ax.yaxis.set_major_formatter(volume_format)
        _pandemic(ax)
    axes[0, 0].legend(loc="upper left", fontsize=9)
    coverage = months[["arrivals", "overnights"]].notna().all(axis=1)
    ax = axes[1, 1]
    ax.step(months.index, coverage.astype(int), color=color, where="mid", lw=1.2)
    ax.set_title("Pokritost uradnega mesečnega niza", loc="left")
    ax.set_yticks([0, 1], ["manjka", "objavljeno"])
    ax.set_ylim(-0.15, 1.15)
    ax.grid(axis="x")
    _years(ax, start, end, period_step)
    _pandemic(ax)
    return fig


def longer_history(official, historical):
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.2), layout="constrained")
    for ax, country, break_year in zip(axes, ["CH", "IT"], [2004, 1959], strict=True):
        series = select_official(official, country)
        recent = annual_totals(series, [], ["overnights"])
        earlier = historical.loc[historical["country"].eq(country)]
        for part, label, line in [
            (earlier, "zgodovinska letna serija", ":"),
            (recent.dropna(), "vsota uradnih mesecev", "-"),
        ]:
            if len(part):
                ax.plot(part["year"], part["overnights"], color=COLORS[country], ls=line, lw=2, label=label)
        ax.axvline(break_year, alpha=0.8, color=MUTED, lw=1)
        ax.set_title(AREAS[country], loc="left")
        ax.yaxis.set_major_formatter(FuncFormatter(_millions))
        ax.set_ylim(bottom=0)
        ax.set_xlabel("leto")
        ax.legend(loc="upper left", fontsize=8)
    axes[0].set_ylabel("prenočitve na leto (mio.)")
    return fig


def official_comparison(official):
    hotels = official.loc[
        official["area_id"].isin(AREAS) & official["scope"].eq("hotel") & official["date"].between(START, END)
    ].copy()
    year = annual_totals(hotels, ["country"], ["overnights"])
    season = seasonal_profile(hotels, ["country"], metric="overnights")
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 3.7), layout="constrained")
    for country, label in AREAS.items():
        subset = year.loc[year["country"].eq(country)]
        axes[0].plot(subset["year"], subset["overnights"], marker="o", ms=3, color=COLORS[country], label=label)
        subset = season.loc[season["country"].eq(country)]
        axes[1].plot(subset["month"], subset["share"], marker="o", ms=4, color=COLORS[country], label=label)
    axes[0].set_title("Letne prenočitve · 2013–2025", loc="left")
    axes[0].yaxis.set_major_formatter(FuncFormatter(_millions))
    axes[0].set_ylabel("prenočitve na leto (mio.)")
    axes[0].set_ylim(bottom=0)
    axes[0].legend(loc="lower right")
    axes[0].set_xlim(2013, 2025)
    axes[0].set_xticks(range(2013, 2026, 2))
    axes[1].set_title("Povprečni mesečni delež · brez 2020–2021", loc="left")
    axes[1].axhline(1 / 12, color=MUTED, ls="--", lw=0.9)
    axes[1].yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[1].set_ylabel("delež letnih prenočitev (%)")
    _month_ticks(axes[1])
    return fig


def _draw_alpine_boundary(ax):
    path = REFERENCE / "alpine_boundary.geojson"
    boundary = shape(json.loads(path.read_text(encoding="utf-8"))["features"][0]["geometry"])
    polygons = boundary.geoms if boundary.geom_type == "MultiPolygon" else [boundary]
    for polygon in polygons:
        if polygon.geom_type == "Polygon":
            ax.fill(*polygon.exterior.xy, facecolor="#E9F0F5", edgecolor="#7890A4", linewidth=0.7)
            for hole in polygon.interiors:
                ax.fill(*hole.xy, facecolor="white", edgecolor="#7890A4", linewidth=0.6)


def alpine_map(panel):
    municipalities = panel.drop_duplicates(["country", "muni_id"])
    fig, ax = plt.subplots(figsize=(11.8, 6.4), layout="constrained")
    _draw_alpine_boundary(ax)
    for country in AREAS:
        selected = municipalities.loc[municipalities["country"].eq(country) & municipalities["alpine_sample"]]
        ax.scatter(selected["longitude"], selected["latitude"], c=COLORS[country], s=21,
                   edgecolors="white", linewidths=0.35, label=municipal_label(country, selected["source"].iat[0]))
    located = municipalities.loc[municipalities["boundary_match"].eq(True) & ~municipalities["alpine_sample"]]
    ax.scatter(located["longitude"], located["latitude"], c="#677783", s=15, marker="x",
               linewidths=0.8, alpha=0.65, label="ostale kartirane občine")
    ax.set_xlim(5.5, 16.4)
    ax.set_ylim(44.9, 48.5)
    ax.set_aspect(1 / np.cos(np.deg2rad(46.7)))
    ax.set_title("Alpske občine v turističnem vzorcu", loc="left", pad=10, fontsize=15)
    ax.set_xlabel("zemljepisna dolžina (°E)")
    ax.set_ylabel("zemljepisna širina (°N)")
    ax.legend(loc="lower right", fontsize=9)
    fig.supxlabel(ATTRIBUTION, fontsize=7, color=MUTED, ha="left", x=0.04)
    return fig


def alpine_monthly(monthly):
    fig, axes = plt.subplots(3, 1, figsize=(11.5, 7.5), sharex=True, sharey=True, layout="constrained")
    for ax, country in zip(axes, AREAS, strict=True):
        series = monthly.loc[monthly["country"].eq(country)]
        label = municipal_label(country, series["source"].iat[0])
        color = COLORS[country]
        ax.plot(series["date"], series["overnights_complete"], color=color, lw=1.5)
        partial = series.loc[series["overnights_complete"].isna() & series["overnights"].notna()]
        ax.scatter(partial["date"], partial["overnights"], s=21, facecolors="none",
                   edgecolors=color, linewidths=1, label="delna vsota")
        ax.set_title(f"{label} · {SCOPE_LABEL[series['scope'].iat[0]]} · {series['expected_units'].iat[0]} občin",
                     loc="left")
        _pandemic(ax)
        _years(ax, step=2)
        ax.yaxis.set_major_formatter(FuncFormatter(_millions))
    axes[0].set_ylim(0, monthly["overnights"].max() * 1.05)
    axes[0].legend(loc="upper left", fontsize=8)
    fig.supylabel("prenočitve na mesec (mio.)")
    return fig


def coverage_heatmap(monthly, metric="overnights_coverage"):
    frame = monthly.assign(year=monthly["date"].dt.year, month=monthly["date"].dt.month)
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.65), sharey=True, layout="constrained")
    for ax, country in zip(axes, AREAS, strict=True):
        group = frame.loc[frame["country"].eq(country)]
        grid = group.pivot(index="year", columns="month", values=metric)
        image = ax.imshow(grid, cmap="viridis", vmin=0.5, vmax=1, aspect="auto")
        ax.set_xticks(range(12), MONTH_LABELS, rotation=40)
        ax.set_yticks(range(len(grid)), grid.index)
        ax.set_title(municipal_label(country, group["source"].iat[0]), loc="left")
        ax.grid(False)
    cb = fig.colorbar(image, ax=axes, shrink=0.83, pad=0.02, extend="min", format=PercentFormatter(1))
    cb.set_label("občine s podatkom o prenočitvah (%)")
    return fig


def alpine_index(monthly, title="Prenočitve v alpskih občinah ≥ 1.000 m"):
    fig, ax = plt.subplots(figsize=(11.5, 3.5), layout="constrained")
    for country in AREAS:
        series = monthly.loc[monthly["country"].eq(country)]
        if series.empty:
            continue
        label = municipal_label(country, series["source"].iat[0])
        units = series["expected_units"].iat[0]
        label += " (deželna vsota)" if np.isnan(units) else f" ({int(units)} občin)"
        ax.plot(series["date"], series["index"], color=COLORS[country], lw=1.5, label=label)
    ax.axhline(100, color=MUTED, ls="--", lw=0.9)
    _pandemic(ax)
    _years(ax, step=2)
    ax.set_title(title, loc="left")
    ax.set_ylabel("isti mesec v 2013–2019 = 100")
    ax.legend(loc="upper left", ncols=3, fontsize=8)
    return fig


def municipality_seasonality(stats):
    fig, axes = plt.subplots(1, 3, figsize=(12.5, 3.6), sharex=True, sharey=True, layout="constrained")
    edges = np.linspace(0, 1, 26)
    for ax, country in zip(axes, AREAS, strict=True):
        subset = stats.loc[stats["country"].eq(country), "winter_share"].dropna()
        label = municipal_label(country, stats.loc[stats["country"].eq(country), "source"].iat[0])
        ax.hist(subset, bins=edges, weights=np.ones(len(subset)) / max(1, len(subset)),
                color=COLORS[country], edgecolor="white")
        ax.axvline(1 / 3, ls="--", lw=0.8, color=MUTED)
        ax.axvline(subset.median(), lw=1.2, color=INK)
        ax.set_title(f"{label} (n = {len(subset)})", loc="left")
        ax.set_xlim(0, 1)
        ax.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[0].set_ylabel("delež občin (%)")
    fig.supxlabel("delež letnih prenočitev od decembra do marca")
    return fig


def height_seasonality(stats):
    fig, ax = plt.subplots(figsize=(10.5, 3.9), layout="constrained")
    for country in AREAS:
        frame = stats.loc[stats["country"].eq(country)]
        ax.scatter(frame["terrain_elev_m"], frame["winter_share"], color=COLORS[country], s=22,
                   alpha=0.7, edgecolors="white", linewidths=0.4,
                   label=municipal_label(country, frame["source"].iat[0]))
    ax.axvline(1000, ls="--", lw=0.9, color=MUTED)
    ax.set_xlabel("nadmorska višina referenčne točke občine (m)")
    ax.set_ylabel("zimski delež prenočitev (%)")
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.legend(loc="upper left", fontsize=9)
    return fig


def volatility_by_band(stats):
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6), sharey=True, layout="constrained")
    columns = ["winter_volatility", "summer_volatility"]
    medians = stats.groupby(["country", "height_band"])[columns].median()
    for ax, country in zip(axes, AREAS, strict=True):
        frame = stats.loc[stats["country"].eq(country)]
        for j, (column, marker) in enumerate([("winter_volatility", "o"), ("summer_volatility", "D")]):
            values = medians.loc[country, column].reindex(ALT_BANDS)
            ax.plot(range(3), values, marker=marker, ms=5, lw=1.4, ls="-" if j == 0 else ":",
                    color=COLORS[country], label=["zima", "poletje"][j])
        ax.set_xticks(range(3), ALT_BANDS)
        ax.set_title(municipal_label(country, frame["source"].iat[0]), loc="left")
        ax.legend(loc="upper right", fontsize=8)
    band_medians = medians.loc[medians.index.get_level_values("height_band").isin(ALT_BANDS)]
    axes[0].set_ylim(0, band_medians.max().max() * 1.07)
    axes[0].set_ylabel("mediana std. odklona log sprememb")
    return fig


def annual_gini(panel, yearly):
    attributes = panel.drop_duplicates(["country", "muni_id"])
    yearly = yearly.merge(attributes[["country", "muni_id", "terrain_elev_m", "source"]], on=["country", "muni_id"], validate="m:1")
    yearly = yearly.loc[yearly["terrain_elev_m"].ge(1000) & ~yearly["year"].isin([2020, 2021])]
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.4), sharey=True, layout="constrained")
    for ax, country in zip(axes, AREAS, strict=True):
        frame = yearly.loc[yearly["country"].eq(country)]
        gini = frame.groupby("year")["gini"].quantile([0.25, 0.5, 0.75]).unstack()
        gini = gini.reindex(range(2013, 2026))
        ax.plot(gini.index, gini[0.5], color=COLORS[country], marker="o", ms=4, lw=1.6)
        ax.fill_between(gini.index, gini[0.25], gini[0.75], color=COLORS[country], alpha=0.18)
        ax.axvspan(2019.5, 2021.5, color=GRID, alpha=0.6, zorder=0)
        ax.set_title(municipal_label(country, frame["source"].iat[0]), loc="left")
        ax.set_xticks(range(2013, 2026, 3))
    axes[0].set_ylabel("Gini · mediana in srednjih 50 % občin")
    return fig


def snow_effects(results):
    figures = results.loc[results["višinski pas"].isin(["vsi višinski pasovi", *ALT_BANDS])]
    fig, axes = plt.subplots(1, 3, figsize=(11.5, 3.65), sharey=True, sharex=True, layout="constrained")
    bands = ["vsi višinski pasovi", *ALT_BANDS]
    for ax, country in zip(axes, AREAS, strict=True):
        frame = figures.loc[figures["country"].eq(country)].set_index("višinski pas").reindex(bands)
        good = frame["ocena (%)"].notna().to_numpy()
        point = frame["ocena (%)"].to_numpy()[good]
        ax.errorbar(point, np.arange(len(frame))[good],
                    xerr=[point - frame["spodnja 95 %"].to_numpy()[good],
                          frame["zgornja 95 %"].to_numpy()[good] - point],
                    fmt="o", capsize=3, color=COLORS[country])
        for pos in np.flatnonzero(~good):
            ax.text(0.05, pos, "premalo podatkov", transform=ax.get_yaxis_transform(),
                    va="center", color=MUTED, fontsize=8)
        ax.axvline(0, ls="--", color=MUTED, lw=0.9)
        ax.set_yticks(range(len(bands)), ["skupaj", *ALT_BANDS])
        ax.set_title(frame["območje"].iat[0], loc="left")
    axes[0].invert_yaxis()
    fig.supxlabel("ocenjena sprememba v % ob 10 dodatnih dneh s snegom · 95 % interval")
    return fig

