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
526 que si lo tienen nunca paso de 47 s. Tambien si hay una fila de la allsky con una
version que los lectores no cuentan.

Y SI FALTA ALGO. El crudo no basta: hay recogidas que no lo tienen, y otras cuyas filas
faltan desde el primer dia. Lo que habia lo sabe el propio repo del archivo: se compara
con su commit de partida (el ultimo que comparte con el remoto, asi que vale antes y
despues del commit de la correccion; `--desde` pone otro). Una fila que estaba y no esta
es un fallo; lo que ya faltaba, no, y se dice cuanto es. Sin repo no hay con que comparar
y tambien sale 1. Lo que se perdiera ANTES de ese commit no lo ve.

Solo lee.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import re
import subprocess
import tarfile
import tempfile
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
# La primera version cuyas horas de la allsky cuentan. Sin ella, o ilegible, la fila esta
# guardada pero nadie la usa.
ALLSKY_SINCE = (0, 3, 0)


def raw_files(archive: Path, source: str):
    """(instante de recogida, contenido) de cada captura de los paquetes diarios."""
    base = archive / "raw" / "site=nerpio" / f"source={source}"
    for bundle in sorted(base.rglob("*.tar.xz")):
        with tarfile.open(bundle) as tar:
            for member in tar.getmembers():
                stamp = dt.datetime.strptime(member.name[:16], "%Y%m%dT%H%M%SZ")
                yield stamp.replace(tzinfo=UTC), tar.extractfile(member).read()


def git(archive: Path, *args: str, stdin: bytes = b"") -> bytes:
    done = subprocess.run(["git", "--no-optional-locks", "-C", str(archive), *args],
                          input=stdin, capture_output=True)
    if done.returncode:
        raise LookupError(done.stderr.decode("utf-8", "replace").strip()
                          or f"git {args[0]} sale con {done.returncode}")
    return done.stdout


def starting_commit(archive: Path, since: str | None = None) -> str:
    """El commit con el que se compara: `since` o, sin el, el ultimo comun con el remoto."""
    if since is None:
        try:
            since = git(archive, "merge-base", "HEAD", "@{upstream}").decode().strip()
        except LookupError:                      # una rama sin remoto
            since = "HEAD"
    commit = git(archive, "rev-parse", "--verify", f"{since}^{{commit}}").decode().strip()
    if not git(archive, "ls-tree", "-r", "--name-only", commit, "--", "measurements"):
        raise LookupError(f"en {commit[:9]} no hay measurements/")
    return commit


def changed_files(archive: Path, commit: str) -> list[str]:
    """Los Parquet de ese commit que hoy no estan o no son iguales."""
    names = git(archive, "diff", "--name-only", "--no-renames", "--relative", "-z",
                "--diff-filter=a", commit, "--", "measurements").decode().split("\0")
    return [name for name in names if name.endswith(".parquet")]


def extract(archive: Path, commit: str, names: list[str], folder: Path) -> None:
    """Esos ficheros, como estaban en el commit. Un solo proceso: son cientos."""
    out = git(archive, "cat-file", "--batch",
              stdin="".join(f"{commit}:./{name}\n" for name in names).encode())
    at = 0
    for i in range(len(names)):
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[-1])
        (folder / f"{i}.parquet").write_bytes(out[end + 1:end + 1 + size])
        at = end + 1 + size + 1


def connection(archive: Path, commit: str | None = None):
    """`m`, las lecturas de los dos sensores que hay; `m0`, las que habia en `commit`. De
    los ficheros que han cambiado se leen todos los sensores: ahi no se puede perder nada."""
    archive = Path(archive).resolve()
    commit = commit or starting_commit(archive)
    changed = changed_files(archive, commit)
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute("CREATE TEMP TABLE changed (name VARCHAR)")
    if changed:
        con.executemany("INSERT INTO changed VALUES (?)", [(name,) for name in changed])
    base = archive.as_posix()
    con.execute(f"""CREATE TEMP TABLE m AS
        SELECT * EXCLUDE (filename), replace(filename, '\\', '/')[{len(base) + 2}:] AS kept_in
        FROM read_parquet('{base}/measurements/**/*.parquet',
                          union_by_name=true, hive_partitioning=false, filename=true)
        WHERE instrument_type IN ('ALLSKY', 'CloudWatcher') OR kept_in IN (FROM changed)""")
    con.execute("CREATE TEMP TABLE m0 AS FROM m WHERE kept_in NOT IN (FROM changed)")
    if changed:
        with tempfile.TemporaryDirectory() as folder:
            extract(archive, commit, changed, Path(folder))
            con.execute(f"""INSERT INTO m0 BY NAME
                FROM read_parquet('{Path(folder).as_posix()}/*.parquet',
                                  union_by_name=true, hive_partitioning=false)""")
    return con


def lost_rows(con, where: str) -> int:
    """Filas de `m0` que no estan en `m`, repetidas incluidas. De la allsky no se miran la
    hora ni la version, que es lo que la correccion cambia: la hora tiene su prueba."""
    same = """SELECT * EXCLUDE (kept_in) REPLACE (
                  CASE WHEN instrument_type = 'ALLSKY' THEN NULL ELSE t_utc END AS t_utc,
                  CASE WHEN instrument_type = 'ALLSKY' THEN NULL
                       ELSE pipeline_version END AS pipeline_version)"""
    return con.execute(f"SELECT count(*) FROM ({same} FROM m0 WHERE {where} "
                       f"EXCEPT ALL {same} FROM m WHERE {where})").fetchone()[0]


def read_by_someone(version: str | None) -> bool:
    found = re.match(r"(\d+)\.(\d+)\.(\d+)(\.|$)", version or "")
    return bool(found) and tuple(int(x) for x in found.groups()[:3]) >= ALLSKY_SINCE


def check_cloudwatcher(con, archive: Path) -> dict:
    # Una fila por lectura, la que ven los lectores: version mas nueva, recogida mas nueva.
    # Se compara con la pagina de SU recogida. Si no tiene crudo, o en el ya estaba
    # caducada, no hay con que comparar.
    stored = {(i, t): (flag, when) for i, t, flag, when in con.execute("""
        SELECT instrument_id, t_utc, clear_flag, retrieved_at FROM m
        WHERE instrument_type = 'CloudWatcher'
        QUALIFY row_number() OVER (PARTITION BY instrument_id, t_utc
                                   ORDER BY pipeline_version DESC, retrieved_at DESC) = 1
    """).fetchall()}
    before = set(con.execute("SELECT instrument_id, t_utc FROM m0 "
                             "WHERE instrument_type = 'CloudWatcher'").fetchall())
    said: dict[tuple, str] = {}
    absent = set()
    for when, body in raw_files(archive, "astrocamp_cloudhtml"):
        page = body.decode("utf-8", "replace")
        verdicts = dict(SKY.findall(page))
        for sensor, stamp in WATCHER.findall(page):
            t = dt.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            key = ("cloudwatcher" + sensor, t)
            fresh = (when - t).total_seconds() <= FRESH_S
            if key not in stored:
                if fresh and key not in before:
                    absent.add(key)
            elif sensor in verdicts and fresh and stored[key][1] == when:
                said[key] = verdicts[sensor]
    out = collections.Counter(lecturas_guardadas=len(stored))
    out["FILAS PERDIDAS"] = lost_rows(con, "instrument_type = 'CloudWatcher'")
    out["lecturas frescas del crudo que ya faltaban"] = len(absent)
    months: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for (sensor, t), (flag, _) in stored.items():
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
    out["FILAS PERDIDAS"] = lost_rows(con, "instrument_type = 'ALLSKY'")
    before = {when for (when,) in con.execute(
        "SELECT DISTINCT retrieved_at FROM m0 WHERE instrument_type = 'ALLSKY'").fetchall()}
    for t, mag, stars, when, version in con.execute(
            "SELECT t_utc, sky_mag_raw, star_count, retrieved_at, pipeline_version FROM m "
            "WHERE instrument_type = 'ALLSKY'").fetchall():
        out["filas"] += 1
        if not read_by_someone(version):
            out["FILA CON UNA VERSION QUE NO CUENTA"] += 1
        stored[when][t] = (mag, stars)
        age = (when - t).total_seconds()
        lag[when] = min(age, lag.get(when, math.inf))
        if age < -AHEAD_S:
            out["POSTERIOR A SU RECOGIDA"] += 1
    backed = set()
    for when, body in raw_files(archive, "astrocamp_allsky"):
        data = json.loads(body)["chart_data"]
        useful = [p for p in data.get("sqm") or []
                  if isinstance(p["y"], (int, float)) and p["y"] > 0]
        if when not in stored:
            if when in before:
                out["CAPTURA QUE ESTABA Y YA NO ESTA"] += 1
            elif useful:
                out["capturas con lecturas que ya faltaban"] += 1
            else:
                out["capturas sin ninguna lectura"] += 1
            continue
        backed.add(when)
        stars = {p["x"]: p["y"] for p in data.get("stars") or []}
        rows = stored[when]
        now_s = when.hour * 3600 + when.minute * 60 + when.second
        for point in useful:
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
        if len(useful) != len(rows):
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
    parser.add_argument("--desde", metavar="COMMIT",
                        help="con que commit del archivo se compara lo que hay (por defecto, "
                             "el ultimo que comparte con el remoto)")
    args = parser.parse_args(argv)
    try:
        commit = starting_commit(args.archivo, args.desde)
        con = connection(args.archivo, commit)
    except (OSError, LookupError) as error:
        print("[comprobar_sensores] MAL: no se puede saber si falta algo, no hay commit de "
              f"partida: {error}")
        return 1
    except duckdb.Error as error:
        print("[comprobar_sensores] MAL: hay ficheros que no se pueden leer: "
              + str(error).splitlines()[0])
        return 1
    changed = con.execute("SELECT count(*) FROM changed").fetchone()[0]
    others = "coalesce(instrument_type, '') NOT IN ('ALLSKY', 'CloudWatcher')"
    result = {"partida": {"commit": commit[:9], "cuentas": {
                  "ficheros que han cambiado desde entonces": changed,
                  "FILAS PERDIDAS DE OTROS SENSORES": lost_rows(con, others)}},
              "cloudwatcher": check_cloudwatcher(con, args.archivo),
              "allsky": check_allsky(con, args.archivo)}
    print(json.dumps(result, indent=1, ensure_ascii=False))
    counts = {f"{name}: {k}": v for name, block in result.items()
              for k, v in block["cuentas"].items() if v}
    # En MAYUSCULAS, lo que no puede pasar.
    bad = [f"{k} = {v}" for k, v in counts.items() if k.split(": ")[1].isupper()]
    print("[comprobar_sensores] no cuenta como fallo:", "; ".join(
        f"{k} = {v}" for k, v in counts.items() if "ya faltaban" in k) or "nada")
    print("[comprobar_sensores]", "MAL: " + "; ".join(bad) if bad else
          f"todo cuadra con el crudo y no falta nada de lo que habia en {commit[:9]} "
          f"({changed} ficheros cambiados)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
