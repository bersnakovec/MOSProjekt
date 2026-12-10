"""Read the Alpine weather cells from the public Open-Meteo reanalysis archive."""
import argparse
import asyncio
from hashlib import sha256
import re
from tempfile import NamedTemporaryFile

import numpy as np
import pandas as pd

from .data import END, MUNI_KEY, REFERENCE, START, read_csv, require_key, write_csv
from .sources import CACHE, download

BUCKET = "openmeteo/data"
LAND = "copernicus_era5_land"
ERA5 = "copernicus_era5"
ARCHIVE = f"{BUCKET}/{LAND}"
START_HOUR = START
END_DAY = END + pd.offsets.MonthBegin()
HOURS = pd.date_range(START_HOUR, END_DAY, freq="h")
DAYS = pd.date_range(START_HOUR, END_DAY, freq="D", inclusive="left")
MONTH_ENDS = np.r_[0, np.flatnonzero(DAYS.day == 1)[1:], len(DAYS)]
SNOW_THRESHOLD_M = 0.10
HOT_THRESHOLD_C = 30
ORIGIN_CODES = ("2701", "351", "6621", "5586", "5192", "3203", "261")
STATION_IDS = (
    "AU000011801", "AU000015410", "AUM00011155", "IT000160220",
    "SZ000002220", "SZM00006796", "SZ000008440",
)
NOAA = "https://www.ncei.noaa.gov/pub/data/ghcn/daily"
WEATHER_VARIABLES = {
    "temperature_2m": (LAND, 0.1),
    "snow_depth": (LAND, 0.1),
    "precipitation": (ERA5, 0.25),
}


def grid_indices(latitudes, longitudes, resolution):
    """The Open-Meteo archive starts at 90° S, 180° W, with increasing latitude."""
    latitudes = np.asarray(latitudes, float)
    longitudes = np.asarray(longitudes, float)
    lat = np.rint((latitudes + 90) / resolution).astype(int)
    lon = np.rint((longitudes + 180) / resolution).astype(int)
    return list(zip(lat, lon, strict=True))


def coordinates(index, resolution):
    lat, lon = index
    return round(lat * resolution - 90, 6), round(lon * resolution - 180, 6)


def station_table():
    path = download(f"{NOAA}/ghcnd-stations.txt", "noaa-station-index.txt")
    rows = []
    with path.open(encoding="utf-8") as file:
        for line in file:
            if line[:11] in STATION_IDS:
                rows.append((line[:11], line[41:71].strip(), float(line[12:20]),
                             float(line[21:30]), float(line[31:37])))
    if len(rows) != len(STATION_IDS):
        raise ValueError("GHCN-D station list has changed")
    return pd.DataFrame(rows, columns=["station", "name", "latitude", "longitude", "elevation_m"])


def load_sites():
    municipalities = read_csv(REFERENCE / "municipal_geography.csv")
    sites = municipalities.loc[municipalities["is_alpine"].eq(True)].copy()
    require_key(sites, MUNI_KEY, "Weather sites")
    origins = municipalities.loc[
        municipalities["country"].eq("CH") & municipalities["muni_id"].isin(ORIGIN_CODES)
    ].dropna(subset=["latitude", "longitude"]).copy()
    return sites, origins


def archive_files(paths):
    """Use whole-year files when published; 21-day chunks cover remaining hours."""
    files = []
    annual_years = set()
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        match = re.fullmatch(r"year_(\d{4})\.om", name)
        if match and START.year <= int(match[1]) <= END_DAY.year:
            year = int(match[1])
            begin, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
            if begin <= HOURS[-1] and end > HOURS[0]:
                annual_years.add(year)
                files.append((path, begin, end))
    chunks = []
    for path in paths:
        match = re.search(r"/chunk_(\d+)\.om$", path)
        if match:
            begin = pd.Timestamp("1970-01-01") + pd.Timedelta(days=21 * int(match[1]))
            end = begin + pd.Timedelta(days=21)
            first, last = max(begin, HOURS[0]), min(end - pd.Timedelta(hours=1), HOURS[-1])
            if first <= last and (first.year not in annual_years or last.year not in annual_years):
                chunks.append((path, begin, end))
    return sorted(chunks, key=lambda x: x[1]) + sorted(files, key=lambda x: x[1])


class Archive:
    """Download only the needed region and time ranges, keeping resumable local chunks."""

    def __init__(self, remote, workers):
        self.remote = remote
        self.limit = asyncio.Semaphore(workers)
        self.directory = CACHE / "weather_chunks"
        self.directory.mkdir(parents=True, exist_ok=True)

    async def read_region(self, path, indices, first_hour=None, last_hour=None):
        from omfiles import OmFileReaderAsync

        y, x = np.asarray(indices).T
        bounds = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
        ranges = bounds if first_hour is None else (*bounds, slice(first_hour, last_hour))
        async with self.limit:
            reader = await OmFileReaderAsync.from_fsspec(self.remote, path)
            try:
                region = await reader.read_array(ranges)
                return region[y - y.min(), x - x.min()]
            finally:
                reader.close()

    async def read_segment(self, descriptor, indices):
        path, begin, end = descriptor
        first = max(begin, HOURS[0])
        last = min(end, HOURS[-1] + pd.Timedelta(hours=1))
        location = HOURS.get_loc(first)
        first_hour = int((first - begin) / pd.Timedelta(hours=1))
        width = int((last - first) / pd.Timedelta(hours=1))
        token = sha256(repr((path, indices, first_hour, width)).encode()).hexdigest()[:20]
        cached = self.directory / f"{token}.npy"
        if cached.exists():
            return location, np.load(cached)
        for attempt in range(3):
            try:
                values = await self.read_region(path, indices, first_hour, first_hour + width)
                if values.shape != (len(indices), width):
                    raise ValueError(f"{path}: unexpected array shape {values.shape}")
                break
            except (OSError, RuntimeError, TimeoutError):
                if attempt == 2:
                    raise
                await asyncio.sleep(2**attempt)
        with NamedTemporaryFile(dir=self.directory, delete=False) as file:
            temporary = Path(file.name)
            np.save(file, values)
        try:
            temporary.replace(cached)
        finally:
            temporary.unlink(missing_ok=True)
        return location, values

    async def variable(self, domain, name, indices):
        folder = f"{BUCKET}/{domain}/{name}"
        paths = await self.remote._ls(folder, detail=False)
        files = archive_files(paths)
        print(f"{name}: {len(indices)} cells, {len(files)} remote segments", flush=True)
        actual = np.full((len(indices), len(HOURS)), np.nan, dtype=np.float32)
        downloaded_hours = np.zeros(len(HOURS), dtype=bool)
        # Each batch bounds memory and avoids saturating a shared public archive.
        for start in range(0, len(files), 6):
            batch = files[start:start + 6]
            for loc, values in await asyncio.gather(*(self.read_segment(f, indices) for f in batch)):
                hours = slice(loc, loc + values.shape[1])
                actual[:, hours] = values
                downloaded_hours[hours] = True
            if (start + 6) % 18 == 0 or start + 6 >= len(files):
                print(f"{name}: {min(start + 6, len(files))}/{len(files)} segments", flush=True)
        required = downloaded_hours[1:] if name == "precipitation" else downloaded_hours[:-1]
        if not required.all():
            timestamp = HOURS[np.flatnonzero(~required)[0] + (name == "precipitation")]
            raise ValueError(f"{name}: remote archive has {len(required) - required.sum()} missing hours, first {timestamp}")
        return actual


def daily_values(hourly, variable):
    # Precipitation is a trailing-hour sum. Midnight closes the preceding UTC day.
    aligned = hourly[:, 1:] if variable == "precipitation" else hourly[:, :-1]
    grouped = aligned.reshape(len(hourly), len(DAYS), 24)
    if variable == "precipitation":
        return {"precipitation_mm": grouped.sum(axis=-1)}
    if variable == "snow_depth":
        return {"snow_days_10cm": (grouped.mean(axis=-1) >= SNOW_THRESHOLD_M).astype(float),
                "_valid_snow": np.isfinite(grouped).all(axis=-1)}
    return {"temperature_c": grouped.mean(axis=-1), "hot_days_30c": (grouped.max(axis=-1) >= HOT_THRESHOLD_C).astype(float),
            "_valid_hot": np.isfinite(grouped).all(axis=-1)}


def summarize_daily(values, variable):
    daily = daily_values(values, variable)
    for flag, key in [("_valid_snow", "snow_days_10cm"), ("_valid_hot", "hot_days_30c")]:
        if flag in daily:
            daily[key][~daily.pop(flag)] = np.nan

    monthly = {}
    for key, matrix in daily.items():
        valid = []
        statistics = []
        for begin, end in zip(MONTH_ENDS[:-1], MONTH_ENDS[1:], strict=True):
            days = matrix[:, begin:end]
            observed = np.isfinite(days).sum(axis=1)
            total = np.nansum(days, axis=1)
            if key == "temperature_c":
                value = np.divide(total, observed, out=np.full(total.shape, np.nan, dtype=float), where=observed > 0)
                value[observed < np.ceil(0.95 * (end - begin))] = np.nan
            else:
                value = np.asarray(total, dtype=float)
                value[observed < end - begin] = np.nan
            valid.append(observed)
            statistics.append(value)
        monthly[key] = (np.array(statistics).T, np.array(valid).T)
    return monthly


def measured_snow(stations):
    records = []
    for row in stations.itertuples(index=False):
        path = download(f"{NOAA}/all/{row.station}.dly", f"noaa-{row.station}.dly")
        with path.open(encoding="ascii") as file:
            for line in file:
                year, month = int(line[11:15]), int(line[15:17])
                if line[17:21] != "SNWD" or not START.year <= year <= END.year:
                    continue
                date = pd.Timestamp(year, month, 1)
                values = [line[i:i + 8] for i in range(21, 21 + 8 * date.days_in_month, 8)]
                valid = [int(value[:5]) for value in values if not value[6].strip() and int(value[:5]) >= 0]
                records.append((row.station, date, sum(v >= 100 for v in valid), len(valid)))
    return pd.DataFrame(records, columns=["station", "date", "observed_snow_days", "station_valid_days"])


def variable_cells(sites, origins, stations):
    return {
        "temperature_2m": [*grid_indices(sites["latitude"], sites["longitude"], 0.1),
                           *grid_indices(origins["latitude"], origins["longitude"], 0.1)],
        "snow_depth": [*grid_indices(sites["ski_latitude"].fillna(sites["latitude"]),
                                    sites["ski_longitude"].fillna(sites["longitude"]), 0.1),
                       *grid_indices(stations["latitude"], stations["longitude"], 0.1)],
        "precipitation": grid_indices(sites["latitude"], sites["longitude"], 0.25),
    }


def monthly_table(geo, keys, indices, variable_output):
    dates = DAYS[DAYS.day == 1]
    frame = geo[keys].merge(pd.DataFrame({"date": dates}), how="cross")
    for cells, output in variable_output:
        positions = [indices[cells].index(index) for index in geo[cells]]
        for name, (metric, days) in output.items():
            frame[name] = metric[positions, :].ravel()
            frame[f"{name}_valid_days"] = days[positions, :].ravel()
    return frame


async def refresh_weather(workers):
    import s3fs

    remote = s3fs.S3FileSystem(asynchronous=True, anon=True, config_kwargs={"max_pool_connections": 48})
    client = await remote.set_session()
    try:
        await build_weather(Archive(remote, workers))
    finally:
        await client.close()


async def build_weather(archive):
    sites, origins = load_sites()
    stations = station_table()
    cells = variable_cells(sites, origins, stations)
    site_count = len(sites)
    ordered = {name: sorted(set(indices)) for name, indices in cells.items()}
    for name in WEATHER_VARIABLES:
        sites[name] = cells[name][:site_count]
    origins["temperature_2m"] = cells["temperature_2m"][site_count:]
    stations["snow_depth"] = cells["snow_depth"][site_count:]

    async def process(name):
        domain, _ = WEATHER_VARIABLES[name]
        hourly = await archive.variable(domain, name, ordered[name])
        return name, summarize_daily(hourly, name)

    output = dict(await asyncio.gather(*(process(name) for name in WEATHER_VARIABLES)))
    weather = monthly_table(sites, MUNI_KEY, ordered, output.items())
    snow_cells = ordered["snow_depth"]
    elevations = await archive.read_region(f"{ARCHIVE}/static/HSURF.om", snow_cells)
    grid_height = dict(zip(snow_cells, elevations, strict=True))
    for name, title in [("temperature_2m", "temperature"), ("snow_depth", "snow"), ("precipitation", "precip")]:
        resolution = WEATHER_VARIABLES[name][1]
        loc = pd.DataFrame([coordinates(p, resolution) for p in sites[name]],
                           columns=[f"{title}_grid_latitude", f"{title}_grid_longitude"], index=sites.index)
        sites = sites.join(loc)
    sites["snow_grid_elev_m"] = sites["snow_depth"].map(grid_height)
    sites["snow_height_difference_m"] = sites["snow_grid_elev_m"] - sites["ski_elev_m"].fillna(sites["terrain_elev_m"])
    cols = MUNI_KEY + [c for c in sites if "_grid_" in c] + ["snow_height_difference_m"]
    weather = weather.merge(sites[cols], on=MUNI_KEY, validate="m:1")
    require_key(weather, [*MUNI_KEY, "date"], "Weather monthly")

    origin_weather = monthly_table(origins, ["muni_id", "muni_name"], ordered,
                                  [("temperature_2m", output["temperature_2m"])])
    origin_weather = origin_weather.rename(columns={"muni_id": "origin_id", "muni_name": "origin_city"})

    observed = measured_snow(stations)
    validation = monthly_table(stations, ["station", "name", "elevation_m"], ordered,
                               [("snow_depth", output["snow_depth"])])
    validation = validation.merge(observed, on=["station", "date"], how="left", validate="1:1")
    validation["observed_snow_days"] = validation["observed_snow_days"].where(
        validation["station_valid_days"].eq(validation["date"].dt.days_in_month)
    )
    validation["grid_elev_m"] = validation["station"].map(
        stations.set_index("station")["snow_depth"].map(grid_height)
    )
    require_key(origin_weather, ["origin_id", "date"], "Origin weather")
    require_key(validation, ["station", "date"], "Station validation")
    write_csv(weather, REFERENCE / "weather_monthly.csv.gz", float_format="%.4f")
    write_csv(origin_weather, REFERENCE / "swiss_origin_weather.csv", float_format="%.3f")
    write_csv(validation, REFERENCE / "snow_station_check.csv", float_format="%.3f")
    print(weather.groupby("country").agg(municipalities=("muni_id", "nunique"), months=("date", "nunique"),
                                          weather_rows=("temperature_c", "count")).to_string(), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3, choices=range(1, 7),
                        help="Parallel remote reads, scaled to the shared public archive")
    args = parser.parse_args()
    import truststore

    truststore.inject_into_ssl()
    asyncio.run(refresh_weather(args.workers))


if __name__ == "__main__":
    main()

