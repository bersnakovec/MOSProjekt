"""Comparable descriptive statistics and municipality-level hypothesis checks."""
from itertools import combinations

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

from .data import (
    AREAS,
    BASE_YEARS,
    END,
    MEASURES,
    MONTHS,
    MUNI_KEY,
    PANDEMIC,
    POST_YEARS,
    PRE_SEASONS,
    REFERENCE,
    START,
    SUMMER,
    WINTER,
    annual_totals,
    altitude_band,
    comparison_rows,
    coverage_sample,
    covered_months,
    load_tourism,
    read_csv,
    regular_panel,
    require_key,
    require_month_start,
    season_totals,
)

ALT_THRESHOLDS = (800, 1000, 1200)
ALT_BANDS = ("<600 m", "600–999 m", "≥1000 m")
OFFICIAL_SCOPES = {"AT": "all", "CH": "hotel", "IT": "all"}
SCOPE_LABEL = {"hotel": "hotelski sektor", "all": "vse nastanitve"}
WINTER_YEARS = PRE_SEASONS + POST_YEARS


def municipal_label(country, source):
    return "Avstrija (Tirolska)" if source in {"LAND_TIROL", "STATAT_TIROL"} else AREAS[country]


def load_official():
    frame = pd.read_csv(REFERENCE / "area_monthly.csv", parse_dates=["date"])
    require_key(frame, ["area_id", "scope", "date"], "Official area totals")
    require_month_start(frame, "Official area totals")
    return frame


def select_official(official, country, scope=None):
    if scope is None:
        scope = OFFICIAL_SCOPES[country]
    series = official.loc[official["area_id"].eq(country) & official["scope"].eq(scope)].copy()
    return series.sort_values("date").assign(
        average_stay=lambda d: d["overnights"].div(d["arrivals"].where(d["arrivals"].gt(0)))
    )


def area_summary(official):
    rows = []
    for country, label in AREAS.items():
        series = select_official(official, country)
        expected = pd.date_range(series["date"].min(), series["date"].max(), freq="MS")
        last = series.loc[series["date"].dt.year.eq(2025), MEASURES].sum(min_count=12)
        latest = series["date"].max()
        partial = series.loc[series["date"].dt.year.eq(latest.year)]
        months = partial.loc[partial[MEASURES].notna().all(axis=1), "date"].dt.month
        previous = series.loc[series["date"].dt.year.eq(latest.year - 1) & series["date"].dt.month.isin(months)]
        ytd = partial.loc[partial["date"].dt.month.isin(months), "overnights"].sum(min_count=len(months))
        previous_ytd = previous["overnights"].sum(min_count=len(months))
        rows.append({
            "območje": label,
            "nastanitve": SCOPE_LABEL[OFFICIAL_SCOPES[country]],
            "prvi mesec": series["date"].min().strftime("%Y-%m"),
            "zadnji mesec": latest.strftime("%Y-%m"),
            "objavljeni / pričakovani meseci": f"{series[MEASURES].notna().all(axis=1).sum()} / {len(expected)}",
            "prihodi 2025": last["arrivals"],
            "prenočitve 2025": last["overnights"],
            "noči na prihod 2025": last["overnights"] / last["arrivals"],
            "sprememba glede na iste mesece (%)": 100 * (ytd / previous_ytd - 1),
        })
    return pd.DataFrame(rows)


def alpine_panel(tourism=None):
    if tourism is None:
        tourism = load_tourism()
    selected = comparison_rows(tourism)
    lookup = selected.sort_values("date").drop_duplicates(MUNI_KEY, keep="last")
    lookup = lookup[MUNI_KEY + ["muni_name", "source", "scope", "region"]]
    geography = read_csv(REFERENCE / "municipal_geography.csv")
    geography = geography.drop(columns=["muni_name", "source"])
    require_key(geography, MUNI_KEY, "Geography")
    panel = regular_panel(selected).merge(lookup, on=MUNI_KEY, validate="m:1")
    panel = panel.merge(geography, on=MUNI_KEY, how="left", validate="m:1")
    panel = panel.merge(coverage_sample(panel), on=MUNI_KEY, how="left", validate="m:1")
    panel["height_band"] = altitude_band(panel["terrain_elev_m"])
    panel["alpine_sample"] = panel["in_sample"] & panel["is_alpine"].eq(True)
    return panel


def sample_audit(panel):
    municipalities = panel.drop_duplicates(MUNI_KEY)
    return municipalities.groupby(["country", "source", "scope"], observed=True).agg(
        občin=("muni_id", "size"),
        kartiranih=("boundary_match", "sum"),
        alpskih=("is_alpine", "sum"),
        izbranih=("alpine_sample", "sum"),
        izbranih_s_smučiščem=("has_ski", lambda s: s[municipalities.loc[s.index, "alpine_sample"]].sum()),
    )


def elevation_sensitivity(panel):
    muni = panel.loc[panel["alpine_sample"]].drop_duplicates(MUNI_KEY)
    result = []
    for cut in ALT_THRESHOLDS:
        subset = muni.loc[muni["terrain_elev_m"].ge(cut)]
        numbers = subset.groupby("country").size().reindex(AREAS, fill_value=0)
        result.append(numbers.rename(cut))
    return pd.DataFrame(result).rename_axis("prag (m)")


def gini(values):
    values = np.asarray(values, dtype=float)
    if len(values) != 12 or not np.isfinite(values).all() or values.sum() <= 0:
        return np.nan
    ordered = np.sort(values)
    ranks = np.arange(1, len(ordered) + 1)
    return 2 * np.dot(ranks, ordered) / (len(ordered) * ordered.sum()) - (len(ordered) + 1) / len(ordered)


def municipality_years(panel):
    year_key = [*MUNI_KEY, "year"]
    frame = panel.assign(winter=panel["overnights"].where(panel["month"].isin(WINTER)))
    aggregate = frame.groupby(year_key)["overnights"]
    annual = aggregate.sum(min_count=12).dropna().rename("total").to_frame()
    annual = annual.loc[annual["total"].gt(0)]
    annual["gini"] = aggregate.agg(gini)
    annual["winter_share"] = frame.groupby(year_key)["winter"].sum(min_count=4) / annual["total"]
    return annual.reset_index()


def municipality_stats(panel):
    sample = panel.loc[panel["alpine_sample"]].copy()
    dims = ["muni_name", "terrain_elev_m", "height_band", "spatial_block", "scope", "source"]
    summary = sample.drop_duplicates(MUNI_KEY).set_index(MUNI_KEY)[dims]
    yearly = municipality_years(sample)
    regular = yearly.loc[~yearly["year"].isin(PANDEMIC)]
    summary["winter_share"] = regular.groupby(MUNI_KEY)["winter_share"].mean()
    summary["complete_years"] = regular.groupby(MUNI_KEY)["winter_share"].count()
    summary["mean_annual_nights"] = regular.groupby(MUNI_KEY)["total"].mean()

    annual_gini = yearly.pivot(index=MUNI_KEY, columns="year", values="gini")
    before = annual_gini.reindex(columns=BASE_YEARS).dropna().mean(axis=1)
    after = annual_gini.reindex(columns=POST_YEARS).dropna().mean(axis=1)
    summary["gini_change"] = after - before

    for months, season in [(WINTER, "winter"), (SUMMER, "summer")]:
        seasons = season_totals(sample, months, WINTER_YEARS, season).unstack("season")
        seasons = seasons.reindex(columns=WINTER_YEARS)
        positive = seasons.where(seasons.gt(0))
        logs = np.log(positive)
        consecutive = [y for y in WINTER_YEARS if y - 1 in WINTER_YEARS]
        changes = logs.diff(axis=1)[consecutive]
        summary[f"{season}_volatility"] = changes.std(axis=1).where(changes.count(axis=1).ge(3))
        pre = positive[list(PRE_SEASONS)].dropna().mean(axis=1)
        post = positive[list(POST_YEARS)].dropna().mean(axis=1)
        summary[f"{season}_growth"] = np.log(post / pre)
    summary["summer_minus_winter_growth"] = summary["summer_growth"] - summary["winter_growth"]
    return summary.reset_index(), yearly


def monthly_alpine_totals(panel, min_altitude=None):
    sample = panel.loc[panel["alpine_sample"]]
    if min_altitude is not None:
        sample = sample.loc[sample["terrain_elev_m"].ge(min_altitude)]
    monthly = covered_months(sample, ["country", "source", "scope"])
    return monthly


def _comparable_index(totals):
    totals = totals.assign(month=totals["date"].dt.month)
    reference = totals.loc[totals["date"].dt.year.isin(BASE_YEARS)]
    baseline = reference.groupby(["country", "month"])["overnights_complete"].mean().rename("normal")
    totals = totals.merge(baseline, on=["country", "month"], how="left", validate="m:1")
    totals["index"] = 100 * totals["overnights_complete"].div(totals["normal"].where(totals["normal"].gt(0)))
    return totals


def _balanced_totals(grouped):
    require = MONTHS[~MONTHS.year.isin(PANDEMIC)]
    balanced = coverage_sample(grouped, require, min_coverage=1).rename(columns={"in_sample": "balanced"})
    grouped = grouped.merge(balanced[MUNI_KEY + ["balanced"]], on=MUNI_KEY, validate="m:1")
    return covered_months(grouped.loc[grouped["balanced"]], ["country", "source", "scope"])


def indexed_alpine_series(panel):
    """Use a stable non-COVID cohort and retain incomplete COVID points as partial."""
    grouped = panel.loc[panel["alpine_sample"] & panel["terrain_elev_m"].ge(1000)]
    return _comparable_index(_balanced_totals(grouped))


def alpine_hotel_series(panel, official):
    """Hotel index using the official Tyrolean state total if local hotels are unavailable."""
    selected = panel.loc[panel["alpine_sample"] & panel["scope"].eq("hotel")]
    totals = _balanced_totals(selected)
    if "AT" not in totals["country"].unique():
        tyrol = select_official(official, "AT-TIROL", "hotel")
        tyrol = tyrol.loc[tyrol["date"].between(START, END)].assign(
            source="STATAT_TIROL", overnights_complete=lambda d: d["overnights"]
        )
        totals = pd.concat([totals, tyrol], ignore_index=True)
    return _comparable_index(totals)


def area_coverage_check(official, tourism):
    totals = select_official(official, "CH", "hotel").loc[:, ["date", "overnights"]]
    bfs = tourism.query("country == 'CH' and source == 'BFS' and scope == 'hotel'")
    bfs = bfs.loc[bfs["date"].between(START, END)]
    observed = bfs.groupby("date")["overnights"].sum(min_count=1).rename("sample")
    result = totals.merge(observed, on="date", how="inner", validate="1:1")
    result["coverage"] = result["sample"] / result["overnights"].where(result["overnights"].gt(0))
    return result


def _spatial_interval(groups, statistic, seed, repetitions=399):
    # Resample geographic blocks, retaining municipalities within a sampled block.
    arrays = [[g for _, g in group.groupby("spatial_block")] for group in groups]
    if min(map(len, arrays)) < 5:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(repetitions):
        sampled = [pd.concat([blocks[i] for i in rng.integers(len(blocks), size=len(blocks))])
                   for blocks in arrays]
        values.append(statistic(*sampled))
    return np.nanpercentile(values, [2.5, 97.5])


def hypothesis_tests(municipalities):
    rows = []

    def report(name, label, groups, effect, p, statistic, effect_unit):
        low, high = _spatial_interval(groups, statistic, 123 + len(rows))
        rows.append((name, label, sum(map(len, groups)), sum(g["spatial_block"].nunique() for g in groups),
                     effect, effect_unit, low, high, p))

    for country, subset in municipalities.groupby("country", observed=True):
        label = municipal_label(country, subset["source"].iat[0])
        winter = subset.dropna(subset=["terrain_elev_m", "winter_share", "spatial_block"])

        def winter_rho(group):
            return stats.spearmanr(group["terrain_elev_m"], group["winter_share"]).statistic

        if len(winter) >= 5:
            test = stats.spearmanr(winter["terrain_elev_m"], winter["winter_share"], alternative="greater")
            report("H1 višina in zimski delež", label, [winter], test.statistic, test.pvalue, winter_rho, "ρ")

        volatility = subset.dropna(subset=["terrain_elev_m", "winter_volatility", "spatial_block"])

        def volatility_rho(group):
            return stats.spearmanr(group["terrain_elev_m"], group["winter_volatility"]).statistic

        if len(volatility) >= 5:
            test = stats.spearmanr(volatility["terrain_elev_m"], volatility["winter_volatility"], alternative="less")
            report("H3 višina in zimsko nihanje", label, [volatility], test.statistic,
                   test.pvalue, volatility_rho, "ρ")

        high = subset.loc[subset["terrain_elev_m"].ge(1000)]
        tests = [
            ("H4 sprememba sezonskosti", "gini_change", "less", "Δ Gini"),
            ("H5 rast poletja glede na zimo", "summer_minus_winter_growth", "greater", "log razlika"),
        ]
        for name, column, direction, unit in tests:
            group = high.dropna(subset=[column, "spatial_block"])
            if len(group) < 5:
                continue
            test = stats.wilcoxon(group[column], alternative=direction) if group[column].ne(0).any() else None
            report(name, label, [group], group[column].median(), test.pvalue if test else 1.0,
                   lambda g: g[column].median(), unit)

    # Distribution comparisons require the same accommodation scope.
    hotels = municipalities.loc[municipalities["scope"].eq("hotel") & municipalities["terrain_elev_m"].ge(1000)]
    hotels = hotels.dropna(subset=["winter_share", "spatial_block"])
    for first, second in combinations(hotels.groupby("country"), 2):
        a, x = first
        b, y = second
        if min(len(x), len(y)) < 5:
            continue

        def rank_effect(g, h):
            u = stats.mannwhitneyu(g["winter_share"], h["winter_share"]).statistic
            return 2 * u / (len(g) * len(h)) - 1

        test = stats.mannwhitneyu(x["winter_share"], y["winter_share"])
        report("H2 razlika v zimskem deležu", f"{AREAS[a]} / {AREAS[b]}", [x, y],
               rank_effect(x, y), test.pvalue, rank_effect, "rangovno-biserialni r")

    results = pd.DataFrame(rows, columns=["hipoteza", "območje", "n", "blokov", "učinek",
                                          "mera", "spodnja 95 %", "zgornja 95 %", "p opisno"])
    if not results.empty:
        results["p Holm (opisno)"] = multipletests(results["p opisno"], method="holm")[1]
    return results

