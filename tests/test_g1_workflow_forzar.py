# -*- coding: utf-8 -*-
"""G1 (auditoria del 02-12-2026): el input `forzar` del workflow no se ejecuta.

Antes el input se interpolaba con `${{ github.event.inputs.forzar ... }}` DENTRO
del `run:`, asi que GitHub lo pegaba como texto en el script de bash ANTES de
ejecutarlo: quien pudiera lanzar `workflow_dispatch` (el PAT de cron-job.org,
con `Actions: write`) ejecutaba lo que quisiera con todos los secretos del job
en el entorno. Ahora el input viaja en una variable de entorno, se trocea sin
evaluar nada y cada trabajo se comprueba contra una lista blanca.

Lo que se prueba es el script REAL del paso, extraido del YAML, con un
`python` falso en el PATH que solo anota con que argumentos lo llamaron.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

from astroweather.scheduler import JOBS

RAIZ = Path(__file__).resolve().parent.parent
WORKFLOWS = RAIZ / ".github" / "workflows"
BASH = shutil.which("bash")

requiere_bash = pytest.mark.skipif(BASH is None, reason="sin bash no se puede probar el paso")


def _workflow(nombre):
    return yaml.safe_load((WORKFLOWS / nombre).read_text(encoding="utf-8"))


def _paso_una_pasada() -> dict:
    pasos = _workflow("colector.yml")["jobs"]["recoger"]["steps"]
    return next(p for p in pasos if p.get("name") == "Una pasada")


def _lista_blanca(script: str) -> set[str]:
    m = re.search(r"validos=\(([^)]*)\)", script)
    assert m, "el paso no declara su lista blanca `validos=(...)`"
    return set(m.group(1).split())


def _ejecutar(tmp_path, forzar, ficheros=(), script=None):
    """Corre el script del paso con FORZAR=forzar y un `python` falso.

    `forzar=None` = la variable ni existe en el entorno. El `python` falso y su
    registro viven FUERA del cwd, y el cwd solo tiene `ficheros`: asi un `*` sin
    proteger se expande a lo que el test decida, no a restos del propio montaje.
    """
    script = script if script is not None else _paso_una_pasada()["run"]
    falso = tmp_path / "bin"
    falso.mkdir()
    cwd = tmp_path / "trabajo"
    cwd.mkdir()
    for f in ficheros:
        (cwd / f).write_text("", encoding="utf-8")
    registro = tmp_path / "llamadas.txt"
    py = falso / "python"
    py.write_text('#!/usr/bin/env bash\nprintf "LLAMADO:" >> "%s"\n'
                  'for a in "$@"; do printf " [%%s]" "$a" >> "%s"; done\n'
                  'echo >> "%s"\n' % (registro, registro, registro), encoding="utf-8")
    py.chmod(py.stat().st_mode | stat.S_IEXEC)
    env = dict(os.environ, PATH=f"{falso}{os.pathsep}{os.environ['PATH']}")
    env.pop("FORZAR", None)
    if forzar is not None:
        env["FORZAR"] = forzar
    proc = subprocess.run([BASH, "-e", "-c", script], env=env, cwd=cwd,
                          capture_output=True, text=True)
    llamadas = registro.read_text(encoding="utf-8") if registro.exists() else ""
    return proc, llamadas


def test_el_input_no_se_interpola_en_ningun_run_de_ningun_workflow():
    for fichero in WORKFLOWS.glob("*.yml"):
        flujo = _workflow(fichero.name)
        for trabajo in flujo["jobs"].values():
            for paso in trabajo["steps"]:
                run = paso.get("run", "")
                assert "github.event" not in run and "inputs." not in run, \
                    f"{fichero.name}: `{paso.get('name')}` interpola una entrada en el run"


def test_el_input_llega_por_env():
    paso = _paso_una_pasada()
    assert "github.event.inputs.forzar" in paso["env"]["FORZAR"]


def test_la_lista_blanca_es_exactamente_los_trabajos_del_colector():
    """Si se anade un trabajo y no se anade aqui, `--forzar` lo rechazaria."""
    assert _lista_blanca(_paso_una_pasada()["run"]) == set(JOBS)


@requiere_bash
def test_sin_forzar_se_llama_sin_argumentos(tmp_path):
    proc, llamadas = _ejecutar(tmp_path, "")
    assert proc.returncode == 0, proc.stderr
    assert llamadas.strip() == "LLAMADO: [-m] [astroweather.colector]"


@requiere_bash
def test_un_trabajo_valido_pasa_como_argumentos_separados(tmp_path):
    proc, llamadas = _ejecutar(tmp_path, "aerosol")
    assert proc.returncode == 0, proc.stderr
    assert llamadas.strip() == "LLAMADO: [-m] [astroweather.colector] [--forzar] [aerosol]"


@requiere_bash
def test_varios_trabajos_validos_con_espacios_raros(tmp_path):
    proc, llamadas = _ejecutar(tmp_path, "  aerosol   nubes\tsalud ")
    assert proc.returncode == 0, proc.stderr
    assert llamadas.strip() == ("LLAMADO: [-m] [astroweather.colector] [--forzar] "
                                "[aerosol] [nubes] [salud]")


@requiere_bash
def test_con_forzar_ausente_del_entorno_se_llama_sin_argumentos(tmp_path):
    proc, llamadas = _ejecutar(tmp_path, None)
    assert proc.returncode == 0, proc.stderr
    assert llamadas.strip() == "LLAMADO: [-m] [astroweather.colector]"


HOSTILES = [
    "x; echo PWNED",
    "aerosol; echo PWNED",
    "aerosol\necho PWNED",
    "$(echo PWNED)",
    "`echo PWNED`",
    "aerosol && echo PWNED",
    "aerosol | echo PWNED",
    "aerosol --only",
    "'; echo PWNED; '",
    "::error::inyeccion",
    "trabajo_que_no_existe",
    "-e",
    "--forzar",
    "-*",
]

# Nombres de fichero que, si el `*` se expandiera, SERIAN trabajos validos o
# banderas: un glob sin proteger los convertiria en argumentos legitimos.
FICHEROS_TRAMPA = ["salud", "sensores", "aerosol", "-e", "--forzar", "a.yml", "a.yaml"]
# (glob, ficheros del cwd). Los que expanden SOLO a nombres validos son los que
# discriminan (sin `set -f` se cuelan); `*.yml`/`*.yaml` solo pueden expandir a
# nombres invalidos y se quedan como prueba de comportamiento.
GLOBS = [("*", ["salud", "sensores"]), ("sal*", ["salud"]), ("s*", ["salud"]),
         ("?????", ["salud"]), ("[a-s]*", ["salud"]), ("*", FICHEROS_TRAMPA),
         ("*.yml", ["a.yml", "salud"]), ("*.yaml", ["a.yaml", "salud"])]


def _sin_set_f(script: str) -> str:
    return "\n".join(l for l in script.splitlines() if l.strip().split("#")[0].strip() not in ("set -f", "set +f"))


def _rechazado(proc, llamadas):
    salida = proc.stdout + proc.stderr
    assert proc.returncode != 0, salida
    assert "PWNED" not in salida            # ni ejecutado ni repetido en el mensaje
    assert llamadas == "", "el colector NO debe llegar a lanzarse"
    assert "::error::inyeccion" not in salida


@requiere_bash
@pytest.mark.parametrize("hostil", HOSTILES)
def test_lo_hostil_o_desconocido_se_rechaza_sin_ejecutar_nada(tmp_path, hostil):
    _rechazado(*_ejecutar(tmp_path, hostil, ficheros=FICHEROS_TRAMPA))


@requiere_bash
@pytest.mark.parametrize("glob,ficheros", GLOBS)
def test_un_glob_no_se_expande_aunque_exista_un_fichero_valido(tmp_path, glob, ficheros):
    """Con `salud` en el cwd, `sal*` expandido seria un trabajo valido: solo `set -f` lo impide."""
    _rechazado(*_ejecutar(tmp_path, glob, ficheros=ficheros))


@requiere_bash
def test_control_sin_set_f_el_glob_si_se_colaria(tmp_path):
    """El instrumento: sin `set -f` el mismo caso SE COLARIA (si no, el test de arriba no discrimina)."""
    script = _paso_una_pasada()["run"]
    assert "set -f" in script
    proc, llamadas = _ejecutar(tmp_path, "sal*", ficheros=["salud"], script=_sin_set_f(script))
    assert proc.returncode == 0 and "[--forzar] [salud]" in llamadas, (proc.stdout, proc.stderr, llamadas)
