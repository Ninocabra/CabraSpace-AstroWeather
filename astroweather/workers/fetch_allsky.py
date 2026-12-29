"""La allsky de AstroCamp: la referencia independiente que faltaba.

Verificado el 29-08-2026 con permiso de AstroCamp. ZWO ASI462MC con indi-allsky
en `com2.astrocamp.es:85`, y el endpoint que sirve la serie es

    /indi-allsky/js/charts?camera_id=1&limit_s=<segundos>&night=0

que devuelve `sqm`, `stars`, `exp`, `temp`, `detection` y nueve `custom_*`, con
una muestra **cada 15 segundos**.

LO QUE PUEDE Y LO QUE NO, medido antes de escribir una linea de analisis:

* **No hay historico.** El endpoint tope en **4.612 puntos, 19,2 h**: pedir 72 h
  o 720 h devuelve exactamente los mismos 4.612. Asi que la allsky **no puede
  responder a la deriva del suelo de 2019-2026** (SPEC 2.2 bis) mirando hacia
  atras. Solo puede empezar una serie independiente HOY. Para lo retrospectivo
  hace falta la base de datos de indi-allsky del servidor, que si la tiene: la
  pregunta concreta a AstroCamp es un volcado de la tabla de imagenes con sus
  marcas de tiempo, no "si guardan historico".

* **El `sqm` NO esta en mag/arcsec2.** Son cuentas: entre 2,4e6 y 4,1e6 a
  mediodia. Es el brillo medio de una region de la imagen en ADU. Aqui se
  guarda como magnitud instrumental, `-2,5 log10(ADU)`, que es una
  transformacion monotona y por tanto no inventa ni pierde nada, con el punto
  cero declarado ARBITRARIO en `quality_flags`. Compararla con el TESS exige
  ajustar ese punto cero, y eso es justo el trabajo que hace falta: dos
  instrumentos independientes que deriven distinto separan el instrumento del
  cielo, que es la pregunta abierta.

* **Las marcas de tiempo vienen sin fecha y sin huso**: `x` es `"HH:MM:SS"` y nada
  mas. **Son UTC**, el reloj del servidor, igual que las de `cloud.html`. Medido el
  23-12-2026 en las 526 descargas archivadas (29-08 a 22-12): la ultima etiqueta va
  de 0 a 47 s por detras de la recogida leida en UTC, en verano y en invierno. Y el
  Sol lo confirma: leidas en UTC, las estrellas aparecen y desaparecen con el Sol a
  -12 grados; leidas en hora de Madrid, como se hacia hasta ese dia, aparecian con el
  Sol a +11. Aquello adelantaba la serie entera 2 h en verano y 1 h en invierno, y
  fechaba un dia en el futuro lo recogido tras la medianoche local.
  La fecha se reconstruye hacia atras desde la descarga, retrocediendo un dia cada
  vez que el reloj da la vuelta. Por eso el raw no necesita envoltorio: el nombre
  del fichero del archivo YA lleva `retrieved_at`, y sin el estos datos no
  significan nada.

* De dia `stars` y `exp` valen cero, que es correcto y no es un fallo: no hay
  estrellas que contar con el Sol arriba.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import ssl
import time
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import NamedTuple

from ..archive import store_raw, utcnow, write_canonical
from ..site import NERPIO, Site

BASE = "https://com2.astrocamp.es:85"
PATH = "/indi-allsky/js/charts"
SOURCE = "astrocamp_allsky"
LICENSE_TAG = "astrocamp-permiso-2026-08-29"
INSTRUMENT = "indi-allsky-cam1"

# Tope real del endpoint, medido: 4.612 puntos a 15 s. Se piden 5 h y se
# consulta cada 4, para que haya una hora de solape y ninguna caida corta deje
# un hueco. Las filas repetidas las quita la vista deduplicada.
DEFAULT_WINDOW_S = 5 * 3600
MEASURED_CAP_POINTS = 4612
CADENCE_S = 15
# Lo mas vieja que puede ser la ultima etiqueta: todo lo que el endpoint sabe servir.
MAX_LABEL_AGE = dt.timedelta(seconds=MEASURED_CAP_POINTS * CADENCE_S)
# Y lo que puede ir por DELANTE de la recogida, que se sella antes de pedir: el
# desfase entre los dos relojes. En 526 descargas no paso nunca.
CLOCK_SLACK = dt.timedelta(minutes=5)

# El servidor responde con un certificado que no valida contra la cadena
# publica. Es el equipo del sitio en una IP conocida y el dato no es secreto:
# se acepta a proposito y se deja escrito, en vez de que parezca un descuido.
_CONTEXT = ssl.create_default_context()
_CONTEXT.check_hostname = False
_CONTEXT.verify_mode = ssl.CERT_NONE


IMAGEN = f"{BASE}/indi-allsky/images/latest.jpg"


# Ocho segundos y no veinte: esto cuelga del trabajo `ahora`, que pasa cada
# diez minutos. La camara contesta en decimas cuando esta viva, asi que un tope
# largo solo sirve para que, cuando este muerta, cada pasada se quede parada
# esperandola. Mas vale callar la hora que retrasar los sensores.
def frame_utc(timeout: int = 8) -> dt.datetime | None:
    """Cuando EXPUSO la camara el fotograma que sirve ahora mismo.

    Existe porque la pagina no lo puede averiguar. La imagen le llega por un
    proxy -- el certificado de la camara es autofirmado y ningun navegador lo
    carga --, y lo que el proxy pone en `Last-Modified` es cuando la bajo EL,
    no cuando se expuso: medido el 21-09-2026, 16:47:06 contra 16:46:57 de la
    camara. Nueve segundos, irrelevante... mientras todo funcione.

    Y ahi esta el problema: un reloj sirve justo para cuando NO funciona. Si la
    camara se congela, el proxy sigue bajando el mismo JPEG y sigue sellandolo
    con la hora de ahora, asi que la pagina diria "hace 0 minutos" sobre una
    imagen de anoche. La hora de verdad solo la puede leer quien habla con la
    camara, y eso es el motor. Un HEAD basta: cabeceras, sin cuerpo.

    Devuelve None si no contesta, y entonces la pagina se calla -- que es lo
    que manda aqui cuando no se sabe algo.
    """
    peticion = urllib.request.Request(
        IMAGEN, method="HEAD",
        headers={"User-Agent": "astroweather/1.0 (+https://cabraspace.com)"})
    try:
        with urllib.request.urlopen(peticion, timeout=timeout,
                                    context=_CONTEXT) as respuesta:
            cabecera = respuesta.headers.get("Last-Modified")
    except Exception:
        return None
    if not cabecera:
        return None
    try:
        return parsedate_to_datetime(cabecera).astimezone(dt.timezone.utc)
    except (TypeError, ValueError):
        return None


class Frame(NamedTuple):
    """Una foto de la camara, con la hora en que la tomo y la hora en que se leyo."""

    jpeg: bytes
    taken_utc: dt.datetime
    read_utc: dt.datetime


# La foto pesa ~250 kB. Lo que pase de aqui no es la foto.
MAX_FRAME_BYTES = 5_000_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Sin comprobar el certificado no se puede dejar que la respuesta diga adonde ir."""

    def redirect_request(self, *args, **kwargs):
        return None             # y urllib lanza el 30x como el error que es


_OPENER = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=_CONTEXT), _NoRedirect)


def fetch_frame(timeout: int = 20) -> Frame:
    """La foto de ahora mismo, para la web (`webcamera`).

    Al reves que `frame_utc`, esta LANZA: sin foto, o con una que no diga cuando se
    tomo, no hay nada que publicar, y el trabajo tiene que salir en FALLO.
    """
    request = urllib.request.Request(
        IMAGEN, headers={"User-Agent": "astroweather/1.0 (+https://cabraspace.com)"})
    # `timeout` acota cada trozo, no el total: una linea que gotea dejaria la pasada
    # entera esperando, y con ella `salud` y `archivo`.
    deadline = time.monotonic() + 3 * timeout
    jpeg = b""
    with _OPENER.open(request, timeout=timeout) as response:
        header = response.headers.get("Last-Modified")
        while chunk := response.read1(65536):
            jpeg += chunk
            if len(jpeg) > MAX_FRAME_BYTES:
                raise ValueError(f"allsky: la foto pasa de {MAX_FRAME_BYTES} bytes")
            if time.monotonic() > deadline:
                raise TimeoutError(f"allsky: la foto no acaba de llegar en {3 * timeout} s")
    read_utc = utcnow()
    if not header:
        raise ValueError("allsky: la foto no trae Last-Modified y no se sabe de cuando es")
    taken_utc = parsedate_to_datetime(header)
    if taken_utc.tzinfo is None:                # `astimezone` supondria la hora de esta maquina
        raise ValueError(f"allsky: la hora de la foto no dice su huso ({header})")
    taken_utc = taken_utc.astimezone(dt.timezone.utc)
    if taken_utc > read_utc + CLOCK_SLACK:
        raise ValueError(f"allsky: la foto dice ser de {taken_utc.isoformat()}, en el futuro")
    return Frame(jpeg, taken_utc, read_utc)


def fetch(window_s: int = DEFAULT_WINDOW_S, camera_id: int = 1) -> dict:
    """La respuesta del proveedor, tal cual."""
    url = f"{BASE}{PATH}?" + urllib.parse.urlencode(
        {"camera_id": camera_id, "limit_s": window_s, "night": 0})
    request = urllib.request.Request(
        url, headers={"User-Agent": "astroweather/1.0 (+https://cabraspace.com)"})
    with urllib.request.urlopen(request, timeout=60, context=_CONTEXT) as response:
        return json.loads(response.read())


def _last_at(clock: dt.time, limit: dt.datetime) -> dt.datetime:
    """El ultimo instante UTC en que el reloj marco `clock` sin pasar de `limit`."""
    moment = dt.datetime.combine(limit.date(), clock, tzinfo=dt.timezone.utc)
    return moment if moment <= limit else moment - dt.timedelta(days=1)


def _timestamps(labels: list[str], retrieved_at: dt.datetime) -> list[dt.datetime | None]:
    """Reconstruye la fecha que el proveedor no manda. Las etiquetas son UTC.

    Los puntos llegan del mas viejo al mas nuevo y el ultimo es de hace segundos: se
    ancla en el instante de la recogida y se va hacia atras, cada etiqueta en el
    ultimo momento posible que no pase de la siguiente. Sin huso local no hay
    medianoche ni cambio de hora que descolocar.

    Si la ultima etiqueta sale mas vieja que todo lo que el endpoint sirve, no es una
    camara parada: es que el servidor ha dejado de escribir en UTC (una etiqueta una
    hora por delante parece de hace 23). Se rechaza la descarga entera en voz alta: el
    raw ya esta guardado y se puede releer; una serie corrida dos horas estuvo cuatro
    meses en el archivo sin que nada lo dijera.
    """
    out: list[dt.datetime | None] = []
    anchor = retrieved_at.astimezone(dt.timezone.utc)
    previous: dt.datetime | None = None
    for label in reversed(labels):
        try:
            clock = dt.time.fromisoformat(label)
        except (TypeError, ValueError):
            out.append(None)
            continue
        moment = _last_at(clock, (anchor if previous is None else previous) + CLOCK_SLACK)
        if previous is None and anchor - moment > MAX_LABEL_AGE:
            raise ValueError(
                f"allsky: la ultima etiqueta ({label}) no cuadra con la recogida "
                f"({anchor:%Y-%m-%d %H:%M:%S} UTC): posible cambio de huso del servidor")
        previous = moment
        out.append(moment.replace(microsecond=0))
    return out[::-1]


def to_rows(payload: dict, retrieved_at: dt.datetime,
            site: Site = NERPIO) -> list[dict]:
    """De las series del panel a filas de `measurements`."""
    series = payload.get("chart_data") or {}
    sqm = [p for p in series.get("sqm", []) if isinstance(p, dict)]
    if not sqm:
        return []
    momentos = _timestamps([p.get("x") for p in sqm], retrieved_at)
    estrellas = {p.get("x"): p.get("y") for p in series.get("stars", [])
                 if isinstance(p, dict)}

    filas = []
    for punto, cuando in zip(sqm, momentos):
        adu = punto.get("y")
        if cuando is None or not isinstance(adu, (int, float)) or adu <= 0:
            continue
        conteo = estrellas.get(punto.get("x"))
        filas.append({
            "site_id": site.site_id,
            "t_utc": cuando,
            # Magnitud INSTRUMENTAL: monotona en el ADU y con punto cero
            # arbitrario, que es justo lo que dice `quality_flags`. Convertirla
            # a mag/arcsec2 sin cruzarla antes con el TESS seria inventarse el
            # punto cero, y el punto cero es el objeto del estudio.
            "sky_mag_raw": -2.5 * math.log10(float(adu)),
            "instrument_type": "ALLSKY",
            "instrument_id": INSTRUMENT,
            "bandpass_id": "asi462mc-sin-filtro",
            "star_count": int(conteo) if isinstance(conteo, (int, float)) else None,
            "source": SOURCE,
            "quality_flags": "zero_point_arbitrario;mag_instrumental_desde_adu",
            "retrieved_at": retrieved_at,
        })
    return filas


def run(site: Site = NERPIO, *, window_s: int = DEFAULT_WINDOW_S,
        root: Path | None = None) -> dict:
    retrieved_at = utcnow()
    payload = fetch(window_s)
    store_raw(payload, source=SOURCE, site_id=site.site_id,
              retrieved_at=retrieved_at, root=root)
    filas = to_rows(payload, retrieved_at, site)
    write_canonical(filas, dataset="measurements", site_id=site.site_id, root=root)
    con_estrellas = sum(1 for f in filas if f["star_count"])
    return {"filas": len(filas), "con_estrellas": con_estrellas,
            "desde": filas[0]["t_utc"].isoformat() if filas else None,
            "hasta": filas[-1]["t_utc"].isoformat() if filas else None}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window-s", type=int, default=DEFAULT_WINDOW_S,
                        help=f"tope medido del proveedor: {MEASURED_CAP_POINTS} puntos, 19,2 h")
    args = parser.parse_args()
    resumen = run(window_s=args.window_s)
    print(f"[allsky] {resumen['filas']} filas "
          f"({resumen['con_estrellas']} con estrellas contadas) "
          f"{resumen['desde']} -> {resumen['hasta']}")


if __name__ == "__main__":
    main()
