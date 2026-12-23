"""El cerrojo de `gitclone`, con procesos de verdad: uno entra, el otro no, y si el primero
muere de golpe el siguiente entra. En Linux es `fcntl`; en Windows, `msvcrt`.

`cerrojo.py` sale 0 si todo va bien. `cerrojo.py --roto` le quita el cerrojo al segundo:
tiene que salir 1, o esta prueba no sabria ver un cerrojo que no cierra.
"""

import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from astroweather import gitclone  # noqa: E402


def child(clone, seconds, broken):
    if broken:
        name, call = ("msvcrt", "locking") if sys.platform == "win32" else ("fcntl", "flock")
        setattr(__import__(name), call, lambda *a: None)
    try:
        with gitclone._only_one(Path(clone)):
            print("DENTRO", flush=True)
            time.sleep(float(seconds))
    except gitclone.PullFailed:
        print("FUERA", flush=True)


def start(clone, seconds, broken=False):
    return subprocess.Popen([sys.executable, __file__, "--hijo", str(clone), str(seconds), str(int(broken))],
                            stdout=subprocess.PIPE, text=True)


if sys.argv[1:2] == ["--hijo"]:
    child(sys.argv[2], sys.argv[3], sys.argv[4] == "1")
    sys.exit()

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    subprocess.run(["git", "init", "-q", folder], check=True)
    first = start(folder, 60)
    seen = [first.stdout.readline().strip()]
    second = start(folder, 0, broken="--roto" in sys.argv)
    seen.append(second.communicate(timeout=60)[0].strip())
    first.kill()
    first.wait()
    third = start(folder, 0)
    seen.append(third.communicate(timeout=60)[0].strip())
print(sys.platform, "| el primero, el segundo a la vez, y otro tras matar al primero:", seen)
sys.exit(seen != ["DENTRO", "FUERA", "DENTRO"])
