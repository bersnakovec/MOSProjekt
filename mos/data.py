"""Tourism input, keys and time windows shared by all notebooks."""
import gzip
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "data/reference"
PROCESSED = ROOT / "data/processed"

AREAS = {"CH": "Švica", "AT": "Avstrija", "IT": "Južna Tirolska"}
COLORS = {"CH": "#B74920", "AT": "#087F6D", "IT": "#2468B0"}
START, END = pd.Timestamp("2013-01-01"), pd.Timestamp("2025-12-01")
MONTHS = pd.date_range(START, END, freq="MS")
PANDEMIC = (2020, 2021)
BASE_YEARS = tuple(range(2013, 2020))
PRE_SEASONS = tuple(range(2014, 2020))
POST_YEARS = (2023, 2024, 2025)
WINTER = (12, 1, 2, 3)
SUMMER = (6, 7, 8, 9)
MIN_COVERAGE = 0.95
REGION_ST = "BOLZANO - BOZEN"
MUNI_KEY = ["country", "muni_id"]
MONTH_KEY = MUNI_KEY + ["date"]
SOURCE_KEY = ["country", "source", "scope", "muni_id", "date"]
MEASURES = ["arrivals", "overnights"]
RAW_COLUMNS = [*SOURCE_KEY[:-1], "muni_name", "region", "date", *MEASURES, "beds"]
PUBLISHED_COLUMNS = [*RAW_COLUMNS, "elev_m", "elev_spread_m", "elev_ambiguous", "year", "month"]


def require_key(frame, key, label):
    invalid = frame[key].isna().any(axis=1) | frame.duplicated(key, keep=False)
    if invalid.any():
        example = frame.loc[invalid, key].head(3).to_dict("records")
        raise ValueError(f"{label}: missing or duplicate key {key}: {example}")


def require_month_start(frame, label):
    date = frame["date"].dt
    if not (date.day.eq(1) & date.normalize().eq(frame["date"])).all():
        raise ValueError(f"{label}: dates must be first-of-month timestamps")


def read_csv(path, **kwargs):
    return pd.read_csv(path, dtype={"muni_id": str}, low_memory=False, **kwargs)


def write_csv(frame, target, **kwargs):
    """Replace a generated file only after the new data have been written."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as output:
        temporary = Path(output.name)
    try:
        if target.suffix == ".gz":
            with temporary.open("wb") as file, gzip.GzipFile(
                filename="", fileobj=file, mode="wb", mtime=0
            ) as zipped:
                frame.to_csv(zipped, index=False, lineterminator="\n", **kwargs)
        else:
            frame.to_csv(temporary, index=False, lineterminator="\n", **kwargs)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def astat_municipal(root):
    paths = sorted((root / "astat_tourism_monthly").glob("????-??.csv"))
    columns = ["TOUR_GEO", "CATEGORY", "INDICATOR", "TIME_PERIOD", "OBS_VALUE"]
    raw = pd.concat(
        (pd.read_csv(path, sep=";", dtype=str, usecols=columns) for path in paths),
        ignore_index=True,
    )
    category = {"A": "hotel", "TOTAL": "all"}
    indicator = {"ARRIVALS_N": "arrivals", "OVERNIGHTS_N": "overnights", "BEDS_N": "beds"}
    raw = raw.loc[
        raw["TOUR_GEO"].str.fullmatch(r"021\d{3}", na=False)
        & raw["CATEGORY"].isin(category)
        & raw["INDICATOR"].isin(indicator)
    ].rename(columns={"TOUR_GEO": "muni_id", "TIME_PERIOD": "date", "CATEGORY": "scope"})
    raw["OBS_VALUE"] = pd.to_numeric(raw["OBS_VALUE"], errors="coerce")
    raw["date"] = pd.to_datetime(raw["date"], format="%Y-%m")
    raw["scope"] = raw["scope"].map(category)
    raw["INDICATOR"] = raw["INDICATOR"].map(indicator)
    key = ["muni_id", "date", "scope"]
    require_key(raw, [*key, "INDICATOR"], "ASTAT")
    full_index = pd.MultiIndex.from_product(
        [sorted(raw["muni_id"].unique()), pd.to_datetime([p.stem for p in paths]), ["all", "hotel"]],
        names=key,
    )
    return (
        raw.pivot(index=key, columns="INDICATOR", values="OBS_VALUE")
        .reindex(full_index)
        .rename_axis(columns=None)
        .reset_index()
        .assign(country="IT", source="ASTAT", region=REGION_ST)
    )


def istat_municipal(root):
    raw = pd.read_csv(root / "istat_tourism/monthly_municipal.csv", dtype={"istat_code": str})
    raw = raw.rename(columns={"istat_code": "muni_id", "municipality": "muni_name"})
    raw["date"] = pd.to_datetime(dict(year=raw["year"], month=raw["month"], day=1))
    require_key(raw, ["muni_id", "date", "indicator"], "ISTAT")
    return (
        raw.pivot(
            index=["muni_id", "muni_name", "region", "date"], columns="indicator", values="value"
        )
        .rename_axis(columns=None)
        .rename(columns={"nights": "overnights"})
        .reset_index()
        .assign(country="IT", source="ISTAT", scope="all")
    )


def bfs_municipal(root, residence="Visitors' country of residence - total"):
    mapping = pd.read_csv(root / "data/reference/bfs_communes.csv", dtype=str)
    require_key(mapping, ["muni_name"], "BFS reference")
    require_key(mapping, ["muni_id"], "BFS reference")
    names = {
        "Commune": "muni_name",
        f"{residence} Arrivals": "arrivals",
        f"{residence} Overnight stays": "overnights",
    }
    series = []
    for path in sorted((root / "bfs_tourism_monthly").glob("????-??.csv")):
        data = pd.read_csv(path, usecols=list(names)).rename(columns=names)
        series.append(data.assign(date=pd.to_datetime(path.stem, format="%Y-%m")))
    frame = pd.concat(series, ignore_index=True)
    frame[MEASURES] = frame[MEASURES].apply(pd.to_numeric, errors="coerce")
    frame = frame.merge(mapping, on="muni_name", how="left", validate="m:1")
    require_key(frame, ["muni_id", "date"], "BFS")
    return frame.assign(country="CH", source="BFS", scope="hotel")


def build_tourism(root=ROOT):
    """Rebuild the municipal data from the recorded snapshots."""
    reference = root / "data/reference"
    parts = [astat_municipal(root), bfs_municipal(root), istat_municipal(root)]
    for filename in ("tirol_monthly.csv.gz", "statat_municipal.csv.gz"):
        source = reference / filename
        if source.exists():
            parts.append(read_csv(source, parse_dates=["date"]))
    frame = pd.concat(parts, ignore_index=True).reindex(columns=RAW_COLUMNS)
    require_key(frame, SOURCE_KEY, "Tourism")
    require_month_start(frame, "Tourism")

    elevation = read_csv(reference / "elevation.csv")
    require_key(elevation, MUNI_KEY, "Wikidata elevation")
    elevation = elevation.assign(
        elev_m=elevation["elev_min_m"],
        elev_spread_m=elevation["elev_max_m"] - elevation["elev_min_m"],
    )
    elevation["elev_ambiguous"] = elevation["elev_spread_m"].gt(100)
    columns = MUNI_KEY + ["name", "elev_m", "elev_spread_m", "elev_ambiguous"]
    frame = frame.merge(elevation[columns], on=MUNI_KEY, how="left", validate="m:1")
    frame["muni_name"] = frame["muni_name"].fillna(frame["name"]).fillna(frame["muni_id"])
    frame["year"], frame["month"] = frame["date"].dt.year, frame["date"].dt.month
    frame = frame[PUBLISHED_COLUMNS].sort_values(SOURCE_KEY, ignore_index=True)
    write_csv(frame, root / "data/processed/tourism_monthly.csv")
    return frame


def load_tourism():
    frame = read_csv(PROCESSED / "tourism_monthly.csv", parse_dates=["date"])
    require_key(frame, SOURCE_KEY, "Tourism")
    require_month_start(frame, "Tourism")
    if not (frame["year"].eq(frame["date"].dt.year) & frame["month"].eq(frame["date"].dt.month)).all():
        raise ValueError("Tourism: the year and month columns must match date")
    return frame


def crosscheck_astat(frame):
    astat = frame.query("source == 'ASTAT' and scope == 'all'")
    istat = frame.loc[frame["source"].eq("ISTAT") & frame["region"].eq(REGION_ST)]
    columns = MONTH_KEY + ["overnights"]
    overlap = astat[columns].merge(
        istat[columns], on=MONTH_KEY, validate="1:1", suffixes=("_astat", "_istat")
    )
    overlap["ratio"] = overlap["overnights_istat"].div(
        overlap["overnights_astat"].where(overlap["overnights_astat"].gt(0))
    )
    return overlap


def comparison_rows(frame):
    """One accountable series per area at the monthly municipality grain."""
    hotel_at = frame.query("country == 'AT' and source == 'STATAT_MUNICIPAL' and scope == 'hotel'")
    if hotel_at["date"].between(START, END).any():
        at = hotel_at
    else:
        at = frame.query("country == 'AT' and source == 'LAND_TIROL' and scope == 'all'")
    st = frame.loc[
        frame["country"].eq("IT")
        & frame["source"].eq("ASTAT")
        & frame["region"].eq(REGION_ST)
        & frame["muni_id"].str.fullmatch(r"021\d{3}", na=False)
        & frame["scope"].eq("hotel")
    ]
    ch = frame.query("country == 'CH' and source == 'BFS' and scope == 'hotel'")
    selected = pd.concat([ch, at, st], ignore_index=True)
    selected = selected.loc[selected["date"].between(START, END)].copy()
    require_key(selected, MONTH_KEY, "Municipal comparison")
    # A municipality can be present in a source even if its hotel series is
    # unavailable. Keep it visible in coverage audits using any scope of that source.
    source_muni = ["country", "source", "muni_id"]
    published = frame["date"].between(START, END) & frame[MEASURES].notna().any(axis=1)
    active = frame.loc[published, source_muni].drop_duplicates()
    selected = selected.merge(active, on=source_muni, how="inner", validate="m:1")
    observed = selected.loc[selected["overnights"].notna()].groupby("country")["date"]
    for area in AREAS:
        actual = pd.DatetimeIndex(observed.get_group(area).unique()) if area in observed.groups else []
        absent = MONTHS.difference(actual)
        if len(absent):
            raise ValueError(f"{area}: missing {len(absent)} comparison months; first {absent[0]:%Y-%m}")
    return selected


def regular_panel(frame, months=MONTHS):
    """Represent missing municipality-months explicitly on the requested calendar."""
    require_key(frame, MONTH_KEY, "Panel")
    municipalities = frame[MUNI_KEY].drop_duplicates()
    index = municipalities.merge(pd.DataFrame({"date": months}), how="cross")
    values = frame[MONTH_KEY + MEASURES]
    panel = index.merge(values, on=MONTH_KEY, how="left", validate="1:1")
    panel["year"], panel["month"] = panel["date"].dt.year, panel["date"].dt.month
    days = panel["date"].dt.days_in_month
    panel["daily_overnights"] = panel["overnights"] / days
    return panel


def coverage_sample(panel, selection_months=None, min_coverage=MIN_COVERAGE):
    """Pass training-only selection_months when using the sample for forecasting."""
    if selection_months is None:
        selection_months = MONTHS[~MONTHS.year.isin(PANDEMIC)]
    selection_months = pd.DatetimeIndex(selection_months).unique()
    if not len(selection_months):
        raise ValueError("Expected at least one selection month")
    eligible = panel.loc[panel["date"].isin(selection_months)]
    coverage = eligible.groupby(MUNI_KEY)["overnights"].count().div(len(selection_months))
    return coverage.rename("coverage").reset_index().assign(in_sample=lambda s: s["coverage"].ge(min_coverage))


def covered_months(panel, by):
    """Retain the observed partial sum and flag any metric's incomplete months."""
    group = panel.groupby([*by, "date"], observed=True, dropna=False)
    result = group[MEASURES].sum(min_count=1).reset_index()
    result["expected_units"] = group.size().to_numpy()
    for metric in MEASURES:
        observed = group[metric].count().to_numpy()
        result[f"{metric}_units"] = observed
        result[f"{metric}_coverage"] = observed / result["expected_units"]
        result[f"{metric}_complete"] = result[metric].where(observed == result["expected_units"])
    arrivals, nights = result["arrivals_complete"], result["overnights_complete"]
    result["average_stay"] = nights.div(arrivals.where(arrivals.gt(0)))
    return result


def annual_totals(monthly, keys, columns):
    """Aggregate only years with 12 non-missing values for each metric."""
    frame = monthly.assign(year=monthly["date"].dt.year)
    require_key(frame, [*keys, "date"], "Annual aggregation")
    return frame.groupby([*keys, "year"], observed=True)[columns].sum(min_count=12).reset_index()


def seasonal_profile(monthly, keys, metric="overnights_complete"):
    frame = monthly.assign(year=monthly["date"].dt.year, month=monthly["date"].dt.month)
    frame = frame.loc[~frame["year"].isin(PANDEMIC)].copy()
    totals = frame.groupby([*keys, "year"], observed=True)[metric].transform("sum", min_count=12)
    frame["share"] = frame[metric] / totals.where(totals.gt(0))
    return frame.groupby([*keys, "month"], observed=True)["share"].mean().reset_index()


def season_totals(panel, months, years, season_name):
    rows = panel.loc[panel["month"].isin(months)].copy()
    rows["season"] = rows["year"] + (rows["month"].eq(12) if 12 in months else 0)
    rows = rows.loc[rows["season"].isin(years)]
    return rows.groupby([*MUNI_KEY, "season"])["overnights"].sum(min_count=len(months)).rename(season_name)


def altitude_band(elevation):
    result = pd.cut(elevation, [-np.inf, 600, 1000, np.inf], labels=["<600 m", "600–999 m", "≥1000 m"], right=False)
    return result.astype("string").fillna("neznana")

