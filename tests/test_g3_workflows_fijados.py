# -*- coding: utf-8 -*-
"""G3 (auditoria del 02-12-2026): nada que se ejecute en el runner se mueve solo.

Un tag (`@v5`) lo puede mover quien controle el repo de la accion; un SHA no.
Y `pip install requests pyarrow numpy` sin version mete en un job con
`contents: write` lo que haya publicado hoy cualquiera de las tres.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
WORKFLOWS = RAIZ / ".github" / "workflows"
SHA = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")


def _pasos(fichero):
    flujo = yaml.safe_load((WORKFLOWS / fichero).read_text(encoding="utf-8"))
    for trabajo in flujo["jobs"].values():
        yield from trabajo["steps"]


def test_toda_accion_externa_va_fijada_a_un_sha_de_40_caracteres():
    vistas = 0
    for fichero in sorted(p.name for p in WORKFLOWS.glob("*.yml")):
        for paso in _pasos(fichero):
            uses = paso.get("uses")
            if not uses or uses.startswith("./"):
                continue
            vistas += 1
            assert SHA.match(uses), f"{fichero}: `{uses}` no esta fijada a un SHA"
    assert vistas >= 8, "el test no esta mirando las acciones de verdad"


def test_la_version_queda_escrita_en_un_comentario():
    for fichero in WORKFLOWS.glob("*.yml"):
        for linea in fichero.read_text(encoding="utf-8").splitlines():
            if re.match(r"\s*(- )?uses: [^@\s]+@[0-9a-f]{40}", linea):
                assert re.search(r"#\s*v\d+\.\d+", linea), f"{fichero.name}: sin version: {linea.strip()}"


def test_el_checkout_del_propio_motor_en_el_colector_no_guarda_credenciales():
    pasos = list(_pasos("colector.yml"))
    motor = next(p for p in pasos if p.get("name") == "El motor")
    assert motor["with"]["persist-credentials"] is False
    # Los otros dos SI empujan con el token y lo necesitan en el .git/config.
    for nombre in ("El archivo (privado) -- es el disco que sobrevive a la pasada",
                   "El repo de datos (publico) -- donde sale el producto"):
        paso = next(p for p in pasos if p.get("name") == nombre)
        assert paso["with"].get("persist-credentials", True) is not False


def _requisitos():
    texto = (RAIZ / "requirements-colector.txt").read_text(encoding="utf-8")
    return {m.group(1).lower(): m.group(2)
            for m in re.finditer(r"^([A-Za-z0-9_.-]+)(~=[^\s#]+)", texto, re.M)}


def test_archivo_eps_instala_versiones_fijadas_iguales_a_las_del_colector():
    instala = next(p["run"] for p in _pasos("archivo-eps.yml")
                   if "pip install" in p.get("run", ""))
    paquetes = re.findall(r'"([A-Za-z0-9_.-]+)(~=[^"]+)"', instala)
    assert {n for n, _ in paquetes} == {"requests", "pyarrow", "numpy"}
    requisitos = _requisitos()
    for nombre, version in paquetes:
        assert requisitos[nombre.lower()] == version, nombre
    # y no queda ningun nombre suelto sin version
    sueltos = [t for t in re.sub(r'"[^"]*"', "", instala).split()[2:]
               if not t.startswith("-")]
    assert sueltos == [], sueltos


def test_dependabot_vigila_acciones_y_pip_cada_semana():
    config = yaml.safe_load((RAIZ / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert config["version"] == 2
    por_eco = {u["package-ecosystem"]: u for u in config["updates"]}
    assert set(por_eco) == {"github-actions", "pip"}
    for u in por_eco.values():
        assert u["schedule"]["interval"] == "weekly"
