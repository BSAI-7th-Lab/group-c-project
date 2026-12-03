"""GC-9: download the free data layers for the Margalla Hills grid.

    python download_data.py          # writes everything into ./raw/

Standard library only, so it runs on any Python 3.8+ without installing anything.

Sources (all free and open, no keys):
  * Copernicus GLO-30 DEM, tiles N33 E072 and N33 E073 (AWS open data)
  * ESA WorldCover 2021 v200 10 m land cover, tile N33E072 (AWS open data)
  * OpenStreetMap via Overpass: roads, tracks and trails, fire stations, settlements (ODbL)
  * Open-Meteo ERA5 archive: hourly 10 m wind at the park centre, 2012-2025 (CC BY 4.0)
  * NASA FIRMS: optional, only when the environment variable FIRMS_MAP_KEY is set

The DEM and WorldCover files are Cloud-Optimised GeoTIFFs of 25-300 MB each.
Only the part over the park is needed, so the script reads the TIFF header and
downloads just the internal tiles that overlap the park (HTTP range requests),
a few MB in total. build_grid.py decodes them (raw/cog_*/).

Files that already exist are skipped, so it can be re-run after a dropped
connection. Progress goes to the console and to raw/download.log.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import struct
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parent / "raw"
LOG = RAW / "download.log"

# Grid area: the park plus about 1.5 km on every side
SOUTH, WEST, NORTH, EAST = 33.66, 72.90, 33.83, 73.21
PARK_CENTRE = (33.75, 73.05)

COGS = {
    "dem_E072": "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N33_00_E072_00_DEM/Copernicus_DSM_COG_10_N33_00_E072_00_DEM.tif",
    "dem_E073": "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N33_00_E073_00_DEM/Copernicus_DSM_COG_10_N33_00_E073_00_DEM.tif",
    "worldcover": "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_N33E072_Map.tif",
}
OVERPASS_URLS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
                 "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
OPEN_METEO = "https://archive-api.open-meteo.com/v1/archive"
FIRMS = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{source}/{bbox}/10/{date}"

# Every road, track and trail near the park; only the main roads in the city to the south
OVERPASS_QUERY = f"""
[out:json][timeout:300];
(
  way["highway"](33.70,{WEST},{NORTH},{EAST});
  way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|motorway_link|trunk_link|primary_link|secondary_link|tertiary_link)$"](33.60,{WEST},33.70,{EAST});
);
out tags geom;
(
  node["amenity"="fire_station"](33.55,72.80,33.90,73.30);
  way["amenity"="fire_station"](33.55,72.80,33.90,73.30);
  node["emergency"="ambulance_station"](33.55,72.80,33.90,73.30);
  node["place"](33.60,{WEST},{NORTH},{EAST});
);
out tags center;
"""

UA = {"User-Agent": "margalla-wildfire-student-project/1.0 (Bahria University)"}


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def http(url: str, data: bytes | None = None, byte_range: tuple[int, int] | None = None, timeout: int = 300) -> bytes:
    headers = dict(UA)
    if byte_range:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1] - 1}"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def retry(fn, what: str, tries: int = 4):
    for attempt in range(1, tries + 1):
        try:
            return fn()
        except Exception as exc:
            log(f"  try {attempt}/{tries} failed for {what}: {exc}")
            time.sleep(4 * attempt)
    raise RuntimeError(f"could not download {what}")


def fetch(url: str, dest: Path, data: bytes | None = None) -> bool:
    if dest.exists() and dest.stat().st_size > 0:
        log(f"skip (exists) {dest.name}")
        return True
    try:
        body = retry(lambda: http(url, data=data), dest.name)
    except RuntimeError as exc:
        log(str(exc))
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    log(f"ok   {dest.name} ({len(body) / 1e6:.2f} MB)")
    return True


# ---------------------------------------------------------------- COG window
TAGS = {256: "width", 257: "height", 258: "bits", 259: "compression", 277: "spp", 317: "predictor",
        322: "tile_w", 323: "tile_h", 324: "tile_offsets", 325: "tile_counts", 339: "sample_format",
        33550: "pixel_scale", 33922: "tiepoint", 42113: "nodata"}
TYPES = {1: ("B", 1), 2: ("c", 1), 3: ("H", 2), 4: ("I", 4), 5: ("II", 8), 6: ("b", 1), 7: ("B", 1), 8: ("h", 2),
         9: ("i", 4), 11: ("f", 4), 12: ("d", 8), 16: ("Q", 8), 17: ("q", 8), 18: ("Q", 8)}


def read_ifd(url: str, head: bytes):
    """First IFD (full resolution) of a classic or Big TIFF. Fetches more bytes if needed."""
    bo = "<" if head[:2] == b"II" else ">"
    big = struct.unpack(bo + "H", head[2:4])[0] == 43
    buf = bytearray(head)

    def need(end: int) -> None:
        if end > len(buf):
            more = retry(lambda: http(url, byte_range=(len(buf), max(end, len(buf) + 65536))), "tiff header")
            buf.extend(more)

    if big:
        off = struct.unpack(bo + "Q", buf[8:16])[0]
        need(off + 8)
        n = struct.unpack(bo + "Q", buf[off:off + 8])[0]
        entry, start, cnt_fmt, val_size = 20, off + 8, "Q", 8
    else:
        off = struct.unpack(bo + "I", buf[4:8])[0]
        need(off + 2)
        n = struct.unpack(bo + "H", buf[off:off + 2])[0]
        entry, start, cnt_fmt, val_size = 12, off + 2, "I", 4
    need(start + n * entry)
    info = {"byteorder": bo}
    for i in range(n):
        e = start + i * entry
        tag, typ = struct.unpack(bo + "HH", buf[e:e + 4])
        count = struct.unpack(bo + cnt_fmt, buf[e + 4:e + 4 + val_size])[0]
        if tag not in TAGS or typ not in TYPES:
            continue
        fmt, size = TYPES[typ]
        nbytes = size * count
        if nbytes <= val_size:
            raw = bytes(buf[e + 4 + val_size:e + 4 + val_size + nbytes])
        else:
            ptr = struct.unpack(bo + cnt_fmt, buf[e + 4 + val_size:e + 4 + 2 * val_size])[0]
            need(ptr + nbytes)
            raw = bytes(buf[ptr:ptr + nbytes])
        if typ == 2:
            value = raw.rstrip(b"\0").decode("ascii", "replace")
        elif typ == 5:
            value = [a / b for a, b in zip(*[iter(struct.unpack(bo + "I" * 2 * count, raw))] * 2)]
        else:
            value = list(struct.unpack(bo + fmt * count, raw))
        info[TAGS[tag]] = value if (typ == 2 or count > 1) else value[0]
    return info


def fetch_cog_window(name: str, url: str) -> bool:
    folder = RAW / f"cog_{name}"
    meta_path = folder / "meta.json"
    if meta_path.exists():
        log(f"skip (exists) cog_{name}")
        return True
    try:
        head = retry(lambda: http(url, byte_range=(0, 65536)), f"{name} header")
        info = read_ifd(url, head)
    except Exception as exc:
        log(f"could not read the TIFF header of {name}: {exc}")
        return False
    sx, sy = info["pixel_scale"][0], info["pixel_scale"][1]
    x0, y0 = info["tiepoint"][3], info["tiepoint"][4]           # upper-left corner (lon, lat)
    tw, th = info["tile_w"], info["tile_h"]
    tiles_across = math.ceil(info["width"] / tw)
    col_a, col_b = int((WEST - x0) / sx), int(math.ceil((EAST - x0) / sx))
    row_a, row_b = int((y0 - NORTH) / sy), int(math.ceil((y0 - SOUTH) / sy))
    col_a, row_a = max(col_a, 0), max(row_a, 0)
    col_b, row_b = min(col_b, info["width"]), min(row_b, info["height"])
    if col_a >= col_b or row_a >= row_b:
        log(f"{name}: the park is not inside this tile")
        return False
    wanted = [(ty, tx) for ty in range(row_a // th, (row_b - 1) // th + 1)
              for tx in range(col_a // tw, (col_b - 1) // tw + 1)]
    folder.mkdir(parents=True, exist_ok=True)
    total = 0
    for ty, tx in wanted:
        idx = ty * tiles_across + tx
        part = folder / f"tile_{ty}_{tx}.bin"
        if part.exists():
            continue
        off, cnt = info["tile_offsets"][idx], info["tile_counts"][idx]
        try:
            body = retry(lambda: http(url, byte_range=(off, off + cnt)), f"{name} tile {ty},{tx}")
        except RuntimeError as exc:
            log(str(exc))
            return False
        part.write_bytes(body)
        total += len(body)
    keep = {k: info[k] for k in ("byteorder", "width", "height", "bits", "compression", "spp", "predictor",
                                 "tile_w", "tile_h", "sample_format", "pixel_scale", "tiepoint", "nodata") if k in info}
    keep.update({"url": url, "tiles": wanted})
    meta_path.write_text(json.dumps(keep, indent=1), encoding="utf-8")
    log(f"ok   cog_{name}: {len(wanted)} tiles, {total / 1e6:.2f} MB")
    return True


def main() -> int:
    RAW.mkdir(exist_ok=True)
    log("=== Margalla data download started ===")
    ok = True
    for name, url in COGS.items():
        ok &= fetch_cog_window(name, url)

    body = urllib.parse.urlencode({"data": OVERPASS_QUERY}).encode()
    if not any(fetch(u, RAW / "osm_overpass.json", data=body) for u in OVERPASS_URLS):
        ok = False

    lat, lon = PARK_CENTRE
    for year in range(2012, 2026):
        q = urllib.parse.urlencode({
            "latitude": lat, "longitude": lon,
            "start_date": f"{year}-01-01", "end_date": f"{year}-12-31",
            "hourly": "wind_speed_10m,wind_direction_10m",
            "wind_speed_unit": "kmh", "timezone": "Asia/Karachi",
        })
        ok &= fetch(f"{OPEN_METEO}?{q}", RAW / "openmeteo" / f"wind_{year}.json")

    key = os.environ.get("FIRMS_MAP_KEY")
    if key:
        bbox = f"{WEST},{SOUTH},{EAST},{NORTH}"
        for source in ("VIIRS_SNPP_SP", "MODIS_SP"):
            day = dt.date(2012, 1, 20)
            while day < dt.date(2026, 1, 1):          # the area API returns at most 10 days per call
                fetch(FIRMS.format(key=key, source=source, bbox=bbox, date=day.isoformat()),
                      RAW / "firms" / f"{source}_{day.isoformat()}.csv")
                day += dt.timedelta(days=10)
    else:
        log("FIRMS_MAP_KEY not set: build_grid.py uses the FIRMS extract raw/firms_margalla.csv")

    osm = RAW / "osm_overpass.json"
    if osm.exists():
        try:
            els = json.loads(osm.read_text(encoding="utf-8"))["elements"]
            log(f"OSM: {len(els)} elements, {sum(e['type'] == 'way' for e in els)} ways")
        except Exception as exc:
            log(f"OSM answer is not valid JSON ({exc}); delete raw/osm_overpass.json and run again")
            osm.unlink()
            ok = False

    log("=== finished: " + ("ALL OK" if ok else "SOME FILES FAILED - run again") + " ===")
    (RAW / ("DONE_OK.txt" if ok else "DONE_WITH_ERRORS.txt")).write_text(time.ctime(), encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
