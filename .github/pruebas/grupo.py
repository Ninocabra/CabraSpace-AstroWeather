"""Una parte de la bateria: `grupo.py <i> <n> [opciones de pytest]`.

Entre las n partes esta cada prueba una vez, menos las de `APART`: piden photutils o
apscheduler, que el colector no lleva a proposito. Van en su propio trabajo (`pruebas.yml`),
que las saca de aqui: `grupo.py --aparte`.
"""

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# Minutos en GitHub: se reparten prueba a prueba.
SLOW = ("tests/test_gitclone.py", "tests/test_webexport.py", "tests/test_formula_capas.py")
EARLY = ("tests/test_scrape_astrocamp.py", "tests/test_site_now.py")     # fijan la hora al importarse
APART = ("tests/test_fwhm.py", "tests/test_scheduler.py::test_jobs_never_overlap_themselves",
         "tests/test_scheduler.py::test_la_hora_utc_de_un_trabajo_es_utc_de_verdad")
PYTEST = [sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider"]

if sys.argv[1] == "--aparte":
    sys.exit(subprocess.run([*PYTEST, *sys.argv[2:], *APART], cwd=REPO).returncode)
part, parts = int(sys.argv[1]), int(sys.argv[2])
files = sorted((p for p in (REPO / "tests").glob("test_*.py") if f"tests/{p.name}" not in SLOW + APART),
               key=lambda p: (-len(p.read_text(encoding="utf-8")), p.name))
mine = []
for i, path in enumerate(files):         # en serpiente: reparte grandes y chicos
    turn, place = divmod(i, parts)
    if part == (place if turn % 2 == 0 else parts - 1 - place):
        mine.append(f"tests/{path.name}")
mine.sort(key=lambda name: name not in EARLY)
listed = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", *SLOW], cwd=REPO,
                        capture_output=True, text=True, encoding="utf-8")
ids = [line.strip() for line in listed.stdout.splitlines() if "::" in line]
if not ids:
    sys.exit(f"no se han encontrado las pruebas de {SLOW}:\n{listed.stdout}{listed.stderr}")
sys.exit(subprocess.run([*PYTEST, "--durations=5", *(f"--deselect={name}" for name in APART), *sys.argv[3:],
                         *mine, *ids[part::parts]], cwd=REPO).returncode)
