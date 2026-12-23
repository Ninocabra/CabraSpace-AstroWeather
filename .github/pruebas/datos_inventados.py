"""Un `data/` inventado, para pasar la bateria donde no esta el archivo (que es privado).

Ningun numero sale de una medida: son los justos para que las consultas tengan que leer.
La climatologia del techo si es la buena: se rehace desde la pagina guardada en el repo.
No pisa nada: si ya hay medidas en `data/`, se niega.
"""

import datetime as dt
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from astroweather import roof  # noqa: E402
from astroweather.archive import DATA_ROOT, write_canonical  # noqa: E402
from astroweather.workers.scrape_astrocamp import parse  # noqa: E402

UTC = dt.timezone.utc
SITE = "nerpio"

if (DATA_ROOT / "measurements").exists():
    sys.exit(f"{DATA_ROOT} ya tiene medidas: no se toca")

now = dt.datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
past = [now - dt.timedelta(hours=h) for h in range(24 * 30, 0, -1)]
ahead = [now + dt.timedelta(hours=h) for h in range(24 * 5)]


def cloud(t):
    return 50 + 50 * math.sin(t.timestamp() / 86400)


common = {"site_id": SITE, "source": "inventado", "retrieved_at": now, "pipeline_version": "0.3.0"}
write_canonical(
    [{**common, "t_utc": t + dt.timedelta(minutes=m), "instrument_type": "TESS",
      "instrument_id": "inventado-tess", "sky_mag_raw": 21.9 - cloud(t) / 50}
     for t in past if t.hour >= 19 or t.hour <= 5 for m in range(0, 60, 2)]
    + [{**common, "t_utc": t, "instrument_type": "WEATHER", "instrument_id": "inventado-estacion",
        "t2m": 5.0, "rh": 60.0, "wind": 4.0, "gust": 7.0, "roof_open": cloud(t) < 50} for t in past],
    dataset="measurements", site_id=SITE)

base = {"site_id": SITE, "member": 0, "license_tag": "inventado", "retrieved_at": now, "pipeline_version": "0.3.0"}
write_canonical(
    [{**base, "model": model, "run_utc": t.replace(hour=0), "valid_utc": t, "lead_h": t.hour,
      "cloud_low": cloud(t) / 2, "cloud_mid": cloud(t) / 3, "cloud_high": cloud(t) / 3, "cloud_total": cloud(t),
      "t2m": 5.0, "rh2m": 60.0, "td2m": -2.0, "wind10m": 3.0, "gust10m": 6.0, "precipitation": 0.0}
     for model in ("ecmwf_ifs", "ecmwf_ifs025", "icon_seamless") for t in past + ahead],
    dataset="forecasts", site_id=SITE)
write_canonical(
    [{"site_id": SITE, "date": (now - dt.timedelta(days=d)).date(), "station_id": "inventada",
      "station_name": "inventada", "t_mean": 6.0, "t_min": 1.0, "t_max": 11.0, "precipitation": 0.0,
      "source": "inventado", "license_tag": "inventado", "retrieved_at": now, "pipeline_version": "0.3.0"}
     for d in range(1, 31)],
    dataset="daily_observations", site_id=SITE)

(DATA_ROOT / "sky_floor.json").write_text(json.dumps({
    "suelo": 22.0, "medido": True,
    "serie": [{"centro": "2019-09-01T00:00:00+00:00", "suelo": 21.6, "n": 1000},
              {"centro": "2026-08-01T00:00:00+00:00", "suelo": 22.0, "n": 1000}]}), encoding="utf-8")
page = (Path(__file__).resolve().parents[2] / "cloud_snapshot.html").read_text(encoding="utf-8", errors="replace")
climatology = roof.build_climatology(parse(page)["open_hours"])
roof.CLIMATOLOGY_PATH.write_text(json.dumps(climatology), encoding="utf-8")
print("inventado:", sorted(p.name for p in DATA_ROOT.iterdir()))
