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

import math


def finito(valor) -> float | None:
    """`valor` como float finito, o None.

    Acepta numeros y cadenas numericas ("5,2" no: la coma decimal la resuelve
    quien conoce la fuente). Rechaza NaN, +-Infinity, booleanos y todo lo que no
    sea un numero.
    """
    if valor is None or isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError, OverflowError):
        return None
    return numero if math.isfinite(numero) else None
