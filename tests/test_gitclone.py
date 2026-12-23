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

from astroweather import archive, archivepush, gitclone, nightscore, scheduler, webpublish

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

def unpushed(repo):
    """Los commits de este clon que el remoto no tiene, del mas nuevo al mas viejo."""
    git(repo, "fetch")
    return git(repo, "log", "--format=%s", "@{upstream}..HEAD").splitlines()


def remote_file(clones, file):
    return git(clones["other"].parent / "remote.git", "show", f"main:{file}")


@each_publisher
def test_if_another_machine_published_it_meanwhile_nothing_goes_up(clones, monkeypatch, file):
    """El choque de verdad. Falla y se dice; el reintento ya se compara con lo de
    la otra, y sale. Con el commit en el clon, chocaban todos los trabajos detras."""
    mine = clones["mine"]
    theirs = push_from_other(clones, file)
    leave_unsaved_work(mine)
    before = snapshot(mine)

    with pytest.raises(gitclone.PullFailed, match=f"choca con lo de arriba en {file}"):
        PUBLISHERS[file](mine, monkeypatch)

    after = snapshot(mine)
    assert after["a medias"] is False and after["rama"] == "refs/heads/main"
    assert unpushed(mine) == [] and remote_head(clones) == theirs
    assert after["stash"] == ""
    assert {k: v for k, v in after["disco"].items() if k != file} == \
           {k: v for k, v in before["disco"].items() if k != file}

    assert PUBLISHERS[file](mine, monkeypatch)
    assert git(mine, "rev-parse", "HEAD~1") == theirs
    assert remote_head(clones) == git(mine, "rev-parse", "HEAD")


def reject_pushes(clones, reject=True):
    """El remoto dice que no DE VERDAD, con un gancho suyo."""
    hook = clones["mine"].parent / "remote.git" / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    if reject:
        hook.write_bytes(b"#!/bin/sh\necho hoy no >&2\nexit 1\n")
        hook.chmod(0o755)
    else:
        hook.unlink()


NEXT = {"noche.json": "marcador.json", "ahora.json": "nubes.json",
        "nubes.json": "ahora.json", "marcador.json": "noche.json"}


@each_publisher
def test_a_rejected_push_leaves_no_commit_behind(clones, monkeypatch, file):
    """Se quedaba en el clon y lo subia el trabajo siguiente, sin que nadie lo
    anotara; el reintento veia lo mismo y callaba."""
    mine = clones["mine"]
    leave_unsaved_work(mine)
    before = snapshot(mine)
    reject_pushes(clones)
    for _ in range(2):          # la segunda tampoco puede decir «sin cambios»
        with pytest.raises(RuntimeError, match="sin subir.*(\n.*)*hoy no"):
            PUBLISHERS[file](mine, monkeypatch)
        assert snapshot(mine) == before

    reject_pushes(clones, False)
    assert PUBLISHERS[NEXT[file]](mine, monkeypatch)
    assert git(mine, "log", "--name-only", "--format=", f"{before['head']}..HEAD") == NEXT[file]
    assert remote_head(clones) == git(mine, "rev-parse", "HEAD")
    assert remote_file(clones, file) == '{"v": "base"}'

    assert PUBLISHERS[file](mine, monkeypatch)
    assert remote_file(clones, file) != '{"v": "base"}'


def test_a_rejected_push_keeps_the_commits_of_others(clones, monkeypatch):
    """Uno ajeno sin subir y arriba algo nuevo: se pone encima, y sigue ahi."""
    mine = clones["mine"]
    commit_mine(clones, "notas.txt")
    theirs = push_from_other(clones, "otro.txt")
    (mine / "suelto.txt").write_text("sin seguir\n")
    (mine / "nubes.json").write_text("sin guardar\n")
    before = snapshot(mine)
    reject_pushes(clones)

    with pytest.raises(RuntimeError, match="hoy no"):
        PUBLISHERS["noche.json"](mine, monkeypatch)
    after = snapshot(mine)
    assert unpushed(mine) == ["mio: notas.txt"]
    assert git(mine, "rev-parse", "HEAD~1") == theirs
    assert after["status"] == before["status"] and after["stash"] == ""
    assert {k: v for k, v in after["disco"].items() if k != "otro.txt"} == \
           {k: v for k, v in before["disco"].items() if k != "otro.txt"}


def test_a_commit_made_during_the_push_is_not_taken_away(clones, monkeypatch):
    """Alguien commitea aqui encima mientras se empuja: quitar el nuestro seria
    quitarle el suyo. Se dice y no se toca."""
    mine = clones["mine"]
    reject_pushes(clones)
    real = webpublish._git

    def meanwhile(repo, *args):
        if args[0] == "push":
            git(mine, "commit", "-q", "--allow-empty", "-m", "de otra ventana")
        return real(repo, *args)

    monkeypatch.setattr(webpublish, "_git", meanwhile)
    with pytest.raises(RuntimeError, match="hoy no(.|\n)*OJO: no se ha podido dejar"):
        PUBLISHERS["noche.json"](mine, monkeypatch)
    assert unpushed(mine) == ["de otra ventana", "Prevision de 2026-12-23T12:00:00+00:00"]


def test_another_pass_publishing_in_between_is_not_covered(clones, monkeypatch):
    """Otra pasada en ESTE clon, entre traer lo de arriba y nuestro commit: lo suyo
    es mas nuevo que lo que se comparo."""
    mine = clones["mine"]
    real, newer = webpublish.own_commit, {**PAYLOAD, "v": "mas nuevo"}

    def another_first(*args):
        monkeypatch.setattr(webpublish, "own_commit", real)
        assert webpublish.publish(repo=mine, payload=newer)
        return real(*args)

    monkeypatch.setattr(webpublish, "own_commit", another_first)
    with pytest.raises(gitclone.PullFailed, match="en noche.json"):
        PUBLISHERS["noche.json"](mine, monkeypatch)
    assert "mas nuevo" in remote_file(clones, "noche.json") and unpushed(mine) == []


def test_other_line_endings_are_not_a_clash(clones, monkeypatch):
    """Con `autocrlf`, como en este PC, el autostash reescribe con CRLF lo que habia
    tocado con LF. Nadie lo ha publicado: no es un choque."""
    mine = clones["mine"]
    git(mine, "config", "core.autocrlf", "true")
    push_from_other(clones, "otro.txt")
    (mine / "noche.json").write_bytes(b'{"v": "tocado a mano"}\n')
    assert PUBLISHERS["noche.json"](mine, monkeypatch)
    assert "lo nuevo" in remote_file(clones, "noche.json")


def test_if_the_file_cannot_be_put_back_both_things_are_said(clones, monkeypatch):
    """Con el fichero bloqueado: el motivo del push no se pierde detras del otro."""
    mine, real = clones["mine"], webpublish._git
    reject_pushes(clones)

    def locked(repo, *args):
        if args[0] == "push":
            (mine / "noche.json").chmod(0o444)
        return real(repo, *args)

    monkeypatch.setattr(webpublish, "_git", locked)
    try:
        with pytest.raises(RuntimeError, match="(?s)hoy no.*OJO: no se ha podido dejar"):
            PUBLISHERS["noche.json"](mine, monkeypatch)
    finally:
        (mine / "noche.json").chmod(0o644)
    assert unpushed(mine) == []


def test_ctrl_c_during_the_push_leaves_no_commit_behind(clones, monkeypatch):
    mine = clones["mine"]
    before = snapshot(mine)
    real = webpublish._git

    def interrupted(repo, *args):
        if args[0] == "push":
            raise KeyboardInterrupt
        return real(repo, *args)

    monkeypatch.setattr(webpublish, "_git", interrupted)
    with pytest.raises(KeyboardInterrupt):
        PUBLISHERS["noche.json"](mine, monkeypatch)
    assert snapshot(mine) == before


# --- un push que dice que no y SI ha llegado ---------------------------------

def deliver_but_fail(clones, on=True):
    """El remoto recibe el commit y la conexion acaba mal: `git push` sale con 1."""
    if on:
        git(clones["mine"], "config", "remote.origin.receivepack",
            'f() { git-receive-pack "$@"; exit 1; }; f')
    else:
        git(clones["mine"], "config", "--unset", "remote.origin.receivepack")


def test_a_push_that_fails_but_arrived_is_published(clones, monkeypatch):
    mine = clones["mine"]
    deliver_but_fail(clones)
    commit = PUBLISHERS["noche.json"](mine, monkeypatch)
    assert commit and git(mine, "rev-parse", commit) == remote_head(clones)
    assert unpushed(mine) == []


def test_it_also_counts_if_someone_pushed_on_top(clones, monkeypatch):
    """La punta del remoto ya no es nuestro commit, pero lo lleva debajo."""
    mine = clones["mine"]
    deliver_but_fail(clones)
    real = webpublish._git

    def then_another(repo, *args):
        result = real(repo, *args)
        if args[0] == "push":
            git(clones["other"], "pull", "-q", "--rebase")
            push_from_other(clones, "otro.txt")
        return result

    monkeypatch.setattr(webpublish, "_git", then_another)
    commit = PUBLISHERS["noche.json"](mine, monkeypatch)
    assert git(mine, "log", "-1", "--format=%s", commit) == "Prevision de 2026-12-23T12:00:00+00:00"
    assert remote_file(clones, "noche.json") == (mine / "noche.json").read_text().strip()


# --- lo que se publico, anotado ----------------------------------------------

def forecast(generated, p=0.5):
    return {"generado_utc": generated, "noches": [
        {"noche": "2026-12-23", "probabilidad_de_abrir": p, "horas": []}]}


@pytest.fixture
def job(clones, monkeypatch, tmp_path):
    """`_job_publish` de verdad, con la prevision y el archivo de prueba."""
    mine = clones["mine"]
    (mine / "noche.json").write_text(json.dumps(forecast("2026-12-23T06:00:00+00:00", 0.1)))
    git(mine, "commit", "-qam", "la que habia")
    git(mine, "push", "-q")
    data = tmp_path / "data"
    monkeypatch.setattr(archive, "DATA_ROOT", data)
    monkeypatch.setattr("astroweather.queries.DATA_ROOT", data)
    monkeypatch.setattr(webpublish, "repo_path", lambda: mine)
    monkeypatch.setattr("astroweather.webexport.write", lambda **k: "noche.json")

    def run(generated, p=0.5):
        monkeypatch.setattr("astroweather.webexport.build", lambda *a, **k: forecast(generated, p))
        return scheduler._job_publish()

    run.recorded = lambda: [f"{pub['generated']:%H:%M}" for pub in nightscore.captured_publications(data)]
    run.files = lambda: len(list(data.rglob("*.parquet")))
    return run


def test_after_a_rejected_push_the_retry_publishes_and_records(clones, monkeypatch, job):
    """U1 entero: ni sale con el trabajo siguiente, ni se queda sin anotar."""
    reject_pushes(clones)
    with pytest.raises(RuntimeError, match="hoy no"):
        job("2026-12-23T12:00:00+00:00")
    assert job.recorded() == []
    reject_pushes(clones, False)
    assert PUBLISHERS["marcador.json"](clones["mine"], monkeypatch)
    assert "06:00" in remote_file(clones, "noche.json")

    job("2026-12-23T12:30:00+00:00")
    assert "12:30" in remote_file(clones, "noche.json")
    assert job.recorded() == ["06:00", "12:30"]         # y la que habia, que tampoco estaba


def test_a_push_that_arrived_is_recorded_on_the_spot(clones, job):
    job("2026-12-23T07:00:00+00:00", 0.2)
    deliver_but_fail(clones)
    job("2026-12-23T12:00:00+00:00")
    assert job.recorded() == ["06:00", "07:00", "12:00"]


@pytest.mark.parametrize("changes", (False, True))
@pytest.mark.parametrize("someone_pulls", (False, True))
def test_a_push_that_arrived_without_knowing_is_recorded_later(clones, monkeypatch, job, changes, someone_pulls):
    """El caso traicionero: llego, git dijo que no y no se pudo preguntar. El
    reintento puede ver lo mismo que hay arriba (y callar) o taparlo con otra."""
    job("2026-12-23T07:00:00+00:00", 0.2)
    deliver_but_fail(clones)
    real = gitclone.run_git
    monkeypatch.setattr(gitclone, "run_git", lambda repo, *args: real(
        repo, *(("fetch", "no-existe") if args == ("fetch",) else args)))
    with pytest.raises(RuntimeError, match="no se puede preguntar si ha llegado"):
        job("2026-12-23T12:00:00+00:00")
    assert "12:00" in remote_file(clones, "noche.json") and "12:00" not in job.recorded()
    monkeypatch.setattr(gitclone, "run_git", real)
    deliver_but_fail(clones, False)

    if someone_pulls:
        assert PUBLISHERS["marcador.json"](clones["mine"], monkeypatch)
    else:
        with pytest.raises(gitclone.PullFailed, match="en noche.json"):
            job("2026-12-23T12:30:00+00:00", 0.9 if changes else 0.5)
    job("2026-12-23T13:00:00+00:00", 0.9 if changes else 0.5)
    assert job.recorded() == ["06:00", "07:00", "12:00"] + (["13:00"] if changes else [])


def test_in_the_runner_with_a_clone_of_depth_one(clones, monkeypatch, job, tmp_path):
    """Lo que ve Actions: solo la punta, que es de otro trabajo, y arriba una
    prevision sin anotar. Y su push tambien puede llegar diciendo que no."""
    other = clones["other"]
    git(other, "pull", "-q")
    push_from_other(clones, "noche.json", json.dumps(forecast("2026-12-23T12:00:00+00:00")))
    push_from_other(clones, "marcador.json")
    runner = tmp_path / "runner"
    git(tmp_path, "clone", "-q", "--depth", "1", (tmp_path / "remote.git").as_uri(), str(runner))
    for key, value in (("user.email", "t@example.com"), ("user.name", "runner")):
        git(runner, "config", key, value)
    assert git(runner, "rev-list", "--count", "HEAD") == "1"
    monkeypatch.setattr(webpublish, "repo_path", lambda: runner)
    deliver_but_fail({"mine": runner})
    job("2026-12-23T13:00:00+00:00", 0.9)
    assert job.recorded() == ["12:00", "13:00"]
    assert "13:00" in remote_file(clones, "noche.json")


def test_what_is_already_recorded_is_not_written_again(job):
    job("2026-12-23T12:00:00+00:00")
    files = job.files()
    assert job("2026-12-23T13:00:00+00:00") == "la prevision no ha cambiado"
    assert job.files() == files and job.recorded() == ["06:00", "12:00"]


def test_if_it_could_not_be_recorded_the_next_pass_does(monkeypatch, job):
    """Ya esta publicada: el reintento la ve igual y no volvia a anotarla."""
    real = nightscore.record_publication

    def full_disk(*args, **kwargs):
        raise OSError("disco lleno")

    monkeypatch.setattr(nightscore, "record_publication", full_disk)
    with pytest.raises(OSError):
        job("2026-12-23T12:00:00+00:00")
    monkeypatch.setattr(nightscore, "record_publication", real)
    job("2026-12-23T12:30:00+00:00")
    assert job.recorded() == ["06:00", "12:00"]


def test_what_never_went_up_is_not_recorded(clones, job):
    """Un commit local que nadie ha visto no se puntua."""
    mine = clones["mine"]
    (mine / "noche.json").write_text(json.dumps(forecast("2026-12-23T10:00:00+00:00", 0.7)))
    git(mine, "commit", "-qam", "sin subir")
    assert job("2026-12-23T11:00:00+00:00", 0.7).startswith("la prevision no ha cambiado")
    assert job.recorded() == ["06:00"]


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
def test_a_stuck_clone_is_said_even_with_nothing_new(clones, monkeypatch, file):
    """Con lo mismo que ya hay no se llega al pull: «sin cambios» sobre un clon
    atascado es como estuvo tres semanas sin que nadie lo viera."""
    mine = clones["mine"]
    assert PUBLISHERS[file](mine, monkeypatch)
    assert PUBLISHERS[file](mine, monkeypatch) is None
    git(mine, "checkout", "-q", "--detach")
    with pytest.raises(gitclone.CloneStuck):
        PUBLISHERS[file](mine, monkeypatch)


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
        with gitclone.own_commit(mine, "nuevo.json", "{}", "nuevo", None):
            pass
    assert not (mine / "nuevo.json").exists()


def test_an_unchanged_file_is_not_a_commit_whatever_else_is_staged(clones):
    mine = clones["mine"]
    git(mine, "config", "core.autocrlf", "input")       # `write_text` pone CRLF en Windows
    leave_unsaved_work(mine)
    (mine / "noche.json").write_text('{"v": "base"}\n')
    before = snapshot(mine)
    with gitclone.own_commit(mine, "noche.json", '{"v": "base"}\n', "nada", '{"v": "base"}\n') as commit:
        assert commit == ""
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
            with gitclone.own_commit(mine, "noche.json", "{}", "a la vez", '{"v": "mio"}\n'):
                pass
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
