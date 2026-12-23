"""Un `pull --rebase` que choca no puede dejar el clon a medias (23-12-2026).

El 02-12-2026 una pasada a mano choco en `noche.json`, nadie miro el resultado y
el repo de datos de este PC se quedo tres semanas a medias de un rebase. Aqui los
choques son DE VERDAD: un remoto y dos clones en una carpeta temporal.
"""

import json
import shutil
import subprocess
import sys

import pytest

from astroweather import archivepush, gitclone, webpublish

FILES = ("noche.json", "ahora.json", "nubes.json", "marcador.json", "notas.txt", "otro.txt")


def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                          text=True, check=check).stdout.strip()


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """Un remoto y dos clones ya montados: se copian en cada prueba, que montarlos
    cuesta 15 procesos de git. La ruta del remoto es relativa para que la copia
    hable con SU remoto y no con el de la plantilla."""
    root = tmp_path_factory.mktemp("template")
    remote = root / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    for name in ("other", "mine"):
        clone = root / name
        subprocess.run(["git", "clone", "-q", str(remote), str(clone)], check=True, capture_output=True)
        for key, value in (("user.email", "t@example.com"), ("user.name", name),
                           ("core.autocrlf", "false"), ("remote.origin.url", "../remote.git")):
            git(clone, "config", key, value)
        if name == "other":
            for file in FILES:
                (clone / file).write_text('{"v": "base"}\n')
            git(clone, "add", "-A")
            git(clone, "commit", "-qm", "base")
            git(clone, "push", "-q", "origin", "main")
    return root


@pytest.fixture
def clones(template, tmp_path):
    """`mine` es el clon que publica; `other` es la otra maquina."""
    shutil.copytree(template, tmp_path, dirs_exist_ok=True)
    return {name: tmp_path / name for name in ("other", "mine")}


def push_from_other(clones, file, text='{"v": "de la otra maquina"}\n'):
    (clones["other"] / file).write_text(text)
    git(clones["other"], "add", "-A")
    git(clones["other"], "commit", "-qm", f"otra: {file}")
    git(clones["other"], "push", "-q")
    return git(clones["other"], "rev-parse", "HEAD")


def commit_mine(clones, file, text='{"v": "mio"}\n'):
    (clones["mine"] / file).write_text(text)
    git(clones["mine"], "add", file)
    git(clones["mine"], "commit", "-qm", f"mio: {file}")


def leave_unsaved_work(repo):
    """Un fichero tocado, otro en el indice Y tocado despues, y uno sin seguir."""
    (repo / "notas.txt").write_text("sin guardar\n")
    (repo / "otro.txt").write_text("en el indice\n")
    git(repo, "add", "otro.txt")
    (repo / "otro.txt").write_text("en el indice y tocado despues\n")
    (repo / "suelto.txt").write_text("sin seguir\n")


def snapshot(repo):
    """Todo lo que no puede cambiar: commit, rama, indice, disco y stash."""
    return {
        "head": git(repo, "rev-parse", "HEAD"),
        "rama": git(repo, "symbolic-ref", "-q", "HEAD", check=False),
        "status": git(repo, "status", "--porcelain"),
        "indice": git(repo, "ls-files", "-s"),
        "disco": {p.name: p.read_bytes() for p in repo.iterdir() if p.is_file()},
        "stash": git(repo, "stash", "list", "--format=%H"),
        "a medias": gitclone.rebase_in_progress(repo),
    }


def remote_head(clones):
    return git(clones["other"], "ls-remote", "origin", "refs/heads/main").split()[0]


def _ahora(repo, monkeypatch):
    monkeypatch.setattr("astroweather.webexport._sensores", lambda *a, **k: {"cielo": 21.5})
    return webpublish.publicar_ahora(repo=repo)


PAYLOAD = {"generado_utc": "2026-12-23T12:00:00+00:00", "v": "lo nuevo"}
PUBLISHERS = {
    "noche.json": lambda repo, mp: webpublish.publish(repo=repo, payload=dict(PAYLOAD)),
    "ahora.json": _ahora,
    "nubes.json": lambda repo, mp: webpublish.publicar_nubes(repo=repo, payload=dict(PAYLOAD)),
    "marcador.json": lambda repo, mp: webpublish.publicar_marcador(
        repo=repo, payload={**PAYLOAD, "salud": {"nivel": "ok"}}),
}
each_publisher = pytest.mark.parametrize("file", PUBLISHERS)


# --- los cuatro publicadores -------------------------------------------------

@each_publisher
def test_a_clash_is_undone_not_pushed_and_said(clones, monkeypatch, file):
    mine = clones["mine"]
    theirs = push_from_other(clones, file)
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match=f"choca con lo de arriba en {file}.*queda como estaba"):
        PUBLISHERS[file](mine, monkeypatch)

    after = snapshot(mine)
    assert after["a medias"] is False and after["rama"] == "refs/heads/main"
    # El commit propio sigue ahi, encima de donde estaba, y SOLO con lo publicado.
    assert git(mine, "rev-parse", "HEAD~1") == before["head"]
    assert git(mine, "show", "--name-only", "--format=", "HEAD") == file
    assert (mine / file).read_bytes() != before["disco"][file]
    # Y lo que habia sin guardar, igual.
    assert after["status"] == before["status"] and after["stash"] == ""
    assert {k: v for k, v in after["disco"].items() if k != file} == \
           {k: v for k, v in before["disco"].items() if k != file}
    assert remote_head(clones) == theirs


@each_publisher
def test_a_clone_already_halfway_is_not_touched(clones, monkeypatch, file):
    """Como estaba `AstroWeather-Data` del 02-12 al 23-12."""
    mine = clones["mine"]
    commit_mine(clones, "notas.txt")
    theirs = push_from_other(clones, "notas.txt")
    git(mine, "pull", "--rebase", check=False)
    before = snapshot(mine)
    assert before["a medias"]

    with pytest.raises(gitclone.CloneStuck, match="a medias de un rebase"):
        PUBLISHERS[file](mine, monkeypatch)
    assert snapshot(mine) == before
    assert remote_head(clones) == theirs


@each_publisher
def test_without_a_clash_it_still_rebases_and_pushes(clones, monkeypatch, file):
    mine = clones["mine"]
    theirs = push_from_other(clones, "otro.txt")
    (mine / "notas.txt").write_text("sin guardar\n")

    assert PUBLISHERS[file](mine, monkeypatch)
    assert remote_head(clones) == git(mine, "rev-parse", "HEAD")
    assert git(mine, "rev-parse", "HEAD~1") == theirs
    assert (mine / "notas.txt").read_text() == "sin guardar\n"


def _half_merge(repo):
    git(repo, "checkout", "-qb", "aparte")
    (repo / "otro.txt").write_text("de una fusion a medias\n")
    git(repo, "commit", "-qam", "aparte")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "--no-commit", "--no-ff", "aparte")


def _half_revert(repo):
    (repo / "otro.txt").write_text("para deshacer\n")
    git(repo, "commit", "-qam", "x")
    git(repo, "revert", "--no-commit", "HEAD")


@pytest.mark.parametrize("prepare, said", (
    (_half_merge, "a medias de una fusion"),
    (_half_revert, "a medias de un revert"),
    (lambda repo: git(repo, "checkout", "-q", "--detach"), "fuera de toda rama"),
))
def test_other_ways_of_being_halfway(clones, monkeypatch, prepare, said):
    """Un `commit` aqui cerraria la fusion de otro con el nombre de la prevision."""
    mine = clones["mine"]
    prepare(mine)
    before = snapshot(mine)
    with pytest.raises(gitclone.CloneStuck, match=said):
        PUBLISHERS["noche.json"](mine, monkeypatch)
    assert snapshot(mine) == before


@each_publisher
def test_if_git_cannot_commit_it_is_a_failure(clones, monkeypatch, file):
    """Con `index.lock` puesto salia «no ha cambiado»; con un gancho que falla, el
    commit de ANTES como si fuera el nuevo. Las dos, trabajo hecho."""
    mine = clones["mine"]
    leave_unsaved_work(mine)
    before = snapshot(mine)
    lock = mine / ".git" / "index.lock"
    for _ in range(2):          # la segunda pasada tampoco puede decir «sin cambios»
        lock.write_text("")
        with pytest.raises(RuntimeError, match="index.lock"):
            PUBLISHERS[file](mine, monkeypatch)
        lock.unlink()
        assert snapshot(mine) == before

    hook = mine / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_bytes(b"#!/bin/sh\necho no me gusta >&2\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(RuntimeError, match="no me gusta"):
        PUBLISHERS[file](mine, monkeypatch)
    assert snapshot(mine) == before
    assert remote_head(clones) == before["head"]


def test_a_new_file_that_cannot_be_committed_is_not_left_behind(clones):
    mine = clones["mine"]
    (mine / ".git" / "index.lock").write_text("")
    with pytest.raises(RuntimeError, match="index.lock"):
        gitclone.commit_file(mine, "nuevo.json", "{}", "nuevo")
    assert not (mine / "nuevo.json").exists()


def test_an_unchanged_file_is_not_a_commit_whatever_else_is_staged(clones):
    mine = clones["mine"]
    git(mine, "config", "core.autocrlf", "input")       # `write_text` pone CRLF en Windows
    leave_unsaved_work(mine)
    (mine / "noche.json").write_text('{"v": "base"}\n')
    before = snapshot(mine)
    assert gitclone.commit_file(mine, "noche.json", '{"v": "base"}\n', "nada") is False
    assert snapshot(mine) == before


# --- el ayudante -------------------------------------------------------------

def test_a_clash_of_commits_gives_everything_back(clones):
    """`rebase --abort` solo no basta: devuelve el disco pero vacia el indice."""
    mine = clones["mine"]
    commit_mine(clones, "noche.json")
    push_from_other(clones, "noche.json")
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match="en noche.json.*queda como estaba"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine) == before


def test_the_clash_that_git_calls_a_success(clones):
    """Chocan los cambios SIN commitear: git sale con 0 y deja `<<<<<<<` dentro."""
    mine = clones["mine"]
    commit_mine(clones, "noche.json")
    push_from_other(clones, "notas.txt")
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match="en notas.txt.*queda como estaba"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine) == before


@pytest.mark.parametrize("clash", ("noche.json", "notas.txt"))
def test_a_stash_of_someone_else_survives(clones, clash):
    """Aunque sea la copia que dejo git otra vez y guarde lo que hay en el disco."""
    mine = clones["mine"]
    commit_mine(clones, "noche.json")
    push_from_other(clones, clash)
    leave_unsaved_work(mine)
    git(mine, "stash", "store", "-m", "autostash", git(mine, "stash", "create"))
    before = snapshot(mine)
    assert before["stash"]

    with pytest.raises(gitclone.PullFailed, match="queda como estaba"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine) == before


@pytest.mark.parametrize("message, same_disk", (
    ("autostash", False), ("autostash", True), ("de la otra ventana", None)))
def test_a_stash_that_appears_meanwhile_survives(clones, monkeypatch, message, same_disk):
    """Otra ventana aparta algo mientras corre el pull: no se tira. Ni aunque se
    llame como la copia de git, ni aunque guarde lo mismo con otro nombre."""
    mine = clones["mine"]
    commit_mine(clones, "noche.json")
    push_from_other(clones, "noche.json")
    leave_unsaved_work(mine)
    if same_disk is None:
        theirs = git(mine, "stash", "create")
    else:                       # otro indice; el disco, igual o no
        git(mine, "reset", "-q")
        (mine / "notas.txt").write_text("sin guardar\n" if same_disk else "de otra ventana\n")
        theirs = git(mine, "stash", "create")
        leave_unsaved_work(mine)
    real = gitclone.run_git

    def meanwhile(repo, *args):
        result = real(repo, *args)
        if args[0] == "pull":
            real(repo, "stash", "store", "-m", message, theirs)
        return result

    monkeypatch.setattr(gitclone, "run_git", meanwhile)
    with pytest.raises(gitclone.PullFailed, match="queda como estaba"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine)["stash"] == theirs


def test_an_untracked_file_in_the_way_is_not_overwritten(clones):
    mine = clones["mine"]
    push_from_other(clones, "suelto.txt")
    commit_mine(clones, "noche.json")
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match="queda como estaba"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine) == before


def test_no_network_is_a_failure_with_its_reason(clones, tmp_path):
    mine = clones["mine"]
    git(mine, "remote", "set-url", "origin", str(tmp_path / "no_existe.git"))
    commit_mine(clones, "noche.json")
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match="no_existe.git.*queda como estaba"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine) == before


@pytest.mark.parametrize("clash, broken", (
    ("noche.json", ("rebase", "--abort")),
    ("notas.txt", ("reset", "--hard")),
    ("notas.txt", ("stash", "apply")),
    ("notas.txt", ("stash", "drop")),
    ("noche.json", ("read-tree",)),
    ("noche.json", ("stash", "create")),
))
def test_if_it_cannot_be_undone_it_says_so_and_keeps_the_work(clones, monkeypatch, clash, broken):
    mine = clones["mine"]
    commit_mine(clones, "noche.json")
    push_from_other(clones, clash)
    leave_unsaved_work(mine)
    real, pulled = gitclone.run_git, []

    def breaks_after_the_pull(repo, *args):
        if pulled and args[:len(broken)] == broken:
            return real(repo, "rev-parse", "--verify", "no-existe")
        pulled.extend(args[:1] if args[0] == "pull" else ())
        return real(repo, *args)

    monkeypatch.setattr(gitclone, "run_git", breaks_after_the_pull)

    with pytest.raises(gitclone.PullFailed, match="NO ha quedado como estaba.*git stash apply"):
        gitclone.pull_rebase(mine)
    assert "astroweather: antes del pull" in git(mine, "stash", "list")
    assert git(mine, "show", "stash@{0}:notas.txt") == "sin guardar"
    assert git(mine, "show", "stash@{0}:otro.txt") == "en el indice y tocado despues"
    # Con marcas de choque en el disco, la pasada siguiente no puede seguir: el
    # `add -A` del archivo las subiria.
    if "<<<<<<<" in (mine / "notas.txt").read_text() + (mine / "noche.json").read_text():
        with pytest.raises(gitclone.CloneStuck):
            gitclone.require_settled(mine)


def test_unresolved_clashes_without_a_rebase_also_stop_it(clones):
    """El otro resto posible: un autostash que choco y nadie resolvio."""
    mine = clones["mine"]
    push_from_other(clones, "notas.txt")
    (mine / "notas.txt").write_text("sin guardar\n")
    git(mine, "pull", "--rebase", "--autostash")
    assert not gitclone.rebase_in_progress(mine)
    with pytest.raises(gitclone.CloneStuck, match="sin resolver .notas.txt"):
        gitclone.require_settled(mine)
    with pytest.raises(gitclone.CloneStuck):
        gitclone.pull_rebase(mine)


def test_a_file_out_of_the_index_but_on_disk_is_not_lost(clones):
    """`git rm --cached`: git se niega a apartarlo (medido con 2.53) y no hay nada
    que deshacer; un `reset --hard` nuestro ahi si lo perderia."""
    mine = clones["mine"]
    push_from_other(clones, "otro.txt")
    git(mine, "rm", "-q", "--cached", "notas.txt")
    (mine / "notas.txt").write_text("mis notas\n")
    (mine / "otro.txt").write_text("sin guardar\n")
    before = snapshot(mine)
    with pytest.raises(gitclone.PullFailed, match="queda como estaba"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine) == before


def test_what_git_cannot_stash_is_not_risked(clones):
    mine = clones["mine"]
    (mine / "suelto.txt").write_text("anunciado con add -N\n")
    git(mine, "add", "-N", "suelto.txt")
    before = snapshot(mine)
    with pytest.raises(gitclone.PullFailed, match="no se intenta"):
        gitclone.pull_rebase(mine)
    assert snapshot(mine) == before


@pytest.mark.parametrize("pull", (gitclone.pull_rebase, archivepush.ponerse_al_dia))
def test_a_rebase_someone_was_resolving_is_not_aborted(clones, pull):
    """Con el choque ya resuelto y `git add` hecho no queda nada «sin resolver»."""
    mine = clones["mine"]
    commit_mine(clones, "notas.txt")
    push_from_other(clones, "notas.txt")
    git(mine, "pull", "--rebase", check=False)
    (mine / "notas.txt").write_text("resuelto a mano\n")
    git(mine, "add", "notas.txt")
    before = snapshot(mine)
    with pytest.raises(gitclone.CloneStuck):
        pull(mine)
    assert snapshot(mine) == before


HOLD = """
import sys
from pathlib import Path
from astroweather import gitclone
with gitclone.undoing(Path(sys.argv[1])):
    print("dentro", flush=True)
    sys.stdin.readline()
"""


def test_two_at_once_do_not_undo_each_other(clones):
    """Otra pasada DE VERDAD, en su proceso, esta trayendo lo de arriba: esta falla
    y lo dice. Deshacer aqui seria abortar el rebase de la otra."""
    mine = clones["mine"]
    commit_mine(clones, "noche.json")
    theirs = push_from_other(clones, "otro.txt")
    before = snapshot(mine)
    other = subprocess.Popen([sys.executable, "-c", HOLD, str(mine)], text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert other.stdout.readline().strip() == "dentro"
        with pytest.raises(gitclone.PullFailed, match="otra pasada"):
            gitclone.pull_rebase(mine)
        with pytest.raises(gitclone.PullFailed, match="otra pasada"):
            gitclone.commit_file(mine, "noche.json", "{}", "a la vez")
        assert snapshot(mine) == before
    finally:
        other.communicate("ya\n", timeout=60)
    gitclone.pull_rebase(mine)                  # al acabar la otra, sigue
    assert git(mine, "rev-parse", "HEAD~1") == theirs


def test_a_commit_made_meanwhile_is_not_taken_away(clones, monkeypatch, tmp_path):
    """Alguien commitea aqui durante el `fetch` y el `fetch` falla: volver a donde
    estabamos seria quitarle su commit."""
    mine = clones["mine"]
    git(mine, "remote", "set-url", "origin", str(tmp_path / "no_existe.git"))
    (mine / "notas.txt").write_text("sin guardar\n")
    real = gitclone.run_git

    def meanwhile(repo, *args):
        if args[0] == "pull":
            git(mine, "commit", "-q", "--allow-empty", "-m", "de otra pasada")
        return real(repo, *args)

    monkeypatch.setattr(gitclone, "run_git", meanwhile)
    with pytest.raises(gitclone.PullFailed, match="NO ha quedado como estaba"):
        gitclone.pull_rebase(mine)
    assert git(mine, "log", "-1", "--format=%s") == "de otra pasada"
    assert (mine / "notas.txt").read_text() == "sin guardar\n"


def test_the_clashing_file_is_named_as_it_is_called(clones):
    mine = clones["mine"]
    push_from_other(clones, "previsión final.txt")
    commit_mine(clones, "previsión final.txt")
    with pytest.raises(gitclone.PullFailed, match="en previsión final.txt. "):
        gitclone.pull_rebase(mine)


def test_a_folder_git_cannot_read_is_not_a_settled_clone(tmp_path):
    with pytest.raises(gitclone.CloneStuck, match="git no puede leer"):
        gitclone.require_settled(tmp_path / "no_existe")


# --- el archivo --------------------------------------------------------------

def _data(data):
    (data / "measurements").mkdir(parents=True)
    (data / "sky_floor.json").write_text('{"suelo": 22.07}\n')
    return data


def _state(path, **jobs):
    path.write_text(json.dumps({"escrito_utc": max(jobs.values()), "trabajos": jobs}, indent=2) + "\n")


def _state_clash(clones):
    """Este clon y el de arriba, con la misma linea del estado cambiada."""
    _state(clones["mine"] / "estado_colector.json", forecast="2026-12-23T08:00:00+00:00")
    git(clones["mine"], "add", "-A")
    git(clones["mine"], "commit", "-qm", "mio")
    _state(clones["other"] / "estado_colector.json", forecast="2026-12-23T09:00:00+00:00")
    return push_from_other(clones, "suelto_de_arriba.txt")


@pytest.mark.parametrize("push_remote", (True, False))
def test_the_archive_does_not_touch_a_rebase_it_did_not_start(clones, tmp_path, push_remote):
    """A medias en `estado_colector.json`: es justo el choque que sabe fundir, y
    antes lo resolvia aunque el rebase lo hubiera empezado otro."""
    mine = clones["mine"]
    theirs = _state_clash(clones)
    git(mine, "pull", "--rebase", check=False)
    before = snapshot(mine)
    assert before["a medias"]

    with pytest.raises(gitclone.CloneStuck):
        archivepush.push(root=_data(tmp_path / "data"), repo=mine, push_remote=push_remote)
    assert snapshot(mine) == before
    assert remote_head(clones) == theirs


def test_the_archive_sees_the_clash_that_git_calls_a_success(clones, tmp_path):
    """Con codigo 0 seguia, y su `add -A` subia el fichero con las marcas."""
    mine = clones["mine"]
    theirs = push_from_other(clones, "notas.txt")
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match="al dia.*en notas.txt"):
        archivepush.push(root=_data(tmp_path / "data"), repo=mine)
    assert snapshot(mine) == before
    assert remote_head(clones) == theirs


def test_the_archive_undoes_a_merge_it_could_not_finish(clones):
    """El estado de arriba no es JSON: fundirlo revienta a medias del rebase."""
    mine = clones["mine"]
    _state(mine / "estado_colector.json", forecast="2026-12-23T08:00:00+00:00")
    git(mine, "add", "-A")
    git(mine, "commit", "-qm", "mio")
    push_from_other(clones, "estado_colector.json", "roto\n")
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match="queda como estaba"):
        archivepush.ponerse_al_dia(mine)
    assert snapshot(mine) == before


def test_the_archive_still_merges_its_own_state_clash_with_unsaved_work(clones):
    """Lo que ya sabia hacer, igual que antes y sin perder lo no commiteado."""
    mine = clones["mine"]
    _state_clash(clones)
    (mine / "notas.txt").write_text("sin guardar\n")

    archivepush.ponerse_al_dia(mine)
    assert not gitclone.rebase_in_progress(mine)
    state = json.loads((mine / "estado_colector.json").read_text())
    assert state["trabajos"] == {"forecast": "2026-12-23T09:00:00+00:00"}
    assert (mine / "notas.txt").read_text() == "sin guardar\n"
