"""Analysis inputs and shared calendars for the wider Alpine study."""
import numpy as np
import pandas as pd
from scipy.stats import wilcoxon
from statsmodels.stats.multitest import multipletests

from .data import (
    END, MEASURES, MONTHS, MONTH_KEY, MUNI_KEY, PANDEMIC, REFERENCE, START, SUMMER, WINTER,
    annual_totals, coverage_sample, read_csv, regular_panel, require_key, require_month_start, season_totals,
)
from .geography import ALPINE_SHARE_MIN

COUNTRIES = {
    "AT": "Avstrija", "CH": "Švica", "DE": "Nemčija", "FR": "Francija",
    "IT": "Italija", "LI": "Lihtenštajn", "MC": "Monako", "SI": "Slovenija",
}
HOTEL_COUNTRIES = ("AT", "CH", "DE", "FR", "SI", "LI")
ADDED_COUNTRIES = ("FR", "DE", "SI", "LI")
AUSTRIAN_STATES = {"AT33": "Tirolska", "AT32": "Salzburg", "AT34": "Vorarlberg", "AT22": "Štajerska"}
REGION_GROUPS = (
    ("Avstrijske dežele", AUSTRIAN_STATES),
    ("Nemške in francoske regije", {
        "DE21": "Zgornja Bavarska", "DE27": "Švabska", "FRK2": "Rona–Alpe", "FRL0": "Provansa–Alpe–Azurna obala",
    }),
    ("Švicarske regije", {"CH05": "Vzhodna Švica", "CH06": "Osrednja Švica", "CH07": "Ticino"}),
    ("Italijanski pokrajini, zahodna Slovenija in Lihtenštajn", {
        "ITH1": "Južna Tirolska", "ITH2": "Trentino", "SI04": "Zahodna Slovenija", "LI00": "Lihtenštajn",
    }),
)
REGIONS = {code: name for _, group in REGION_GROUPS for code, name in group.items()}
YEARS = pd.Index(range(START.year, END.year + 1), name="year")
PAIR_YEARS = [year for year in YEARS[1:] if year not in PANDEMIC and year - 1 not in PANDEMIC]
AT_GEOGRAPHY = {"5": "AT32", "6": "AT22", "7": "AT33", "8": "AT34"}


def load_eurostat_monthly():
    rows = pd.read_csv(REFERENCE / "eurostat_hotel_monthly.csv", parse_dates=["date"])
    require_key(rows, ["area_id", "date"], "Eurostat monthly hotels")
    require_month_start(rows, "Eurostat monthly hotels")
    return rows


def hotel_comparison(monthly):
    """Keep the same 156 month grid for every country, including missing values."""
    calendar = pd.MultiIndex.from_product([HOTEL_COUNTRIES, MONTHS], names=["area_id", "date"])
    values = monthly.set_index(["area_id", "date"]).reindex(calendar).reset_index()
    values["country"] = values["area_id"]
    values["scope"], values["source"] = "hotel", "EUROSTAT"
    annual = annual_totals(values, ["area_id"], MEASURES)
    annual["average_stay"] = annual["overnights"].div(annual["arrivals"].where(annual["arrivals"].gt(0)))
    return values, annual


def load_eurostat_regions():
    rows = pd.read_csv(REFERENCE / "eurostat_hotel_regions.csv")
    require_key(rows, ["area_id", "year"], "Eurostat regional hotels")
    return rows


def indexed_nights(annual):
    nights = annual.pivot(index="year", columns="area_id", values="overnights").reindex(YEARS)
    baseline = nights.loc[2019].where(nights.loc[2019].gt(0))
    return nights.div(baseline) * 100


def load_alpine_inventory():
    rows = read_csv(REFERENCE / "alpine_inventory.csv.gz")
    require_key(rows, MUNI_KEY, "Alpine municipality inventory")
    return rows.loc[rows["alpine_share"].ge(ALPINE_SHARE_MIN)].copy()


def austrian_alpine_panel(inventory):
    """Join reporting municipalities to the Alps with official municipality codes."""
    tirol = read_csv(REFERENCE / "tirol_monthly.csv.gz", parse_dates=["date"])
    others = read_csv(REFERENCE / "austria_extra_municipal.csv.gz", parse_dates=["date"])
    rows = pd.concat([tirol, others], ignore_index=True)
    rows = rows.loc[rows["date"].between(START, END), [*MONTH_KEY, *MEASURES]]
    require_key(rows, MONTH_KEY, "Austrian municipal tourism")
    mapped = inventory.loc[inventory["country"].eq("AT"), MUNI_KEY].copy()
    mapped["area_id"] = mapped["muni_id"].str[0].map(AT_GEOGRAPHY)
    mapped = mapped.loc[mapped["area_id"].isin(["AT32", "AT33", "AT34"])]
    rows = rows.merge(mapped[MUNI_KEY], on=MUNI_KEY, validate="m:1")
    panel = regular_panel(rows).merge(mapped, on=MUNI_KEY, validate="m:1")
    coverage = coverage_sample(panel).merge(mapped, on=MUNI_KEY, validate="1:1")
    audit = mapped.groupby("area_id").size().rename("alpske občine v GISCO").to_frame()
    observed = panel.loc[panel["overnights"].notna()].drop_duplicates(MUNI_KEY)
    audit["občine z objavljenimi prenočitvami"] = observed.groupby("area_id").size()
    audit["občine z objavljenimi prenočitvami"] = audit["občine z objavljenimi prenočitvami"].fillna(0).astype(int)
    audit["občine z vsaj 95 % mesecev"] = coverage.groupby("area_id")["in_sample"].sum()
    sample = coverage.loc[coverage["in_sample"], MUNI_KEY]
    return panel.merge(sample, on=MUNI_KEY, validate="m:1"), audit


def paired_alpine_seasons(panel):
    """Compare paired municipality means, using spatial blocks for inference."""
    sample = panel.loc[panel["alpine_sample"]]
    strata = sample.drop_duplicates(MUNI_KEY).set_index(MUNI_KEY)[["scope", "source", "spatial_block"]]
    winter = season_totals(sample, WINTER, PAIR_YEARS, "winter")
    summer = season_totals(sample, SUMMER, PAIR_YEARS, "summer")
    pairs = pd.concat([winter, summer], axis=1).dropna()
    grouped = pairs.groupby(MUNI_KEY)
    means = grouped[["winter", "summer"]].mean().loc[grouped.size().eq(len(PAIR_YEARS))]
    means = means.loc[means.sum(axis=1).gt(0)].join(strata).reset_index()
    means["difference"] = means["winter"] - means["summer"]
    results = []
    for (country, scope), area in means.groupby(["country", "scope"]):
        blocks = area.groupby("spatial_block")["difference"].median()
        p = wilcoxon(blocks).pvalue if len(blocks) >= 5 and blocks.ne(0).any() else np.nan
        results.append({
            "country": country, "scope": scope, "občine": len(area), "prostorski bloki": len(blocks),
            "mediana zima": area["winter"].median(), "mediana poletje": area["summer"].median(),
            "mediana razlike zima − poletje": area["difference"].median(), "p": p,
        })
    table = pd.DataFrame(results)
    tested = table["p"].notna()
    table["p (Holm)"] = np.nan
    if tested.any():
        table.loc[tested, "p (Holm)"] = multipletests(table.loc[tested, "p"], method="holm")[1]
    return table
