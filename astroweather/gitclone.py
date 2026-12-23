"""Commitear y traer lo de arriba en un clon sin dejarlo nunca a medias (23-12-2026).

El 02-12-2026 una pasada a mano en el escritorio hizo `pull --rebase` sobre un
clon atrasado, choco en `noche.json` y nadie miro el resultado: el clon se quedo
a medias de un rebase tres semanas, con tres ficheros sin commitear dentro. Lo
usan `webpublish` (repo de datos) y `archivepush` (el archivo).

NO BASTA CON EL CODIGO DE SALIDA. Hay dos choques y git solo falla en uno:

1. Chocan los commits: codigo 1 y el rebase a medias.
2. Chocan los cambios SIN commitear que aparta `--autostash`: codigo **0**, la
   rama ya movida y marcas `<<<<<<<` dentro del fichero. Un `add -A` despues las
   commitea.

En los dos se deshace, se comprueba que ha quedado como estaba y se lanza.
"""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, NamedTuple

# Sin ventana de consola. `pythonw.exe` no tiene consola, asi que Windows le
# CREA una a cada proceso de consola que arranque: con el scheduler local en
# marcha, cada pasada abria un parpadeo de ventanas de git cada diez minutos, y
# el 31-08-2026 acabo siendo lo primero que se pregunto al ver la pantalla.
# `getattr` y no `subprocess.CREATE_NO_WINDOW` a secas: la bandera no existe
# fuera de Windows, y esto corre tambien en el runner de Actions, que es Linux.
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Lo que git deja en `.git` mientras algo esta a medias.
HALFWAY = {"rebase-merge": "un rebase", "rebase-apply": "un rebase", "MERGE_HEAD": "una fusion",
           "CHERRY_PICK_HEAD": "un cherry-pick", "REVERT_HEAD": "un revert"}


class CloneStuck(RuntimeError):
    """El clon ya estaba a medias de otra vez. No se toca: lo mira una persona."""


class PullFailed(RuntimeError):
    """No se pudo traer lo de arriba. No se ha subido nada."""


def run_git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(("git", "-C", str(repo)) + args, creationflags=SIN_VENTANA,
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          check=False)


def _git_dir(repo: Path) -> Path:
    found = run_git(repo, "rev-parse", "--absolute-git-dir")
    if found.returncode != 0:
        raise CloneStuck(f"git no puede leer {repo}: {found.stderr.strip()}")
    return Path(found.stdout.strip())


def rebase_in_progress(repo: Path) -> bool:
    git_dir = _git_dir(repo)
    return (git_dir / "rebase-merge").exists() or (git_dir / "rebase-apply").exists()


def conflicts(repo: Path) -> list[str]:
    """Los ficheros con un choque sin resolver."""
    return run_git(repo, "-c", "core.quotePath=false", "diff", "--name-only",
                   "--diff-filter=U").stdout.splitlines()


def require_settled(repo: Path) -> None:
    """Lanza `CloneStuck` si el clon esta a medias de otra vez.

    Se mira ANTES de escribir nada en el. No se arregla solo: deshacer un rebase
    que empezo otro puede tirar lo que esa persona ya habia resuelto, y un commit
    encima de una fusion a medias la cierra con nuestro nombre.
    """
    git_dir = _git_dir(repo)
    halfway = next((what for name, what in HALFWAY.items() if (git_dir / name).exists()), None)
    clash = conflicts(repo)
    if halfway:
        state = f"a medias de {halfway}"
    elif clash:
        state = f"con choques sin resolver ({', '.join(clash)})"
    elif run_git(repo, "symbolic-ref", "-q", "HEAD").returncode != 0:
        state = "fuera de toda rama (HEAD suelto)"
    else:
        return
    raise CloneStuck(f"{repo} ya estaba {state}: no se toca ni se publica. "
                     f'Mirarlo con `git -C "{repo}" status`')


@contextmanager
def _only_one(repo: Path) -> Iterator[None]:
    """Uno a la vez por clon; el sistema suelta el cerrojo si el proceso muere.

    La pasada a mano y el scheduler pueden coincidir en este PC, y deshacer lo
    propio seria entonces abortar el rebase de la otra o quitarle su commit.
    """
    with open(_git_dir(repo) / "astroweather-pull.lock", "a") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PullFailed(f"otra pasada esta commiteando o trayendo lo de arriba en {repo}: "
                             "se deja para la siguiente") from None
        yield


def read_text(path: Path) -> str | None:
    """El texto, o None si no existe. Sin distinguir LF de CRLF, que con
    `autocrlf` los cambia git al traer lo de arriba."""
    return path.read_text(encoding="utf-8") if path.exists() else None


@contextmanager
def own_commit(repo: Path, name: str, text: str, message: str,
               compared: str | None) -> Iterator[str]:
    """Commitea ese fichero y SOLO ese; si lo de dentro falla, no ha pasado.

    Da el commit, o "" si el fichero no cambia nada. Lo que otro tuviera en el
    indice se queda alli, no se publica con nuestro nombre. `compared` es lo que
    decia el fichero al decidir publicar (`read_text`): si ya dice otra cosa, lo ha
    publicado otro mientras tanto y taparlo seria hacerlo a ciegas.

    Dentro va el push. Un commit que no ha subido no se puede quedar: lo subia el
    trabajo siguiente, nadie lo anotaba, y el reintento veia el fichero igual y
    callaba (dos publicaciones del 04-11-2026 no estan en `night_publications`).
    """
    path = repo / name

    def put_back() -> bool:
        cleared = run_git(repo, "reset", "-q", "--", name).returncode == 0
        try:
            if old is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(old)
        except OSError:                             # bloqueado: que no tape por que se deshacia
            return False
        return cleared

    with _only_one(repo):
        if read_text(path) != compared:
            raise PullFailed(f"choca con lo de arriba en {name}, que se ha publicado mientras tanto. "
                             "No se sube nada; el reintento ya se compara con eso")
        parent = run_git(repo, "rev-parse", "-q", "--verify", "HEAD").stdout.strip()
        old = path.read_bytes() if path.exists() else None
        path.write_text(text, encoding="utf-8")
        result = run_git(repo, "add", "--", name)
        if result.returncode == 0:
            if run_git(repo, "diff", "--cached", "--quiet", "--", name).returncode == 0:
                yield ""
                return
            result = run_git(repo, "commit", "-m", message, "--", name)
        if result.returncode != 0:
            put_back()
            raise RuntimeError(f"no se pudo commitear {name}: {(result.stderr or result.stdout).strip()}")
        commit = run_git(repo, "rev-parse", "HEAD").stdout.strip()
        try:
            yield commit
        except BaseException as error:              # tambien Ctrl+C: el commit se quedaria igual
            # Solo si la rama sigue en NUESTRO commit: con otro encima, quitar el
            # nuestro seria quitarle el suyo a quien lo hizo.
            if run_git(repo, "update-ref", "HEAD", parent, commit).returncode == 0 and put_back():
                raise
            raise RuntimeError(f"{error}. OJO: no se ha podido dejar {repo} como estaba. Si el commit "
                               f"{commit[:7]} de {name} sigue ahi, lo subira el trabajo siguiente") from error


def reached_remote(repo: Path, commit: str) -> bool | None:
    """Si el remoto tiene ese commit; None si no se le puede preguntar.

    Un `push` puede decir que no y haber llegado: la conexion se corta despues de
    entregarlo. No vale con mirar la punta, que otro puede haber subido encima.
    """
    if run_git(repo, "fetch").returncode != 0:
        return None
    answer = run_git(repo, "merge-base", "--is-ancestor", commit, "@{upstream}").returncode
    return {0: True, 1: False}.get(answer)


class State(NamedTuple):
    """Como esta un clon: donde apunta y que hay sin commitear."""

    head: str
    branch: str
    contents: str       # arboles del disco y del indice; vacio si esta limpio


class _Undo:
    """Apunta como esta el clon al crearse; `failure` lo devuelve ahi."""

    def __init__(self, repo: Path):
        self.repo = repo
        self.before, self.saved = self._look()
        self.stash = self._stash_top()

    def _look(self) -> tuple[State, str]:
        """El estado, y el commit suelto que guarda lo que hay sin commitear.

        `stash create` lo apunta SIN tocar ni el disco ni la lista de stash. Los
        ficheros sin seguir no entran: git no los pisa, se niega antes.
        """
        made = run_git(self.repo, "stash", "create")
        if made.returncode != 0:
            raise PullFailed(f"{self.repo}: git no puede apartar lo que hay sin commitear, asi que "
                             f"no se intenta: {made.stderr.strip()}")
        saved = made.stdout.strip()
        return State(run_git(self.repo, "rev-parse", "HEAD").stdout.strip(),
                     run_git(self.repo, "symbolic-ref", "-q", "HEAD").stdout.strip(),
                     self._trees(saved) if saved else ""), saved

    def _trees(self, stash: str) -> str:
        return run_git(self.repo, "rev-parse", f"{stash}^{{tree}}", f"{stash}^2^{{tree}}").stdout

    def _stash_top(self) -> str:
        return run_git(self.repo, "rev-parse", "-q", "--verify", "refs/stash").stdout.strip()

    def _restore(self) -> bool:
        repo = self.repo
        if rebase_in_progress(repo):
            run_git(repo, "rebase", "--abort")      # devuelve la rama y lo no commiteado
        elif conflicts(repo):
            # El choque del autostash. Lo que habia esta en `saved` (y git lo ha
            # dejado ademas en la lista de stash): se puede limpiar el disco. Sin
            # choque no se mueve la rama: si no esta donde estaba, la movio otro.
            run_git(repo, "reset", "--hard", self.before.head)
            if self.saved:
                run_git(repo, "stash", "apply", self.saved)
        if rebase_in_progress(repo) or conflicts(repo):
            return False        # sin tocar el indice: es lo que parara a la pasada siguiente
        if self.saved:
            run_git(repo, "read-tree", f"{self.saved}^2")       # y el indice, igual que estaba
        if self._look()[0] != self.before:
            return False
        if self.saved and self._stash_top() != self.stash and self._top_is_our_autostash():
            return run_git(repo, "stash", "drop").returncode == 0   # la copia de git, ya devuelta
        return True

    def _top_is_our_autostash(self) -> bool:
        name = run_git(self.repo, "stash", "list", "-1", "--format=%gs").stdout.strip()
        return name == "autostash" and self._trees("refs/stash") == self.before.contents

    def failure(self, reason: str) -> PullFailed:
        """Deshace y devuelve el error que hay que lanzar."""
        try:
            restored = self._restore()
        except RuntimeError:                        # git ya no deja ni mirar
            restored = False
        if restored:
            after = "El clon queda como estaba, con lo suyo sin subir"
        else:
            after = "OJO: el clon NO ha quedado como estaba y hay que mirarlo a mano"
            if self.saved:
                run_git(self.repo, "stash", "store", "-m", "astroweather: antes del pull", self.saved)
                after += f"; lo que habia sin commitear se recupera con `git stash apply {self.saved}`"
        return PullFailed(f"no se pudo poner al dia {self.repo}: {reason}. {after}")


@contextmanager
def undoing(repo: Path) -> Iterator[None]:
    """Si lo de dentro falla, el clon vuelve a como estaba y se lanza `PullFailed`.

    Como estaba: el commit, la rama, el indice, lo no commiteado y la lista de
    stash. Si ya venia a medias, `CloneStuck` y no se toca.
    """
    with _only_one(repo):
        require_settled(repo)
        undo = _Undo(repo)
        try:
            yield
        except Exception as error:
            raise undo.failure(str(error)) from error


def pull_reason(repo: Path, result: subprocess.CompletedProcess) -> str:
    """Por que fallo, en una linea. Se llama ANTES de deshacer."""
    clash = conflicts(repo)
    if clash:
        return f"choca con lo de arriba en {', '.join(clash)}"
    lines = [line for line in result.stderr.splitlines() if line.startswith(("fatal:", "error:"))]
    return " ".join(lines or result.stderr.split("\n")[:1]) or "git no dice por que"


def pull_rebase(repo: Path) -> None:
    """`pull --rebase --autostash` que termina bien o no ha pasado.

    Si no puede, lanza: quien llama no llega al push.
    """
    with undoing(repo):
        result = run_git(repo, "pull", "--rebase", "--autostash")
        if result.returncode != 0 or conflicts(repo):
            raise PullFailed(pull_reason(repo, result))
