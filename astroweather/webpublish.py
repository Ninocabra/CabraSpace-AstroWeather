"""Sacar la noche del disco duro: publicarla en el repo de datos publico.

Decidido el 29-08-2026, y es la opcion (a) de las tres que habia. `webexport`
ya generaba el JSON, pero lo dejaba en `data/web/noche.json`, que esta ignorado
por git: el producto existia y no se podia leer desde ningun sitio. Las otras
dos opciones eran commitear el JSON en el repo de la web (funciona hoy y ensucia
la web con un fichero que cambia cada 6 h) y colgarlo de una Release (publico,
con URL incomoda). Esta es la que ademas desbloquea el scheduler 24/7: si el
producto vive en su propio repo publico, quien lo genera puede ser cualquier
maquina.

Lo que se publica es la PREVISION, no el archivo. El raw de terceros --
AstroCamp, STARS4ALL, AEMET, Open-Meteo, CAMS -- no se republica: cada fuente
tiene sus condiciones y SPEC 8 deja escrito que el permiso por escrito de
AstroCamp y STARS4ALL para uso continuado esta pendiente. Lo que sale de aqui
es nuestro: nuestra prevision, con nuestra incertidumbre dentro.

El historial no se guarda aparte. El fichero se sobrescribe SIEMPRE en la misma
ruta, asi que el `git log` de `noche.json` es el registro de lo que dijimos y
cuando, diffeable y sin poder reescribirse en silencio. Una prevision que se
puede cambiar sin dejar rastro no se puede verificar, y verificarnos es medio
proyecto.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
import numbers
import os
import subprocess
from pathlib import Path

from .site import NERPIO, Site
from .webexport import build

# Donde esta clonado el repo publico. Configurable porque cada maquina lo tiene
# en un sitio; por defecto, al lado del repo del motor.
ENV_VAR = "ASTROWEATHER_DATA_REPO"
DEFAULT_REPO = Path(__file__).resolve().parent.parent.parent / "AstroWeather-Data"
FILENAME = "noche.json"

logger = logging.getLogger("astroweather.webpublish")


def sanear(valor, _ruta: str = "$") -> tuple:
    """Copia de `valor` sin ningun float no finito, y cuantos se cambiaron.

    `json.dumps` escribe `NaN` e `Infinity` por defecto y eso NO es JSON: el
    `JSON.parse` de la web lanza y la pagina deja de cargar (G4, 02-12-2026).
    Cada `NaN` pasa a `None` -- ausencia, que es lo que la web ya sabe pintar --
    y el resto del fichero SE PUBLICA: perder la publicacion entera por un valor
    malo es peor que publicarlo con un hueco. Cada cambio queda en el log con su
    ruta, para que el valor malo se pueda perseguir hasta su origen.
    """
    cuantos = 0

    def recorre(v, ruta):
        nonlocal cuantos
        if isinstance(v, dict):
            return {k: recorre(x, f"{ruta}.{k}") for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [recorre(x, f"{ruta}[{i}]") for i, x in enumerate(v)]
        if (isinstance(v, numbers.Real) and not isinstance(v, (bool, numbers.Integral))
                and not math.isfinite(v)):
            cuantos += 1
            logger.warning("valor no finito (%r) en %s: se publica como null", float(v), ruta)
            return None
        return v

    return recorre(valor, _ruta), cuantos


def _volcar(payload: dict, **opciones) -> tuple[dict, str]:
    """El payload saneado y su texto JSON, ESTRICTO (`allow_nan=False`).

    Si algo no finito sobreviviera al saneado, `dumps` lanza en vez de escribir
    un fichero que el navegador no puede leer.
    """
    limpio, _ = sanear(payload)
    return limpio, json.dumps(limpio, allow_nan=False, ensure_ascii=False, **opciones)


# Lo unico que cambia en cada pasada aunque no cambie la prevision. Comparar
# con esto dentro convertiria el historial en un latido: un commit cada 6 h
# diciendo lo mismo. Lo que interesa que quede en el `git log` es cuando cambio
# lo que PENSAMOS, no cuando volvimos a pensarlo.
VOLATILE = ("generado_utc",)


def repo_path() -> Path | None:
    """El clon del repo de datos, o None si esta maquina no lo tiene."""
    candidate = Path(os.environ.get(ENV_VAR, "")) if os.environ.get(ENV_VAR) else DEFAULT_REPO
    return candidate if (candidate / ".git").is_dir() else None


def _significant(payload: dict) -> str:
    return json.dumps({k: v for k, v in payload.items() if k not in VOLATILE},
                      sort_keys=True, ensure_ascii=False)


# Sin ventana de consola. `pythonw.exe` no tiene consola, asi que Windows le
# CREA una a cada proceso de consola que arranque: con el scheduler local en
# marcha, cada pasada abria un parpadeo de ventanas de git cada diez minutos, y
# el 31-08-2026 acabo siendo lo primero que se pregunto al ver la pantalla.
# `getattr` y no `subprocess.CREATE_NO_WINDOW` a secas: la bandera no existe
# fuera de Windows, y esto corre tambien en el runner de Actions, que es Linux.
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(("git", "-C", str(repo)) + args,
                          creationflags=SIN_VENTANA,
                          capture_output=True, text=True, check=False)


def publish(site: Site = NERPIO, *, nights: int = 2, root=None,
            repo: Path | None = None, push: bool = True,
            payload: dict | None = None) -> str | None:
    """Genera la noche y la publica. Devuelve el commit, o None si no hizo falta.

    No lanza si el repo no esta clonado: el scheduler corre en maquinas que no
    publican, y no publicar no es un error.
    """
    repo = repo or repo_path()
    if repo is None:
        return None

    payload = payload if payload is not None else build(site, nights=nights, root=root)
    # Saneado ANTES de comparar: NaN != NaN, y un payload con un NaN repetido
    # parecia cambiar en cada pasada y commiteaba un latido.
    payload, texto = _volcar(payload, indent=1)
    destination = repo / FILENAME
    if destination.exists():
        try:
            previous = json.loads(destination.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = None
        if previous is not None and _significant(previous) == _significant(payload):
            return None

    destination.write_text(texto, encoding="utf-8")
    _git(repo, "add", FILENAME)
    if _git(repo, "diff", "--cached", "--quiet").returncode == 0:
        return None

    generated = payload.get("generado_utc", "")
    _git(repo, "commit", "-m", f"Prevision de {generated}")
    if push:
        # Rebase antes de empujar. Cuando esto corria en un PC, un push
        # rechazado dejaba el commit en local y la pasada siguiente lo
        # reintentaba; desde que la recogida vive en un runner que se DESTRUYE
        # al terminar, "queda en local" significa que se ha perdido.
        _git(repo, "pull", "--rebase", "--autostash")
        pushed = _git(repo, "push")
        if pushed.returncode != 0:
            raise RuntimeError(f"publicado en local pero sin subir: {pushed.stderr.strip()}")
    return _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()


# El fichero pequeno. `noche.json` son 660 kB y cuesta 26 s de calculo; esto
# son ~1,5 kB y cuesta 0,1 s de raspado.
FICHERO_AHORA = "ahora.json"


def publicar_ahora(site: Site = NERPIO, *, root=None, repo: Path | None = None,
                   push: bool = True) -> str | None:
    """Solo los sensores del sitio, para que el panel este fresco sin rehacer nada.

    POR QUE UN SEGUNDO FICHERO. La previsión cambia cada 6 h -- es cuando llega
    modelo nuevo -- pero los sensores cambian cada minuto, y es lo que mira
    quien entra a las nueve de la noche a decidir si sube. Meterlos en
    `noche.json` obligaba a elegir entre un panel viejo o republicar 660 kB
    cada cuarto de hora: a 48 publicaciones diarias eso son 11 GB al ano de
    historial en un repo publico, por 1,5 kB de informacion nueva.

    `generado_utc` NO se toca aqui, y es deliberado: lo que se refresca son los
    sensores, no la prevision. Poner la hora de ahora encima de un modelo de
    hace cinco horas seria decir que es reciente cuando no lo es. Cada bloque
    lleva su propia marca y la pagina las lee por separado.
    """
    repo = repo or repo_path()
    if repo is None:
        return None

    from .webexport import _sensores

    contenido = {
        "leido_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "sensores": _sensores(site, root),
    }
    contenido, texto = _volcar(contenido, indent=1)
    destino = repo / FICHERO_AHORA
    if destino.exists():
        try:
            previo = json.loads(destino.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previo = None
        # Mismo criterio que con la noche: se compara SIN la hora de lectura,
        # o el historial seria un latido diciendo lo mismo 48 veces al dia.
        if previo is not None and previo.get("sensores") == contenido["sensores"]:
            return None

    destino.write_text(texto, encoding="utf-8")
    _git(repo, "add", FICHERO_AHORA)
    if _git(repo, "diff", "--cached", "--quiet").returncode == 0:
        return None
    _git(repo, "commit", "-m", f"Sensores de {contenido['leido_utc']}")
    if push:
        _git(repo, "pull", "--rebase", "--autostash")
        subido = _git(repo, "push")
        if subido.returncode != 0:
            raise RuntimeError(f"sensores sin subir: {subido.stderr.strip()}")
    return _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()


# El campo de nubes del mapa. Aparte de `noche.json` por la misma razon que
# `ahora.json`, solo que al reves: este no cambia MAS deprisa que la noche,
# cambia al mismo ritmo -- una pasada de modelo -- pero son 91 kB que no le
# hacen falta a nadie que solo quiera el veredicto. Meterlo dentro habria
# subido el fichero grande de 800 kB a 890 para quien entra desde el movil a
# ver si puede abrir el techo.
FICHERO_NUBES = "nubes.json"


def publicar_nubes(site: Site = NERPIO, *, repo: Path | None = None,
                   push: bool = True, payload: dict | None = None) -> str | None:
    """El campo de nubes de MAPA, al repo de datos.

    Misma regla de silencio que los otros dos: si el contenido no ha cambiado,
    no se commitea. Aqui casi siempre cambiara -- es una prevision nueva -- pero
    la comprobacion no sobra: cuando el proveedor repite pasada porque la suya
    aun no ha salido, el fichero es identico, y un commit diciendo lo mismo es
    ruido en un historial que existe para poder auditar que dijimos y cuando.
    """
    repo = repo or repo_path()
    if repo is None:
        return None

    if payload is None:
        from .cloudmap import build
        payload, _gasto = build(site)

    payload, texto = _volcar(payload, separators=(",", ":"))
    destino = repo / FICHERO_NUBES
    if destino.exists():
        try:
            previo = json.loads(destino.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previo = None
        if previo is not None and _significant(previo) == _significant(payload):
            return None

    # Sin `indent`: son 465 caracteres por linea de campo y 49 horas por
    # campo. Indentado esto pasa de 91 kB a mas de 300 sin anadir NADA legible
    # -- nadie va a leer a mano una cadena de 465 caracteres -- y el repo es
    # publico y se reescribe cuatro veces al dia.
    destino.write_text(texto, encoding="utf-8")
    _git(repo, "add", FICHERO_NUBES)
    if _git(repo, "diff", "--cached", "--quiet").returncode == 0:
        return None
    _git(repo, "commit", "-m", f"Nubes de mapa de {payload.get('generado_utc', '')}")
    if push:
        _git(repo, "pull", "--rebase", "--autostash")
        subido = _git(repo, "push")
        if subido.returncode != 0:
            raise RuntimeError(f"nubes sin subir: {subido.stderr.strip()}")
    return _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()


# La salud del producto y sus ultimas notas, para que la web pueda pintar
# "como vamos" (26-10-2026). Fichero aparte por lo mismo que `ahora.json`: cambia
# a otro ritmo que la prevision y pesa ~10 kB que no necesita quien solo quiere
# el veredicto. Formato estable en docs/aprendizaje_continuo.md.
FICHERO_MARCADOR = "marcador.json"


def publicar_marcador(*, payload: dict, repo: Path | None = None,
                      push: bool = True) -> str | None:
    """`marcador.json` al repo de datos, SOLO si cambio algo que importa.

    El bloque se calcula en cada pasada y lleva la edad de cada sensor, que
    cambia siempre: comparar con eso dentro haria un commit cada media hora. Se
    compara sin las horas ni las edades (`health.significant`), asi que el
    historial guarda cuando cambio un nivel o una cifra diaria, no cada latido.
    """
    from .health import significant
    repo = repo or repo_path()
    if repo is None:
        return None
    payload, texto = _volcar(payload, indent=1)
    destino = repo / FICHERO_MARCADOR
    if destino.exists():
        try:
            previo = json.loads(destino.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previo = None
        if previo is not None and significant(previo) == significant(payload):
            return None
    destino.write_text(texto, encoding="utf-8")
    _git(repo, "add", FICHERO_MARCADOR)
    if _git(repo, "diff", "--cached", "--quiet").returncode == 0:
        return None
    _git(repo, "commit", "-m", f"Marcador de {payload.get('generado_utc', '')}")
    if push:
        _git(repo, "pull", "--rebase", "--autostash")
        subido = _git(repo, "push")
        if subido.returncode != 0:
            raise RuntimeError(f"marcador sin subir: {subido.stderr.strip()}")
    return _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=None)
    parser.add_argument("--nights", type=int, default=2)
    parser.add_argument("--no-push", action="store_true")
    parser.add_argument("--nubes", action="store_true",
                        help="publica tambien el campo de nubes del mapa")
    args = parser.parse_args()

    repo = args.repo or repo_path()
    if repo is None:
        print(f"[webpublish] sin repo de datos ({ENV_VAR} o {DEFAULT_REPO}): no se publica")
        return
    commit = publish(nights=args.nights, repo=repo, push=not args.no_push)
    print(f"[webpublish] {commit}" if commit
          else "[webpublish] la prevision no ha cambiado: nada que publicar")
    if args.nubes:
        nubes = publicar_nubes(repo=repo, push=not args.no_push)
        print(f"[webpublish] nubes {nubes}" if nubes
              else "[webpublish] el campo de nubes no ha cambiado")


if __name__ == "__main__":
    main()
