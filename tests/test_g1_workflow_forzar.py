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

pytestmark = pytest.mark.skipif(BASH is None, reason="sin bash no se puede probar el paso")


def _workflow(nombre):
    return yaml.safe_load((WORKFLOWS / nombre).read_text(encoding="utf-8"))


def _paso_una_pasada() -> dict:
    pasos = _workflow("colector.yml")["jobs"]["recoger"]["steps"]
    return next(p for p in pasos if p.get("name") == "Una pasada")


def _lista_blanca(script: str) -> set[str]:
    m = re.search(r"validos=\(([^)]*)\)", script)
    assert m, "el paso no declara su lista blanca `validos=(...)`"
    return set(m.group(1).split())


def _ejecutar(tmp_path, forzar):
    """Corre el script del paso con FORZAR=forzar y un `python` falso."""
    script = _paso_una_pasada()["run"]
    falso = tmp_path / "bin"
    falso.mkdir()
    registro = tmp_path / "llamadas.txt"
    py = falso / "python"
    py.write_text('#!/usr/bin/env bash\nprintf "LLAMADO:" >> "%s"\n'
                  'for a in "$@"; do printf " [%%s]" "$a" >> "%s"; done\n'
                  'echo >> "%s"\n' % (registro, registro, registro), encoding="utf-8")
    py.chmod(py.stat().st_mode | stat.S_IEXEC)
    env = dict(os.environ, FORZAR=forzar, PATH=f"{falso}{os.pathsep}{os.environ['PATH']}")
    proc = subprocess.run([BASH, "-e", "-c", script], env=env, cwd=tmp_path,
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


def test_sin_forzar_se_llama_sin_argumentos(tmp_path):
    proc, llamadas = _ejecutar(tmp_path, "")
    assert proc.returncode == 0, proc.stderr
    assert llamadas.strip() == "LLAMADO: [-m] [astroweather.colector]"


def test_un_trabajo_valido_pasa_como_argumentos_separados(tmp_path):
    proc, llamadas = _ejecutar(tmp_path, "aerosol")
    assert proc.returncode == 0, proc.stderr
    assert llamadas.strip() == "LLAMADO: [-m] [astroweather.colector] [--forzar] [aerosol]"


def test_varios_trabajos_validos_con_espacios_raros(tmp_path):
    proc, llamadas = _ejecutar(tmp_path, "  aerosol   nubes\tsalud ")
    assert proc.returncode == 0, proc.stderr
    assert llamadas.strip() == ("LLAMADO: [-m] [astroweather.colector] [--forzar] "
                                "[aerosol] [nubes] [salud]")


@pytest.mark.parametrize("hostil", [
    "x; echo PWNED",
    "aerosol; echo PWNED",
    "aerosol\necho PWNED",
    "$(echo PWNED)",
    "`echo PWNED`",
    "aerosol && echo PWNED",
    "aerosol | echo PWNED",
    "*",
    "aerosol --only",
    "'; echo PWNED; '",
    "::error::inyeccion",
    "trabajo_que_no_existe",
])
def test_lo_hostil_o_desconocido_se_rechaza_sin_ejecutar_nada(tmp_path, hostil):
    proc, llamadas = _ejecutar(tmp_path, hostil)
    assert proc.returncode != 0
    assert "PWNED" not in proc.stdout        # ni ejecutado ni repetido en el mensaje
    assert llamadas == "", "el colector NO debe llegar a lanzarse"
    # y el mensaje no devuelve el texto crudo (ni comandos de workflow `::...`)
    assert "::error::inyeccion" not in proc.stdout + proc.stderr
