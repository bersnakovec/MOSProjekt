"""Monthly weather joins and exploratory fixed-effects models."""
import numpy as np
import pandas as pd
from dateutil.easter import easter
from scipy.spatial import cKDTree
import statsmodels.api as sm

from .data import BASE_YEARS, END, MONTH_KEY, MUNI_KEY, REFERENCE, START, WINTER, bfs_municipal, read_csv, require_key, require_month_start
from .geography import TO_METERS
from .statistics import ALT_BANDS, WINTER_YEARS, municipal_label

MAX_HEIGHT_GAP_M = 600
MIN_CLUSTERS = 5
WEATHER_METRICS = ["snow_days_10cm", "temperature_c", "precipitation_mm"]


def join_weather(panel, weather=None):
    if weather is None:
        weather = read_csv(REFERENCE / "weather_monthly.csv.gz", parse_dates=["date"])
    require_key(panel, MONTH_KEY, "Tourism weather input")
    require_key(weather, MONTH_KEY, "Monthly weather")
    require_month_start(weather, "Monthly weather")
    if not weather["date"].between(START, END).all():
        raise ValueError("Monthly weather falls outside the study window")
    sample = panel.loc[panel["alpine_sample"]]
    result = sample.merge(weather, on=MONTH_KEY, how="left", validate="1:1", indicator="weather_join")
    result["weather_matched"] = result.pop("weather_join").eq("both")
    result["weather_complete"] = result[WEATHER_METRICS].notna().all(axis=1)
    result["height_match"] = result["snow_height_difference_m"].abs().le(MAX_HEIGHT_GAP_M)
    return result


def weather_coverage(panel):
    return panel.groupby(["country", "scope", "year", "height_band"], observed=True).agg(
        občina_mesecev=("date", "size"),
        s_prenočitvami=("overnights", "count"),
        z_vremenskim_ključem=("weather_matched", "sum"),
        z_veljavnimi_merami=("weather_complete", "sum"),
        z_višinskim_ujemanjem=("height_match", "sum"),
        veljavnih_dni_sneg=("snow_days_10cm_valid_days", "min"),
    ).reset_index()


def weather_anomalies(panel):
    columns = ["overnights", "temperature_c", "precipitation_mm", "snow_days_10cm"]
    reference = panel.loc[panel["year"].isin(BASE_YEARS)]
    baseline = reference.groupby([*MUNI_KEY, "month"])[columns].mean()
    result = panel.merge(baseline, on=[*MUNI_KEY, "month"], how="left", validate="m:1", suffixes=("", "_ref"))
    result["nights_anomaly_pct"] = (
        result["overnights"] / result["overnights_ref"].where(result["overnights_ref"].gt(0)) - 1
    ) * 100
    result["snow_anomaly_days"] = result["snow_days_10cm"] - result["snow_days_10cm_ref"]
    return result


def station_performance():
    check = pd.read_csv(REFERENCE / "snow_station_check.csv", parse_dates=["date"])
    check = check.loc[check["date"].dt.month.isin(WINTER)].copy()
    check["grid_minus_station"] = check["snow_days_10cm"] - check["observed_snow_days"]
    check["abs_error"] = check["grid_minus_station"].abs()
    return check.groupby(["station", "name"], observed=True).agg(
        mesecev=("abs_error", "count"),
        višina_postaje_m=("elevation_m", "first"),
        višina_celice_m=("grid_elev_m", "first"),
        povprečna_napaka_dni=("grid_minus_station", "mean"),
        povprečna_absolutna_napaka_dni=("abs_error", "mean"),
    ).reset_index()


def easter_window():
    counts = {}
    for year in range(START.year, END.year + 1):
        sunday = pd.Timestamp(easter(year))
        for day in pd.date_range(sunday - pd.Timedelta(days=2), periods=5):
            month = day.to_period("M").to_timestamp()
            counts[month] = counts.get(month, 0) + 1
    return counts


def _fit_effect(frame, predictors, exposure, fixed, cluster, time, response="log_daily_nights"):
    columns = [response, *predictors, *fixed, cluster, time]
    data = frame.dropna(subset=list(dict.fromkeys(columns))).copy()
    units = data[MUNI_KEY].drop_duplicates().shape[0]
    clusters = data[cluster].nunique()
    result = {"opazovanj": len(data), "občin": units, "blokov": clusters,
              "ocena (%)": np.nan, "spodnja 95 %": np.nan, "zgornja 95 %": np.nan,
              "p opisno": np.nan, "status": "premalo podatkov"}
    if clusters < MIN_CLUSTERS or units < 8:
        return result

    # Frisch–Waugh–Lovell within transformation absorbs the municipality-level
    # or municipality×calendar-month effects before fitting the year indicators.
    year_dummies = pd.get_dummies(data[time], prefix="year", drop_first=True, dtype=float)
    values = data[[response, *predictors]].join(year_dummies)
    demeaned = values - values.groupby([data[c] for c in fixed]).transform("mean")
    x = demeaned.drop(columns=response)
    x = x.loc[:, x.abs().max().gt(1e-10)]
    if exposure not in x or np.linalg.matrix_rank(x.to_numpy()) < x.shape[1]:
        result["status"] = "premalo neodvisne variacije"
        return result

    model = sm.OLS(demeaned[response], x).fit(
        cov_type="cluster", cov_kwds={"groups": data[cluster]}, use_t=True
    )
    limits = model.conf_int().loc[exposure].to_numpy()
    result.update({
        "ocena (%)": 100 * np.expm1(model.params[exposure]),
        "spodnja 95 %": 100 * np.expm1(limits[0]),
        "zgornja 95 %": 100 * np.expm1(limits[1]),
        "p opisno": model.pvalues[exposure],
        "status": "ocenjeno" if clusters >= 8 else "malo prostorskih blokov",
    })
    return result


def snow_models(panel):
    frame = panel.loc[panel["has_ski"].eq(True) & panel["month"].isin(WINTER)].copy()
    frame["winter_year"] = frame["year"] + frame["month"].eq(12)
    frame = frame.loc[frame["winter_year"].isin(WINTER_YEARS)].copy()
    frame["log_daily_nights"] = np.log1p(frame["daily_overnights"])
    frame["snow_10_days"] = frame["snow_days_10cm"] / 10
    frame["temperature_5c"] = frame["temperature_c"] / 5
    frame["precipitation_100mm"] = frame["precipitation_mm"] / 100
    frame["easter_window_days"] = frame["date"].map(easter_window()).fillna(0)
    predictors = ["snow_10_days", "temperature_5c", "precipitation_100mm", "easter_window_days"]
    winter = []
    for country, region in frame.groupby("country"):
        match = region.loc[region["height_match"]]
        samples = {
            "vsi višinski pasovi": match,
            **{band: match.loc[match["height_band"].eq(band)] for band in ALT_BANDS},
            "občutljivost ≤300 m": region.loc[region["snow_height_difference_m"].abs().le(300)],
            "občutljivost brez višinskega reza": region,
        }
        for band, subset in samples.items():
            fit = _fit_effect(subset, predictors, "snow_10_days", ["muni_id", "month"], "spatial_block", "winter_year")
            winter.append({"country": country, "območje": municipal_label(country, region["source"].iat[0]),
                           "scope": region["scope"].iat[0], "višinski pas": band, **fit})
    return pd.DataFrame(winter)


def swiss_june_model(panel, root):
    cities = pd.read_csv(REFERENCE / "swiss_origin_weather.csv", dtype={"origin_id": str}, parse_dates=["date"])
    require_key(cities, ["origin_id", "date"], "Swiss origin weather")
    coords = read_csv(REFERENCE / "municipal_geography.csv").query("country == 'CH'")
    sites = panel.loc[
        panel["country"].eq("CH") & panel["alpine_sample"] & panel["month"].eq(6)
    ].dropna(subset=["latitude", "longitude"]).copy()
    origins = coords.loc[coords["muni_id"].isin(cities["origin_id"].unique())]
    if origins.empty:
        raise ValueError("No reference points for the Swiss lowland origins")

    def meters(frame):
        return np.column_stack(TO_METERS(frame["longitude"], frame["latitude"]))

    distances, positions = cKDTree(meters(origins)).query(meters(sites))
    sites["origin_id"] = origins["muni_id"].to_numpy()[positions]
    sites["origin_distance_km"] = distances / 1000
    domestic = bfs_municipal(root, residence="Switzerland")[MONTH_KEY + ["overnights"]]
    sites = sites.merge(domestic, on=MONTH_KEY, how="left", validate="1:1", suffixes=("", "_domestic"))
    sites = sites.merge(cities[["origin_id", "date", "origin_city", "hot_days_30c"]],
                        on=["origin_id", "date"], how="left", validate="m:1")
    sites = sites.loc[~sites["year"].isin([2020, 2021]) & sites["origin_distance_km"].le(150)].copy()
    sites["log_daily_nights"] = np.log1p(sites["overnights_domestic"] / 30)
    sites["hot_5_days"] = sites["hot_days_30c"] / 5
    fit = _fit_effect(sites, ["hot_5_days"], "hot_5_days", ["muni_id"], "origin_id", "year")
    return pd.DataFrame([fit]), sites

