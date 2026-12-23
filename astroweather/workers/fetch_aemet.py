"""AEMET daily observations from the nearest comparable station (SPEC v8 3.1/15).

Station 7067Y "Canadas del Nerpio" sits 11.5 km from AstroCamp at 1485 m --
165 m below the observatory but far closer in altitude than anything else
around. It is external ground truth, not site data, and every row says so.

What this gives us, verified 2026-08-27:

* daily T (mean/min/max with the hours of the extremes), RH (mean/min/max),
  precipitation and its peak intensity, from 2019 onwards (2010 and 2015 come
  back empty: the station simply did not exist).
* Hourly TOO, desde el 29-08-2026 (`run_hourly`). El endpoint
  `observacion/convencional` solo sirve las ultimas ~12 h -- medido: 11
  registros de 00:00 a 10:00 a las 11:57 UTC -- asi que no da historico, pero
  sondeandolo tres veces al dia la serie horaria se construye HACIA ADELANTE
  con solape. Nadie lo estaba sondeando: cada dia que pasaba era una serie
  horaria que no se podia recuperar despues.
* NOT wind, en NINGUNA de las tres. Verificado el 29-08-2026 sobre el endpoint
  horario: los campos con valor son `ta`, `hr`, `prec` (mas `tamax`/`tamin`) y
  `vv`, `vmax` y `dv` no vienen. Importa mas de lo que parece: el `gust`
  alimenta una puerta de SEGURIDAD y esto cierra la ultima esperanza de verdad
  terreno externa para el viento. La unica que queda es la estacion de
  AstroCamp, que publica viento medio y no rachas.

Its real value is verification: was that night actually rainy, and does the
NWP surface temperature carry a bias at this altitude.
"""

from __future__ import annotations

import math
import argparse
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

from ..archive import store_raw, utcnow, write_canonical
from ..secretos import leer as leer_secreto
from ..site import NERPIO, Site

BASE = "https://opendata.aemet.es/opendata/api"
LICENSE_TAG = "aemet-opendata-reuse"
HISTORY_START = date(2019, 1, 1)

# Nearest usable stations, ordered by distance (measured 2026-08-27).
STATIONS = {
    "7067Y": {"name": "Canadas del Nerpio", "elevation": 1485.0, "distance_km": 11.5},
    "7072Y": {"name": "Sege", "elevation": 960.0, "distance_km": 14.6},
    "7066Y": {"name": "Embalse de la Fuensanta", "elevation": 680.0, "distance_km": 27.0},
}
DEFAULT_STATION = "7067Y"


class ClaveRechazada(RuntimeError):
    """AEMET no acepta la clave (caducada o invalida). Renovarla es cosa de Nino:
    docs/aprendizaje_continuo.md, «Renovar la clave de AEMET»."""


class AemetSinRespuesta(RuntimeError):
    """No llego ni un dato y al menos una peticion dio ERROR.

    Hasta el 23-12-2026 esto acababa en «ok, filas=0»: el trabajo marcaba su
    fecha y no reintentaba en 8 o 24 h. Asi se perdio el dia 28-11 (limite de
    peticiones) y asi paso 18 dias la clave caducada el 05-12 sin un solo fallo
    en el log. Al levantar, el trabajo sigue vencido y se reintenta en la pasada
    siguiente.
    """


def _comprueba_respuesta(total: int, errores: list[str]) -> None:
    if errores and not total:
        raise AemetSinRespuesta("; ".join(errores))
    if errores:
        print(f"::warning::[aemet] respuesta parcial: {'; '.join(errores)}")


def _api_key() -> str:
    """A 3-month token, never committed. Environment first, then .env."""
    return leer_secreto("AEMET_API_KEY")


# El segundo GET lo dicta el sobre que devuelve AEMET, es decir, un tercero. Solo
# se sigue si es https y va a AEMET (G7, 02-12-2026): sin esto, un sobre
# manipulado o un fallo aguas arriba haria que el runner pidiera cualquier URL.
DATOS_HOST = "opendata.aemet.es"


def _url_de_datos_valida(url) -> bool:
    if not isinstance(url, str):
        return False
    # urlsplit descarta en silencio espacios y caracteres de control iniciales y
    # requests recibiria la cadena cruda: se exige que la URL sea exactamente
    # lo que se valida.
    if url != url.strip() or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        partes = urlsplit(url)
        return (partes.scheme == "https" and partes.hostname == DATOS_HOST
                and partes.path.startswith("/opendata/") and len(partes.path) > len("/opendata/")
                and partes.username is None and partes.password is None
                and partes.port in (None, 443))
    except ValueError:
        return False


def _get(path: str, key: str):
    """AEMET answers in two steps: a envelope with a temporary `datos` URL.

    La clave va en la query (`api_key=`), que es lo que lleva meses funcionando.
    G7 (02-12-2026) proponia la cabecera `api_key`: la doc propia de AEMET no se
    pudo leer desde aqui (su ayuda y su swagger no cargan sin navegador) y solo
    la confirman fuentes de terceros, y sin poder probarlo contra la API real no
    se cambia lo que funciona. Pendiente de que alguien lo pruebe con su clave.

    Devuelve `(datos, "")`; `([], nota)` si AEMET contesta que no hay datos, que
    es una respuesta valida; `(None, nota)` si algo fallo. Y levanta
    `ClaveRechazada` si lo que falla es la clave: con ella mal no hay nada mas
    que pedir.
    """
    # Sin redirecciones: un 30x podria llevar el GET (con la clave en la query)
    # a otro host o esquema saltandose la validacion de arriba.
    respuesta = requests.get(f"{BASE}{path}", params={"api_key": key}, timeout=60,
                             allow_redirects=False)
    if 300 <= getattr(respuesta, "status_code", 200) < 400:
        return None, f"redireccion HTTP {respuesta.status_code} no seguida"
    envelope = respuesta.json()
    estado = envelope.get("estado")
    if estado != 200:
        nota = str(envelope.get("descripcion", "")) or f"estado {estado}"
        # Lo que contesto el 05-12-2026: "La API Key ha expirado. Genere una
        # nueva API Key".
        if estado in (401, 403) or ("api key" in nota.lower() and estado not in (404, 429)):
            raise ClaveRechazada(nota)
        return ([] if estado == 404 else None), nota
    if not _url_de_datos_valida(envelope.get("datos")):
        return None, "url de datos fuera de https://" + DATOS_HOST
    payload = requests.get(envelope["datos"], timeout=90, allow_redirects=False)
    if not 200 <= getattr(payload, "status_code", 200) < 300:
        return None, f"HTTP {payload.status_code} en la url de datos"
    payload.encoding = "latin-1"      # AEMET does not serve UTF-8
    return payload.json(), ""


def _number(value) -> float | None:
    """AEMET writes decimals with a comma, and uses 'Ip' for trace rainfall."""
    if value in (None, "", "Ip"):
        return 0.0 if value == "Ip" else None
    try:
        numero = float(str(value).replace(",", "."))
    except ValueError:
        return None
    return numero if math.isfinite(numero) else None     # float() acepta nan/inf


def _to_rows(payload: list[dict], site: Site, station_id: str, retrieved_at: datetime):
    meta = STATIONS.get(station_id, {})
    rows = []
    for entry in payload:
        rows.append(
            {
                "site_id": site.site_id,
                "date": date.fromisoformat(entry["fecha"]),
                "station_id": station_id,
                "station_name": meta.get("name", entry.get("nombre")),
                "station_elevation": meta.get("elevation", _number(entry.get("altitud"))),
                "station_distance_km": meta.get("distance_km"),
                "t_mean": _number(entry.get("tmed")),
                "t_min": _number(entry.get("tmin")),
                "t_max": _number(entry.get("tmax")),
                "hour_t_min": entry.get("horatmin"),
                "hour_t_max": entry.get("horatmax"),
                "rh_mean": _number(entry.get("hrMedia")),
                "rh_min": _number(entry.get("hrMin")),
                "rh_max": _number(entry.get("hrMax")),
                "precipitation": _number(entry.get("prec")),
                "precipitation_max_intensity": _number(entry.get("pintMax")),
                "wind_mean": _number(entry.get("velmedia")),
                "source": "aemet_opendata",
                "license_tag": LICENSE_TAG,
                # The row is external ground truth: never mistake it for the site.
                "quality_flags": f"external_station;{meta.get('distance_km')}km;daily_aggregate",
                "retrieved_at": retrieved_at,
            }
        )
    return rows


def _to_hourly_rows(payload: list[dict], site: Site, station_id: str,
                    retrieved_at: datetime):
    """De la observacion convencional a filas de `measurements`.

    Son de una estacion EXTERNA, a 11,5 km y 165 m por debajo del observatorio,
    y la fila lo dice en `quality_flags`: confundirla con dato del sitio seria
    exactamente el error que este proyecto lleva dos dias persiguiendo.
    """
    meta = STATIONS.get(station_id, {})
    rows = []
    for entry in payload:
        marca = entry.get("fint")
        if not marca:
            continue
        cuando = datetime.strptime(marca, "%Y-%m-%dT%H:%M:%S%z").astimezone(timezone.utc)
        rows.append({
            "site_id": site.site_id,
            "t_utc": cuando.replace(microsecond=0),
            "t2m": _number(entry.get("ta")),
            "rh": _number(entry.get("hr")),
            "station_pressure": _number(entry.get("pres")),
            "wind": _number(entry.get("vv")),      # vacio en las tres estaciones
            "gust": _number(entry.get("vmax")),    # idem
            "source": f"aemet_{station_id}_horario",
            "quality_flags": (f"external_station;{meta.get('distance_km')}km;"
                              f"{meta.get('elevation')}m;hourly_observation"),
            "retrieved_at": retrieved_at,
        })
    return rows


def run_hourly(site: Site = NERPIO, *, stations: tuple[str, ...] | None = None,
               pause: float = 2.0) -> int:
    """Las ultimas ~12 h de observacion, de todas las estaciones cercanas.

    No hay historico que pedir: lo que no se sondee hoy, no existe manana. Por
    eso esto corre tres veces al dia y no dos -- la ventana es de 12 h y con dos
    pasadas cualquier retraso abre un hueco irrecuperable.
    """
    key = _api_key()
    total = 0
    errores = []
    for station in (stations or tuple(STATIONS)):
        retrieved_at = utcnow()
        payload, note = _get(f"/observacion/convencional/datos/estacion/{station}", key)
        if payload is None:
            errores.append(f"{station}: {note}")
        if not payload:
            print(f"[fetch_aemet horario] {station}: sin datos ({note})")
            time.sleep(pause)
            continue
        store_raw(payload, source=f"aemet_{station}_horario", site_id=site.site_id,
                  retrieved_at=retrieved_at)
        rows = _to_hourly_rows(payload, site, station, retrieved_at)
        write_canonical(rows, dataset="measurements", site_id=site.site_id)
        total += len(rows)
        print(f"[fetch_aemet horario] {station}: {len(rows):>3} horas "
              f"({rows[0]['t_utc']:%H:%M} -> {rows[-1]['t_utc']:%H:%M} UTC)"
              if rows else f"[fetch_aemet horario] {station}: 0 horas")
        time.sleep(pause)
    _comprueba_respuesta(total, errores)
    return total


def _chunks(start: date, end: date, months: int = 6):
    """AEMET caps the span per request, so walk it in half-year windows."""
    cursor = start
    while cursor < end:
        following = cursor
        for _ in range(months):
            following = (following.replace(day=1) + timedelta(days=32)).replace(day=1)
        yield cursor, min(following - timedelta(days=1), end)
        cursor = following


def run(site: Site = NERPIO, *, station: str = DEFAULT_STATION,
        start: date | None = None, end: date | None = None, pause: float = 2.0,
        stop_on_error: bool = False) -> int:
    """`stop_on_error`: no pide mas ventanas tras una que falla. El relleno de anios
    a mano sigue con las demas."""
    key = _api_key()
    start = start or HISTORY_START
    end = end or datetime.now(timezone.utc).date()
    total = 0
    errores = []

    for window_start, window_end in _chunks(start, end):
        path = (
            f"/valores/climatologicos/diarios/datos"
            f"/fechaini/{window_start}T00:00:00UTC"
            f"/fechafin/{window_end}T23:59:59UTC/estacion/{station}"
        )
        retrieved_at = utcnow()
        payload, note = _get(path, key)
        if payload is None:
            errores.append(f"{window_start}..{window_end}: {note}")
            if stop_on_error:
                break
        if not payload:
            print(f"[fetch_aemet] {window_start}..{window_end}: sin datos ({note})")
            time.sleep(pause)
            continue

        store_raw(payload, source=f"aemet_{station}", site_id=site.site_id,
                  retrieved_at=retrieved_at)
        rows = _to_rows(payload, site, station, retrieved_at)
        write_canonical(rows, dataset="daily_observations", site_id=site.site_id)
        total += len(rows)
        print(f"[fetch_aemet] {window_start}..{window_end}: {len(rows):>4} dias")
        time.sleep(pause)      # AEMET throttles aggressively

    print(f"[fetch_aemet] total {total} dias archivados de {station}")
    _comprueba_respuesta(total, errores)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--station", default=DEFAULT_STATION)
    parser.add_argument("--start", help="YYYY-MM-DD (por defecto 2019-01-01)")
    parser.add_argument("--hourly", action="store_true",
                        help="las ultimas ~12 h de observacion de las tres estaciones")
    args = parser.parse_args()
    if args.hourly:
        run_hourly()
    else:
        run(
            station=args.station,
            start=date.fromisoformat(args.start) if args.start else None,
        )
