"""Una parte de la bateria: `grupo.py <i> <n> [opciones de pytest]`.

Entre las n partes esta cada prueba una vez, menos `test_fwhm.py`: pide photutils, que el
colector no lleva a proposito, y va en su propio trabajo (`pruebas.yml`).
"""

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SLOW = "tests/test_gitclone.py"          # clona repositorios: se reparte prueba a prueba
EARLY = ("tests/test_scrape_astrocamp.py", "tests/test_site_now.py")     # fijan la hora al importarse

APART = "tests/test_fwhm.py"
HEAVY = ("test_webexport.py", "test_formula_capas.py", "test_roof.py")       # minutos en GitHub: una por parte

part, parts = int(sys.argv[1]), int(sys.argv[2])
files = sorted((p for p in (REPO / "tests").glob("test_*.py") if f"tests/{p.name}" not in (SLOW, APART)),
               key=lambda p: (p.name not in HEAVY, -len(p.read_text(encoding="utf-8")), p.name))
mine = []
for i, path in enumerate(files):         # en serpiente: reparte grandes y chicos
    turn, place = divmod(i, parts)
    if part == (place if turn % 2 == 0 else parts - 1 - place):
        mine.append(f"tests/{path.name}")
mine.sort(key=lambda name: name not in EARLY)
listed = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", SLOW], cwd=REPO,
                        capture_output=True, text=True, encoding="utf-8")
ids = [line.strip() for line in listed.stdout.splitlines() if "::" in line]
if not ids:
    sys.exit(f"no se han encontrado las pruebas de {SLOW}:\n{listed.stdout}{listed.stderr}")
sys.exit(subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                         "--durations=5", *sys.argv[3:], *mine, *ids[part::parts]], cwd=REPO).returncode)
