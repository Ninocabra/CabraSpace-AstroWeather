"""Rehace el historico de los sensores con los dos fallos de lectura ya corregidos.

    python tools/rehacer_sensores.py --archivo C:\\ruta\\al\\archivo             (en seco)
    python tools/rehacer_sensores.py --archivo C:\\ruta\\al\\archivo --aplicar

QUE CORRIGE (23-12-2026)

* **CloudWatcher.** El "nublado" del sensor se guardaba nulo, o despejado si el log
  de seguridad lo decia (`scrape_astrocamp._clear_flag`).
* **Allsky.** Las etiquetas del proveedor son UTC y se leian en hora de Madrid: toda
  la serie quedaba 2 h antes de su hora en verano y 1 h en invierno, y parte de lo
  recogido tras la medianoche local, un dia en el futuro (`fetch_allsky._timestamps`).
* **Las notas de cada noche** que se calcularon con esa verdad (`night_scores`): solo
  sus columnas de sensores y el voto. Lo publicado y el techo no se tocan.

COMO, Y POR QUE ASI. El archivo es de solo anadir y sus lectores se quedan con una fila
por (instrumento, hora): la de version mas nueva (`queries.connect`).

* En el CloudWatcher la hora estaba bien y el valor mal: se ANADE la fila corregida con
  la version nueva, y gana en todos los lectores. No se reescribe nada.
* En la allsky lo que estaba mal era la hora, que es la clave: anadir la fila buena
  dejaria la mala viva para siempre, contando en otra hora. Hay que cambiar el fichero, y
  se cambia EN SU SITIO, con el mismo nombre, solo las columnas `t_utc` y
  `pipeline_version`. Con el mismo nombre porque `archivepush.mirror_tree` sube lo que
  no encuentre por nombre: un fichero borrado o renombrado volveria a subir desde
  cualquier PC que guarde el viejo en su `data/`.

DE DONDE SALE LA HORA BUENA. Del crudo: se relee con el lector de produccion y cada
lectura tiene que coincidir en valor y etiqueta con la guardada. Sin crudo (dias que el
runner perdio, y el dia en curso), de la propia fila: la etiqueta se recupera
deshaciendo la conversion, y se comprueba que el algoritmo VIEJO, con esa etiqueta y su
`retrieved_at`, da exactamente las horas guardadas. Si algo no cuadra, el fichero se
deja como esta y se cuenta.

En el CloudWatcher sin crudo no hay de donde sacarlo: un nulo puede ser "nublado" o "el
sensor callaba". Se deja y se cuenta.

ES IDEMPOTENTE: lo corregido lleva la version nueva y no se vuelve a mirar. Se puede
repetir cuando el crudo de los ultimos dias llegue al archivo (un dia despues).
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import gzip
import json
import os
import sys
import tarfile
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astroweather import nightscore as NS                                   # noqa: E402
from astroweather import nighttruth as NT                                   # noqa: E402
from astroweather.archive import PIPELINE_VERSION, write_canonical          # noqa: E402
from astroweather.site import NERPIO                                        # noqa: E402
from astroweather.workers import fetch_allsky, scrape_astrocamp             # noqa: E402

UTC = dt.timezone.utc
# La primera version que lee bien los dos sensores.
FIXED = (0, 3, 0)
MADRID = ZoneInfo("Europe/Madrid")
TAG = "clearflag"
NOTE = "clear_flag_releido_del_crudo"
ORIGIN = "correccion"


def _version(text: str | None) -> tuple[int, ...]:
    return tuple(int(x) for x in (text or "0").split("."))


# --- el crudo -------------------------------------------------------------------

def raw_captures(root: Path, source: str):
    """(recogida, bytes) de cada captura: paquetes diarios (`archivepush.bundle_days`)
    y ficheros sueltos en gzip (`archive.store_raw`, lo que hay en `data/`)."""
    base = Path(root) / "raw" / f"site={NERPIO.site_id}" / f"source={source}"

    def when(name: str) -> dt.datetime:
        return dt.datetime.strptime(name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)

    if not base.is_dir():
        return
    for path in sorted(base.rglob("*")):
        if path.name.endswith(".tar.xz"):
            with tarfile.open(path) as tar:
                for member in tar.getmembers():
                    yield when(member.name), tar.extractfile(member).read()
        elif path.name.endswith(".gz"):
            yield when(path.name), gzip.decompress(path.read_bytes())


def _connect(root: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute(f"""CREATE VIEW stored AS
        SELECT * FROM read_parquet('{Path(root).as_posix()}/measurements/**/*.parquet',
                                   union_by_name=true, hive_partitioning=false, filename=true)""")
    return con


# --- la allsky: la hora -----------------------------------------------------------

def legacy_timestamps(labels: list[str], retrieved_at: dt.datetime) -> list[dt.datetime]:
    """El algoritmo VIEJO, congelado tal como escribio el historico hasta el 23-12-2026.
    Solo sirve para demostrar que una etiqueta recuperada es la que hubo."""
    day = retrieved_at.astimezone(MADRID).date()
    out, previous = [], None
    for label in reversed(labels):
        clock = dt.time.fromisoformat(label)
        if previous is not None and clock > previous:
            day -= dt.timedelta(days=1)
        previous = clock
        out.append(dt.datetime.combine(day, clock, tzinfo=MADRID).astimezone(UTC))
    return out[::-1]


def recover_labels(times: list[dt.datetime], retrieved_at: dt.datetime) -> list[str] | None:
    """Las etiquetas HH:MM:SS que produjeron `times` con el algoritmo viejo, o None si no
    se puede demostrar. La conversion vieja se deshace sola salvo en la hora que marzo se
    salta, donde dos etiquetas distintas daban el mismo instante: ahi no se adivina."""
    hour = dt.timedelta(hours=1)
    for t in times:
        if t.astimezone(MADRID).utcoffset() > (t - hour).astimezone(MADRID).utcoffset():
            return None
    labels = [f"{t.astimezone(MADRID):%H:%M:%S}" for t in times]
    return labels if legacy_timestamps(labels, retrieved_at) == times else None


def _same_readings(table: pa.Table, rows: list[dict]) -> bool:
    if table.num_rows != len(rows):
        return False
    mags, stars = table["sky_mag_raw"].to_pylist(), table["star_count"].to_pylist()
    return all(abs(m - r["sky_mag_raw"]) < 1e-4 and s == r["star_count"]
               for m, s, r in zip(mags, stars, rows))


def plan_allsky(root: Path) -> tuple[list[tuple[Path, list]], collections.Counter]:
    """([(fichero, horas nuevas)], cuentas) de lo que esta por corregir."""
    con = _connect(root)
    found = con.execute("""SELECT filename, min(pipeline_version), max(pipeline_version),
                                  min(retrieved_at), max(retrieved_at),
                                  bool_and(coalesce(instrument_type, '') = 'ALLSKY'), count(*)
                           FROM stored GROUP BY 1
                           HAVING bool_or(instrument_type = 'ALLSKY') ORDER BY 1""").fetchall()
    count: collections.Counter = collections.Counter()
    pending = []
    for name, low, high, first, last, only_allsky, rows in found:
        if _version(low) >= FIXED:
            count["ficheros ya correctos"] += 1
        elif _version(high) >= FIXED or first != last or not only_allsky:
            count["ficheros mezclados, sin tocar"] += 1
        else:
            pending.append((Path(name), first.astimezone(UTC)))
    if not pending:
        return [], count
    wanted = {when for _, when in pending}
    raw = {when: body for when, body in raw_captures(root, fetch_allsky.SOURCE)
           if when in wanted}
    plan = []
    for path, when in pending:
        # `ParquetFile`: el fichero tal cual, sin que nadie interprete su ruta
        # (site=, year=, month=) y le anada columnas que al reescribir quedarian dentro.
        table = pq.ParquetFile(path).read()
        times = [t.astimezone(UTC) for t in table["t_utc"].to_pylist()]
        labels = recover_labels(times, when)
        if when in raw:
            fresh = fetch_allsky.to_rows(json.loads(raw[when]), when)
            new = [r["t_utc"] for r in fresh]
            if not _same_readings(table, fresh) or labels != [f"{t:%H:%M:%S}" for t in new]:
                count["ficheros que no casan con su crudo, sin tocar"] += 1
                count["filas que no casan con su crudo, sin tocar"] += table.num_rows
                continue
            source = "crudo"
        elif labels is not None:
            new, source = fetch_allsky._timestamps(labels, when), "la propia fila (sin crudo)"
        else:
            count["ficheros sin crudo ni demostracion, sin tocar"] += 1
            count["filas sin crudo ni demostracion, sin tocar"] += table.num_rows
            continue
        plan.append((path, new))
        count[f"ficheros a corregir desde {source}"] += 1
        count[f"filas a corregir desde {source}"] += len(new)
        count["filas que estaban en el futuro"] += sum(1 for t in times if t > when)
    return plan, count


def apply_allsky(plan) -> list[Path]:
    """Reescribe cada fichero en su sitio: mismas filas, mismo nombre, otra hora."""
    for path, times in plan:
        table = pq.ParquetFile(path).read()
        for name, values in (("t_utc", times),
                             ("pipeline_version", [PIPELINE_VERSION] * len(times))):
            i = table.schema.get_field_index(name)
            table = table.set_column(i, table.schema.field(i),
                                     pa.array(values, table.schema.field(i).type))
        # A un lado y de golpe: una interrupcion no puede dejar medio fichero.
        aside = path.with_suffix(".tmp")
        pq.write_table(table, aside, compression="zstd")
        os.replace(aside, path)
    return [path for path, _ in plan]


# --- el CloudWatcher: el veredicto --------------------------------------------------

def plan_cloudwatcher(root: Path) -> tuple[list[dict], collections.Counter]:
    """(filas corregidas que hay que anadir, cuentas). Se mira la fila VIGENTE de cada
    lectura, la que ven los lectores; corregir una que ya perdia la haria ganar."""
    cursor = _connect(root).execute("""
        SELECT * EXCLUDE (filename) FROM stored WHERE instrument_type = 'CloudWatcher'
        QUALIFY row_number() OVER (PARTITION BY instrument_id, t_utc
                                   ORDER BY pipeline_version DESC, retrieved_at DESC) = 1
        ORDER BY t_utc, instrument_id""")
    names = [d[0] for d in cursor.description]
    count: collections.Counter = collections.Counter()
    legacy: dict[dt.datetime, list[dict]] = collections.defaultdict(list)
    for values in cursor.fetchall():
        row = dict(zip(names, values))
        if _version(row["pipeline_version"]) >= FIXED:
            count["lecturas ya correctas"] += 1
        else:
            legacy[row["retrieved_at"].astimezone(UTC)].append(row)

    fixed: list[dict] = []
    for when, body in raw_captures(root, "astrocamp_cloudhtml"):
        if when not in legacy:
            continue
        page = scrape_astrocamp.parse(body.decode("utf-8", "replace"))
        fresh = {(r["instrument_id"], r["t_utc"]): r
                 for r in scrape_astrocamp.to_rows(page, NERPIO, when)}
        for row in legacy.pop(when):
            now = fresh.get((row["instrument_id"], row["t_utc"].astimezone(UTC)))
            if now is None or not _close(now["t_sky_ir"], row["t_sky_ir"]):
                count["lecturas que no casan con su crudo, sin tocar"] += 1
                continue
            old, new = row["clear_flag"], now["clear_flag"]
            if new == old:
                count["lecturas que ya estaban bien"] += 1
            elif new is None:
                count["lecturas con veredicto que el crudo no da, sin tocar"] += 1
            else:
                word = {None: "nulo", True: "despejado", False: "nublado"}
                count[f"lecturas a corregir: {word[old]} -> {word[new]}"] += 1
                fixed.append({**row, "clear_flag": new, "quality_flags": NOTE,
                              "pipeline_version": PIPELINE_VERSION})
    for rows in legacy.values():
        for row in rows:
            count["lecturas sin crudo, sin tocar"] += 1
            count["  de ellas, nulas"] += row["clear_flag"] is None
    return fixed, count


def _close(a, b) -> bool:
    if a is None or b is None:
        return a is b
    return abs(float(a) - float(b)) < 1e-3


def apply_cloudwatcher(root: Path, rows: list[dict]) -> list[Path]:
    """Un fichero nuevo por mes: `health` solo abre las particiones de los dos ultimos."""
    months: dict[str, list[dict]] = collections.defaultdict(list)
    for row in rows:
        months[f"{row['t_utc'].astimezone(UTC):%Y%m}"].append(row)
    return [write_canonical(group, dataset="measurements", site_id=NERPIO.site_id,
                            root=root, tag=TAG) for _, group in sorted(months.items())]


# --- las notas de cada noche ----------------------------------------------------------

SENSOR_KEYS = tuple(f"{sensor}_{field}" for sensor in ("phot", "cw", "sky", "consensus")
                    for field in ("hours", "clear_frac"))


def plan_scores(root: Path, now: dt.datetime) -> tuple[list[dict], collections.Counter]:
    """La fila vigente de cada noche con los sensores recalculados. El resto se copia: lo
    publicado, el techo y sus aciertos no dependen de estos dos fallos.

    No pasa por `nightscore.merge`: su regla "un sensor no pierde horas" conservaria las
    horas de la allsky que no existieron. Y no usa `nightscore.backfill`: reharia tambien
    lo publicado y el techo desde el historial git, que aqui no hay motivo para tocar."""
    stored = NS.latest_scores(root)
    count: collections.Counter = collections.Counter()
    if not stored:
        return [], count
    fresh = NS.score(list(stored), root=root, pubs=[], snapshots=[], now=now, origin=ORIGIN)
    out = []
    for row in fresh:
        # `read_rows` trae ademas las columnas de la carpeta (site=, year=, month=).
        old = {k: v for k, v in stored[row["date"]].items() if k in row}
        new = {**old, **{k: row[k] for k in SENSOR_KEYS}, "scored_utc": now, "origin": ORIGIN}
        new["vote"] = NS._vote(new)
        if NS._same(new, old):
            count["noches iguales"] += 1
            continue
        count["noches con otra verdad de sensores"] += 1
        count["  cambia el voto de la noche"] += new["vote"] != old["vote"]
        out.append(new)
    return out, count


def apply_scores(root: Path, rows: list[dict]) -> list[Path]:
    if not rows:
        return []
    return [write_canonical(rows, dataset=NS.DATASET, site_id=NERPIO.site_id, root=root)]


# --- todo junto -------------------------------------------------------------------------

def run(root: Path, *, apply: bool, scores: bool = True,
        now: dt.datetime | None = None) -> dict:
    """Las tres correcciones. Devuelve las cuentas y los ficheros tocados. En seco, las
    notas no se calculan: dependen de lo que no se ha escrito."""
    now = (now or dt.datetime.now(UTC)).replace(microsecond=0)
    root = Path(root)
    if not (root / "measurements").is_dir():
        raise SystemExit(f"{root}: ahi no hay measurements/")
    files, sky = plan_allsky(root)
    rows, watcher = plan_cloudwatcher(root)
    out = {"allsky": dict(sky), "cloudwatcher": dict(watcher), "notas": {},
           "reescritos": [], "nuevos": []}
    if apply:
        out["reescritos"] = apply_allsky(files)
        out["nuevos"] = apply_cloudwatcher(root, rows)
    if scores and (apply or not (files or rows)):
        nights, count = plan_scores(root, now)
        out["notas"] = dict(count)
        if apply:
            out["nuevos"] += apply_scores(root, nights)
    out["por_escribir"] = 0 if apply else len(files) + len(rows)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--archivo", type=Path, required=True,
                        help="raiz con measurements/, raw/ y night_scores/")
    parser.add_argument("--aplicar", action="store_true", help="escribe; sin esto, solo cuenta")
    parser.add_argument("--sin-notas", action="store_true",
                        help="no recalcula las columnas de sensores de night_scores")
    parser.add_argument("--lista", type=Path, default=None,
                        help="deja aqui la lista de ficheros tocados")
    args = parser.parse_args(argv)
    NT.astropy_offline()
    out = run(args.archivo, apply=args.aplicar, scores=not args.sin_notas)
    for name in ("allsky", "cloudwatcher", "notas"):
        print(f"[rehacer_sensores] {name}")
        for key, value in out[name].items():
            print(f"    {value:>7}  {key}")
    if args.aplicar:
        touched = [f"M {p.relative_to(args.archivo).as_posix()}" for p in out["reescritos"]]
        touched += [f"A {p.relative_to(args.archivo).as_posix()}" for p in out["nuevos"]]
        print(f"[rehacer_sensores] {len(out['reescritos'])} ficheros reescritos en su sitio, "
              f"{len(out['nuevos'])} nuevos")
        if args.lista:
            args.lista.write_text("\n".join(touched) + "\n", encoding="utf-8")
    elif out["por_escribir"]:
        print("[rehacer_sensores] EN SECO: no se ha escrito nada. Las notas se recalculan "
              "al aplicar.")
    else:
        print("[rehacer_sensores] EN SECO: nada que corregir en los sensores.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
