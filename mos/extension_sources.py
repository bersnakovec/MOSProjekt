"""Refresh the Eurostat, Alpine geography and Austrian municipal inputs."""
from argparse import ArgumentParser
import json
from urllib.parse import urlencode
from zipfile import ZipFile

import ijson
import pandas as pd
from shapely import prepare, transform
from shapely.geometry import Point

from .data import MEASURES, MONTH_KEY, MUNI_KEY, REFERENCE, require_key, require_month_start, write_csv
from .extension import AT_GEOGRAPHY, COUNTRIES, HOTEL_COUNTRIES, REGIONS
from .geography import BOUNDARY_URL, LAU_URL, TO_DEGREES, TO_METERS, alpine_boundary, geometry
from .sources import download

EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
VORARLBERG = (
    "https://data.vorarlberg.gv.at/katalog/wirtschaft/"
    "wirfin_vbg_tour_ankuenfte_naechtigungen_hauptgliederung_monatlich.csv"
)
SALZBURG = "https://service.salzburg.gv.at/tourdata/getTourismus?zeit=5&ort=4"


def eurostat_series(path, period, metric):
    payload = json.loads(path.read_bytes())
    dimensions = payload["dimension"]
    selectors = {"freq": "M" if period == "date" else "A", "unit": "NR", "nace_r2": "I551", "c_resid": "TOTAL"}
    for axis, code in selectors.items():
        if dimensions[axis]["category"]["index"] != {code: 0}:
            raise ValueError(f"{path.name}: unexpected Eurostat {axis} dimension")
    if payload["id"][-2:] != ["geo", "time"]:
        raise ValueError(f"{path.name}: unexpected Eurostat dimension order")
    geos = dimensions["geo"]["category"]["index"]
    times = dimensions["time"]["category"]["index"]
    values, flags = payload["value"], payload.get("status", {})
    records = []
    for area, i in geos.items():
        for time, j in times.items():
            index = str(i * len(times) + j)
            if index in values or index in flags:
                records.append((area, time, values.get(index), flags.get(index)))
    rows = pd.DataFrame(records, columns=["area_id", period, metric, f"{metric}_status"])
    rows[metric] = rows[metric].astype("Int64")
    if period == "date":
        rows["date"] = pd.to_datetime(rows["date"], format="%Y-%m")
    else:
        rows["year"] = rows["year"].astype(int)
    return rows


def eurostat_hotels(areas, freq, periods, refresh=False):
    period = "date" if freq == "M" else "year"
    query = urlencode({
        "lang": "en", "unit": "NR", "nace_r2": "I551", "c_resid": "TOTAL",
        "freq": freq, "geo": list(areas),
    }, doseq=True)
    inputs = []
    for dataset, metric in zip(periods, MEASURES, strict=True):
        path = download(f"{EUROSTAT}{dataset}?{query}", f"mos-eurostat-{dataset}.json", refresh)
        inputs.append(eurostat_series(path, period, metric))
    result = inputs[0].merge(inputs[1], on=["area_id", period], how="outer", validate="1:1")
    actual = set(result["area_id"].unique())
    if actual != set(areas):
        raise ValueError(f"Eurostat {freq}: unexpected area coverage {sorted(actual ^ set(areas))}")
    result["country"] = result["area_id"].str[:2]
    result["scope"], result["source"] = "hotel", "EUROSTAT"
    result = result[["country", "area_id", "scope", "source", period,
                     *MEASURES, "arrivals_status", "overnights_status"]]
    return result.sort_values(["area_id", period], ignore_index=True)


def municipality_inventory(lau_path, boundary_path):
    """Intersect GISCO 2024 municipalities with the 2025 perimeter in EPSG:3035."""
    boundary_wgs = alpine_boundary(boundary_path)
    boundary = transform(boundary_wgs, TO_METERS, interleaved=False)
    prepare(boundary)
    records = []
    with ZipFile(lau_path) as archive, archive.open("LAU_RG_01M_2024_3035.geojson") as stream:
        for feature in ijson.items(stream, "features.item", use_float=True):
            props = feature["properties"]
            country = props["CNTR_CODE"]
            if country not in COUNTRIES:
                continue
            outline = geometry(feature)
            if outline.area == 0 or not boundary.intersects(outline):
                continue
            overlap = boundary.intersection(outline)
            if overlap.area <= 0:
                continue
            center = transform(overlap.representative_point(), TO_DEGREES, interleaved=False)
            parts = props["GISCO_ID"].split("_", 1)
            if len(parts) != 2 or parts[0] != country:
                raise ValueError(f"Unexpected GISCO code {props['GISCO_ID']}")
            muni_id = parts[1].lstrip("0") if country == "CH" else parts[1]
            records.append((country, muni_id, props["LAU_NAME"], min(1.0, overlap.area / outline.area),
                            center.x, center.y, "GISCO_2024"))
    if not any(row[0] == "MC" for row in records):
        # The Monaco accession protocol includes the entire principality.
        monaco = Point(7.4246, 43.7384)
        if not boundary_wgs.covers(monaco):
            raise ValueError("The Alpine perimeter does not cover the reference point in Monaco")
        records.append(("MC", "MC", "Monako", 1.0, monaco.x, monaco.y, "ALPINE_CONVENTION_2025"))
    columns = [*MUNI_KEY, "muni_name", "alpine_share", "longitude", "latitude", "geography_source"]
    result = pd.DataFrame(records, columns=columns)
    require_key(result, MUNI_KEY, "Alpine municipality inventory")
    return result.sort_values(MUNI_KEY, ignore_index=True)


def vorarlberg_municipal(path):
    frame = pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype={"gkz": str}).rename(columns={
        "gkz": "muni_id", "berichtsjahr": "year", "monat": "month", "ankuenfte": "arrivals", "naechtigungen": "overnights",
    })
    frame["date"] = pd.to_datetime(frame[["year", "month"]].assign(day=1))
    require_key(frame, ["muni_id", "date", "hauptgliederung"], "Vorarlberg categories")
    grouped = frame.groupby(["muni_id", "date"])[MEASURES]
    totals = grouped.sum(min_count=1).where(grouped.count().eq(grouped.size(), axis=0)).reset_index()
    return totals.assign(country="AT", area_id="AT34", source="LAND_VORARLBERG", scope="all_reported")


def salzburg_municipal(path):
    frame = pd.read_json(path, dtype={"gemeindekennziffer": str}).rename(columns={
        "gemeindekennziffer": "muni_id", "jahr": "year", "monat": "month",
        "ankuenfte": "arrivals", "naechtigungen": "overnights",
    })
    frame["date"] = pd.to_datetime(frame[["year", "month"]].assign(day=1))
    return frame.assign(country="AT", area_id="AT32", source="LAND_SALZBURG", scope="all_reported")


def refresh_extension(refresh=False):
    monthly = eurostat_hotels(HOTEL_COUNTRIES, "M", ["tour_occ_arm", "tour_occ_nim"], refresh)
    regional = eurostat_hotels(REGIONS, "A", ["tour_occ_arn2", "tour_occ_nin2"], refresh)
    local = pd.concat([
        vorarlberg_municipal(download(VORARLBERG, "mos-vorarlberg.csv", refresh)),
        salzburg_municipal(download(SALZBURG, "mos-salzburg.json", refresh)),
    ], ignore_index=True)
    local = local[["country", "area_id", "source", "scope", "muni_id", "date", *MEASURES]]
    require_key(local, MONTH_KEY, "Salzburg and Vorarlberg")
    require_month_start(local, "Salzburg and Vorarlberg")
    if not (local["muni_id"].str.fullmatch(r"\d{5}") & local["muni_id"].str[0].map(AT_GEOGRAPHY).eq(local["area_id"])).all():
        raise ValueError("Salzburg or Vorarlberg: a municipality code does not match the federal state")
    for metric in MEASURES:
        local[metric] = local[metric].astype("Int64")
    inventory = municipality_inventory(
        download(LAU_URL, "gis-2024.geojson.zip", refresh),
        download(BOUNDARY_URL, "alpine-2025.geojson", refresh),
    )
    write_csv(monthly, REFERENCE / "eurostat_hotel_monthly.csv")
    write_csv(regional, REFERENCE / "eurostat_hotel_regions.csv")
    write_csv(local.sort_values(MONTH_KEY), REFERENCE / "austria_extra_municipal.csv.gz")
    write_csv(inventory, REFERENCE / "alpine_inventory.csv.gz", float_format="%.8f")
    print(f"Eurostat: {len(monthly)} monthly rows and {len(regional)} regional years.", flush=True)
    print(f"GISCO: {len(inventory)} intersecting municipalities. Salzburg/Vorarlberg: {len(local)} municipality-months.")


def main():
    import truststore

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Download updated snapshots")
    args = parser.parse_args()
    truststore.inject_into_ssl()
    refresh_extension(args.refresh)


if __name__ == "__main__":
    main()
