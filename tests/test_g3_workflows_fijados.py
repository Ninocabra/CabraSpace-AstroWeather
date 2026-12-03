# -*- coding: utf-8 -*-
"""G3 (auditoria del 02-12-2026): nada que se ejecute en el runner se mueve solo.

Un tag (`@v5`) lo puede mover quien controle el repo de la accion; un SHA no.
Y `pip install requests pyarrow numpy` sin version mete en un job con
`contents: write` lo que haya publicado hoy cualquiera de las tres.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import yaml
from packaging.specifiers import SpecifierSet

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
    vistas = 0
    for fichero in WORKFLOWS.glob("*.yml"):
        for linea in fichero.read_text(encoding="utf-8").splitlines():
            if re.match(r"\s*(- )?uses: [^@\s]+@[0-9a-f]{40}", linea):
                vistas += 1
                assert re.search(r"#\s*v\d+\.\d+", linea), f"{fichero.name}: sin version: {linea.strip()}"
    assert vistas >= 8, "el test no esta mirando ningun `uses:` (pasaba en vacio)"


def test_el_checkout_del_propio_motor_en_el_colector_no_guarda_credenciales():
    pasos = list(_pasos("colector.yml"))
    motor = next(p for p in pasos if p.get("name") == "El motor")
    assert motor["with"]["persist-credentials"] is False
    # Los otros dos SI empujan con el token y lo necesitan en el .git/config.
    for nombre in ("El archivo (privado) -- es el disco que sobrevive a la pasada",
                   "El repo de datos (publico) -- donde sale el producto"):
        paso = next(p for p in pasos if p.get("name") == nombre)
        assert paso["with"].get("persist-credentials", True) is not False


PIN3 = re.compile(r"^[A-Za-z0-9_.-]+(~=|==)\d+\.\d+\.\d+$")


def _requisitos(fichero):
    """{nombre: especificador} de un requirements; falla si una linea no es un pin."""
    out = {}
    for linea in (RAIZ / fichero).read_text(encoding="utf-8").splitlines():
        linea = linea.split("#")[0].strip()
        if not linea:
            continue
        assert PIN3.match(linea), f"{fichero}: `{linea}` no esta fijado con tres componentes"
        m = re.match(r"^([A-Za-z0-9_.-]+)(.*)$", linea)
        out[m.group(1).lower()] = m.group(2)
    return out


def _pip_installs():
    """(fichero, paso, argumentos de cada `pip install`) de todos los workflows."""
    for fichero in sorted(p.name for p in WORKFLOWS.glob("*.yml")):
        for paso in _pasos(fichero):
            for linea in paso.get("run", "").splitlines():
                if "pip install" in linea:
                    yield fichero, shlex.split(linea.split("pip install", 1)[1])


def test_requirements_fijados_con_tres_componentes():
    """`~=2.34` admite 2.99 (PEP 440): el minor solo queda fijo con `~=2.34.2`."""
    assert len(_requisitos("requirements-colector.txt")) >= 10
    assert len(_requisitos("requirements-eps.txt")) == 3
    assert SpecifierSet("~=2.34").contains("2.99")          # el control: el error existe
    assert not SpecifierSet("~=2.34.2").contains("2.99")


def test_todo_pip_install_es_un_pin_o_un_requirements_fijado():
    vistos = 0
    for fichero, args in _pip_installs():
        vistos += 1
        if "-r" in args:
            i = args.index("-r")
            assert (RAIZ / args[i + 1]).is_file(), args
            args = args[:i] + args[i + 2:]
        for a in args:
            if a.startswith("-"):
                continue
            assert PIN3.match(a), f"{fichero}: `{a}` instalado sin fijar a X.Y.Z"
    assert vistos >= 2, "el test no esta viendo los pip install de verdad"


def test_archivo_eps_instala_requirements_eps_con_las_versiones_del_colector():
    args = next(a for f, a in _pip_installs() if f == "archivo-eps.yml")
    assert args[args.index("-r") + 1] == "requirements-eps.txt"
    eps = _requisitos("requirements-eps.txt")
    assert set(eps) == {"requests", "pyarrow", "numpy"}
    colector = _requisitos("requirements-colector.txt")
    for nombre, version in eps.items():
        assert colector[nombre] == version, nombre


def test_archivo_eps_tiene_tope_de_tiempo_y_python_del_colector():
    flujo = yaml.safe_load((WORKFLOWS / "archivo-eps.yml").read_text(encoding="utf-8"))
    job = flujo["jobs"]["archivar"]
    assert 0 < job["timeout-minutes"] <= 15
    py = lambda f: next(p["with"]["python-version"] for p in _pasos(f) if "setup-python" in p.get("uses", ""))
    assert py("archivo-eps.yml") == py("colector.yml")


def test_dependabot_vigila_acciones_y_pip_cada_semana():
    config = yaml.safe_load((RAIZ / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert config["version"] == 2
    por_eco = {u["package-ecosystem"]: u for u in config["updates"]}
    assert set(por_eco) == {"github-actions", "pip"}
    for u in por_eco.values():
        assert u["schedule"]["interval"] == "weekly"
