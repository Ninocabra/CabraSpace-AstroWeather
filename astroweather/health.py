"""La salud del producto en un bloque: ¿acertamos?, ¿llegan los sensores?, ¿que
decidio la curva?

POR QUE EXISTE (26-10-2026). El retroanalisis encontro dos fallos que llevaban
semanas sin que nada avisara: desde el 30-09 el colector solo leia el techo y
el CloudWatcher 2-4 veces al dia (octubre: 45 lecturas de techo contra 608 en
septiembre, M11), y la allsky parecia apagarse cada madrugada (M13, que resulto
ser nuestra: se leian sus horas UTC como hora de Madrid). Los dos se ven en una
consulta de un segundo; lo que faltaba era que alguien la hiciera cada dia. Esto
la hace en cada pasada del colector y deja el resultado en `estado_colector.json`
(bloque `salud`) y, cuando cambia algo que importa, en `marcador.json` del repo de
datos para que la web lo pinte.

LAS FUENTES CALLADAS (23-12-2026). El polvo llevaba un mes sin un dato y AEMET 18
dias, y este bloque no decia nada: solo miraba cinco sensores. Ahora cada fuente
se compara con el periodo que le pone `scheduler.JOBS` (`source_block`), cada
trabajo con la ultima vez que termino bien, y las claves con su fecha de
caducidad (`credential_block`).

TRES NIVELES, `ok` / `aviso` / `rojo`, y el nivel general es el peor. Cada
umbral dice de donde sale junto a su constante. Formato estable, claves,
unidades y ejemplo: docs/aprendizaje_continuo.md.

BARATO: lee solo lo escrito en los ultimos dias (`_recent_files`), sin la vista
deduplicada, que recorre los 75 MB; las filas de nota y el registro de
decisiones. Medido en docs/aprendizaje_continuo.md, «Coste».
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

import numpy as np

from . import nighttruth as NT
from .numeros import finito, volcar
from .site import NERPIO

UTC = dt.timezone.utc
LOCAL = ZoneInfo(NERPIO.timezone)
logger = logging.getLogger("astroweather.health")
VERSION = 2          # 2 (23-12-2026): bloques `fuentes` y `credenciales`
FILENAME = "salud.json"
LEVELS = ("ok", "aviso", "rojo")

# --- la nota movil -------------------------------------------------------------
# 14 noches: dos semanas, lo que tarda en verse una deriva de la curva sin que
# una sola noche rara mande. Con menos de 7 noches puntuables no se juzga.
SCORE_WINDOW = 14
SCORE_MIN_NIGHTS = 7
# "aviso" mientras no bata a la climatologia por al menos un 10 % de Brier. Con
# 14 noches el BSS tiene un IC90 de unos +-0,3 (medido sobre el relleno), asi que
# rojo = peor que la climatologia (lo pedido) y la franja 0-0,10 solo dice "no
# se distingue de no saber nada": vigilar, no actuar.
BSS_WARN = 0.10
# La climatologia de la nota es la fraccion de noches abiertas en las noches
# puntuadas ANTES de la ventana (fuera de muestra); con menos de estas, la de la
# propia ventana, y se dice.
CLIM_MIN_NIGHTS = 14

# --- los sensores ----------------------------------------------------------------
# Lecturas por dia ESPERADAS: la media de septiembre de 2026 (02-09 a 28-09),
# cuando el reloj de cron-job.org servia una pasada cada 30 min, contando solo las
# lecturas con el dato que importa y sin repetidas. Medido: techo 35,7, estacion
# 35,7, CloudWatcher 34,0 (cloudwatcher4), fotometro 630 (586 a 722 segun dura la
# noche: solo mide de noche) y allsky 4.812.
# Edad maxima de la ultima lectura: el hueco mas largo entre lecturas de
# septiembre fue de 2,0 h en los sensores de `cloud.html` (p99 1,5 h); el
# fotometro no mide de dia (hueco de 13,9 h cada dia) y la allsky llega en
# tandas de 5 h cada 4 h (hueco maximo 4,0 h).
SENSORS = {
    "techo": {"sql": "instrument_id = 'astrocamp_roofs' AND quality_flags LIKE 'open=%'",
              "esperadas_dia": 36, "edad_aviso_h": 2.0, "edad_rojo_h": 6.0},
    "cloudwatcher": {"sql": "instrument_id LIKE 'cloudwatcher%' AND clear_flag IS NOT NULL",
                     "esperadas_dia": 34, "edad_aviso_h": 2.0, "edad_rojo_h": 6.0},
    "estacion": {"sql": "instrument_type = 'WeatherStation' AND t2m IS NOT NULL",
                 "esperadas_dia": 36, "edad_aviso_h": 2.0, "edad_rojo_h": 6.0},
    "fotometro": {"sql": "instrument_type = 'TESS' AND sky_mag_raw IS NOT NULL",
                  "esperadas_dia": 600, "edad_aviso_h": 16.0, "edad_rojo_h": 24.0},
    "allsky": {"sql": "instrument_type = 'ALLSKY' AND star_count IS NOT NULL",
               "esperadas_dia": 4800, "edad_aviso_h": 6.0, "edad_rojo_h": 12.0},
}
# Fraccion de lo esperado en el ultimo dia completo: por debajo de 0,75 es que
# falta una de cada cuatro pasadas (aviso); por debajo de 0,25, que el sensor
# practicamente no se esta leyendo (rojo). El techo de octubre: 2-4 de 36.
CADENCE_WARN = 0.75
CADENCE_RED = 0.25
SENSOR_DAYS = 7

# --- la allsky que se apaga ------------------------------------------------------
# ¿Se queda sin estrellas antes de que acabe la noche astronomica? Se cuenta en
# las ultimas 7 noches cuantas tienen ese corte: la mediana de las
# horas oscuras anteriores con >= 100 estrellas (el umbral de la verdad: habia
# cielo) y, desde una hora y hasta el final de la noche astronomica, cada hora
# con menos del 5 % de esa mediana. Una nube que entra y se queda hasta el alba
# tambien da un corte, pero no noche tras noche; una camara apagada, si. Por eso
# avisa con 3 o mas de 7, y no es rojo.
#
# Desde el 23-12-2026 no hay corte "habitual" que perdonar. El que se veia cada
# madrugada (M13) era el amanecer, leido una o dos horas antes de su hora: las
# etiquetas de la camara son UTC y se tomaban por hora de Madrid. TODO corte de
# aqui cae en noche astronomica y se come verdad, asi que `noches_con_corte` y
# `noches_con_corte_temprano` valen lo mismo; se dejan las dos claves porque el
# formato publicado es estable.
#
# Las filas guardadas con la hora corrida (`nighttruth.ALLSKY_DATED`) no se miran: su
# "corte" es el amanecer y daria un aviso falso. Se dice cuantas noches quedan fuera.
ALLSKY_NIGHTS = 7
ALLSKY_CUT_WARN = 3
ALLSKY_CUT_FRACTION = 0.05

# --- la decision de la curva -------------------------------------------------------
# El examen es diario: sin decision en 2 dias se ha saltado uno (aviso); en 7,
# el trabajo esta muerto (rojo).
DECISION_WARN_DAYS = 2
DECISION_RED_DAYS = 7

# --- las fuentes calladas ------------------------------------------------------------
# Aviso con mas de TRES periodos sin dato nuevo. Repasado dia a dia sobre el
# archivo del 10-09 al 22-12-2026: solo salta en cortes de verdad -- el runner sin
# arrancar (30-09 y 23 a 25-11), el EPS parado dos veces en noviembre, el polvo, y
# AEMET --. Rojo solo en lo que alimenta la noche publicada y con mas de SEIS: para
# el EPS son 3 dias, antes de que sus miembros caduquen aguas arriba (~4). El polvo
# y AEMET no entran en el veredicto: se quedan en aviso.
SILENT_PERIODS = 3
RED_PERIODS = 6
VITAL_JOBS = {"ensemble", "weathernext", "forecast", "prediccion", "publicar"}
# Un trabajo con periodo de 10 min no corre cada 10 min sino en cada pasada, y
# entre pasadas hay hasta 2 h (los mismos huecos que en SENSORS).
PASS_GAP = dt.timedelta(hours=2)


class Source(NamedTuple):
    """Una fuente del archivo: que trabajo la trae y que filas son suyas."""

    job: str
    dataset: str
    sql: str
    # Viaja al archivo por meses CERRADOS (`archivepush.MONTHLY_TAGS`): fuera del
    # runner el mes en curso no esta, y no es que falte.
    monthly: bool = False


# Lo que prueba que llego algo nuevo: la hora del dato si es una medida; la de
# recogida en lo demas (el `run_utc` de Open-Meteo es el dia truncado a 00Z, y los
# dias de AEMET se publican con 3-4 de retraso).
NEWEST_COLUMN = {"measurements": "t_utc", "forecasts": "retrieved_at",
                 "daily_observations": "retrieved_at", "night_publications": "published_utc",
                 "formula_shadow": "computed_utc"}

SOURCES = {
    "polvo": Source("polvo", "measurements", "source = 'astrocamp_dust_png'"),
    "aemet_horario_7067Y": Source("aemet_horario", "measurements",
                                  "source = 'aemet_7067Y_horario'"),
    "aemet_horario_7072Y": Source("aemet_horario", "measurements",
                                  "source = 'aemet_7072Y_horario'"),
    "aemet_horario_7066Y": Source("aemet_horario", "measurements",
                                  "source = 'aemet_7066Y_horario'"),
    "aemet_diario": Source("aemet", "daily_observations", "source = 'aemet_opendata'"),
    "eps": Source("ensemble", "forecasts", "model = 'ecmwf_ifs025' AND member IS NOT NULL"),
    "weathernext": Source("weathernext", "forecasts", "model = 'weathernext3'", monthly=True),
    "ecmwf": Source("forecast", "forecasts", "model = 'ecmwf_ifs'"),
    "ecmwf_025": Source("forecast", "forecasts", "model = 'ecmwf_ifs025' AND member IS NULL"),
    "icon": Source("forecast", "forecasts", "model = 'icon_seamless'"),
    "gfs": Source("forecast", "forecasts", "model = 'gfs_seamless'"),
    "meteofrance": Source("forecast", "forecasts", "model = 'meteofrance_seamless'"),
    "aerosol": Source("aerosol", "forecasts", "model = 'cams_openmeteo'"),
    "aerosol_especies": Source("aerosol", "forecasts", "model = 'cams_ads'"),
    "prediccion": Source("prediccion", "forecasts", "model = 'astroweather'"),
    "noche_publicada": Source("publicar", "night_publications", "true"),
    # La formula que NO se publica, y contestando ella: con la publicada sola, o con
    # la otra cayendo siempre a esta (`reason`), no hay nada que comparar. El trabajo
    # no falla nunca (`formulashadow.run`), asi que solo se ve por lo que archiva.
    "sombra": Source("sombra", "formula_shadow", "NOT published AND formula_used = formula"),
}

# Los trabajos sin fila en SOURCES, y por que. De ellos se vigila solo cuando
# terminaron bien por ultima vez. Un trabajo nuevo tiene que entrar en un sitio o
# en el otro (`tests/test_fuentes_calladas.py`): es lo que le falto al polvo.
JOBS_WITHOUT_SOURCE = {
    **dict.fromkeys(("sensores", "tess", "tess_vivo", "allsky"),
                    "sus lecturas las juzga el bloque `sensores`"),
    **dict.fromkeys(("nubes", "ahora", "camara"), "publican en el repo de datos, no en el archivo"),
    **dict.fromkeys(("verificacion", "suelo", "nota", "techo_curva", "nube_curva", "modelo_d1",
                     "formulas_ajuste", "formula_examen", "seeing_terciles",
                     "credenciales"), "calculan, no recogen"),
    **dict.fromkeys(("salud", "archivo"), "son los que lo cuentan: si no corren, no hay bloque"),
}

# Que trabajos mueren con cada clave de `scheduler.CREDENTIAL_DEADLINES`.
CREDENTIAL_JOBS = {"AEMET_API_KEY": ("aemet", "aemet_horario")}


def _worst(*levels: str) -> str:
    return max(levels, key=LEVELS.index) if levels else "ok"


def _r(x, d=3):
    """`x` redondeado, o None si no es un numero finito (np.float32 incluido)."""
    numero = finito(x)
    return None if numero is None else round(numero, d)


# --- la nota movil -----------------------------------------------------------------

def score_block(scores: dict, today: dt.date, prefix: str = "d0") -> dict:
    """Nota de las ultimas SCORE_WINDOW noches frente a la climatologia."""
    from .skill import NightBootstrap, brier
    last = today - dt.timedelta(days=1)
    first = last - dt.timedelta(days=SCORE_WINDOW - 1)
    window = [r for n, r in scores.items() if first <= n <= last and r.get(f"{prefix}_outcome")]
    before = [r for n, r in scores.items() if n < first and r.get(f"{prefix}_outcome")]
    out = {"desde": first.isoformat(), "hasta": last.isoformat(), "noches": len(window)}
    counts = {k: sum(1 for r in window if r[f"{prefix}_outcome"] == k)
              for k in ("acierto", "falsa_alarma", "sorpresa", "cierre_bien")}
    out.update({"aciertos": counts["acierto"], "falsas_alarmas": counts["falsa_alarma"],
                "sorpresas": counts["sorpresa"], "cierres_bien": counts["cierre_bien"]})
    if not window:
        out.update({"nivel": "aviso", "motivo": "ninguna noche puntuable en la ventana"})
        return out
    o = np.array([1.0 if r["roof_opened"] else 0.0 for r in window])
    p = np.array([float(r[f"{prefix}_p_open"]) for r in window])
    said = np.array([1.0 if r[f"{prefix}_open"] else 0.0 for r in window])
    if len(before) >= CLIM_MIN_NIGHTS:
        clim = float(np.mean([1.0 if r["roof_opened"] else 0.0 for r in before]))
        source = f"noches anteriores a la ventana (n={len(before)})"
    else:
        clim = float(o.mean())
        source = f"la propia ventana (solo {len(before)} noches antes)"
    c = np.full(len(o), clim)
    b, bc = brier(p, o), brier(c, o)
    bss = 1.0 - b / bc if bc > 0 else float("nan")
    boot = NightBootstrap(np.arange(len(o)), 1000, 20261026)
    _, lo, hi = boot.interval(
        lambda i: (1.0 - brier(p[i], o[i]) / brier(c[i], o[i])) if brier(c[i], o[i]) > 0
        else float("nan"), 5, 95)
    accuracy = float(np.mean(said == o))
    accuracy_clim = float(np.mean((1.0 if clim >= 0.5 else 0.0) == o))
    out.update({"acierto": _r(accuracy), "acierto_climatologia": _r(accuracy_clim),
                "brier": _r(b), "brier_climatologia": _r(bc), "bss": _r(bss),
                "bss_ic90": [_r(lo), _r(hi)], "climatologia_p": _r(clim),
                "climatologia_fuente": source,
                "p_media": _r(float(p.mean())), "abrio_frac": _r(float(o.mean()))})
    if len(window) < SCORE_MIN_NIGHTS:
        out["nivel"], out["motivo"] = "aviso", (f"solo {len(window)} noches puntuables "
                                                f"(minimo {SCORE_MIN_NIGHTS})")
    elif b > bc:
        out["nivel"], out["motivo"] = "rojo", (f"Brier {b:.3f} peor que la climatologia "
                                               f"{bc:.3f} en {len(window)} noches")
    elif any(finito(x) is None for x in (b, bc, bss, accuracy, accuracy_clim)):
        # Con NaN cada comparacion de abajo es False y caia en "ok" con un
        # "BSS nan" de motivo (G4b). Indefinido NO es bueno: es aviso.
        out["nivel"], out["motivo"] = "aviso", (
            "la nota no se puede calcular: Brier o BSS indefinido "
            "(datos no finitos o climatologia sin varianza)")
    elif bss < BSS_WARN or accuracy < accuracy_clim:
        out["nivel"], out["motivo"] = "aviso", (
            f"no bate a la climatologia con claridad (BSS {bss:+.2f}, acierto "
            f"{accuracy:.2f} contra {accuracy_clim:.2f})")
    else:
        out["nivel"], out["motivo"] = "ok", (f"BSS {bss:+.2f} y acierto {accuracy:.2f} "
                                             f"contra {accuracy_clim:.2f}")
    return out


# --- los sensores ------------------------------------------------------------------

def _recent_globs(root: Path, now: dt.datetime, dataset: str = "measurements") -> list[str]:
    """Las particiones de este mes y del anterior. Un fichero se particiona por su
    PRIMERA fila, asi que un relleno de dias atras puede caer en el mes anterior;
    mas atras no llega ninguno de los trabajos que corren a diario."""
    out = []
    for t in (_previous_month(now), now):
        d = Path(root) / dataset / "site=nerpio" / f"year={t:%Y}" / f"month={t:%m}"
        if d.is_dir() and any(d.glob("*.parquet")):
            out.append((d / "*.parquet").as_posix())
    return out


def _previous_month(now: dt.datetime) -> dt.datetime:
    return (now.replace(day=1) - dt.timedelta(days=1)).replace(day=1, hour=0, minute=0,
                                                               second=0, microsecond=0)


def _sensor_days(now: dt.datetime) -> list[dt.date]:
    return [now.date() - dt.timedelta(days=i) for i in range(SENSOR_DAYS, 0, -1)]


def _recent_files(root: Path, now: dt.datetime, dataset: str) -> str:
    """Los ficheros ESCRITOS en los ultimos SENSOR_DAYS + 2 dias, como lista SQL.

    El nombre empieza por la hora de escritura (`archive.write_canonical`), y lo
    medido esta semana no se pudo escribir antes. Son ~730 de los ~4.000 que hay
    en dos meses de `measurements`: abrirlos todos era casi todo el coste. Los que
    no llevan hora (WeatherNext por mes cerrado) entran siempre.

    De AEMET diario se mira en todas las particiones (son ~100 ficheros): al
    renovar la clave, un hueco de meses entra en UN fichero en la del primer dia.
    """
    since = f"{now - dt.timedelta(days=SENSOR_DAYS + 2):%Y%m%dT%H%M%SZ}"
    folders = ([Path(g).parent for g in _recent_globs(root, now, dataset)]
               if dataset != "daily_observations" else (Path(root) / dataset).glob("site=nerpio/*/*"))
    found = (f for folder in folders for f in folder.glob("*.parquet"))
    files = [f for f in found if not re.match(r"\d{8}T\d{6}Z", f.name) or f.name[:16] >= since]
    return _sql_list(f.as_posix() for f in files)


def _sql_list(paths) -> str:
    """`['a', 'b']`, o cadena vacia si no hay ninguno."""
    quoted = ", ".join(f"'{p}'" for p in paths)
    return f"[{quoted}]" if quoted else ""


def measurement_scan(root: Path, now: dt.datetime) -> dict[str, list]:
    """`{sensor o fuente: [(dia, lecturas, ultima)]}` de los ultimos SENSOR_DAYS
    dias, en UNA lectura del disco."""
    import duckdb
    labels = {**{name: spec["sql"] for name, spec in SENSORS.items()},
              **{name: spec.sql for name, spec in SOURCES.items()
                 if spec.dataset == "measurements"}}
    out: dict[str, list] = {name: [] for name in labels}
    files = _recent_files(root, now, "measurements")
    if not files:
        return out
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    label = "CASE " + " ".join(f"WHEN {sql} THEN '{name}'" for name, sql in labels.items()) + " END"
    # UNA lectura para todos (eran cinco y costaban 2,1 s de los 2,5 del bloque).
    # Por instrumento y sin repetidos -- el raspador archiva la misma lectura
    # varias veces --; de un grupo con dos instrumentos, el que mas lee.
    rows = con.execute(f"""
        SELECT label, instrument_id, CAST(t_utc AS DATE), count(DISTINCT t_utc), max(t_utc)
        FROM (SELECT {label} AS label, instrument_id, t_utc
              FROM read_parquet({files}, union_by_name=true)
              WHERE t_utc >= ? AND t_utc <= ?)
        WHERE label IS NOT NULL
        GROUP BY 1, 2, 3
    """, [dt.datetime.combine(_sensor_days(now)[0], dt.time(), UTC), now]).fetchall()
    for name, _, day, n, t in rows:
        out[name].append((day, int(n), NT.aware(t)))
    return out


def sensor_block(root: Path, now: dt.datetime, scan: dict[str, list] | None = None) -> dict:
    scan = measurement_scan(root, now) if scan is None else scan
    days = _sensor_days(now)
    out = {}
    for name, spec in SENSORS.items():
        counts, last = {}, None
        for day, n, t in scan[name]:
            counts[day] = max(counts.get(day, 0), n)
            last = t if last is None or t > last else last
        yesterday = counts.get(days[-1], 0)
        fraction = yesterday / spec["esperadas_dia"]
        age = (now - last).total_seconds() / 3600.0 if last else None
        cadence = ("rojo" if fraction < CADENCE_RED else
                   "aviso" if fraction < CADENCE_WARN else "ok")
        fresh = ("rojo" if age is None or age > spec["edad_rojo_h"] else
                 "aviso" if age > spec["edad_aviso_h"] else "ok")
        level = _worst(cadence, fresh)
        reasons = []
        if cadence != "ok":
            reasons.append(f"{yesterday} lecturas el {days[-1]:%d-%m} de {spec['esperadas_dia']} "
                           f"esperadas ({fraction:.0%})")
        if fresh != "ok":
            # La HORA de la lectura y no su edad: el motivo se publica, y una edad
            # cambia en cada pasada. Con el CloudWatcher sin veredictos del 18 al
            # 22-12-2026 (estaba nublado y los perdiamos nosotros, no caido),
            # `marcador.json` hacia ~37 commits al dia por ese numero.
            reasons.append("sin lecturas" if age is None else
                           f"ultima lectura el {last:%d-%m %H:%M} UTC "
                           f"(aviso a las {spec['edad_aviso_h']:g} h)")
        out[name] = {"nivel": level, "motivo": "; ".join(reasons) or "al dia",
                     "ultima_utc": last.isoformat(timespec="seconds") if last else None,
                     "edad_h": _r(age, 1), "lecturas_ayer": yesterday,
                     "esperadas_dia": spec["esperadas_dia"], "fraccion": _r(fraction, 2),
                     "ultimos_dias": {d.isoformat(): counts.get(d, 0) for d in days}}
    return out


def allsky_cut_block(root: Path, now: dt.datetime) -> dict:
    """¿Se queda la allsky sin estrellas antes de que acabe la noche astronomica?"""
    import duckdb
    globs = _recent_globs(root, now)
    nights = [now.date() - dt.timedelta(days=i) for i in range(ALLSKY_NIGHTS, 0, -1)]
    frames = NT.night_frames(nights)
    by_hour: dict[dt.datetime, float] = {}
    undated: set[dt.datetime] = set()
    if globs:
        files = "[" + ", ".join(f"'{g}'" for g in globs) + "]"
        con = duckdb.connect()
        con.execute("SET TimeZone = 'UTC'")
        rows = con.execute(f"""
            SELECT date_trunc('hour', t_utc), dated, median(star_count), count(*)
            FROM (SELECT DISTINCT t_utc, star_count, {NT.ALLSKY_DATED} AS dated
                  FROM read_parquet({files}, union_by_name=true)
                  WHERE instrument_type = 'ALLSKY' AND star_count IS NOT NULL AND t_utc >= ?)
            GROUP BY 1, 2
        """, [frames[nights[0]]["sunset"]]).fetchall()
        by_hour = {NT.hour_key(h): float(m) for h, dated, m, n in rows if dated and n >= 20}
        undated = {NT.hour_key(h) for h, dated, _, _ in rows if not dated}
    cuts, looked, skipped = [], 0, 0
    for n in nights:
        f = frames[n]
        if not f["dusk"] or not f["dawn"]:
            continue
        hours = [h for h in NT.night_hours(f)
                 if f["dusk"] <= NT.aware(h) + dt.timedelta(minutes=30) <= f["dawn"]]
        seen = [(h, by_hour[h]) for h in hours if h in by_hour]
        if len(seen) < 4:
            skipped += any(h in undated for h in hours)
            continue
        looked += 1
        # La hora desde la que todo cae por debajo del 5 % de lo de antes, hasta
        # el final de lo medido; "lo de antes" se recalcula para cada candidata.
        start = None
        for i in range(len(seen) - 1, 0, -1):
            earlier = float(np.median([s for _, s in seen[:i]]))
            if earlier < NT.ALLSKY_CLEAR_STARS:
                break
            if all(s <= ALLSKY_CUT_FRACTION * earlier for _, s in seen[i:]):
                start = seen[i][0]
            else:
                break
        if start is not None:
            cuts.append(start)
    level = "aviso" if len(cuts) >= ALLSKY_CUT_WARN else "ok"
    local = [NT.aware(c).astimezone(LOCAL).hour for c in cuts]
    hour = max(set(local), key=local.count) if local else None
    if cuts:
        motivo = (f"{len(cuts)} de {looked} noches sin estrellas desde las {hour:02d} locales "
                  f"hasta el alba: " + ("la camara puede estar apagandose" if level == "aviso"
                                        else "lo normal si entro nube"))
    else:
        motivo = "sin cortes de madrugada"
    if skipped:
        motivo = (f"{motivo}; " if looked else "") + (
            f"{skipped} noches sin mirar: su allsky sigue guardada con la hora corrida")
    return {"nivel": level, "noches_miradas": looked, "noches_con_corte": len(cuts),
            "noches_con_corte_temprano": len(cuts), "hora_corte_local": hour,
            "motivo": motivo}


# --- las fuentes calladas y las claves --------------------------------------------------

def _newest(files: str, names: list[str], column: str, now: dt.datetime) -> dict:
    """`{fuente: su dato mas nuevo en esos ficheros, o None}`."""
    import duckdb
    if not names or not files:
        return dict.fromkeys(names)
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    columns = ", ".join(f"max({column}) FILTER (WHERE {SOURCES[n].sql})" for n in names)
    row = con.execute(f"SELECT {columns} FROM read_parquet({files}, union_by_name=true) "
                      f"WHERE {column} <= ?", [now]).fetchone()
    return {n: NT.aware(t) if t else None for n, t in zip(names, row)}


def newest_data(root: Path, now: dt.datetime, scan: dict[str, list] | None = None,
                known: dict[str, dt.datetime] | None = None) -> dict[str, dt.datetime | None]:
    """El dato mas nuevo de cada fuente, o None si no hay ninguno en dos meses.

    Se mira en lo escrito esta semana. La que no aparece ahi ya esta callada:
    desde cuando, lo dice el bloque de la pasada anterior (`known`) y, la primera
    vez, los dos meses enteros. Asi el coste se paga una vez y la fecha no se
    pierde cuando el ultimo dato sale de los dos meses.
    """
    scan = measurement_scan(root, now) if scan is None else scan
    newest: dict[str, dt.datetime | None] = {}
    for dataset, column in NEWEST_COLUMN.items():
        names = [name for name, spec in SOURCES.items() if spec.dataset == dataset]
        if dataset == "measurements":
            found = {n: max((t for _, _, t in scan[n]), default=None) for n in names}
        else:
            found = _newest(_recent_files(root, now, dataset), names, column, now)
        found.update({n: known[n] for n in names if found[n] is None and n in (known or {})})
        lost = [n for n in names if found[n] is None]
        found.update(_newest(_sql_list(_recent_globs(root, now, dataset)), lost, column, now))
        newest.update(found)
    return newest


def _previous_silent(previous: dict | None) -> dict[str, dict]:
    return ((previous or {}).get("fuentes") or {}).get("calladas") or {}


def _known_silent(previous: dict | None) -> dict[str, dt.datetime]:
    """Desde cuando callaba cada fuente segun el bloque anterior. Las entradas de
    trabajo no valen: su fecha es la de la ultima pasada buena, no la de un dato."""
    return {name: dt.datetime.fromisoformat(entry["ultima_utc"])
            for name, entry in _previous_silent(previous).items()
            if name in SOURCES and entry.get("de") == "fuente" and entry.get("ultima_utc")}


def _known_errors(previous: dict | None, last_ok: dict | None) -> dict[str, str]:
    """Con que fallaba cada trabajo callado, si en esta pasada no ha terminado bien.

    `nota` no se intenta de 00 a 10 UTC: sin esto su error se borraria del motivo
    cada madrugada y volveria cada manana, con un commit cada vez.
    """
    return {entry["trabajo"]: entry["error"] for entry in _previous_silent(previous).values()
            if entry.get("error") and entry["trabajo"] not in (last_ok or {})}


def _silence_level(age: dt.timedelta | None, period: dt.timedelta, vital: bool) -> str:
    """`age` None: nada en todo lo que se ha mirado."""
    if age is not None and age <= SILENT_PERIODS * period:
        return "ok"
    return "rojo" if vital and (age is None or age > RED_PERIODS * period) else "aviso"


def source_block(now: dt.datetime, newest: dict[str, dt.datetime | None],
                 done: dict[str, dt.datetime], errors: dict[str, str] | None = None) -> dict:
    """Que fuentes llevan mas de tres periodos sin dato nuevo, y que trabajos sin
    terminar bien.

    Son dos preguntas porque ninguna basta: la clave de AEMET caduco y el trabajo
    siguio diciendo «ok» con cero filas; `nubes` no deja nada en el archivo que
    mirar. Un trabajo solo sale aparte si ninguna de sus fuentes sale ya.
    """
    from .scheduler import JOBS
    errors = errors or {}
    silent: dict[str, dict] = {}

    def judge(kind, name, job, last, reference, since, never):
        period = max(JOBS[job].periodo, PASS_GAP)
        level = _silence_level(reference - last if last else None, period, job in VITAL_JOBS)
        if level == "ok":
            return
        reason = f"{since} el {last:%d-%m-%Y %H:%M} UTC" if last else never
        reason += f" (toca cada {JOBS[job].periodo.total_seconds() / 3600:.3g} h)"
        if job in errors:
            # Solo el NOMBRE del tipo (G6): este JSON es publico.
            reason += f"; el trabajo falla: {errors[job]}"
        silent[name] = {"nivel": level, "motivo": reason, "de": kind, "trabajo": job,
                        "error": errors.get(job),
                        "ultima_utc": last.isoformat(timespec="seconds") if last else None}

    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    in_runner = os.getenv("GITHUB_ACTIONS") == "true"
    for name, spec in SOURCES.items():
        away = spec.monthly and not in_runner
        if away and now - month_start < dt.timedelta(days=1):
            continue                    # el mes que acaba de cerrar aun no ha viajado
        judge("fuente", name, spec.job, newest.get(name), month_start if away else now,
              "sin dato nuevo desde",
              f"ningun dato archivado, mirando desde el {_previous_month(now):%d-%m-%Y}")
    explained = {entry["trabajo"] for entry in silent.values()}
    looked = 0
    for job, spec in JOBS.items() if done or errors else ():
        if job in explained or job in ("salud", "archivo"):
            continue
        if job not in done and now.hour < (spec.desde_hora_utc or 0):
            continue                    # recien anadido: todavia no le ha tocado
        looked += 1
        judge("trabajo", job, job, done.get(job), now,
              "no termina bien desde", "no ha terminado bien nunca")
    return {"nivel": _worst(*(entry["nivel"] for entry in silent.values())),
            "motivo": (f"{len(silent)} sin novedad: {', '.join(silent)}" if silent else
                       "todas traen dato nuevo a su ritmo"),
            "fuentes_miradas": len(SOURCES), "trabajos_mirados": looked, "calladas": silent}


def credential_block(now: dt.datetime, newest: dict[str, dt.datetime | None]) -> dict:
    """Las claves que caducan, con la fecha de `scheduler.CREDENTIAL_DEADLINES`.

    La fecha se escribe a mano al renovar, asi que puede quedarse vieja: si la
    fuente sigue trayendo datos de despues, la clave vale y lo que falta es la
    fecha. Es aviso y no rojo, y no se calla: sin ella nadie avisara de la proxima.
    """
    from .scheduler import CREDENTIAL_DEADLINES, WARN_DAYS_BEFORE
    keys = {}
    for name, expiry in CREDENTIAL_DEADLINES.items():
        left = (expiry - now.date()).days
        used = max((t for source, t in newest.items()
                    if t and SOURCES[source].job in CREDENTIAL_JOBS.get(name, ())), default=None)
        if left < 0 and used and used.date() > expiry:
            level, reason = "aviso", (f"caducaba el {expiry:%d-%m-%Y} y sigue trayendo datos: "
                                      "falta poner su fecha nueva en el codigo")
        elif left < 0:
            level, reason = "rojo", f"caduco el {expiry:%d-%m-%Y}: hay que renovarla"
        elif left <= WARN_DAYS_BEFORE:
            level, reason = "aviso", f"caduca el {expiry:%d-%m-%Y} (quedan {left} dias)"
        else:
            level, reason = "ok", f"vale hasta el {expiry:%d-%m-%Y}"
        keys[name] = {"nivel": level, "motivo": reason, "caduca": expiry.isoformat()}
    return {"nivel": _worst(*(k["nivel"] for k in keys.values())),
            "motivo": "; ".join(f"{name} {k['motivo']}" for name, k in keys.items()
                                if k["nivel"] != "ok") or "ninguna clave cerca de caducar",
            "claves": keys}


def annotations(block: dict) -> list[str]:
    """Las fuentes calladas y las claves, como anotaciones de GitHub Actions.

    El log de una pasada en verde no lo abre nadie; las anotaciones salen en la
    portada del run.
    """
    out = []
    for part in ("credenciales", "fuentes"):
        level = block.get(part, {}).get("nivel", "ok")
        if level != "ok":
            out.append(f"::{'error' if level == 'rojo' else 'warning'}::"
                       f"[salud] {part}: {block[part]['motivo']}")
    return out


# --- la decision de la curva ----------------------------------------------------------

def decision_block(root: Path, now: dt.datetime) -> dict:
    from .curvecontest import last_decision
    d = last_decision(root, "techo")
    if d is None:
        return {"nivel": "aviso", "motivo": "aun no hay ninguna decision registrada"}
    when = NT.aware(d["decided_utc"])
    days = (now - when).total_seconds() / 86400.0
    level = ("rojo" if days > DECISION_RED_DAYS else
             "aviso" if days > DECISION_WARN_DAYS else "ok")
    return {"nivel": level,
            "motivo": d["reason"] if level == "ok" else f"la ultima decision es de hace {days:.1f} dias",
            "fecha_utc": when.isoformat(timespec="seconds"), "decision": d["decision"],
            "razon": d["reason"], "k_noches": d["k_nights"], "margen": _r(d["margin"]),
            "noches_examinadas": d["n_nights"], "brier_vigente": _r(d["champion_brier"]),
            "brier_aspirante": _r(d["challenger_brier"]), "dif_brier": _r(d["d_brier"]),
            "dif_brier_ic90": [_r(d["d_brier_lo"]), _r(d["d_brier_hi"])],
            "auc_vigente": _r(d["champion_auc"]), "auc_aspirante": _r(d["challenger_auc"]),
            "curva_vigente_ajustada": (d["challenger_fitted_at"]
                                       if d["decision"] in ("sustituye", "arranque_en_frio")
                                       else d["champion_fitted_at"])}


# --- todo junto ----------------------------------------------------------------------

def compute(root: Path | None = None, now: dt.datetime | None = None, *,
            last_ok: dict[str, dt.datetime] | None = None,
            last_error: dict[str, str] | None = None) -> dict:
    """El bloque `salud`. Cada parte se calcula aparte: una que falla sale en
    `aviso` con su error y no tumba a las demas.

    `last_ok` y `last_error` son lo que ha pasado en ESTA pasada
    (`scheduler.LAST_OK`, `LAST_ERROR`); lo de las anteriores sale del estado.
    """
    from .colector import leer_estado
    from .nightscore import latest_scores
    from .queries import DATA_ROOT
    root = Path(root or DATA_ROOT)
    now = (now or dt.datetime.now(UTC)).replace(microsecond=0)
    block: dict = {"version": VERSION, "calculado_utc": now.isoformat(timespec="seconds")}

    def guard(name, fn):
        try:
            return fn()
        except Exception as error:          # noqa: BLE001 -- la salud no tumba la pasada
            # G6 (02-12-2026): `marcador.json` es publico. Al JSON, solo el
            # NOMBRE del tipo; el texto de la excepcion (rutas, URLs con claves,
            # cuerpos de respuesta) va al log.
            logger.warning("salud: no se pudo calcular %s -- %s: %s",
                           name, type(error).__name__, error)
            return {"nivel": "aviso", "motivo": f"no se pudo calcular: {type(error).__name__}"}

    def nota():
        scores = latest_scores(root)
        d0, dm1 = score_block(scores, now.date(), "d0"), score_block(scores, now.date(), "dm1")
        return {"nivel": d0["nivel"], "motivo": d0["motivo"], "ventana_noches": SCORE_WINDOW,
                "d0": d0, "dm1": dm1}

    block["nota"] = guard("nota", nota)
    previous = _previous(root)
    scan: dict[str, list] = {}
    newest: dict[str, dt.datetime | None] = {}

    def sensores():
        scan.update(measurement_scan(root, now))
        return sensor_block(root, now, scan)

    def fuentes():
        done = leer_estado(root)
        for job, when in (last_ok or {}).items():
            done[job] = max(when, done.get(job, when))
        newest.update(newest_data(root, now, scan or None, _known_silent(previous)))
        return source_block(now, newest, done,
                            {**_known_errors(previous, last_ok), **(last_error or {})})

    block["sensores"] = guard("sensores", sensores)
    block["fuentes"] = guard("fuentes", fuentes)
    block["credenciales"] = guard("credenciales", lambda: credential_block(now, newest))
    # El corte de la allsky mira noches cerradas: cambia una vez al dia. Se
    # reutiliza el de la ultima pasada si es de hoy (1,0 s de los 1,6 del bloque,
    # en cada una de las ~48 pasadas diarias).
    cut = (previous or {}).get("allsky_corte")
    if (cut and "noches_miradas" in cut
            and str(previous.get("calculado_utc", ""))[:10] == now.date().isoformat()):
        block["allsky_corte"] = cut
    else:
        block["allsky_corte"] = guard("allsky", lambda: allsky_cut_block(root, now))
    block["curva_techo"] = guard("curva", lambda: decision_block(root, now))

    def formulas():
        # Informativo (23-12-2026): las dos formulas del techo contra lo que paso. No
        # lleva `nivel`: que la sombra se pare lo dice `fuentes`, como de las demas.
        from .formulashadow import summary
        return summary(latest_scores(root))

    def examen():
        from .curvecontest import decisions
        from .formulacontest import health_block
        return health_block(decisions(root), now)

    block["formulas"] = guard("formulas", formulas)
    block["formulas"]["examen"] = guard("examen", examen)
    sensors = block["sensores"]
    sensor_levels = ([s["nivel"] for s in sensors.values()] if "nivel" not in sensors
                     else [sensors["nivel"]])
    block["nivel"] = _worst(block["nota"]["nivel"], *sensor_levels,
                            block["fuentes"]["nivel"], block["credenciales"]["nivel"],
                            block["allsky_corte"]["nivel"], block["curva_techo"]["nivel"])
    # El del EXAMEN entra: que la formula publicada pierda contra otra es cosa de Nino.
    # Y `formulas` solo trae `nivel` si no se pudo calcular (`guard`): eso tampoco se calla.
    block["nivel"] = _worst(block["nivel"], block["formulas"].get("nivel", "ok"),
                            block["formulas"]["examen"]["nivel"])
    return block


def _previous(root: Path) -> dict | None:
    """El bloque de la pasada anterior: `salud.json` si sigue en el disco, o el
    que viajo dentro de `estado_colector.json` (en el runner, el unico que
    sobrevive de una pasada a otra)."""
    block = read(root)
    if block is not None:
        return block
    try:
        return json.loads((Path(root) / "estado_colector.json").read_text(
            encoding="utf-8")).get("salud")
    except (ValueError, OSError):
        return None


def last_nights(root: Path, today: dt.date, n: int = SCORE_WINDOW) -> list[dict]:
    """Las ultimas noches puntuadas en forma compacta, para la web."""
    from .nightscore import latest_scores
    out = []
    for night, r in latest_scores(root).items():
        if night < today - dt.timedelta(days=n) or night >= today:
            continue
        out.append({
            "noche": night.isoformat(), "techo_abrio": r["roof_opened"],
            "techo_horas": _r(r["roof_hours"], 1), "techo_fuente": r["roof_source"],
            "techo_horas_oscuras": _r(r["roof_dark_hours"], 1),
            "d0": {"p_abrir": _r(r["d0_p_open"]), "abierto": r["d0_open"],
                   "resultado": r["d0_outcome"], "brier": _r(r["d0_brier"]),
                   "error_horas": _r(r["d0_hours_error"], 1)},
            "dm1": {"p_abrir": _r(r["dm1_p_open"]), "abierto": r["dm1_open"],
                    "resultado": r["dm1_outcome"], "brier": _r(r["dm1_brier"])},
            "despejado": {"fotometro": _r(r["phot_clear_frac"], 2),
                          "cloudwatcher": _r(r["cw_clear_frac"], 2),
                          "allsky": _r(r["sky_clear_frac"], 2),
                          "consenso": _r(r["consensus_clear_frac"], 2)},
            "voto": r["vote"]})
    return out


def write(block: dict, root: Path | None = None) -> Path:
    from .queries import DATA_ROOT
    path = Path(root or DATA_ROOT) / FILENAME
    path.write_text(volcar(block, indent=1)[1], encoding="utf-8")
    return path


def read(root: Path | None = None) -> dict | None:
    from .queries import DATA_ROOT
    path = Path(root or DATA_ROOT) / FILENAME
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None


def marcador(block: dict, root: Path | None = None, now: dt.datetime | None = None) -> dict:
    """Lo que se publica en `marcador.json`: la salud y las ultimas noches."""
    from .queries import DATA_ROOT
    now = now or dt.datetime.fromisoformat(block["calculado_utc"])
    return {"generado_utc": block["calculado_utc"], "formato": "docs/aprendizaje_continuo.md",
            "salud": block, "ultimas_noches": last_nights(Path(root or DATA_ROOT), now.date())}


# Lo que cambia en cada pasada sin que cambie nada que importe: la hora y la edad
# de las lecturas. Comparar con esto dentro haria del historial un latido.
_VOLATILE = {"generado_utc", "calculado_utc", "edad_h", "ultima_utc"}


def significant(payload) -> str:
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in _VOLATILE}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    return json.dumps(strip(payload), sort_keys=True, ensure_ascii=False)
