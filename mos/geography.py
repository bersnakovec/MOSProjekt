"""Build the municipality crosswalk for the Alpine Convention study."""
import argparse
from hashlib import sha256
import json
from urllib.parse import urlencode
from zipfile import ZipFile

import ijson
import pandas as pd
from pyproj import Transformer
from shapely import STRtree, force_2d, make_valid, transform
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

from .data import MUNI_KEY, REFERENCE, comparison_rows, load_tourism, require_key, write_csv
from .sources import download

BOUNDARY_URL = (
    "https://www.atlas.alpconv.org/geoserver/ows?service=WFS&version=2.0.0&request=GetFeature"
    "&typeNames=geonode:Alpine_Convention_Perimeter_2025&srsName=EPSG:4326&outputFormat=application%2Fjson"
)
LAU_URL = "https://gisco-services.ec.europa.eu/distribution/v2/lau/download/ref-lau-2024-01m.geojson.zip"
CH_BOUNDARIES_URL = "https://dam-api.bfs.admin.ch/hub/api/dam/assets/34367751/master"
SKI_URL = "https://tiles.openskimap.org/geojson/ski_areas.geojson"
ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
TO_METERS = Transformer.from_crs(4326, 3035, always_xy=True).transform
TO_DEGREES = Transformer.from_crs(3035, 4326, always_xy=True).transform
CH_TO_DEGREES = Transformer.from_crs(2056, 4326, always_xy=True).transform
ALPINE_SHARE_MIN = 0.05
ATTRIBUTION = (
    "Meja: Alpska konvencija 2025 (CC BY 4.0). Občine: © EuroGeographics / Eurostat GISCO 2024 in BFS GEOSTAT 2025.\n"
    "Smučišča: OpenSkiData / OpenSkiMap.org, © OpenStreetMap contributors (ODbL), "
    "Skimap.org, Who’s On First, © Mapterhorn."
)


def geometry(feature):
    return make_valid(force_2d(shape(feature["geometry"])))


def area_feature_dict(path, wanted):
    with ZipFile(path) as archive, archive.open("LAU_RG_01M_2024_4326.geojson") as stream:
        result = {}
        for feature in ijson.items(stream, "features.item", use_float=True):
            props = feature["properties"]
            country, _, muni_id = props["GISCO_ID"].partition("_")
            if country == "CH":
                muni_id = muni_id.lstrip("0")
            key = (country, muni_id)
            if key in wanted:
                if key in result:
                    raise ValueError(f"GISCO: duplicate municipality {key}")
                result[key] = (props["LAU_NAME"], geometry(feature), None, None)
    return result


def swiss_footprints(path, wanted):
    result = {}
    with ZipFile(path) as archive:
        file = next(n for n in archive.namelist() if n.endswith("/Communes_G1_20250101_2056.geojson"))
        with archive.open(file) as data:
            for feature in ijson.items(data, "features.item", use_float=True):
                props = feature["properties"]
                key = ("CH", str(props["GDENR"]))
                if key not in wanted or props["CODE_ISO"] != "CH":
                    continue
                outline = transform(geometry(feature), CH_TO_DEGREES, interleaved=False)
                center = None
                if props["E_CNTR"] and props["N_CNTR"]:
                    center = Point(*CH_TO_DEGREES(props["E_CNTR"], props["N_CNTR"]))
                result[key] = (props["GDENAME"], outline, center, props.get("Z_CNTR"))
    return result


def alpine_boundary(path):
    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    return unary_union([geometry(feature) for feature in features])


def ski_areas(path):
    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    results = []
    for feature in features:
        props = feature["properties"]
        in_scope = {p["iso3166_1Alpha2"] for p in props.get("places", [])} & {"AT", "CH", "IT"}
        if not (in_scope and "downhill" in props.get("activities", []) and props.get("status") == "operating"):
            continue
        if not feature["geometry"] or not props.get("name"):
            continue
        stats = props.get("statistics") or {}
        downhill = ((stats.get("runs") or {}).get("byActivity") or {}).get("downhill") or {}
        length = sum(s.get("lengthInKm", 0) for s in downhill.get("byDifficulty", {}).values())
        results.append((props["name"], geometry(feature), length))
    return results


def profile_municipalities(municipalities, footprints, boundary, resorts):
    boundary_m = transform(boundary, TO_METERS, interleaved=False)
    ski_names, ski_wgs, downhill_km = zip(*resorts, strict=True)
    ski_m = [transform(geom, TO_METERS, interleaved=False) for geom in ski_wgs]
    tree = STRtree(ski_m)
    records = []
    for row in municipalities.itertuples(index=False):
        item = {"country": row.country, "muni_id": row.muni_id, "muni_name": row.muni_name,
                "source": row.source, "boundary_match": False, "is_alpine": pd.NA, "has_ski": pd.NA}
        if (row.country, row.muni_id) not in footprints:
            records.append(item)
            continue
        name, outline, center, height = footprints[row.country, row.muni_id]
        outline_m = transform(outline, TO_METERS, interleaved=False)
        point = outline.representative_point() if center is None else center
        latitude, longitude = point.y, point.x
        overlap = outline_m.intersection(boundary_m)
        share = overlap.area / outline_m.area
        alpine = share >= ALPINE_SHARE_MIN
        item.update(boundary_match=True, boundary_name=name, latitude=latitude, longitude=longitude,
                    alpine_share=share, is_alpine=alpine, has_ski=False, terrain_elev_m=height,
                    elevation_source="BFS_GEOSTAT" if height is not None else "Copernicus_GLO_90")
        if alpine:
            matches = tree.query(overlap, predicate="intersects")
            if len(matches):
                selected = max(
                    matches, key=lambda i: (downhill_km[i], overlap.intersection(ski_m[i]).area, ski_names[i])
                )
                ski_point = transform(
                    overlap.intersection(ski_m[selected]).representative_point(), TO_DEGREES, interleaved=False
                )
                item.update(has_ski=True, ski_name=ski_names[selected], ski_longitude=round(ski_point.x, 6),
                            ski_latitude=round(ski_point.y, 6))
        records.append(item)
    return pd.DataFrame(records)


def elevations(points):
    """Sample Copernicus GLO-90 at the given WGS84 points, preserving order."""
    values = []
    for i in range(0, len(points), 80):
        chunk = points[i:i + 80]
        query = urlencode({
            "latitude": ",".join(f"{p[0]:.6f}" for p in chunk),
            "longitude": ",".join(f"{p[1]:.6f}" for p in chunk),
        })
        digest = sha256(query.encode()).hexdigest()[:16]
        path = download(f"{ELEVATION_URL}?{query}", f"elevation-{digest}.json")
        payload = json.loads(path.read_text(encoding="utf-8"))
        if len(payload["elevation"]) != len(chunk):
            raise ValueError("Elevation service returned an unexpected number of values")
        values.extend(payload["elevation"])
    return values


def refresh_geography(refresh=False):
    selected = comparison_rows(load_tourism())
    muni = selected.sort_values("date").drop_duplicates(MUNI_KEY, keep="last")
    muni = muni.sort_values(MUNI_KEY)[MUNI_KEY + ["muni_name", "source"]]
    wanted = set(muni[MUNI_KEY].itertuples(index=False, name=None))
    footprints = area_feature_dict(download(LAU_URL, "gis-2024.geojson.zip", refresh), wanted)
    footprints.update(swiss_footprints(download(CH_BOUNDARIES_URL, "bfs-geometry-2025.zip", refresh), wanted))
    boundary = alpine_boundary(download(BOUNDARY_URL, "alpine-2025.geojson", refresh))
    resorts = ski_areas(download(SKI_URL, "ski-areas.geojson", refresh))
    result = profile_municipalities(muni, footprints, boundary, resorts)
    for lat, lon, alt in [
        ("latitude", "longitude", "terrain_elev_m"),
        ("ski_latitude", "ski_longitude", "ski_elev_m"),
    ]:
        if alt not in result:
            result[alt] = float("nan")
        available = result[lat].notna() & result[alt].isna()
        coordinates = result.loc[available, [lat, lon]].itertuples(index=False, name=None)
        result.loc[available, alt] = elevations(list(coordinates))
    # Spatial blocks for uncertainty. Projected bins are approximately 45 km wide.
    located = result["longitude"].notna()
    east, north = TO_METERS(result.loc[located, "longitude"], result.loc[located, "latitude"])
    result.loc[located, "spatial_block"] = (
        [f"{int(x // 45_000)}-{int(y // 45_000)}" for x, y in zip(east, north, strict=True)]
    )
    require_key(result, MUNI_KEY, "Municipality geography")
    write_csv(result, REFERENCE / "municipal_geography.csv", float_format="%.6f")

    simplified = boundary.simplify(0.001, preserve_topology=True)
    feature = {"type": "Feature", "properties": {"source": BOUNDARY_URL, "vintage": 2025},
               "geometry": mapping(simplified)}
    with (REFERENCE / "alpine_boundary.geojson").open("w", encoding="utf-8") as file:
        json.dump({"type": "FeatureCollection", "features": [feature]}, file, separators=(",", ":"))
        file.write("\n")
    print(result.groupby("country")[["boundary_match", "is_alpine", "has_ski"]].sum().to_string())
    print(result.loc[~result["boundary_match"], MUNI_KEY + ["muni_name"]].to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Download updated snapshots")
    refresh_geography(parser.parse_args().refresh)


if __name__ == "__main__":
    main()

