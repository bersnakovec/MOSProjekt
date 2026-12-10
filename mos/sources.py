"""Download and normalize the official tourism inputs used by the notebooks."""
import argparse
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

from lxml import html
import pandas as pd

from .data import (
    MEASURES,
    REFERENCE,
    ROOT,
    SOURCE_KEY,
    require_key,
    require_month_start,
    write_csv,
)

CACHE = ROOT / "data/.cache"
AT_OPEN = "https://data.statistik.gv.at/data/OGD_touextsai_Tour_UA_1.csv"
TIROL = "https://statistik.tirol.gv.at/homepage/tourismus/ank_nacht_mon/index.html"
BFS_API = (
    "https://www.pxweb.bfs.admin.ch/api/v1/en/"
    "px-x-1003020000_102/px-x-1003020000_102.px"
)
BFS_HISTORY = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/347606/master"
ASTAT_HISTORY = (
    "https://assets-eu-01.kc-usercontent.com/b5376750-8076-01cf-17d2-d343e29778a7/"
    "563eebc1-3420-489d-9986-e6a5925a7f43/astat%20data%2006_2026%20Zeitreihe.xlsx"
)
ASTAT_COMMUNES_HISTORY = (
    "https://assets-eu-01.kc-usercontent.com/b5376750-8076-01cf-17d2-d343e29778a7/"
    "17a9c673-9799-4497-967f-ad52d963008f/astat%20data%2006_2026%20Gemeindetabellen.xlsx"
)
HOTEL_AT = ("BBTR-01", "BBTR-02", "BBTR-03")
MONTHLY_AREA_KEY = ["country", "area_id", "scope", "date"]


def download(url, filename, refresh=False, body=None):
    """Keep immutable downloaded snapshots unless a refresh is requested."""
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / filename
    if target.exists() and not refresh:
        return target
    headers = {"User-Agent": "MOSProjekt/1.0 (academic tourism analysis)"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    request = Request(url, headers=headers, data=data)
    with NamedTemporaryFile(dir=CACHE, delete=False) as output:
        temporary = Path(output.name)
    try:
        with urlopen(request, timeout=120) as response, temporary.open("wb") as file:
            while chunk := response.read(1024 * 1024):
                file.write(chunk)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def austria_monthly(path):
    rename = {
        "C-SDB_TIT-0": "date",
        "C-W96-0": "state",
        "C-BBTR-0": "category",
        "F-ANK": "arrivals",
        "F-UEB": "overnights",
    }
    frame = pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str).rename(columns=rename)
    frame = frame.loc[frame["date"].str.fullmatch(r"\d{4}(0[1-9]|1[0-2])", na=False)].copy()
    frame["date"] = pd.to_datetime(frame["date"], format="%Y%m")
    frame[MEASURES] = frame[MEASURES].apply(pd.to_numeric)
    require_key(frame, ["state", "category", "date"], "Statistik Austria open data")
    states = frame.groupby("date")["state"].nunique()
    if not states.eq(9).all():
        raise ValueError("Statistik Austria: expected nine federal states per month")
    selections = {"AT": frame, "AT-TIROL": frame.loc[frame["state"].eq("W96-7")]}
    data = []
    for area, rows in selections.items():
        for scope, scope_rows in [
            ("all", rows),
            ("hotel", rows.loc[rows["category"].isin(HOTEL_AT)]),
        ]:
            total = scope_rows.groupby("date")[MEASURES].sum(min_count=1).reset_index()
            data.append(total.assign(country="AT", area_id=area, source="STATAT_OPEN", scope=scope))
    return pd.concat(data, ignore_index=True)


def tirol_municipal(path):
    """Read Land Tirol calendar-year tables keyed by the official Gemnr."""
    tree = html.parse(str(path), parser=html.HTMLParser(encoding="utf-8"))
    rows = []
    for section in tree.xpath("//div[./h3 and .//table]"):
        title = section.find("h3").text_content()
        year = re.search(r"im Kalenderjahr (\d{4})\s*$", title)
        if year is None:
            continue
        for table in section.xpath(".//table"):
            headers = [x.text_content().strip() for x in table.xpath("./thead/tr[1]/th")]
            if headers[:3] != ["Gemeinde", "Gemnr", "Bezirk"]:
                continue
            for line in table.xpath("./tbody/tr"):
                values = [cell.text_content().strip() for cell in line.xpath("./td|./th")]
                if len(values) != 27 or not re.fullmatch(r"7\d{4}", values[1]):
                    continue
                name, code, district = values[:3]
                for month, (arrivals, nights) in enumerate(
                    zip(values[3:15], values[15:27], strict=True), start=1
                ):
                    rows.append((code, name, district, f"{year[1]}-{month:02d}-01", arrivals, nights))
    frame = pd.DataFrame(rows, columns=["muni_id", "muni_name", "region", "date", *MEASURES])
    if frame.empty:
        raise ValueError("Land Tirol: no municipality tables matched")
    for metric in MEASURES:
        frame[metric] = pd.to_numeric(frame[metric].str.replace(".", "", regex=False), errors="coerce")
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.loc[frame["date"].le(frame.loc[frame["overnights"].notna(), "date"].max())].copy()
    frame = frame.assign(country="AT", source="LAND_TIROL", scope="all", beds=float("nan"))
    require_key(frame, SOURCE_KEY, "Land Tirol")
    return frame.sort_values(["muni_id", "date"], ignore_index=True)


def bfs_monthly(refresh=False):
    meta = json.loads(download(BFS_API, "bfs-national-meta.json", refresh).read_text(encoding="utf-8"))
    years = next(v["values"] for v in meta["variables"] if v["code"] == "Jahr")
    values = {"Jahr": years, "Monat": [str(m) for m in range(1, 13)], "Kanton": ["8100"],
              "Herkunftsland": ["00"], "Indikator": ["1", "2"]}
    query = [{"code": key, "selection": {"filter": "item", "values": strings}}
             for key, strings in values.items()]
    body = {"query": query, "response": {"format": "json"}}
    path = download(BFS_API, "bfs-national.json", refresh, body)
    payload = json.loads(path.read_text(encoding="utf-8"))
    # PxWeb returns a separate categorical indicator when it is included in the key.
    dimensions = [c["code"] for c in payload["columns"] if c["type"] in ("d", "t")]
    rows = [dict(zip(dimensions, item["key"], strict=True), value=item["values"][0])
            for item in payload["data"]]
    raw = pd.DataFrame(rows)
    raw["value"] = pd.to_numeric(raw["value"], errors="coerce")
    raw["date"] = pd.to_datetime(raw["Jahr"] + "-" + raw["Monat"], format="%Y-%m")
    require_key(raw, ["date", "Indikator"], "BFS national")
    return (
        raw.pivot(index="date", columns="Indikator", values="value")
        .rename_axis(columns=None)
        .rename(columns={"1": "arrivals", "2": "overnights"})
        .dropna(how="all")
        .reset_index()
        .assign(country="CH", area_id="CH", scope="hotel", source="BFS_HESTA")
    )


def astat_history(path):
    # The Italian month column is an actual Excel date, including January rows.
    frame = pd.read_excel(path, sheet_name="Tab. 4", header=None, usecols=[1, 2, 5])
    frame.columns = [*MEASURES, "date"]
    footnotes = {"gen-20 (a)": "2020-01-01", "gen-21 (a)": "2021-01-01"}
    date_labels = frame["date"].replace(footnotes)
    frame["date"] = pd.to_datetime(date_labels, format="%Y-%m-%d", errors="coerce")
    invalid = frame["date"].isna() & pd.to_numeric(frame["arrivals"], errors="coerce").notna()
    if invalid.any():
        raise ValueError(f"ASTAT history: unreadable month labels {date_labels[invalid].tolist()}")
    frame = frame.dropna(subset=["date"]).copy()
    frame[MEASURES] = frame[MEASURES].apply(pd.to_numeric, errors="raise")
    return frame.assign(country="IT", area_id="IT", source="ASTAT_TIME_SERIES", scope="all")


def astat_province(root=ROOT):
    columns = ["TOUR_GEO", "CATEGORY", "INDICATOR", "TIME_PERIOD", "OBS_VALUE"]
    series = []
    for file in sorted((root / "astat_tourism_monthly").glob("????-??.csv")):
        raw = pd.read_csv(file, sep=";", usecols=columns, dtype=str)
        selected = raw.loc[
            raw["TOUR_GEO"].eq("ITH10")
            & raw["CATEGORY"].isin(["A", "TOTAL"])
            & raw["INDICATOR"].isin(["ARRIVALS_N", "OVERNIGHTS_N"])
        ]
        series.append(selected)
    frame = pd.concat(series, ignore_index=True)
    frame["date"] = pd.to_datetime(frame["TIME_PERIOD"], format="%Y-%m")
    frame["OBS_VALUE"] = pd.to_numeric(frame["OBS_VALUE"], errors="coerce")
    require_key(frame, ["date", "CATEGORY", "INDICATOR"], "ASTAT provincial total")
    result = (
        frame.pivot(index=["date", "CATEGORY"], columns="INDICATOR", values="OBS_VALUE")
        .rename_axis(columns=None)
        .rename(columns={"ARRIVALS_N": "arrivals", "OVERNIGHTS_N": "overnights"})
        .reset_index()
    )
    result["scope"] = result.pop("CATEGORY").map({"A": "hotel", "TOTAL": "all"})
    return result.assign(country="IT", area_id="IT", source="ASTAT")


def astat_annual_history(path):
    frame = pd.read_excel(path, sheet_name="TAB", header=None, nrows=84, usecols=[0, 9, 10])
    frame.columns = ["year", *MEASURES]
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce")
    frame = frame.loc[frame["year"].between(1950, 1958)].copy()
    frame["year"] = frame["year"].astype(int)
    frame[MEASURES] = frame[MEASURES].apply(pd.to_numeric)
    # The source records both 1958 totals as zero, indicating an unreported year.
    frame.loc[frame[MEASURES].eq(0).all(axis=1), MEASURES] = float("nan")
    require_key(frame, ["year"], "ASTAT annual history")
    return frame.assign(country="IT", source="ASTAT_MUNICIPAL_TABLE_TOTAL", scope="all")


def bfs_history(path):
    from pypdf import PdfReader

    pdf = PdfReader(path)
    rows = []
    for index in (37, 38):
        for line in pdf.pages[index].extract_text(extraction_mode="layout").splitlines():
            match = re.match(r"\s*(\d{4})\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s", line)
            if match and 1934 <= int(match[1]) <= 2003:
                rows.append((int(match[1]), int(match[4].replace(",", "")) * 1_000))
    if [year for year, _ in rows] != list(range(1934, 2004)):
        raise ValueError("BFS historic annual series should cover each year 1934–2003")
    return pd.DataFrame(rows, columns=["year", "overnights"]).assign(
        country="CH", source="BFS_2009_TABLE_5_2", scope="hotel", arrivals=float("nan")
    )


def refresh_tourism(refresh=False):
    at = austria_monthly(download(AT_OPEN, "statat.csv", refresh))
    tyrol = tirol_municipal(download(TIROL, "tyrol-monthly.html", refresh))
    ch = bfs_monthly(refresh)
    jt = astat_province()
    jt_history = astat_history(download(ASTAT_HISTORY, "astat-history.xlsx", refresh))
    newest_jt = jt.loc[jt["scope"].eq("all"), "date"].max()
    jt = pd.concat([
        jt.loc[jt["scope"].eq("hotel") | ~jt["date"].isin(jt_history["date"])],
        jt_history,
    ], ignore_index=True)
    if jt["date"].max() != newest_jt:
        raise ValueError("ASTAT history extends beyond the current provincial series")
    monthly = pd.concat([at, ch, jt], ignore_index=True)
    require_key(monthly, MONTHLY_AREA_KEY, "Official totals")
    require_month_start(monthly, "Official totals")
    monthly = monthly[MONTHLY_AREA_KEY + ["source", *MEASURES]].sort_values(MONTHLY_AREA_KEY)
    ch_history = bfs_history(download(BFS_HISTORY, "bfs-history.pdf", refresh))
    jt_annual = astat_annual_history(download(ASTAT_COMMUNES_HISTORY, "astat-municipal-history.xlsx", refresh))
    historic = pd.concat([ch_history, jt_annual], ignore_index=True)
    write_csv(monthly, REFERENCE / "area_monthly.csv")
    write_csv(tyrol, REFERENCE / "tirol_monthly.csv.gz")
    write_csv(historic, REFERENCE / "area_historical_annual.csv")
    print(monthly.groupby(["area_id", "scope"])["date"].agg(["min", "max", "count"]).to_string())
    print(f"Land Tirol: {tyrol['muni_id'].nunique()} municipalities, {len(tyrol):,} rows")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Download updated snapshots")
    refresh_tourism(parser.parse_args().refresh)


if __name__ == "__main__":
    main()

