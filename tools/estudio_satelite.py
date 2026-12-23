"""Study: is the Meteosat cloud mask a usable night-time cloud truth over Nerpio?

Read-only study, nothing here runs in production. The write-up, in Spanish, is
docs/satelite_2026-12.md.

Source: layer `msg_fes:clm` of EUMETView, EUMETSAT's public WMS. No account and no
key; one image every 15 minutes since 2020-09-01. The product is "Core" data
(CC-BY-4.0, EUMETSAT Data Policy art. 4-6): "Contains modified EUMETSAT Meteosat
data 2026".

    python tools/estudio_satelite.py fetch  --live live2.parquet --db clm.sqlite
    python tools/estudio_satelite.py fetch  --hist hist.parquet  --db clm_hist.sqlite --minutes 15 45
    python tools/estudio_satelite.py fetch  --since 2026-12-23 --until 2027-01-01 --db clm.sqlite
    python tools/estudio_satelite.py viirs  --since 2024-02-01 --until 2026-12-23 --out viirs.csv
    python tools/estudio_satelite.py export --db clm.sqlite [otra.sqlite] [--fog-db fog.sqlite] --out docs/satelite_2026-12/clm_nerpio_horario.csv.gz
    python tools/estudio_satelite.py measure --live live2.parquet --sat <export> [--viirs viirs.csv]
    python tools/estudio_satelite.py years   --hist hist.parquet  --sat <export> --viirs viirs.csv
    python tools/estudio_satelite.py train   --live live2.parquet --hist hist.parquet --sat <export>

`fetch` resumes where it stopped; `export` adds to an existing file, keeping its other hours.
The parquet inputs are the master tables of the December 2026 audit (one row per dark
hour and lead); see the write-up.

THREE TRAPS OF THE SERVICE, all handled below:

* A missing image is not an error: the server answers with the NEAREST one and only
  says so in a `Warning` header. A slot served with another time is discarded.
* The mask arrives as a coloured picture (white cloud, green/blue clear). Anything
  that is not one of those colours is "no data", never "clear".
* A cloud is drawn where the satellite's line of sight meets the ground, not over
  the place it covers: from Nerpio, about 1 km further north per km of height.

The all-sky camera is NOT used as a reference: its archived times are 1-2 h late
(UTC labels read as Madrid time, found on 2026-12-23), and so is the consensus
that contains it. Ground truths here: roof, CloudWatcher and photometer.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import math
import re
import sqlite3
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

SITE_LAT, SITE_LON, SITE_KM = 38.16583, -2.32672, 1.650
WMS = "https://view.eumetsat.int/geoserver/ows"
# `clm` is the mask. `fog` is the night microphysics composite, three infrared channels:
# red 12.0-10.8 um (-4..2 K), green 10.8-3.9 um (0..10 K, positive over low water cloud
# at night), blue 10.8 um (243..293 K).
LAYERS = {"clm": "msg_fes:clm", "fog": "msg_fes:rgb_fog"}
KM_PER_DEG = 111.2
HALF_DEG = 0.30          # tile half height: 33 km each way
PIXELS = 60              # 1.1 km per cell, 4x finer than the served grid
SLOT_MINUTES = (0, 15, 30, 45)

# The service announces 20 requests/s and 8 at a time per user; this stays far below.
THREADS = 3
MIN_SPACING_S = 0.12
MAX_CONSECUTIVE_FAILURES = 12
# An image not published yet is also answered with the nearest one. Younger slots are left
# for the next run: stored as `absent` they would never be asked again.
SETTLE = dt.timedelta(hours=6)

# Footprint, fixed from geometry BEFORE looking at any score: what a cone of 45 deg
# around the zenith sees at three typical cloud heights (km above sea level).
CLOUD_LEVELS_KM = {"low": 3.0, "mid": 6.0, "high": 10.0}
CONE_DEG = 45.0
CLOUDY_FROM = 0.5        # an hour is cloudy when at least half of the footprint is


# --- geometry -----------------------------------------------------------------

def satellite_zenith_deg(lat: float = SITE_LAT, lon: float = SITE_LON,
                         sat_lon: float = 0.0) -> float:
    """Zenith angle of a geostationary satellite seen from the ground."""
    ratio = 6378.137 / 42164.0
    cos_c = math.cos(math.radians(lat)) * math.cos(math.radians(lon - sat_lon))
    return math.degrees(math.atan2(math.sqrt(1 - cos_c ** 2), cos_c - ratio))


def parallax_km(height_km: float, lat: float = SITE_LAT, lon: float = SITE_LON,
                sat_lon: float = 0.0) -> tuple[float, float]:
    """(east, north) km between a point at `height_km` and where the satellite draws it."""
    shift = height_km * math.tan(math.radians(satellite_zenith_deg(lat, lon, sat_lon)))
    dlon = math.radians(sat_lon - lon)
    # Bearing from the site to the sub-satellite point; the shift goes the other way.
    bearing = math.atan2(math.sin(dlon), -math.sin(math.radians(lat)) * math.cos(dlon))
    return -shift * math.sin(bearing), -shift * math.cos(bearing)


def cell_offsets_km() -> tuple[np.ndarray, np.ndarray]:
    """(east, north) km of every tile cell centre from the site. Row 0 is the north."""
    axis = (np.arange(PIXELS) + 0.5) / PIXELS * 2 - 1
    half = HALF_DEG * KM_PER_DEG
    return np.meshgrid(axis * half, -axis * half)


def disc(radius_km: float, east: float = 0.0, north: float = 0.0) -> np.ndarray:
    x, y = cell_offsets_km()
    return (x - east) ** 2 + (y - north) ** 2 <= radius_km ** 2


def level_disc(height_km: float) -> np.ndarray:
    """Cells where the clouds at `height_km` over the site's 45 deg cone are drawn."""
    radius = (height_km - SITE_KM) * math.tan(math.radians(CONE_DEG))
    return disc(radius, *parallax_km(height_km))


def footprints() -> dict[str, list[np.ndarray]]:
    """Name -> discs whose mean cover is averaged. `sat` is the one that decides;
    the rest only show how much the choice matters."""
    levels = {name: level_disc(h) for name, h in CLOUD_LEVELS_KM.items()}
    return {
        "sat": list(levels.values()),
        "sat_low": [levels["low"]],
        "sat_mid": [levels["mid"]],
        "sat_high": [levels["high"]],
        "sat_pixel": [disc(1.2)],                        # the pixel on the site, no parallax
        "sat_south": [disc((h - SITE_KM), -parallax_km(h)[0], -parallax_km(h)[1])
                      for h in CLOUD_LEVELS_KM.values()],  # parallax with the wrong sign
        "sat_25km": [disc(25.0)],
    }


# --- the picture ----------------------------------------------------------------

def classify(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(cloud, valid) from the legend: white cloud, green clear land, blue clear water."""
    r, g, b = (rgb[..., i].astype(int) for i in range(3))
    cloud = (r > 230) & (g > 230) & (b > 230)
    clear = (r < 60) & (np.maximum(g, b) > 150) & (np.minimum(g, b) < 60)
    return cloud, cloud | clear


def cloud_cover(cloud: np.ndarray, valid: np.ndarray, discs: list[np.ndarray]) -> float:
    """Mean over the discs of the cloudy share; NaN unless 90 % of each disc is valid."""
    shares = []
    for mask in discs:
        ok = valid & mask
        if ok.sum() < 0.9 * mask.sum():
            return float("nan")
        shares.append(cloud[ok].mean())
    return float(np.mean(shares))


# --- download -------------------------------------------------------------------

def tile_params(slot: dt.datetime, layer: str = "clm") -> dict:
    half_lon = HALF_DEG / math.cos(math.radians(SITE_LAT))
    box = (SITE_LON - half_lon, SITE_LAT - HALF_DEG, SITE_LON + half_lon, SITE_LAT + HALF_DEG)
    # CRS:84 is longitude, latitude. EPSG:4326 in WMS 1.3.0 is the other way round.
    return {"service": "WMS", "version": "1.3.0", "request": "GetMap", "crs": "CRS:84",
            "layers": LAYERS[layer], "styles": "", "format": "image/png",
            "width": PIXELS, "height": PIXELS, "bbox": ",".join(f"{v:.5f}" for v in box),
            "time": slot.strftime("%Y-%m-%dT%H:%M:%SZ")}


def served_time(headers) -> dt.datetime | None:
    """The time of the image actually served, from the `Warning` header."""
    found = re.search(r"time=(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", headers.get("warning") or "")
    return dt.datetime.fromisoformat(found.group(1)) if found else None


def read_tile(response, slot: dt.datetime) -> tuple[str, np.ndarray | None]:
    """(status, picture). Status is `ok`, `absent` (another image) or `error`."""
    from PIL import Image
    if response.status_code != 200:
        return "error", None
    if "image/png" not in response.headers.get("content-type", ""):
        # The service reports "no image near that time" as XML with a 200.
        return ("absent" if "No nearest match" in response.text else "error"), None
    if served_time(response.headers) != slot:
        return "absent", None
    try:
        rgb = np.array(Image.open(io.BytesIO(response.content)).convert("RGB"))
    except OSError:                       # truncated or damaged picture
        return "error", None
    if rgb.shape != (PIXELS, PIXELS, 3):
        return "error", None
    return "ok", rgb


def open_db(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS slot (t TEXT PRIMARY KEY, status TEXT, "
                "cloud BLOB, valid BLOB)")
    return con


def pack(rgb: np.ndarray, layer: str) -> tuple[bytes, bytes | None]:
    """The two blobs of a slot: mask bits and valid bits, or the picture for `fog`."""
    if layer == "fog":
        return zlib.compress(rgb.tobytes()), None
    cloud, valid = classify(rgb)
    return np.packbits(cloud).tobytes(), np.packbits(valid).tobytes()


def fetch(slots: list[dt.datetime], db: Path, layer: str = "clm") -> None:
    import requests

    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    settled = [s for s in slots if s <= now - SETTLE]
    if len(settled) < len(slots):
        print(f"{len(slots) - len(settled)} huecos aun sin publicar o de hace menos de 6 h: "
              "quedan para la proxima vez", flush=True)
    slots, con = settled, open_db(db)
    done = {row[0] for row in con.execute("SELECT t FROM slot")}
    pending = [s for s in slots if s.isoformat() not in done]
    print(f"{len(slots)} huecos, {len(slots) - len(pending)} ya bajados, faltan {len(pending)}",
          flush=True)
    local, gate = threading.local(), threading.Lock()
    state = {"next": 0.0, "failures": 0}

    def one(slot: dt.datetime):
        if state["failures"] >= MAX_CONSECUTIVE_FAILURES:
            return slot, "skipped", None
        if not hasattr(local, "session"):
            local.session = requests.Session()
        status = rgb = None
        for attempt in range(4):
            with gate:
                wait = state["next"] - time.monotonic()
                state["next"] = max(state["next"], time.monotonic()) + MIN_SPACING_S
            if wait > 0:
                time.sleep(wait)
            try:
                response = local.session.get(WMS, params=tile_params(slot, layer), timeout=60)
                status, rgb = read_tile(response, slot)
            except requests.RequestException:
                status = "error"
            if status != "error" or attempt == 3:
                break
            time.sleep(2.0 * 3 ** attempt)
        with gate:
            state["failures"] = state["failures"] + 1 if status == "error" else 0
        return slot, status, rgb

    start, counts = time.monotonic(), {}
    with ThreadPoolExecutor(THREADS) as pool:
        for n, (slot, status, rgb) in enumerate(pool.map(one, pending), 1):
            counts[status] = counts.get(status, 0) + 1
            if status in ("ok", "absent"):     # errors are not stored: next run retries them
                blobs = (None, None) if rgb is None else pack(rgb, layer)
                con.execute("INSERT OR REPLACE INTO slot VALUES (?,?,?,?)",
                            (slot.isoformat(), status, *blobs))
            if n % 250 == 0 or n == len(pending):
                con.commit()
                rate = n / (time.monotonic() - start)
                print(f"iter={n}/{len(pending)} {counts} {rate:.1f}/s, faltan "
                      f"{(len(pending) - n) / rate / 60:.0f} min", flush=True)
    con.commit()
    con.close()
    if counts.get("error") or counts.get("skipped"):
        sys.exit(f"INCOMPLETO: {counts}; vuelve a lanzarlo para seguir")


def is_dark(hours) -> np.ndarray:
    """Sun below -18 deg at half past, with the low-precision formula (0.01 deg)."""
    t = np.asarray(hours, dtype="datetime64[s]") + np.timedelta64(30, "m")
    n = (t - np.datetime64("2000-01-01T12:00:00")).astype(float) / 86400.0
    g = np.radians((357.528 + 0.9856003 * n) % 360)
    lam = np.radians((280.460 + 0.9856474 * n) % 360 + 1.915 * np.sin(g) + 0.020 * np.sin(2 * g))
    eps = np.radians(23.439 - 4e-7 * n)
    ra = np.arctan2(np.cos(eps) * np.sin(lam), np.cos(lam))
    dec = np.arcsin(np.sin(eps) * np.sin(lam))
    lst = np.radians((280.46062 + 360.98564737 * n + SITE_LON) % 360)
    lat = np.radians(SITE_LAT)
    alt = np.arcsin(np.sin(lat) * np.sin(dec) + np.cos(lat) * np.cos(dec) * np.cos(lst - ra))
    return np.degrees(alt) < -18.0


def slots_from_tables(live: Path | None, hist: Path | None,
                      minutes: tuple[int, ...]) -> list[dt.datetime]:
    """15-minute slots of the dark hours in the audit tables."""
    import pandas as pd
    hours: set = set()
    if live:
        hours |= set(pd.read_parquet(live, columns=["h"]).h.unique())
    if hist:
        unique = pd.read_parquet(hist, columns=["h"]).h.unique()
        hours |= set(unique[is_dark(unique)])
    return [pd.Timestamp(h).to_pydatetime() + dt.timedelta(minutes=m)
            for h in sorted(hours) for m in minutes]


def slots_between(since: str, until: str, minutes: tuple[int, ...]) -> list[dt.datetime]:
    """Slots of every dark hour from one date to another (UTC, `until` not included)."""
    start, end = dt.datetime.fromisoformat(since), dt.datetime.fromisoformat(until)
    hours = [start + dt.timedelta(hours=k) for k in range(int((end - start).total_seconds() // 3600))]
    return [h + dt.timedelta(minutes=m) for h, dark in zip(hours, is_dark(hours)) if dark
            for m in minutes]


def hourly_cover(dbs: list[Path]):
    """One row per hour: number of valid slots and mean cover of every footprint."""
    import pandas as pd
    unpack = lambda blob: np.unpackbits(np.frombuffer(blob, np.uint8)).astype(bool).reshape(
        PIXELS, PIXELS)
    shapes, rows, slots = footprints(), [], {}
    for db in dbs:                      # the same slot in two files counts once
        slots.update({t: blobs for t, *blobs in open_db(db).execute(
            "SELECT t, cloud, valid FROM slot WHERE status='ok'")})
    for t, blobs in sorted(slots.items()):
        cloud, valid = map(unpack, blobs)
        rows.append({"t": pd.Timestamp(t),
                     **{k: cloud_cover(cloud, valid, d) for k, d in shapes.items()}})
    table = pd.DataFrame(rows).dropna(subset=["sat"])
    table["h"] = table.t.dt.floor("h")
    out = table.drop(columns="t").groupby("h").mean()
    out.insert(0, "n_slots", table.groupby("h").size())
    return out.reset_index()


# --- VIIRS, an independent look ---------------------------------------------------

def viirs_cloudy(flag: int) -> bool | None:
    """VNP46A2 `QF_Cloud_Mask`: night looks only; bits 6-7 >= 2 is (probably) cloudy."""
    if flag & 1:
        return None
    return ((flag >> 6) & 3) >= 2


def fetch_viirs(since: str, until: str, out: Path, project: str) -> None:
    """One look per night (Suomi-NPP, ~01:30 solar) through the project's Earth Engine access."""
    import csv
    import ee
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from astroweather.workers.fetch_weathernext import initialize
    initialize(ee, project)
    point = ee.Geometry.Point([SITE_LON, SITE_LAT])
    looks: dict[str, dict] = {}
    for year in range(int(since[:4]), int(until[:4]) + 1):
        start, end = max(since, f"{year}-01-01"), min(until, f"{year + 1}-01-01")
        for collection, band, scale in (("NASA/VIIRS/002/VNP46A2", "QF_Cloud_Mask", 500),
                                        ("NASA/VIIRS/002/VNP21A1N", "View_Time", 1000)):
            table = (ee.ImageCollection(collection).filterDate(start, end).select([band])
                     .getRegion(point, scale).getInfo())
            for row in table[1:]:
                looks.setdefault(row[0], {})[band] = row[4]
    with open(out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["t_utc", "cloudy"])
        n = 0
        for day, look in sorted(looks.items()):
            flag, solar = look.get("QF_Cloud_Mask"), look.get("View_Time")
            cloudy = viirs_cloudy(int(flag)) if flag is not None else None
            if cloudy is None or solar is None:
                continue
            when = dt.datetime.strptime(day, "%Y_%m_%d") + dt.timedelta(hours=solar - SITE_LON / 15)
            writer.writerow([when.isoformat(timespec="minutes"), int(cloudy)])
            n += 1
    print(f"{n} pasadas nocturnas -> {out}")


# --- statistics -------------------------------------------------------------------

def kappa_of(counts: np.ndarray) -> np.ndarray:
    """Cohen's kappa of (..., 4) counts ordered 11, 10, 01, 00."""
    n11, n10, n01, n00 = np.moveaxis(np.asarray(counts, float), -1, 0)
    total = n11 + n10 + n01 + n00
    agree = (n11 + n00) / total
    chance = ((n11 + n10) * (n11 + n01) + (n01 + n00) * (n10 + n00)) / total ** 2
    return (agree - chance) / (1 - chance)


def night_counts(a, b, nights) -> np.ndarray:
    """Agreement counts per night, shape (nights, 4)."""
    a, b = np.asarray(a).astype(bool), np.asarray(b).astype(bool)
    _, index = np.unique(np.asarray(nights), return_inverse=True)
    out = np.zeros((index.max() + 1, 4))
    np.add.at(out, (index, np.where(a, np.where(b, 0, 1), np.where(b, 2, 3))), 1)
    return out


def draws(n: int, times: int = 2000, seed: int = 7) -> np.ndarray:
    """How often each night enters each bootstrap resample, shape (times, n)."""
    return np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=times)


def interval(values) -> str:
    low, high = np.nanpercentile(values, [2.5, 97.5])
    return f"[{low:+.3f}, {high:+.3f}]"


def auc(score, truth) -> float:
    from scipy.stats import rankdata
    score, truth = np.asarray(score, float), np.asarray(truth).astype(bool)
    n1, n0 = truth.sum(), (~truth).sum()
    if not n1 or not n0:
        return float("nan")
    return (rankdata(score)[truth].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def fit_logistic(x: np.ndarray, y: np.ndarray, ridge: float = 1.0) -> np.ndarray:
    x = np.c_[np.ones(len(x)), x]
    w, penalty = np.zeros(x.shape[1]), np.full(x.shape[1], ridge)
    penalty[0] = 1e-6
    for _ in range(60):
        p = 1 / (1 + np.exp(-np.clip(x @ w, -40, 40)))
        step = np.linalg.solve(x.T @ (x * (p * (1 - p) + 1e-9)[:, None]) + np.diag(penalty),
                               x.T @ (y - p) - penalty * w)
        w += step
        if np.abs(step).max() < 1e-7:
            break
    return w


def predict_logistic(w: np.ndarray, x: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(w[0] + x @ w[1:], -40, 40)))


def prequential(x: np.ndarray, y: np.ndarray, nights, min_nights: int = 20,
                lead: int = 0) -> np.ndarray:
    """Probability for each night from a curve fitted on the nights already over when its
    forecast was issued, `lead` days before."""
    nights, out = np.asarray(nights), np.full(len(y), np.nan)
    if nights.dtype.kind == "M":
        nights = nights.astype("datetime64[D]")       # so that `- lead` means days
    unique = np.unique(nights)
    for night in unique[min_nights:]:
        past = nights < night - lead
        now = nights == night
        out[now] = predict_logistic(fit_logistic(x[past], y[past]), x[now])
    return out


# --- commands ---------------------------------------------------------------------

def autumn_table(live: Path, sat: Path):
    """Dark hours since 2026-08-28 with roof, CloudWatcher, photometer and satellite."""
    import pandas as pd
    table = pd.read_parquet(live)
    table = table[table.lead == 0].copy()
    # NEVER t2_allsky / t2_consenso here: see the docstring.
    table = table[["h", "night", "roof", "t2_cloudwatcher", "t2_fotometro", "moon_alt", "s_wind",
                   "s_rh", *(f"ecmwf_ifs__cloud_{k}" for k in ("low", "mid", "high"))]]
    table["night"] = pd.to_datetime(table.night)
    cover = pd.read_csv(sat, parse_dates=["h"])
    table = table.merge(cover, on="h", how="left")
    table["open"] = (table.roof >= 0.5).astype(float).where(table.roof.notna())
    for name in footprints():
        table[name + "_clear"] = (table[name] < CLOUDY_FROM).astype(float).where(
            table[name].notna())
    layers = table[[f"ecmwf_ifs__cloud_{k}" for k in ("low", "mid", "high")]]
    kind = layers.fillna(-1).to_numpy().argmax(axis=1)
    table["forecast"] = np.where(layers.isna().any(axis=1), "sin dato", np.where(
        layers.max(axis=1) < 20, "despejado", np.array(["bajas", "medias", "altas"])[kind]))
    return table.sort_values("h").reset_index(drop=True)


def compare(d, columns: dict, truth: str, times: int = 2000) -> None:
    """Kappa of each 0/1 column against `truth`, and its difference to the first one,
    resampling whole nights over the SAME hours."""
    d = d.dropna(subset=[truth, *columns])
    if d[truth].nunique() < 2 or d.night.nunique() < 5:
        print(f"   n={len(d)} h: no alcanza")
        return
    counts = {c: night_counts(d[c], d[truth], d.night) for c in columns}
    n = len(next(iter(counts.values())))
    weight = draws(n, times)
    boot = {c: kappa_of(weight @ k) for c, k in counts.items()}
    first = next(iter(columns))
    print(f"   n={len(d)} h, {n} noches, verdad positiva {d[truth].mean():.2f}")
    for c, label in columns.items():
        k = counts[c].sum(axis=0)
        line = (f"   {label:26s} kappa {kappa_of(k):+.3f} {interval(boot[c])}  acierto "
                f"{(k[0] + k[3]) / k.sum():.3f}  dice bien y no {k[1]:.0f} h, mal y si {k[2]:.0f} h")
        if c != first:
            diff = boot[first] - boot[c]
            seen = kappa_of(counts[first].sum(axis=0)) - kappa_of(k)
            line += f"  | {columns[first]} - este {seen:+.3f} {interval(diff)}"
        print(line)


def shuffled(d, column: str, truth: str, times: int = 500) -> np.ndarray:
    """Null: the satellite of ANOTHER night at the same clock hour, nights permuted."""
    d = d.dropna(subset=[column, truth])
    nights, clock = np.unique(d.night), d.h.dt.hour.to_numpy()
    index = np.searchsorted(nights, d.night.to_numpy())
    grid = np.full((len(nights), 24), np.nan)
    grid[index, clock] = d[column]
    rng, out = np.random.default_rng(11), []
    for _ in range(times):
        value = grid[rng.permutation(len(nights))[index], clock]
        ok = np.isfinite(value)
        out.append(kappa_of(night_counts(value[ok], d[truth].to_numpy()[ok],
                                         np.zeros(ok.sum())).sum(axis=0)))
    return np.array(out)


def viirs_hours(path: Path):
    """Hour of every VIIRS look and whether it saw a clear sky."""
    import pandas as pd
    looks = pd.read_csv(path, parse_dates=["t_utc"])
    looks["h"], looks["viirs_clear"] = looks.t_utc.dt.floor("h"), 1.0 - looks.cloudy
    return looks[["h", "viirs_clear"]].drop_duplicates("h")


def measure(live: Path, sat: Path, viirs: Path | None = None) -> None:
    import pandas as pd
    d = autumn_table(live, sat)
    three = {"sat_clear": "satelite", "t2_fotometro": "fotometro", "t2_cloudwatcher": "CloudWatcher"}
    two = {"sat_clear": "satelite", "t2_fotometro": "fotometro"}
    print(f"HORAS OSCURAS {len(d)}, {d.night.min():%Y-%m-%d} a {d.night.max():%Y-%m-%d}")
    print("cobertura:", {k: int(d[k].notna().sum()) for k in ("open", *three)})
    print("\n1) contra el TECHO"); compare(d, three, "open")
    print("   el satelite en TODAS las horas con techo, haya o no fotometro:")
    compare(d, {"sat_clear": "satelite"}, "open")
    print("   y solo en las horas en que el fotometro no dio dato:")
    compare(d[d.t2_fotometro.isna()], {"sat_clear": "satelite"}, "open")
    print("\n2) contra el CLOUDWATCHER"); compare(d, two, "t2_cloudwatcher")
    print("   el satelite en TODAS las horas con CloudWatcher:")
    compare(d, {"sat_clear": "satelite"}, "t2_cloudwatcher")

    print("\n3) controles contra el techo (satelite)")
    null = shuffled(d, "sat_clear", "open")
    print(f"   noches barajadas: kappa {null.mean():+.3f} {interval(null)}")
    by_hour = d.set_index("h").sat_clear
    moved = np.array([by_hour.reindex(d.h + pd.Timedelta(hours=k)).to_numpy() for k in range(-3, 4)])
    # Only hours known at every lag: otherwise each lag would be judged on another set.
    ok = np.isfinite(moved).all(axis=0) & d.open.notna().to_numpy()
    lags = {k: round(float(kappa_of(night_counts(moved[k + 3][ok], d.open[ok], np.zeros(ok.sum()))
                                    .sum(axis=0))), 3) for k in range(-3, 4)}
    print("   con el satelite desplazado n horas (mismas horas en todos):", lags, f"n={ok.sum()} h")
    d["same"], d["before"], d["after"] = moved[3], moved[2], moved[4]
    compare(d, {"same": "sin desfase", "before": "satelite 1 h antes", "after": "satelite 1 h despues"}, "open")

    print("\n4) otras huellas (NO deciden; `sat` se fijo antes por geometria)")
    compare(d, {k + "_clear": k for k in footprints()}, "open", 500)

    print("\n5) por tipo de nube prevista (ECMWF 9 km, D0), contra el techo")
    for kind in ("despejado", "bajas", "medias", "altas"):
        print(f"  {kind}"); compare(d[d.forecast == kind], two, "open")
        compare(d[d.forecast == kind], {"sat_clear": "satelite (todas sus horas)"}, "open")
    print("  todo menos bajas"); compare(d[d.forecast != "bajas"], two, "open")
    compare(d[d.forecast != "bajas"], {"sat_clear": "satelite (todas sus horas)"}, "open")
    print("  que hizo el techo segun lo que dice el satelite (1 = limpio):")
    known = d.dropna(subset=["open", "sat_clear"])
    print(known.groupby(["forecast", "sat_clear"]).agg(horas=("open", "size"), noches=("night", "nunique"),
                                                       techo_abierto=("open", "mean")).round(2))
    print("\n6) Luna, contra el techo")
    for label, rows in (("con Luna sobre el horizonte", d.moon_alt > 0), ("sin Luna", d.moon_alt <= 0)):
        print(f"  {label}: techo conocido {int(d[rows].open.notna().sum())} h, fotometro "
              f"{int(d[rows].t2_fotometro.notna().sum())} h, satelite {int(d[rows].sat.notna().sum())} h")
        compare(d[rows], two, "open")

    print("\n7) como probabilidad: curva ajustada cada noche solo con las anteriores")
    e = d.dropna(subset=["open", "sat", "t2_fotometro", "t2_cloudwatcher"]).copy()
    e["p_sat"] = prequential(e[["sat"]].to_numpy(), e.open.to_numpy(), e.night)
    e["p_sat01"] = prequential(e[["sat_clear"]].to_numpy(), e.open.to_numpy(), e.night)
    e["p_fot"] = prequential(e[["t2_fotometro"]].to_numpy(), e.open.to_numpy(), e.night)
    e["p_cw"] = prequential(e[["t2_cloudwatcher"]].to_numpy(), e.open.to_numpy(), e.night)
    e["p_clima"] = prequential(np.zeros((len(e), 1)), e.open.to_numpy(), e.night)
    score(e.dropna(subset=["p_sat"]), {"p_sat": "satelite (fraccion)", "p_sat01": "satelite (si/no)",
          "p_fot": "fotometro (si/no)", "p_cw": "CloudWatcher (si/no)", "p_clima": "frecuencia"}, "open")

    print("\n8) combinaciones sin ajustar nada: limpio solo si los dos lo dicen")
    d["both"] = (d.sat_clear * d.t2_fotometro).where(d.sat_clear.notna() & d.t2_fotometro.notna())
    for truth in ("open", "t2_cloudwatcher"):
        print("  contra", truth)
        compare(d, {"both": "satelite Y fotometro", "sat_clear": "satelite", "t2_fotometro": "fotometro"}, truth)

    if "fog_g" in d:
        print("\n9) la mascara mas los tres canales de la imagen de niebla (ajuste noche a noche)")
        for truth in ("open", "t2_cloudwatcher"):
            f = d.dropna(subset=[truth, "sat", "fog_r", "fog_g", "fog_b"]).copy()
            sets = {"p_clm": ["sat"], "p_fog": ["sat", "fog_r", "fog_g", "fog_b"]}
            for name, features in sets.items():
                f[name] = prequential(f[features].to_numpy(), f[truth].to_numpy(), f.night)
            f = f.dropna(subset=["p_clm"])
            print("  contra", truth)
            score(f, {"p_clm": "mascara", "p_fog": "mascara + niebla"}, truth)
            f["k_clm"], f["k_fog"] = (f.p_clm >= 0.5) * 1.0, (f.p_fog >= 0.5) * 1.0
            compare(f, {"k_fog": "mascara + niebla", "k_clm": "mascara"}, truth)
            low = f[f.forecast == "bajas"]
            print("  solo nube baja prevista")
            compare(low, {"k_fog": "mascara + niebla", "k_clm": "mascara"}, truth)

    print("\n10) desacuerdos satelite-techo")
    known = d.dropna(subset=["open", "sat_clear"])
    windy = known.s_wind >= 8.0          # hourly mean in m/s; the archive has no gusts
    for label, rows in (("satelite limpio, techo CERRADO", (known.sat_clear == 1) & (known.open == 0)),
                        ("satelite nublado, techo ABIERTO", (known.sat_clear == 0) & (known.open == 1))):
        r = known[rows]
        print(f"  {label}: {len(r)} h en {r.night.nunique()} noches; CloudWatcher dice limpio en "
              f"{int((r.t2_cloudwatcher == 1).sum())}, nublado en {int((r.t2_cloudwatcher == 0).sum())}; "
              f"humedad mediana {r.s_rh.median():.0f} %, humedad>=90 % en {int((r.s_rh >= 90).sum())}; "
              f"viento fuerte en {int(windy[rows].sum())}; previsto {r.forecast.value_counts().to_dict()}")

    if viirs:
        print("\n11) el otro satelite, VIIRS, contra el techo (una pasada por noche)")
        both = d.merge(viirs_hours(viirs), on="h")
        compare(both, {"viirs_clear": "VIIRS", "sat_clear": "Meteosat"}, "open")
        both = both.dropna(subset=["open", "viirs_clear", "sat_clear"])
        print("   horas en que VIIRS y Meteosat no dicen lo mismo:", int((both.viirs_clear != both.sat_clear).sum()))


def score(d, columns: dict, truth: str, times: int = 2000) -> None:
    """Brier and AUC of probabilities, with the Brier difference to the first column."""
    y, nights = d[truth].to_numpy(), d.night.to_numpy()
    unique, index = np.unique(nights, return_inverse=True)
    size = np.bincount(index)
    weight = draws(len(unique), times)
    first = next(iter(columns))
    error = {c: (d[c].to_numpy() - y) ** 2 for c in columns}
    print(f"   n={len(d)} h, {len(unique)} noches, verdad positiva {y.mean():.2f}")
    for c, label in columns.items():
        diff = np.bincount(index, error[c] - error[first])
        boot = (weight @ diff) / (weight @ size)
        extra = "" if c == first else f"  | este - {columns[first]} {diff.sum() / len(d):+.4f} {interval(boot)}"
        print(f"   {label:34s} Brier {error[c].mean():.4f}  AUC {auc(d[c], y):.3f}  media {d[c].mean():.2f}{extra}")


SEASON = {12: "invierno", 1: "invierno", 2: "invierno", 3: "primavera", 4: "primavera", 5: "primavera",
          6: "verano", 7: "verano", 8: "verano", 9: "otono", 10: "otono", 11: "otono"}


def years(hist: Path, sat: Path, viirs: Path) -> None:
    """Does the mask behave the same in every season? Against two independent instruments."""
    import pandas as pd
    cover = pd.read_csv(sat, parse_dates=["h"])
    cover["sat_clear"] = (cover.sat < CLOUDY_FROM).astype(float)
    cover["night"] = (cover.h - pd.Timedelta(hours=12)).dt.normalize()
    cover["season"] = cover.h.dt.month.map(SEASON)
    table = pd.read_parquet(hist, columns=["h", "t_fot"]).drop_duplicates("h")
    d = cover.merge(table, on="h", how="left")
    d = d.merge(viirs_hours(viirs), on="h", how="left")
    print(f"satelite: {len(d)} h, {d.night.nunique()} noches, {d.h.min():%Y-%m-%d} a {d.h.max():%Y-%m-%d}")
    print("horas limpias por mes:", d.groupby(d.h.dt.strftime("%Y-%m")).sat_clear.mean().round(2).to_dict())
    print("\nnota: en estas tablas la 'verdad' es el otro instrumento, no el techo")
    for season in (None, "otono", "invierno", "primavera", "verano"):
        rows = d if season is None else d[d.season == season]
        print(f"## {season or 'todo el año'}")
        print("  contra VIIRS (una pasada por noche)")
        compare(rows, {"sat_clear": "satelite", "t_fot": "fotometro"}, "viirs_clear", 1000)
        compare(rows, {"sat_clear": "satelite (todas sus horas)"}, "viirs_clear", 1000)
        print("  contra el fotometro")
        compare(rows, {"sat_clear": "satelite"}, "t_fot", 1000)


# The roof curve in production: `roof_calibration.json` of the archive, read on 2026-12-23
# (cloud as a 0-1 fraction of ecmwf_ifs025), fitted with the nights up to 2026-10-26.
CURRENT_CURVE, CURRENT_SINCE = np.array([2.127156056131608, -3.1367591572332354]), "2026-10-27"


def train(live: Path, hist: Path, sat: Path) -> None:
    """The question that matters: a curve taught by the satellite (or by the photometer) on
    the years BEFORE the roof was known, judged by the roof of this autumn."""
    import pandas as pd
    models = {"ecmwf_ifs025": "ec", "icon_seamless": "ic", "gfs_seamless": "gf", "meteofrance_seamless": "mf"}
    names = list(models.values())
    cover = pd.read_csv(sat, parse_dates=["h"])[["h", "sat"]]
    past = pd.read_parquet(hist)
    past = past.rename(columns={f"{m}__c": s for m, s in models.items()})
    past = past[["h", "lead", "night", "t_fot", *names]].merge(cover, on="h", how="left")
    past = past[(past.h < "2026-08-28") & is_dark(past.h)].dropna(subset=names)
    past[names] /= 100
    past["sat_clear"] = (past.sat < CLOUDY_FROM).astype(float).where(past.sat.notna())
    now = pd.read_parquet(live).rename(columns={f"{m}__cloud_total": s for m, s in models.items()})
    now = now[["h", "lead", "night", "roof", *names]].dropna(subset=["roof", *names])
    now[names] /= 100
    now["night"] = pd.to_datetime(now.night)
    now["open"] = (now.roof >= 0.5).astype(float)
    for lead in (1, 2, 3):          # Meteo-France is archived three days ahead, not more
        a, b = past[past.lead == lead], now[now.lead == lead].sort_values("h").copy()
        both = a.dropna(subset=["t_fot", "sat_clear"])
        fits = {"satelite": (a.dropna(subset=["sat_clear"]), "sat_clear"),
                "fotometro": (a.dropna(subset=["t_fot"]), "t_fot"),
                "satelite, mismas horas": (both, "sat_clear"),
                "fotometro, mismas horas": (both, "t_fot")}
        x = b[names].to_numpy()
        columns = {}
        for k, (label, (rows, y)) in enumerate(fits.items()):
            w = fit_logistic(rows[names].to_numpy(), rows[y].to_numpy())
            b[f"p{k}"] = predict_logistic(w, x)
            columns[f"p{k}"] = f"ensena {label}"
            print(f"   D-{lead} {label}: {len(rows)} h, limpias {rows[y].mean():.2f}, pesos {np.round(w, 2)}")
        b["p_roof"] = prequential(x, b.open.to_numpy(), b.night, lead=lead)
        columns["p_roof"] = "ensena el techo (noche a noche)"
        columns["p_mean"] = "frecuencia del techo"
        b["p_mean"] = prequential(np.zeros((len(b), 1)), b.open.to_numpy(), b.night, lead=lead)
        late = b.dropna(subset=["p_roof"]).copy()
        print(f"## D-{lead}: examen contra el techo"); score(late, columns, "open")
        # Same curves, corrected with two numbers learnt from the previous nights' roof.
        logit = lambda p: np.log(np.clip(p, 1e-4, 1 - 1e-4) / (1 - np.clip(p, 1e-4, 1 - 1e-4)))
        for c in ("p0", "p1"):
            b[c + "r"] = prequential(logit(b[[c]].to_numpy()), b.open.to_numpy(), b.night, lead=lead)
        score(b.dropna(subset=["p0r", "p_roof"]), {"p0r": "satelite + ajuste al techo",
              "p1r": "fotometro + ajuste al techo", "p_roof": "solo techo"}, "open")
        b["p_now"] = predict_logistic(CURRENT_CURVE, b[["ec"]].to_numpy())
        print(f"## D-{lead}: solo noches desde {CURRENT_SINCE}, que la curva vigente no vio")
        score(b[b.night >= CURRENT_SINCE].dropna(subset=["p_roof"]), {
            "p0": "ensena satelite", "p1": "ensena fotometro", "p_roof": "ensena el techo",
            "p_now": "curva vigente (26-10)"}, "open")

    print("## ¿hace falta entrenar en todas las estaciones? D-1, juez: el satelite en 2026")
    rows = past[past.lead == 1].dropna(subset=["sat_clear"]).copy()
    rows["season"], rows["night"] = rows.h.dt.month.map(SEASON), pd.to_datetime(rows.night)
    old = rows[rows.night < "2026-01-01"]
    fits = {"p_all": ("ensenan todas las estaciones", old),
            "p_autumn": ("ensena solo el otono", old[old.season == "otono"])}
    test = rows[rows.night >= "2026-01-01"].copy()
    for c, (label, taught) in fits.items():
        w = fit_logistic(taught[names].to_numpy(), taught.sat_clear.to_numpy())
        test[c] = predict_logistic(w, test[names].to_numpy())
        print(f"   {label}: {len(taught)} h, pesos {np.round(w, 2)}")
    for season in ("invierno", "primavera", "verano"):
        print(f"  {season} de 2026")
        score(test[test.season == season], {c: label for c, (label, _) in fits.items()}, "sat_clear")


def hourly_fog(db: Path):
    """One row per hour: mean of the three channels over the low-cloud disc."""
    import pandas as pd
    mask, rows = level_disc(CLOUD_LEVELS_KM["low"]), []
    for t, blob in open_db(db).execute("SELECT t, cloud FROM slot WHERE status='ok' ORDER BY t"):
        rgb = np.frombuffer(zlib.decompress(blob), np.uint8).reshape(PIXELS, PIXELS, 3)
        rows.append((pd.Timestamp(t).floor("h"), *(rgb[mask].mean(axis=0) / 255)))
    table = pd.DataFrame(rows, columns=["h", "fog_r", "fog_g", "fog_b"])
    return table.groupby("h").mean().reset_index()


def join_series(new, path: Path):
    """The new hours plus those of `path` that were not exported again."""
    import pandas as pd
    if not path.exists():
        return new
    old = pd.read_csv(path, parse_dates=["h"])
    kept = old[~old.h.isin(new.h)]
    print(f"{path.name} ya existe: conserva {len(kept)} horas suyas")
    return pd.concat([kept, new]).sort_values("h").reset_index(drop=True)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("fetch", help="download the mask tiles of the dark hours")
    p.add_argument("--live", type=Path)
    p.add_argument("--hist", type=Path)
    p.add_argument("--since", help="instead of the tables: every dark hour from this date")
    p.add_argument("--until", help="until this date, not included")
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--minutes", type=int, nargs="+", default=list(SLOT_MINUTES))
    p.add_argument("--layer", choices=LAYERS, default="clm")
    p = sub.add_parser("export", help="hourly cover per footprint, from the tiles")
    p.add_argument("--db", type=Path, nargs="+", required=True)
    p.add_argument("--fog-db", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("viirs", help="one independent look per night, via Earth Engine")
    p.add_argument("--since", default="2024-02-01")
    p.add_argument("--until", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--project", default="astroweather-cabra")
    for name, needs in (("measure", ("live",)), ("years", ("hist", "viirs")), ("train", ("live", "hist"))):
        p = sub.add_parser(name)
        for need in (*needs, "sat"):
            p.add_argument(f"--{need}", type=Path, required=True)
        if name == "measure":
            p.add_argument("--viirs", type=Path)
    args = parser.parse_args(argv)
    if args.command == "fetch":
        if bool(args.since) != bool(args.until) or not (args.since or args.live or args.hist):
            parser.error("fetch necesita --live, --hist o --since con --until")
        slots = (slots_between(args.since, args.until, tuple(args.minutes)) if args.since
                 else slots_from_tables(args.live, args.hist, tuple(args.minutes)))
        fetch(slots, args.db, args.layer)
    elif args.command == "export":
        table = hourly_cover(args.db)
        if args.fog_db:
            table = table.merge(hourly_fog(args.fog_db), on="h", how="left")
        table = join_series(table, args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        table.to_csv(args.out, index=False, float_format="%.3f")
        print(f"{len(table)} horas, {table.h.min()} a {table.h.max()} -> {args.out}")
    elif args.command == "viirs":
        fetch_viirs(args.since, args.until, args.out, args.project)
    elif args.command == "measure":
        measure(args.live, args.sat, args.viirs)
    elif args.command == "years":
        years(args.hist, args.sat, args.viirs)
    elif args.command == "train":
        train(args.live, args.hist, args.sat)


if __name__ == "__main__":
    main()
