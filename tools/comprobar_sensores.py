"""¿Dice el archivo lo que decian los sensores? Comprobador INDEPENDIENTE del motor.

    python tools/comprobar_sensores.py --archivo ..\\AstroWeather-Archive

Relee el crudo (`raw/`) y lo compara con lo guardado (`measurements/`). No importa
nada de `astroweather` a proposito: si usara el mismo lector que comprueba, un fallo
de lectura saldria correcto en los dos lados. Por eso las cuentas van por otra via:

* CloudWatcher: expresiones regulares sobre la pagina, no `scrape_astrocamp.parse`.
* Allsky: cada etiqueta HH:MM:SS se fecha SOLA, restando a la recogida los segundos que
  van de una hora a otra (modulo 24 h). `fetch_allsky` lo hace en cadena, de la ultima a
  la primera.

Sale con codigo 1 si encuentra un nublado perdido o invertido, una lectura de la allsky
en otra hora, una fila posterior a su recogida, o una recogida SIN crudo cuya ultima
lectura no es de los diez minutos anteriores: ahi no hay con que comparar, pero en las
526 que si lo tienen nunca paso de 47 s. Solo lee.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import re
import tarfile
from pathlib import Path

import duckdb

UTC = dt.timezone.utc
SKY = re.compile(r"<th>Sky \((\d+)\)</th><td[^>]*>\s*(Clear|Cloudy)\s*</td>")
WATCHER = re.compile(r"<tr><td>(\d+)<td>(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)"
                     r"<td>[^<]*<td>[^<]*<td>[^<]*</tr>")
# El reloj del servidor puede ir unos segundos por delante de la recogida.
AHEAD_S = 300
# Lo que puede tardar en leerse la ultima lectura de la allsky, sin crudo que la avale.
LAST_READING_S = 600
# `cloud.html` mezcla aparatos vivos y parados. Una lectura mas vieja que esto cuando se
# descargo la pagina es de uno parado, y la franja de estado ya no habla de ella.
FRESH_S = 900


def raw_files(archive: Path, source: str):
    """(instante de recogida, contenido) de cada captura de los paquetes diarios."""
    base = archive / "raw" / "site=nerpio" / f"source={source}"
    for bundle in sorted(base.rglob("*.tar.xz")):
        with tarfile.open(bundle) as tar:
            for member in tar.getmembers():
                stamp = dt.datetime.strptime(member.name[:16], "%Y%m%dT%H%M%SZ")
                yield stamp.replace(tzinfo=UTC), tar.extractfile(member).read()


def connection(archive: Path):
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute(f"""CREATE TEMP TABLE m AS
        SELECT instrument_type, instrument_id, t_utc, clear_flag, sky_mag_raw, star_count,
               pipeline_version, retrieved_at
        FROM read_parquet('{archive.as_posix()}/measurements/**/*.parquet',
                          union_by_name=true, hive_partitioning=false)
        WHERE instrument_type IN ('ALLSKY', 'CloudWatcher')""")
    return con


def check_cloudwatcher(con, archive: Path) -> dict:
    # La ultima recogida GUARDADA de cada lectura es la que manda. Si no tiene crudo, o en
    # el ya estaba caducada, no hay con que comparar.
    last = {(i, t): when for i, t, when in con.execute("""
        SELECT instrument_id, t_utc, max(retrieved_at) FROM m
        WHERE instrument_type = 'CloudWatcher' GROUP BY 1, 2""").fetchall()}
    said: dict[tuple, str] = {}
    for when, body in raw_files(archive, "astrocamp_cloudhtml"):
        page = body.decode("utf-8", "replace")
        verdicts = dict(SKY.findall(page))
        for sensor, stamp in WATCHER.findall(page):
            t = dt.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            key = ("cloudwatcher" + sensor, t)
            fresh = (when - t).total_seconds() <= FRESH_S
            if sensor in verdicts and fresh and last.get(key) == when:
                said[key] = verdicts[sensor]
    # Una fila por lectura, la que ven los lectores: version mas nueva, recogida mas nueva.
    stored = {(i, t): flag for i, t, flag in con.execute("""
        SELECT instrument_id, t_utc, clear_flag FROM m
        WHERE instrument_type = 'CloudWatcher'
        QUALIFY row_number() OVER (PARTITION BY instrument_id, t_utc
                                   ORDER BY pipeline_version DESC, retrieved_at DESC) = 1
    """).fetchall()}
    out = collections.Counter(lecturas_guardadas=len(stored))
    months: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for (sensor, t), flag in stored.items():
        months[f"{t:%Y-%m}"][{True: "despejado", False: "nublado", None: "nulo"}[flag]] += 1
        if (sensor, t) not in said:
            out["sin veredicto propio en el crudo"] += 1
            continue
        verdict = said[(sensor, t)]
        out["comparadas"] += 1
        out[f"crudo {verdict}"] += 1
        if verdict == "Cloudy" and flag is None:
            out["NUBLADO PERDIDO"] += 1
        elif verdict == "Cloudy" and flag is True:
            out["NUBLADO INVERTIDO"] += 1
        elif verdict == "Clear" and flag is not True:
            out["DESPEJADO MAL"] += 1
    return {"cuentas": dict(out), "por_mes": {k: dict(v) for k, v in sorted(months.items())}}


def check_allsky(con, archive: Path) -> dict:
    stored: dict[dt.datetime, dict] = collections.defaultdict(dict)
    out: collections.Counter = collections.Counter()
    lag: dict[dt.datetime, float] = {}
    for t, mag, stars, when in con.execute(
            "SELECT t_utc, sky_mag_raw, star_count, retrieved_at FROM m "
            "WHERE instrument_type = 'ALLSKY'").fetchall():
        out["filas"] += 1
        stored[when][t] = (mag, stars)
        age = (when - t).total_seconds()
        lag[when] = min(age, lag.get(when, math.inf))
        if age < -AHEAD_S:
            out["POSTERIOR A SU RECOGIDA"] += 1
    backed = set()
    for when, body in raw_files(archive, "astrocamp_allsky"):
        if when not in stored:
            out["capturas sin filas guardadas"] += 1
            continue
        backed.add(when)
        data = json.loads(body)["chart_data"]
        stars = {p["x"]: p["y"] for p in data.get("stars") or []}
        rows = stored[when]
        now_s = when.hour * 3600 + when.minute * 60 + when.second
        expected = 0
        for point in data.get("sqm") or []:
            if not isinstance(point["y"], (int, float)) or point["y"] <= 0:
                continue
            expected += 1
            h, m, s = (int(x) for x in point["x"].split(":"))
            age = (now_s - (h * 3600 + m * 60 + s)) % 86400
            if age > 86400 - AHEAD_S:
                age -= 86400
            found = rows.get(when - dt.timedelta(seconds=age))
            if found is None:
                out["LECTURA EN OTRA HORA"] += 1
            elif (abs(found[0] + 2.5 * math.log10(point["y"])) > 1e-4
                  or found[1] != stars.get(point["x"])):
                out["LECTURA CON OTRO VALOR"] += 1
            else:
                out["en su sitio"] += 1
        if expected != len(rows):
            out["CAPTURA CON OTRO NUMERO DE FILAS"] += 1
    out["capturas con crudo"], out["recogidas guardadas"] = len(backed), len(stored)
    out["RECOGIDA SIN CRUDO Y A DESTIEMPO"] = sum(
        1 for when, age in lag.items() if when not in backed and abs(age) > LAST_READING_S)
    ages = sorted(lag.values())
    return {"cuentas": dict(out),
            "ultima_lectura_antes_de_la_recogida_s": {
                "min": ages[0], "mediana": ages[len(ages) // 2], "max": ages[-1]}
            if ages else {}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--archivo", type=Path, required=True)
    args = parser.parse_args(argv)
    con = connection(args.archivo)
    result = {"cloudwatcher": check_cloudwatcher(con, args.archivo),
              "allsky": check_allsky(con, args.archivo)}
    print(json.dumps(result, indent=1, ensure_ascii=False))
    # En MAYUSCULAS, lo que no puede pasar.
    bad = {f"{name}: {k}": v for name, block in result.items()
           for k, v in block["cuentas"].items() if k.isupper() and v}
    print("[comprobar_sensores]", "MAL: " + "; ".join(f"{k} = {v}" for k, v in bad.items())
          if bad else "todo cuadra con el crudo")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
