"""Coercion de lecturas externas a numeros que se pueden publicar.

Todo lo que acaba en un JSON publico (`noche.json`, `ahora.json`, `nubes.json`,
`marcador.json`) y que viene de fuera -- una pagina raspada, la respuesta de un
proveedor -- pasa por aqui, porque dos fallos distintos acaban igual:

* `NaN` e `Infinity` NO son JSON. `json.dumps` los escribe tal cual por defecto
  y el `JSON.parse` de la web lanza: la pagina entera deja de cargar.
* Una cadena donde la web espera un numero rompe la aritmetica del navegador
  sin avisar ("5" + 1 es "51").

La regla es la de siempre del proyecto: lo que no se puede leer como numero no
es un cero, es AUSENCIA, y la ausencia viaja como `None`.
"""

from __future__ import annotations

import json
import logging
import math
import numbers

import numpy as np

logger = logging.getLogger("astroweather.numeros")


def finito(valor) -> float | None:
    """`valor` como float finito, o None.

    Acepta numeros y cadenas numericas ("5,2" no: la coma decimal la resuelve
    quien conoce la fuente). Rechaza NaN, +-Infinity, booleanos (tambien
    `np.bool_`, que NO es un `bool` y `float()` convertia en 1.0), matrices y
    todo lo que no sea un numero.
    """
    if valor is None or isinstance(valor, (bool, np.bool_)):
        return None
    if isinstance(valor, np.ndarray):
        if valor.ndim != 0:
            return None
        return finito(valor.item())
    try:
        numero = float(valor)
    except (TypeError, ValueError, OverflowError):
        return None
    return numero if math.isfinite(numero) else None


# --- la ultima red: todo lo que se escribe como JSON publico ----------------------
#
# Vive aqui y no en `webpublish` (G4b, 03-12-2026) porque `webpublish` importa
# `webexport`, y `webexport`, `health`, `colector`, `cloudmap` y `nightscore`
# tambien escriben JSON: cada uno tenia que poder llamarlo sin un import
# circular, y cinco de ellos no lo hacian.

def sanear(valor, _ruta: str = "$") -> tuple:
    """Copia de `valor` en tipos de JSON y sin ningun float no finito, y cuantos
    se cambiaron.

    `json.dumps` escribe `NaN` e `Infinity` por defecto y eso NO es JSON: el
    `JSON.parse` de la web lanza y la pagina deja de cargar (G4, 02-12-2026).
    Cada `NaN` pasa a `None` -- ausencia, que es lo que la web ya sabe pintar --
    y el resto del fichero SE PUBLICA: perder la publicacion entera por un valor
    malo es peor que publicarlo con un hueco. Cada cambio queda en el log con su
    ruta, para que el valor malo se pueda perseguir hasta su origen.

    Los tipos de numpy se convierten a los de Python: `np.float32`, `np.int64` y
    `np.bool_` finitos pasaban tal cual y `json.dumps` lanzaba `TypeError`,
    tumbando la publicacion entera (G4b).
    """
    cuantos = 0

    def recorre(v, ruta):
        nonlocal cuantos
        if isinstance(v, np.ndarray):
            v = v.tolist()
        elif isinstance(v, np.bool_):
            return bool(v)
        elif isinstance(v, np.integer):
            return int(v)
        elif isinstance(v, np.floating):
            v = float(v)
        if isinstance(v, dict):
            return {_clave(k): recorre(x, f"{ruta}.{k}") for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [recorre(x, f"{ruta}[{i}]") for i, x in enumerate(v)]
        if (isinstance(v, numbers.Real) and not isinstance(v, (bool, numbers.Integral))
                and not math.isfinite(v)):
            cuantos += 1
            logger.warning("valor no finito (%r) en %s: se publica como null", float(v), ruta)
            return None
        return v

    return recorre(valor, _ruta), cuantos


def _clave(k):
    if isinstance(k, np.bool_):
        return bool(k)
    if isinstance(k, np.integer):
        return int(k)
    if isinstance(k, np.floating):
        return float(k)
    return k


def volcar(payload, **opciones) -> tuple:
    """El payload saneado y su texto JSON, ESTRICTO (`allow_nan=False`).

    Si algo no finito sobreviviera al saneado, `dumps` lanza en vez de escribir
    un fichero que el navegador no puede leer. Es el unico camino por el que un
    JSON publico se convierte en texto.
    """
    limpio, _ = sanear(payload)
    return limpio, json.dumps(limpio, allow_nan=False, ensure_ascii=False, **opciones)
