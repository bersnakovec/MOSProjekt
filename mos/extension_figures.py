"""Comparable charts for the additional countries and regions."""
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter, StrMethodFormatter
import numpy as np

from .data import AREAS, COLORS, END, MUNI_KEY, START, seasonal_profile
from .extension import AUSTRIAN_STATES, COUNTRIES, HOTEL_COUNTRIES, REGION_GROUPS, indexed_nights
from .figures import MUTED, _draw_alpine_boundary, _month_ticks
from .statistics import SCOPE_LABEL, municipal_label

COUNTRY_COLORS = {
    **COLORS, "DE": "#4C566A", "FR": "#7954A1", "SI": "#6B5A17", "LI": "#0083A2", "MC": "#BE4672",
}
REGION_COLORS = ("#2468B0", "#087F6D", "#B74920", "#7954A1")


def international_hotels(monthly, annual):
    trends = indexed_nights(annual)
    season = seasonal_profile(monthly, ["area_id"], metric="overnights")
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.1), layout="constrained")
    for country in HOTEL_COUNTRIES:
        profile = season.loc[season["area_id"].eq(country)]
        color = COUNTRY_COLORS[country]
        axes[0].plot(trends.index, trends[country], color=color, marker="o", ms=3, label=COUNTRIES[country])
        axes[1].plot(profile["month"], profile["share"], color=color, marker="o", ms=3)
    axes[0].axhline(100, color=MUTED, ls=":", lw=1)
    axes[0].set(title="Letni trend prenočitev", ylabel="indeks prenočitev (2019 = 100)",
                xticks=range(START.year, END.year + 1, 2), xlim=(START.year, END.year), ylim=(0, None))
    axes[0].legend(ncol=2, loc="lower left", fontsize=8)
    axes[1].set(title="Povprečni mesečni delež", ylabel="delež letnih prenočitev (%)",
                ylim=(0, None))
    axes[1].yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[1].axhline(1 / 12, color=MUTED, ls=":", lw=1)
    _month_ticks(axes[1])
    return fig


def regional_hotel_trends(annual):
    indexed = indexed_nights(annual)
    fig, axes = plt.subplots(2, 2, figsize=(12.0, 7.6), sharex=True, sharey=True, layout="constrained")
    for ax, (title, regions) in zip(axes.flat, REGION_GROUPS, strict=True):
        ax.axhline(100, color=MUTED, ls=":", lw=1)
        for (area_id, label), color in zip(regions.items(), REGION_COLORS):
            ax.plot(indexed.index, indexed[area_id], color=color, marker="o", ms=3, lw=1.5, label=label)
        ax.set_title(title, loc="left")
        ax.set(xticks=range(START.year, END.year + 1, 2), xlim=(START.year, END.year), ylim=(0, None))
        ax.legend(loc="lower left", ncol=2, fontsize=8)
    for ax in axes[:, 0]:
        ax.set_ylabel("indeks prenočitev (2019 = 100)")
    for ax in axes[-1, :]:
        ax.set_xlabel("leto")
    return fig


def alpine_inventory_map(munis):
    fig, ax = plt.subplots(figsize=(11.5, 6), layout="constrained")
    _draw_alpine_boundary(ax)
    for country, rows in munis.groupby("country"):
        ax.scatter(rows["longitude"], rows["latitude"], c=COUNTRY_COLORS[country],
                   s=9 if len(rows) < 15 else 3.5, alpha=0.8, linewidths=0,
                   label=COUNTRIES[country], zorder=3)
    ax.set(title="Občine v obsegu Alpske konvencije", xlabel="zemljepisna dolžina (°E)",
           ylabel="zemljepisna širina (°N)", xlim=(4.6, 16.7), ylim=(43.2, 48.6))
    ax.set_aspect(1 / np.cos(np.deg2rad(46)))
    ax.legend(loc="lower right", ncol=2, fontsize=9, markerscale=2.2)
    fig.supxlabel("Meja · Alpska konvencija 2025 (CC BY 4.0). Občine · © EuroGeographics / Eurostat GISCO 2024.",
                  fontsize=8, color=MUTED)
    return fig


def austrian_alpine_profiles(panel):
    profiles = seasonal_profile(panel, [*MUNI_KEY, "area_id"], "overnights")
    provinces = profiles.groupby(["area_id", "month"], as_index=False)["share"].mean()
    fig, ax = plt.subplots(figsize=(9.6, 3.9), layout="constrained")
    for (area, rows), color in zip(provinces.groupby("area_id"), REGION_COLORS):
        ax.plot(rows["month"], rows["share"], marker="o", ms=4, color=color, label=AUSTRIAN_STATES[area])
    _month_ticks(ax)
    ax.set(title="Sezonskost opazovanih avstrijskih alpskih občin", ylim=(0, None),
           xlabel="mesec", ylabel="povprečni delež letnih prenočitev (%)")
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.axhline(1 / 12, color=MUTED, ls=":", lw=1)
    ax.legend()
    return fig


def nights_and_elevation(stats):
    fig, axes = plt.subplots(2, len(AREAS), figsize=(12, 6.7), sharex="row", sharey="row", layout="constrained")
    for i, country in enumerate(AREAS):
        area = stats.loc[stats["country"].eq(country) & stats["mean_annual_nights"].gt(0)]
        label = municipal_label(country, area["source"].iat[0])
        scope = SCOPE_LABEL[area["scope"].iat[0]]
        annual = area["mean_annual_nights"]
        log_nights = np.log10(annual)
        ax = axes[0, i]
        ax.hist(log_nights, bins=np.arange(0, 8.5, 0.5), weights=np.full(len(area), 100 / len(area)),
                color=COLORS[country], alpha=0.85, edgecolor="white", linewidth=0.5)
        ax.set_title(f"{label}\n{scope}", loc="left", fontsize=10)
        ax.set_xlabel("povprečne letne prenočitve · log₁₀")
        scatter = area.loc[area["terrain_elev_m"].notna()]
        ax = axes[1, i]
        ax.scatter(scatter["terrain_elev_m"], scatter["mean_annual_nights"],
                   color=COLORS[country], alpha=0.62, s=16, linewidths=0)
        ax.set(yscale="log", xlabel="nadmorska višina (m)")
    axes[0, 0].set_ylabel("delež občin (%)")
    axes[1, 0].set_ylabel("povprečne letne prenočitve")
    axes[1, 0].yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    return fig
