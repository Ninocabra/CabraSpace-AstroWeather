# -*- coding: utf-8 -*-
"""La noche en curso: la prevision publicada, corregida con lo que ya se ve.

POR QUE EXISTE (23-12-2026). `noche.json` se rehace cada 6 h y los sensores
llegan cada 30 min. Si a las 23 h el techo lleva dos horas cerrado, la web
seguia diciendo lo que creia por la tarde. Esto no hace otra prevision: coge la
probabilidad horaria YA PUBLICADA, venga de la formula que venga, y la mueve
hacia lo que dice el techo ahora mismo. Cuanto mas lejos la hora, menos.

LA FORMULA, en una linea: una media ponderada (en logit) entre "lo que dice el
techo" y "lo que dice la prevision", con un peso que se apaga con las horas.

    peso          w = exp(-h / memoria(estado))   h = de la lectura a esa hora
    corregida     logit(q) = (1 - w) * logit(p) + w * nivel(estado)

`nivel` y `memoria` son dos numeros con el techo abierto y otros dos con el techo
cerrado: un techo abierto suele seguir abierto mas tiempo del que uno cerrado sigue
cerrado. Con h -> infinito, q -> p: la prevision manda. La media y no una suma
("logit(p) + empujon") porque con el techo cerrado y un 80 % previsto el fallo es
de la prevision, y sumarle un empujon la deja a medio corregir. Los cuatro numeros
y su procedencia estan en `PARAMS`; la forma se fijo mirando solo noches
anteriores al 27-10-2026 (docs/noche_en_curso_2026-12.md).

CUANDO NO SE TOCA NADA (se devuelve la publicada tal cual, y se dice el motivo):

* `aun_no_abren`: techo cerrado antes de ocaso + 30 min. El observatorio no
  espera a la noche astronomica: abre alrededor del OCASO (62 aperturas entre
  agosto y diciembre: mediana, 5 min despues; 44 antes de los 30 min). Hasta
  entonces un techo cerrado no dice nada del tiempo.
* `lectura_vieja` / `sin_lectura`: mas de 90 min sin leer, o nada que leer.
* `lectura_contradictoria`: techo cerrado con el observatorio ya en "Safe" (puede
  estar a punto de abrir) o abierto con "Unsafe" (a punto de cerrar), o solo
  algunos techos abiertos. Pasada la primera hora tras el ocaso, un techo cerrado
  estaba abierto una hora despues el 51 % de las veces con "Safe" y el 8 % con
  "Unsafe". (Todo esto: `tools/noche_en_curso.py --aperturas`.)
* `sin_seguridad`: hay techo pero no vino el "Safe/Unsafe", o es de otro momento.
  Sin el no se puede saber si la lectura se contradice, y suponer que no seria un
  valor de repuesto.
* `sin_prevision` / `prevision_incompleta`: nadie ha publicado esta noche, o a lo
  publicado le falta alguna hora de las que quedan (o el dato de su puerta). El
  bloque sale igual, para decirlo, con los totales a `null`: sumar las horas que
  hay daria una noche mas corta sin avisar.

NADA DE REPUESTOS CALLADOS: lo que falta sale en `motivo` y no se corrige.

TRES GARANTIAS que no dependen del ajuste:

* Una hora que cierra una puerta de seguridad (`seguro_para_abrir` = False) no
  sube nunca, aunque el techo este abierto ahora: la lluvia prevista sigue
  cerrando.
* Un techo cerrado nunca sube una hora y uno abierto nunca la baja.
* Solo hay bloque desde el ocaso hasta que se acaba la ultima casilla de noche
  astronomica; fuera, `tonight_block` devuelve None. Que casillas son de noche lo
  decide la regla del producto (su punto medio), asi que si el alba cae a y cuarto
  ese ultimo cuarto de hora ya no cuenta, ni aqui ni en `noche.json`.

QUE NOCHE. Desde las 00 UTC `noche.json` ya no lleva la noche que esta pasando
(`webexport.build` empieza por el dia de HOY): la pasada de las 02-03 UTC la
sustituye por la siguiente. Por eso se busca primero ahi y, si no esta, en la
ultima captura de `night_publications`, que `publicar` escribe en cada commit.

GRATIS. Ni previsiones ni consultas al archivo: el JSON que ya esta en disco, a lo
sumo unos pocos Parquet de 5 kB y la efemeride de una noche.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import re
from bisect import bisect_right
from dataclasses import asdict, dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from .numeros import finito
from .site import NERPIO, Site

logger = logging.getLogger("astroweather.nowcast")

UTC = dt.timezone.utc
LOCAL = ZoneInfo("Europe/Madrid")
BLOCK = "noche_en_curso"
VERSION = "nowcast/1"

# Desde cuando un techo cerrado dice algo, contado desde el OCASO (no desde la
# noche astronomica). Medido: ver `aun_no_abren` arriba.
CLOSED_COUNTS_AFTER = dt.timedelta(minutes=30)
# Tres pasadas perdidas. Mas alla, la lectura no se usa aunque su peso aun no
# fuera cero: el techo puede haber cambiado dos veces.
MAX_AGE = dt.timedelta(minutes=90)
# Una lectura "del futuro" es un reloj mal puesto; hasta aqui se tolera.
CLOCK_SLACK = dt.timedelta(minutes=5)
# El techo rescatado del archivo y el "Safe/Unsafe" de la pagina son de dos descargas.
# De los 64 paneles publicados hasta el 23-12-2026 en que la pagina contesto sin
# techos, 47 estan a 5 min o menos de la fila del archivo (la misma pasada) y 17
# entre 7 y 90 min (otra anterior): esos no se pueden cruzar.
SAME_READING = dt.timedelta(minutes=5)
# Para el logit: una p publicada de 0,000 o 1,000 es un redondeo, no certeza.
P_FLOOR = 0.005
# Los pasos que tienen los modelos. Cualquier otro (2 h) es una prevision con huecos.
FORECAST_STEPS_H = (1.0, 3.0, 6.0)
WINDOW_THRESHOLD = 0.5          # el mismo corte que el veredicto (`webexport.UMBRAL_ABRIR`)


@dataclass(frozen=True)
class Params:
    """Los cuatro numeros de la correccion y de donde salieron."""

    open_level: float            # logit hacia el que tira un techo abierto
    closed_level: float          # ...y uno cerrado
    open_memory_h: float         # horas en las que el peso de "abierto" cae a 1/e
    closed_memory_h: float       # ...y el de "cerrado"
    fitted_at: str = ""
    nights: int = 0
    pairs: int = 0
    last_night: str = ""


# CONSTANTES Y NO UN FICHERO DE ESTADO. Son cuatro numeros que se mueven despacio (el
# ajuste noche a noche esta en el informe), y un fichero suelto tendria que viajar
# por el archivo (`archivepush.LOOSE`, `colector.yml`) y podria pisarlo una maquina
# atrasada, para ganar nada. Se rehacen con
# `python -m astroweather.nowcast --fit --root <archivo>` (~35 s), y `fit()`
# queda lista para quien quiera meterla en un examen automatico.
#
# Estos salen de las 77 noches con lecturas que cuentan entre el 29-08 y el
# 16-12-2026 (del 17 al 22-12 una puerta cerro todas las horas: no ensenan nada).
# El examen NO se hizo con ellos, sino con los de cada noche anterior.
PARAMS = Params(open_level=3.90, closed_level=-3.37, open_memory_h=3.19, closed_memory_h=2.64,
                fitted_at="2026-12-23", nights=77, pairs=11988, last_night="2026-12-16")


# --- la correccion --------------------------------------------------------------

def _logit(p: float) -> float:
    p = min(max(p, P_FLOOR), 1.0 - P_FLOOR)
    return math.log(p / (1.0 - p))


def _sigmoid(z: float) -> float:
    return 1.0 / (1.0 + math.exp(-min(max(z, -40.0), 40.0)))


def corrected(p: float, lead_h: float, is_open: bool, params: Params = PARAMS) -> float:
    """La probabilidad de una hora a `lead_h` horas de la lectura del techo."""
    level, memory = ((params.open_level, params.open_memory_h) if is_open
                     else (params.closed_level, params.closed_memory_h))
    weight = math.exp(-max(0.0, lead_h) / memory)
    q = _sigmoid((1.0 - weight) * _logit(p) + weight * level)
    # La evidencia solo empuja hacia su lado. Sin esto, un techo cerrado SUBIRIA
    # una hora publicada al 1 % (el nivel "cerrado" es ~5 %, no 0).
    return max(p, q) if is_open else min(p, q)


# --- la lectura -----------------------------------------------------------------

@dataclass(frozen=True)
class Observation:
    """Lo ultimo que se sabe del techo, y de cuando es."""

    read_utc: dt.datetime | None
    state: str | None                       # 'abierto' | 'cerrado' | 'parcial' | None
    roofs_open: int | None = None
    roofs_total: int | None = None
    safe: bool | None = None                # el "Safe/Unsafe" del observatorio


def roof_state(roofs_open: int | None, roofs_total: int | None) -> str | None:
    """17 de 18 es "abierto" (hay un techo que falla a menudo); 1 de 18, no."""
    if roofs_open is None or not roofs_total:
        return None
    if roofs_open <= 0:
        return "cerrado"
    return "abierto" if roofs_open / roofs_total >= 0.5 else "parcial"


def _when(text) -> dt.datetime | None:
    if not text:
        return None
    try:
        t = dt.datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=UTC)).astimezone(UTC)


def observation_from_panel(panel: dict | None) -> Observation:
    """La lectura, del bloque `sensores` que ya lleva `ahora.json`: no se vuelve a
    raspar nada. Si la pagina vino sin techos, el panel trae el ultimo estado del
    archivo CON SU HORA, y se juzga con esa hora y con la misma regla que uno vivo:
    la cuenta decide si es "abierto" o "parcial", y el "Safe/Unsafe" solo vale si es
    de la misma lectura (`SAME_READING`)."""
    panel = panel or {}
    safety = panel.get("estado_seguridad")
    safe = {"Safe": True, "Unsafe": False}.get(safety)
    # Una pagina CONGELADA se descarga perfectamente: si la estacion y los
    # detectores de nubes estan parados, lo que diga del techo y de la seguridad
    # tampoco es de ahora. Se fecha por la estacion, que es lo ultimo que se movio;
    # si tampoco vino, nada dice de cuando es, y una lectura sin hora no cuenta.
    # (0 de 1.937 paneles nocturnos hasta el 23-12-2026: es un seguro.)
    page = _when(panel.get("leido_utc")
                 if panel.get("fresco") or panel.get("cielo_fresco") else panel.get("medido_utc"))
    count = _roof_count(panel, "techos_abiertos", "techos_total")
    if count:
        return Observation(page, roof_state(*count), *count, safe)
    if panel.get("techos_estado_archivo") is not None:
        read = _when((panel.get("del_archivo") or {}).get("techos"))
        if read is None or page is None or abs(page - read) > SAME_READING:
            safe = None
        count = _roof_count(panel, "techos_abiertos_archivo", "techos_total_archivo")
        if count:
            return Observation(read, roof_state(*count), *count, safe)
        if not panel["techos_estado_archivo"]:      # ninguno abierto: sobra la cuenta
            return Observation(read, "cerrado", None, None, safe)
        # "Alguno abierto", sin saber cuantos, puede ser 18 de 18 o 1 de 18.
    return Observation(None, None, None, None, safe)


def _roof_count(panel: dict, opened_key: str, total_key: str) -> tuple[int, int] | None:
    opened, total = finito(panel.get(opened_key)), finito(panel.get(total_key))
    return (int(opened), int(total)) if total and opened is not None else None


def evidence(obs: Observation, now: dt.datetime,
             sunset: dt.datetime) -> tuple[bool | None, str | None]:
    """(abierto si/no, None) si la lectura cuenta; (None, motivo) si no."""
    if obs.state is None:
        return None, "sin_lectura"
    if obs.read_utc is None:
        return None, "lectura_vieja"
    age = now - obs.read_utc
    if age > MAX_AGE or age < -CLOCK_SLACK:
        return None, "lectura_vieja"
    if obs.state == "cerrado" and obs.read_utc < sunset + CLOSED_COUNTS_AFTER:
        return None, "aun_no_abren"
    if obs.state == "parcial":
        return None, "lectura_contradictoria"
    if obs.safe is None:
        return None, "sin_seguridad"
    is_open = obs.state == "abierto"
    if obs.safe != is_open:
        return None, "lectura_contradictoria"
    return is_open, None


# --- las horas que quedan -------------------------------------------------------

def remaining_hours(hours: list[dict], now: dt.datetime, dusk: dt.datetime | None,
                    dawn: dt.datetime | None) -> list[dict]:
    """Las casillas de noche astronomica que no han terminado, con el trozo que
    les queda. Cuales son de noche lo decide la regla del producto
    (`ephem.dark_slot_weights`), para que la lista sea la misma que la de
    `noche.json`.

    `hours`: dicts con `t` (inicio, UTC), `p`, `safe` y `limits`.
    """
    from .ephem import dark_slot_weights
    hours = sorted((h for h in hours if h["p"] is not None), key=lambda h: h["t"])
    if not hours:
        return []
    gaps = [(b["t"] - a["t"]).total_seconds() / 3600 for a, b in zip(hours, hours[1:])]
    step_h = min((g for g in gaps if g > 0), default=1.0)
    step = dt.timedelta(hours=step_h)
    out = []
    for h, weight in zip(hours, dark_slot_weights([h["t"] for h in hours], step_h, dusk, dawn)):
        start = max(filter(None, (h["t"], now, dusk)))
        end = min(filter(None, (h["t"] + step, dawn)))
        if weight <= 0 or end <= start:
            continue
        out.append({**h, "start": start, "end": end, "slot_end": h["t"] + step,
                    "left_h": (end - start).total_seconds() / 3600, "step_h": step_h})
    return out


def night_slots_left(now: dt.datetime, dusk: dt.datetime, dawn: dt.datetime) -> list[dict]:
    """Las horas de noche que quedan segun la efemeride, haya o no prevision."""
    first = dusk.replace(minute=0, second=0, microsecond=0)
    count = int((dawn - first).total_seconds() // 3600) + 1
    return remaining_hours([{"t": first + dt.timedelta(hours=k), "p": 0.0, "safe": True,
                             "limits": None} for k in range(count)], now, dusk, dawn)


def forecast_gap(hours: list[dict], now: dt.datetime, dusk: dt.datetime,
                 dawn: dt.datetime) -> str | None:
    """Que le falta a lo publicado para lo que queda de noche; None si nada. Una
    hora sin el dato de su puerta tampoco vale: no se sabe si se puede subir.

    El paso sale de TODAS las horas publicadas, tambien las que vienen sin
    probabilidad: sacado de las que quedan, una de cada dos pareceria una prevision
    completa cada 2 h."""
    stamps = sorted({h["t"] for h in hours})
    step_h = min(((b - a).total_seconds() / 3600 for a, b in zip(stamps, stamps[1:])),
                 default=1.0)
    step = dt.timedelta(hours=step_h if step_h in FORECAST_STEPS_H else 1.0)
    slots = night_slots_left(now, dusk, dawn)

    def covered(by):
        return [any(h["t"] <= slot["t"] < h["t"] + step for h in by) for slot in slots]

    published = [h for h in hours if h["p"] is not None]
    if slots and not any(covered(published)):
        return "sin_prevision"
    if not all(covered([h for h in published if h["safe"] is not None])):
        return "prevision_incompleta"
    return None


def correct_hours(hours: list[dict], obs: Observation, now: dt.datetime, *,
                  sunset: dt.datetime, dusk: dt.datetime, dawn: dt.datetime,
                  params: Params = PARAMS) -> tuple[list[dict], bool | None, str | None]:
    """Las horas que quedan con su `q` (corregida), lo que dijo la lectura y, si no
    conto, por que. Es la funcion que usan la publicacion y el retroanalisis."""
    left = remaining_hours(hours, now, dusk, dawn)
    is_open, reason = evidence(obs, now, sunset)
    gap = forecast_gap(hours, now, dusk, dawn)
    if gap:
        is_open, reason = None, gap
    for h in left:
        if is_open is None:
            h["q"] = h["p"]
            continue
        middle = h["start"] + (h["end"] - h["start"]) / 2
        lead_h = (middle - obs.read_utc).total_seconds() / 3600
        q = corrected(h["p"], lead_h, is_open, params)
        # LA PUERTA SIGUE CERRANDO: que el techo este abierto ahora no quita la
        # lluvia prevista para dentro de tres horas.
        h["q"] = min(h["p"], q) if h["safe"] is False else q
    return left, is_open, reason


def longest_window(left: list[dict], key: str = "q") -> dict | None:
    """El tramo seguido mas largo de lo que queda con la hora al 50 % o mas, como
    `mejor_ventana` de `noche.json`; aqui vale tambien si solo queda una hora."""
    best, run = None, []
    for h in left + [None]:
        if h is not None and h[key] >= WINDOW_THRESHOLD and (
                not run or run[-1]["slot_end"] == h["t"]):
            run.append(h)
            continue
        if run and (best is None or sum(x["left_h"] for x in run)
                    > sum(x["left_h"] for x in best)):
            best = run
        run = [h] if h is not None and h[key] >= WINDOW_THRESHOLD else []
    if not best:
        return None
    hours = sum(h["left_h"] for h in best)
    return {"desde": best[0]["start"], "hasta": best[-1]["end"],
            "p_media": sum(h[key] * h["left_h"] for h in best) / hours}


# --- lo publicado para esta noche -------------------------------------------------

def _hour(t, p, safe, limits) -> dict | None:
    when = _when(t)
    return None if when is None else {"t": when, "p": finito(p), "safe": safe, "limits": limits}


def _from_night_json(path: Path, night: dt.date) -> tuple[dt.datetime | None, list[dict]] | None:
    """La noche `night` en un `noche.json`, buscada por FECHA y no por posicion."""
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    for entry in payload.get("noches") or []:
        if entry.get("noche") == night.isoformat():
            hours = [_hour(h.get("t_utc"), h.get("p_utilizable"), h.get("seguro_para_abrir"),
                           h.get("limita")) for h in entry.get("horas") or []]
            return _when(payload.get("generado_utc")), [h for h in hours if h]
    return None


def _hours_from_capture(text: str) -> list[dict]:
    hours = [_hour(h.get("t"), h.get("pu"), h.get("s"), h.get("l"))
             for h in json.loads(text or "[]")]
    return [h for h in hours if h]


def _from_captures(root: Path, night: dt.date, now: dt.datetime,
                   site: Site) -> tuple[dt.datetime, list[dict]] | None:
    """La ultima captura de `night_publications` que llevaba esta noche.

    Sin DuckDB y sin abrir el almacen entero: el nombre de cada fichero lleva la
    hora en que se escribio, asi que se leen solo los de las ultimas 36 horas
    (seis u ocho de 5 kB). La particion es la de la PRIMERA noche de la
    publicacion: hoy o ayer, y por eso se miran los dos meses.
    """
    import pyarrow.parquet as pq
    base = Path(root) / "night_publications" / f"site={site.site_id}"
    since = f"{now - dt.timedelta(hours=36):%Y%m%dT%H%M%SZ}"
    folders = {base / f"year={d:%Y}" / f"month={d:%m}"
               for d in (night, night - dt.timedelta(days=1))}
    best = None
    for path in (f for folder in folders if folder.is_dir() for f in folder.glob("*.parquet")):
        if path.name[:16] < since:
            continue
        # `ParquetFile` y no `read_table`: este ultimo ve `year=/month=` en la
        # ruta y anade columnas de particion que no se han pedido.
        rows = pq.ParquetFile(path).read(
            columns=["date", "published_utc", "hours_json"]).to_pylist()
        for row in rows:
            published = row["published_utc"]
            if row["date"] == night and published <= now and (best is None or published > best[0]):
                best = (published.astimezone(UTC), row["hours_json"])
    return None if best is None else (best[0], _hours_from_capture(best[1]))


def published_tonight(night: dt.date, now: dt.datetime, *, data_repo: Path | None,
                      root: Path | None = None, site: Site = NERPIO):
    """(cuando se publico, horas) de la ultima prevision que lleva esta noche, o
    None. Primero `noche.json`; despues de medianoche, casi siempre la captura."""
    if data_repo is not None:
        found = _from_night_json(Path(data_repo) / "noche.json", night)
        if found and found[1]:
            return found
    if root is None:
        from .queries import DATA_ROOT
        root = DATA_ROOT
    return _from_captures(Path(root), night, now, site)


# --- el texto ---------------------------------------------------------------------

_GATE = {"lluvia": ("lluvia", "rain"), "viento": ("viento", "wind"),
         "tormenta": ("tormenta", "a storm"), "equipo": ("un problema del equipo",
                                                         "an equipment problem")}


# Lo que le falta a la PREVISION. No llevan "vale la prevision" ni ventana.
_GAP = {
    "sin_prevision": ("No hay previsión publicada para lo que queda de noche.",
                      "No forecast has been published for the rest of the night."),
    "prevision_incompleta": ("A la previsión publicada le faltan datos de alguna de las horas "
                             "que quedan: sale tal cual, sin corregir.",
                             "The published forecast is missing data for some of the remaining "
                             "hours: shown as it is, uncorrected."),
}


def _clock(t: dt.datetime) -> str:
    """Hora de Nerpio: es la del reloj de quien lo lee, no UTC."""
    return t.astimezone(LOCAL).strftime("%H:%M")


def _percent(p: float) -> int:
    """Redondeo como el del navegador (`Math.round`), no el de Python (al par): el
    texto y la cifra que pinte la web tienen que decir lo mismo."""
    return math.floor(p * 100 + 0.5)


def _next_full_hour(left: list[dict], now: dt.datetime) -> dict:
    """La casilla de la que habla el texto: la siguiente entera, o la que quede."""
    return next((h for h in left if h["t"] >= now), left[-1])


def texts(left: list[dict], is_open: bool | None, reason: str | None, obs: Observation,
          now: dt.datetime, window: dict | None) -> tuple[str, str]:
    """Dos o tres frases, en espanol y en ingles, con la misma informacion."""
    if reason in _GAP:
        return _GAP[reason]
    at = _clock(obs.read_utc) if obs.read_utc else ""
    if is_open is None:
        doubt = {
            "sin_lectura": ("Sin lectura del techo", "No roof reading"),
            "lectura_vieja": ("Sin lectura reciente del techo", "No recent roof reading"),
            "aun_no_abren": (f"Techo cerrado a las {at}, pero aún no dice nada: suelen abrir "
                             "alrededor del ocaso",
                             f"Roof closed at {at}, but that says little yet: they usually "
                             "open around sunset"),
            "sin_seguridad": (f"Techo {obs.state} a las {at}, pero falta el dato de seguridad del "
                              "observatorio a esa hora",
                              f"Roof {'open' if obs.state == 'abierto' else 'closed'} at {at}, but "
                              "the observatory's safety status at that time is missing"),
            "lectura_contradictoria": (
                (f"Techo cerrado a las {at} con el observatorio ya en seguro: puede estar a "
                 "punto de abrir",
                 f"Roof closed at {at} while the observatory already reports safe: it may be "
                 "about to open") if obs.state == "cerrado" else
                (f"Techo abierto a las {at} con el observatorio en no seguro: puede estar a "
                 "punto de cerrar",
                 f"Roof open at {at} while the observatory reports unsafe: it may be about to "
                 "close") if obs.state == "abierto" else
                (f"Solo {obs.roofs_open} de {obs.roofs_total} techos abiertos a las {at}",
                 f"Only {obs.roofs_open} of {obs.roofs_total} roofs open at {at}")),
        }[reason]
        es, en = doubt[0] + ". Vale la previsión.", doubt[1] + ". The forecast stands."
    else:
        h = _next_full_hour(left, now)
        start, end = _clock(h["start"]), _clock(h["end"])
        changes = h["start"].astimezone(LOCAL).utcoffset() != h["end"].astimezone(LOCAL).utcoffset()
        # La noche en que se retrasa el reloj hay una hora que va "de 02:00 a 02:00".
        slot_es = f"{start} a {end}" + (" (cambio de hora)" if changes else "")
        slot_en = f"{start} to {end}" + (" (clock change)" if changes else "")
        es = f"Techo {'abierto' if is_open else 'cerrado'} a las {at}."
        en = f"Roof {'open' if is_open else 'closed'} at {at}."
        if h["safe"] is False:
            gate = _GATE.get(h["limits"], ("riesgo", "a hazard"))
            es += (f" {'Aun así, de' if is_open else 'De'} {slot_es} la previsión de {gate[0]} "
                   "da la hora por cerrada.")
            en += (f" {'Even so, from' if is_open else 'From'} {slot_en} the forecast of "
                   f"{gate[1]} rules that hour out.")
        else:
            q, p = _percent(h["q"]), _percent(h["p"])
            es += (f" De {slot_es}, {q} % de probabilidad de que esté abierto "
                   f"(la previsión decía {p} %).")
            en += (f" From {slot_en}, {q}% chance that it is open "
                   f"(the forecast said {p}%).")
    if window:
        es += f" Queda noche útil de {_clock(window['desde'])} a {_clock(window['hasta'])}."
        en += f" Usable night left: {_clock(window['desde'])} to {_clock(window['hasta'])}."
    else:
        es += " Ninguna de las horas que quedan llega al 50 %."
        en += " None of the remaining hours reaches 50%."
    return es, en


# --- el bloque de `ahora.json` ------------------------------------------------------

def _iso(t: dt.datetime | None, spec: str = "seconds") -> str | None:
    return t.astimezone(UTC).isoformat(timespec=spec) if t else None


def night_label(now: dt.datetime) -> dt.date:
    """La noche a la que pertenece un instante: la fecha en que EMPEZO."""
    return (now.astimezone(UTC) - dt.timedelta(hours=12)).date()


def build_block(published: tuple, obs: Observation, now: dt.datetime, frame,
                params: Params = PARAMS) -> dict | None:
    """El bloque, sin tocar disco. None si ya no quedan horas de noche.

    Si a lo publicado le falta algo (`forecast_gap`), los totales y la ventana van a
    None: hechos con las horas que hay parecerian los de la noche entera."""
    from .gates import opening_probability
    generated, hours = published
    left, is_open, reason = correct_hours(
        hours, obs, now, sunset=frame.sunset, dusk=frame.dusk_astronomical,
        dawn=frame.dawn_astronomical, params=params)
    complete = reason not in _GAP
    if complete and not left:
        return None
    for h in left:          # se redondea UNA vez: horas, ventana y texto, la misma cifra
        h["p"], h["q"] = round(h["p"], 3), round(h["q"], 3)
    window = longest_window(left) if complete else None
    es, en = texts(left, is_open, reason, obs, now, window)

    def night_probability(key):
        return (round(opening_probability([h[key] for h in left], step_hours=left[0]["step_h"]), 3)
                if complete else None)

    def expected_hours(key):
        return round(sum(h[key] * h["left_h"] for h in left), 1) if complete else None

    return {
        "noche": night_label(now).isoformat(),
        "corregida": is_open is not None,
        "motivo": reason,
        "observacion": {
            "techo": obs.state,
            "techos_abiertos": obs.roofs_open,
            "techos_total": obs.roofs_total,
            "seguridad": {True: "Safe", False: "Unsafe"}.get(obs.safe),
            "leido_utc": _iso(obs.read_utc),
            "antiguedad_min": (round((now - obs.read_utc).total_seconds() / 60, 1)
                               if obs.read_utc else None),
        },
        "prevision_utc": _iso(generated),
        "horas": [{
            "t_utc": _iso(h["t"]),
            "p_publicada": h["p"],
            "p_corregida": h["q"],
            "seguro_para_abrir": h["safe"],
        } for h in left],
        "ventana": ({"desde": _iso(window["desde"], "minutes"),
                     "hasta": _iso(window["hasta"], "minutes"),
                     "p_media": round(window["p_media"], 3)} if window else None),
        "probabilidad_restante": night_probability("q"),
        "probabilidad_restante_publicada": night_probability("p"),
        "horas_esperadas_restantes": expected_hours("q"),
        "horas_esperadas_restantes_publicadas": expected_hours("p"),
        "horas_oscuras_restantes": round(sum(h["left_h"] for h in (
            left if complete else night_slots_left(now, frame.dusk_astronomical,
                                                   frame.dawn_astronomical))), 1),
        "texto": es,
        "texto_en": en,
        "version": VERSION,
    }


def tonight_block(panel: dict | None, *, data_repo: Path | None, root: Path | None = None,
                  now: dt.datetime | None = None, site: Site = NERPIO,
                  params: Params = PARAMS) -> dict | None:
    """El bloque `noche_en_curso` de esta pasada, o None fuera de la noche.

    De noche quiere decir desde el ocaso hasta la ultima casilla de noche
    astronomica (`remaining_hours`). Si nadie ha publicado una prevision para esta
    noche no se inventa una: sale el bloque sin horas y con `sin_prevision`, que no
    es lo mismo que "no es de noche".
    """
    from .ephem import night_for
    now = (now or dt.datetime.now(UTC)).astimezone(UTC)
    night = night_label(now)
    frame = night_for(dt.datetime(night.year, night.month, night.day, 12, tzinfo=UTC), site)
    if not (frame.sunset and frame.dusk_astronomical and frame.dawn_astronomical):
        return None
    if not (frame.sunset <= now < frame.dawn_astronomical):
        return None
    published = published_tonight(night, now, data_repo=data_repo, root=root, site=site)
    if published is None:
        logger.warning("noche en curso: ninguna prevision publicada para la noche del %s", night)
        published = (None, [])
    return build_block(published, observation_from_panel(panel), now, frame, params)


# --- rehacer el pasado: para ajustar y para medir -----------------------------------
#
# POR QUE NO SE GUARDA NADA NUEVO EN EL ARCHIVO. Cada bloque publicado queda ya en
# el historial git de `ahora.json` (repo de datos, un commit por pasada), que no se
# puede reescribir en silencio; y se puede rehacer desde el archivo, porque sus
# entradas estan alli con la hora a la que se supieron: el techo (`measurements`,
# `retrieved_at`), el "Safe/Unsafe" (las paginas de `raw/`) y lo publicado
# (`night_publications`). Un almacen mas serian miles de Parquet al anio para
# repetir lo mismo.

@dataclass(frozen=True)
class Pass:
    """Una pasada del colector rehecha: que se leyo, que habia publicado y que
    lecturas del techo llegaron DESPUES esa noche (la verdad)."""

    night: dt.date
    now: dt.datetime
    obs: Observation
    published_utc: dt.datetime
    hours: list[dict]
    later: list[tuple[dt.datetime, bool]]


def roof_readings(root: Path) -> list[tuple[dt.datetime, int, int]]:
    """(cuando se supo, abiertos, total) de cada raspado, del Parquet crudo: por
    `retrieved_at`, no por la hora ni por la media de la hora."""
    import duckdb
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    rows = con.execute(rf"""
        SELECT DISTINCT retrieved_at,
               CAST(regexp_extract(quality_flags, 'open=(\d+)/', 1) AS INT),
               CAST(regexp_extract(quality_flags, 'open=\d+/(\d+)', 1) AS INT)
        FROM read_parquet('{Path(root).as_posix()}/measurements/**/*.parquet',
                          union_by_name=true)
        WHERE instrument_id = 'astrocamp_roofs' AND quality_flags LIKE 'open=%'
        ORDER BY 1
    """).fetchall()
    return [(t.astimezone(UTC), a, b) for t, a, b in rows]


def safety_history(root: Path) -> dict[dt.datetime, bool]:
    """El "Safe/Unsafe" que decia cada pagina archivada. No esta en
    `measurements`, asi que sale de los .tar.xz de `raw/` (~8 s, 3.500 paginas).
    La clave es la hora del raspado, la misma `retrieved_at` del techo. Si no
    sale ni uno revienta: devolver {} dejaria el ajuste y el examen sin lecturas."""
    import tarfile
    from .site_now import _safety_status
    from .workers.scrape_astrocamp import parse
    out = {}
    base = Path(root) / "raw" / f"site={NERPIO.site_id}" / "source=astrocamp_cloudhtml"
    for bundle in sorted(base.rglob("*.tar.xz")) if base.is_dir() else ():
        with tarfile.open(bundle) as tar:
            for member in tar.getmembers():
                stamp = re.match(r"(\d{8}T\d{6})Z_", member.name)
                if not stamp:
                    continue
                status = _safety_status(parse(
                    tar.extractfile(member).read().decode("utf-8", "replace"))["safety_log"])
                if status:
                    when = dt.datetime.strptime(stamp[1], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)
                    out[when] = status == "Safe"
    if not out:
        raise ValueError(f"ningun Safe/Unsafe en las paginas de AstroCamp de {base}")
    return out


def replay(root: Path, *, safety: dict[dt.datetime, bool] | None = None,
           readings=None, frames: dict | None = None) -> list[Pass]:
    """Cada pasada de ocaso a fin de noche con lo que se sabia ENTONCES: la lectura
    por su `retrieved_at` y la ultima prevision ya publicada en ese instante.
    `frames` se rellena con el marco de cada noche (`ephem.Night`)."""
    from .ephem import night_for
    from .nightscore import PUBLICATIONS, read_rows
    readings = readings if readings is not None else roof_readings(root)
    safety = safety or {}
    frames = {} if frames is None else frames
    published: dict[dt.date, dict] = {}
    for row in read_rows(Path(root), PUBLICATIONS):
        when = row["published_utc"].astimezone(UTC)
        published.setdefault(row["date"], {})[when] = row["hours_json"]
    by_night: dict[dt.date, list] = {}
    for reading in readings:
        by_night.setdefault(night_label(reading[0]), []).append(reading)
    out = []
    for night, rows in sorted(by_night.items()):
        captures = sorted(published.get(night, {}).items())
        if not captures:
            continue
        stamps = [c[0] for c in captures]
        parsed: dict[int, list] = {}
        if night not in frames:
            frames[night] = night_for(dt.datetime(night.year, night.month, night.day, 12,
                                                  tzinfo=UTC))
        frame = frames[night]
        for i, (now, opened, total) in enumerate(rows):
            if not (frame.sunset <= now < frame.dawn_astronomical):
                continue
            j = bisect_right(stamps, now) - 1
            if j < 0:
                continue
            if j not in parsed:
                parsed[j] = _hours_from_capture(captures[j][1])
            later = [(t, a > 0) for t, a, _ in rows[i + 1:]
                     if frame.dusk_astronomical <= t <= frame.dawn_astronomical]
            out.append(Pass(night, now, Observation(now, roof_state(opened, total), opened,
                                                    total, safety.get(now)),
                            stamps[j], parsed[j], later))
    return out


# --- el ajuste ----------------------------------------------------------------------

FIT_MAX_LEAD_H = 8.0
FIT_MIN_NIGHTS = 20
# De donde parte el ajuste y cuanto le cuesta alejarse (valor, holgura): niveles de
# +-3 (95 % y 5 %) y dos horas de memoria. Cada NOCHE cuenta como una observacion
# frente a este punto de partida, porque las lecturas de una misma noche repiten la
# misma informacion. Con pocas noches la memoria se queda corta, que es el lado
# seguro: antes manda la prevision. Los dos ultimos son los que se tiran.
PRIOR = ((3.0, 1.5), (-3.0, 1.5), (math.log(2.0), 0.5), (math.log(2.0), 0.5),
         (0.0, 1.0), (1.0, 0.5))


def thinned(passes: list[Pass]) -> list[Pass]:
    """Una pasada por media hora: en agosto se raspaba cada 10 minutos y esas cuatro
    noches pesarian nueve veces mas que las demas."""
    first: dict[int, Pass] = {}
    for one in passes:
        first.setdefault(int(one.now.timestamp() // 1800), one)
    return list(first.values())


def training_pairs(passes: list[Pass], frames: dict) -> list[tuple]:
    """(noche, p publicada, horas hasta la lectura futura, abierto ahora, abierto
    entonces) de las pasadas cuya lectura CUENTA (`evidence`) y las horas sin
    puerta cerrada."""
    pairs = []
    for one in thinned(passes):
        is_open, _ = evidence(one.obs, one.now, frames[one.night].sunset)
        if is_open is None:
            continue
        by_hour = {h["t"]: h for h in one.hours}
        used = set()
        for t, opened in one.later:
            lead = (t - one.obs.read_utc).total_seconds() / 3600
            slot = int(t.timestamp() // 1800)
            hour = by_hour.get(t.replace(minute=0, second=0, microsecond=0))
            if (lead > FIT_MAX_LEAD_H or slot in used or hour is None or hour["p"] is None
                    or hour["safe"] is not True):
                continue
            used.add(slot)
            pairs.append((one.night, hour["p"], lead, is_open, opened))
    return pairs


def fit(pairs: list[tuple], *, fitted_at: str | None = None) -> Params:
    """Los cuatro numeros, por maxima verosimilitud penalizada (`PRIOR`) sobre
    `training_pairs`.

    Junto a ellos se ajustan DOS QUE SE TIRAN: un desplazamiento y una pendiente de
    la prevision, `logit(p) -> a + b * logit(p)`. Sin ellos, el sesgo de la formula
    de turno se colaria en los niveles del techo: hasta el 26-10-2026 la publicada
    tenia un tope de 0,72 y salia corta, y un "abierto" ajustado con ella habria
    aprendido a compensar un defecto que la formula siguiente no tiene. En
    produccion la prevision entra tal cual (a = 0, b = 1): corregirla es trabajo de
    su propia calibracion.
    """
    import numpy as np
    from scipy.optimize import minimize
    nights = {p[0] for p in pairs}
    if len(nights) < FIT_MIN_NIGHTS:
        raise ValueError(f"hacen falta {FIT_MIN_NIGHTS} noches, hay {len(nights)}")
    published = np.array([_logit(p[1]) for p in pairs])
    lead = np.array([p[2] for p in pairs])
    is_open = np.array([p[3] for p in pairs], dtype=bool)
    y = np.array([p[4] for p in pairs], dtype=float)

    center = np.array([c for c, _ in PRIOR])
    scale = np.array([w for _, w in PRIOR])

    def loss(theta):
        open_level, closed_level, open_memory, closed_memory, a, b = theta
        weight = np.exp(-lead / np.exp(np.where(is_open, open_memory, closed_memory)))
        z = ((1 - weight) * (a + b * published)
             + weight * np.where(is_open, open_level, closed_level))
        # -log verosimilitud de Bernoulli, estable para z grande.
        return ((np.logaddexp(0, z) - y * z).mean()
                + (((theta - center) / scale) ** 2).sum() / (2 * len(nights)))

    hours = (math.log(0.25), math.log(8))
    best = minimize(loss, x0=center, method="L-BFGS-B",
                    bounds=[(0.5, 7), (-7, -0.5), hours, hours, (-3, 3), (0, 3)])
    return Params(open_level=round(float(best.x[0]), 2), closed_level=round(float(best.x[1]), 2),
                  open_memory_h=round(float(math.exp(best.x[2])), 2),
                  closed_memory_h=round(float(math.exp(best.x[3])), 2),
                  fitted_at=fitted_at or dt.datetime.now(UTC).date().isoformat(),
                  nights=len(nights), pairs=len(pairs), last_night=max(nights).isoformat())


def refit(root: Path, *, until: dt.date | None = None) -> Params:
    """Reajusta con el archivo hasta la noche `until` incluida. No guarda nada: lo
    que devuelve se copia a `PARAMS` o se examina contra la vigente."""
    frames: dict = {}
    passes = [p for p in replay(root, safety=safety_history(root), frames=frames)
              if until is None or p.night <= until]
    return fit(training_pairs(passes, frames))


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--fit", action="store_true", help="reajusta los cuatro numeros y los ensena")
    parser.add_argument("--root", type=Path, default=None,
                        help="raiz del archivo (por defecto, data/ del motor)")
    parser.add_argument("--data-repo", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.fit:
        from .queries import DATA_ROOT
        print(json.dumps(asdict(refit(args.root or DATA_ROOT)), indent=2))
        return 0
    from .webexport import _sensores
    from .webpublish import repo_path
    block = tonight_block(_sensores(NERPIO, args.root), root=args.root,
                          data_repo=args.data_repo or repo_path())
    print(json.dumps(block, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
