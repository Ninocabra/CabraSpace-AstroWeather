"""La foto de la camara para la web (N11, 29-12-2026).

Con repos de git de verdad: lo que se protege es que la rama no acumule historial,
que `main` y el disco del clon no se enteren, y que una foto nunca salga con una
hora que no es la suya.
"""

import datetime as dt
import http.server
import io
import json
import subprocess
import threading
import urllib.error
from email.utils import format_datetime

import pytest
from PIL import Image

from astroweather import scheduler, webcamera, webpublish
from astroweather.workers import fetch_allsky
from astroweather.workers.fetch_allsky import Frame

T0 = dt.datetime(2026, 12, 29, 9, 30, 37, tzinfo=dt.timezone.utc)
MIN = dt.timedelta(minutes=1)


def _jpeg(size=(1936, 1096), color=(40, 60, 120), exif=False):
    image, out, extra = Image.new("RGB", size, color), io.BytesIO(), {}
    if exif:
        tags = Image.Exif()
        tags[0x010F] = "ZWO"
        tags.get_ifd(0x8825)[1] = "N"           # GPS
        extra = {"exif": tags, "comment": b"Lat 38"}
    image.save(out, "JPEG", **extra)
    return out.getvalue()


def _frame(taken=T0, jpeg=None):
    return Frame(jpeg or _jpeg(), taken, taken + dt.timedelta(seconds=20))


def _git(repo, *args, text=True):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=text)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip() if text else result.stdout


def _clone(remote, path):
    subprocess.run(["git", "clone", "-q", str(remote), str(path)], check=True, capture_output=True)
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    return path


@pytest.fixture
def remote(tmp_path):
    path = tmp_path / "remoto.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(path)], check=True)
    seed = _clone(path, tmp_path / "semilla")
    (seed / "ahora.json").write_text("{}\n", encoding="utf-8")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "uno")
    _git(seed, "push", "-q", "origin", "HEAD:main")
    return path


@pytest.fixture
def repo(remote, tmp_path):
    return _clone(remote, tmp_path / "datos")


def _files(remote):
    return _git(remote, "ls-tree", "--name-only", "camara").splitlines()


def _index(remote):
    return json.loads(_git(remote, "show", "camara:camara.json"))


def test_the_index_names_a_photo_that_is_there_with_the_time_of_the_camera(repo, remote):
    assert webcamera.publish(repo, frame=_frame())
    index = _index(remote)
    assert index["foto"] == "camara_20261229T093037Z.jpg"
    assert index["tomada_utc"] == "2026-12-29T09:30:37+00:00"
    assert index["leida_utc"] == "2026-12-29T09:30:57+00:00"
    photo = Image.open(io.BytesIO(_git(remote, "show", f"camara:{index['foto']}", text=False)))
    photo.load()
    assert photo.size == (index["ancho"], index["alto"]) == (1100, 623)


def test_the_branch_never_has_more_than_one_commit_and_two_photos(repo, remote):
    for i in range(4):
        assert webcamera.publish(repo, frame=_frame(T0 + 30 * i * MIN, _jpeg(color=(i, 0, 0))))
    assert _git(remote, "rev-list", "--count", "camara") == "1"
    # La anterior sigue: el indice viejo que tenga una cache aun apunta a algo.
    assert _files(remote) == ["camara.json", "camara_20261229T103037Z.jpg",
                              "camara_20261229T110037Z.jpg"]
    assert _index(remote)["foto"] == "camara_20261229T110037Z.jpg"


def test_main_and_the_working_copy_do_not_notice(repo, remote):
    (repo / "ahora.json").write_text('{"a medias": 1}\n', encoding="utf-8")
    (repo / "otro.json").write_text("{}\n", encoding="utf-8")
    _git(repo, "add", "otro.json")

    def look():
        return (_git(repo, "status", "--porcelain"), _git(repo, "rev-parse", "HEAD"),
                _git(repo, "symbolic-ref", "HEAD"), _git(repo, "branch", "--list"),
                _git(remote, "rev-parse", "main"))

    before = look()
    webcamera.publish(repo, frame=_frame())
    webcamera.publish(repo, frame=_frame(T0 + 30 * MIN))
    assert look() == before


def test_a_frozen_camera_keeps_its_photo_and_says_when_it_was_last_read(repo, remote):
    webcamera.publish(repo, frame=_frame())
    webcamera.publish(repo, frame=Frame(_jpeg(), T0, T0 + 40 * MIN))
    assert _files(remote) == ["camara.json", "camara_20261229T093037Z.jpg"]
    assert _index(remote)["tomada_utc"] == "2026-12-29T09:30:37+00:00"
    assert _index(remote)["leida_utc"] == "2026-12-29T10:10:37+00:00"


def test_an_older_photo_does_not_replace_a_newer_one(repo, remote):
    webcamera.publish(repo, frame=_frame(T0 + 30 * MIN))
    assert webcamera.publish(repo, frame=_frame(T0)) is None
    assert _index(remote)["foto"] == "camara_20261229T100037Z.jpg"


def test_two_passes_at_once_the_second_gives_up(repo, remote, tmp_path, monkeypatch):
    """La otra sube entre que esta lee y empuja: no se la pisa a ciegas."""
    webcamera.publish(repo, frame=_frame())
    other = _clone(remote, tmp_path / "otra")
    read = webcamera._published

    def meanwhile(path):
        seen = read(path)
        if path == repo:
            webcamera.publish(other, frame=_frame(T0 + 60 * MIN))
        return seen

    monkeypatch.setattr(webcamera, "_published", meanwhile)
    with pytest.raises(RuntimeError, match="push"):
        webcamera.publish(repo, frame=_frame(T0 + 30 * MIN))
    assert _index(remote)["foto"] == "camara_20261229T103037Z.jpg"


def test_without_the_remote_it_fails_instead_of_starting_over(repo, remote):
    """No poder preguntar no es que la rama no exista."""
    _git(repo, "remote", "set-url", "origin", str(remote) + "-no-esta")
    with pytest.raises(RuntimeError, match="ls-remote"):
        webcamera.publish(repo, frame=_frame())


@pytest.mark.parametrize("body", [b"<html>502</html>", b"", _jpeg()[:-4000]],
                         ids=["html", "vacio", "cortado"])
def test_what_is_not_a_whole_photo_is_not_published(repo, remote, body):
    webcamera.publish(repo, frame=_frame())
    with pytest.raises(Exception):
        webcamera.publish(repo, frame=Frame(body, T0 + 30 * MIN, T0 + 31 * MIN))
    assert _index(remote)["foto"] == "camara_20261229T093037Z.jpg"


def test_neither_another_format_nor_a_giant_is_opened(monkeypatch):
    png = io.BytesIO()
    Image.new("RGB", (50, 50)).save(png, "PNG")
    with pytest.raises(Exception, match="cannot identify"):
        webcamera.shrink(png.getvalue())
    monkeypatch.setattr(webcamera, "MAX_PIXELS", 1936 * 1096 - 1)
    with pytest.raises(ValueError, match="1936x1096"):
        webcamera.shrink(_jpeg())


def test_the_gps_of_the_original_does_not_go_out():
    original = _jpeg(exif=True)
    assert Image.open(io.BytesIO(original)).getexif()       # el control: ahi estaba
    photo = Image.open(io.BytesIO(webcamera.shrink(original)[0]))
    assert not photo.getexif() and "comment" not in photo.info


# ------------------------------------------------------- lo que dice la camara

class _Response(io.BytesIO):
    def __init__(self, body, headers):
        super().__init__(body)
        self.headers = headers


def _camera(monkeypatch, body, headers):
    monkeypatch.setattr(fetch_allsky, "utcnow", lambda: T0 + MIN)
    monkeypatch.setattr(fetch_allsky._OPENER, "open", lambda *a, **k: _Response(body, headers))


def test_the_time_is_the_one_the_camera_gives(monkeypatch):
    _camera(monkeypatch, b"foto", {"Last-Modified": format_datetime(T0, usegmt=True)})
    assert fetch_allsky.fetch_frame() == Frame(b"foto", T0, T0 + MIN)


@pytest.mark.parametrize("headers, reason", [
    ({}, "no trae Last-Modified"), ({"Last-Modified": "ayer"}, "ayer"),
    ({"Last-Modified": "Tue, 29 Dec 2026 09:30:37 -0000"}, "huso"),
    ({"Last-Modified": format_datetime(T0 + 60 * MIN, usegmt=True)}, "en el futuro")],
    ids=["sin hora", "ilegible", "sin huso", "en el futuro"])
def test_a_photo_without_a_credible_time_is_refused(monkeypatch, headers, reason):
    _camera(monkeypatch, b"foto", headers)
    with pytest.raises(ValueError, match=reason):
        fetch_allsky.fetch_frame()


def test_a_huge_answer_is_refused(monkeypatch):
    monkeypatch.setattr(fetch_allsky, "MAX_FRAME_BYTES", 10)
    _camera(monkeypatch, b"x" * 11, {"Last-Modified": format_datetime(T0, usegmt=True)})
    with pytest.raises(ValueError, match="bytes"):
        fetch_allsky.fetch_frame()


def test_a_photo_that_drips_is_dropped(monkeypatch):
    clock = iter(range(0, 1000, 50))
    monkeypatch.setattr(fetch_allsky.time, "monotonic", lambda: next(clock))
    _camera(monkeypatch, b"x" * 200_000, {"Last-Modified": format_datetime(T0, usegmt=True)})
    with pytest.raises(TimeoutError):
        fetch_allsky.fetch_frame()


def test_a_redirect_is_not_followed(monkeypatch):
    """Con un servidor de verdad: el certificado no se comprueba, asi que no manda."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(302 if self.path == "/foto" else 200)
            self.send_header("Location", "/otra")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(fetch_allsky, "IMAGEN", f"http://127.0.0.1:{server.server_port}/foto")
    try:
        with pytest.raises(urllib.error.HTTPError, match="302"):
            fetch_allsky.fetch_frame()
    finally:
        server.shutdown()
        server.server_close()
    assert asked == ["/foto"]


# ------------------------------------------------------------------ el trabajo

def test_the_job_publishes_and_a_dead_camera_only_fails_its_own_job(repo, remote, monkeypatch):
    monkeypatch.setattr(webpublish, "repo_path", lambda: repo)
    monkeypatch.setattr(fetch_allsky, "fetch_frame", _frame)
    scheduler.JOBS["camara"].funcion()
    assert _index(remote)["foto"] == "camara_20261229T093037Z.jpg"

    def dead():
        raise TimeoutError("no contesta")

    monkeypatch.setattr(fetch_allsky, "fetch_frame", dead)
    monkeypatch.setattr(scheduler, "TALLY", {})
    monkeypatch.setattr(scheduler, "LAST_ERROR", {})
    monkeypatch.setattr(scheduler, "LAST_OK", {})
    scheduler.guarded("camara", scheduler.JOBS["camara"].funcion)()
    assert scheduler.TALLY["camara"]["failed"] == 1
    assert _index(remote)["foto"] == "camara_20261229T093037Z.jpg"


def test_a_machine_without_the_clone_does_not_ask_the_camera(monkeypatch):
    monkeypatch.setattr(webpublish, "repo_path", lambda: None)
    monkeypatch.setattr(fetch_allsky, "fetch_frame", lambda: pytest.fail("ha pedido la foto"))
    assert "sin repo" in scheduler.JOBS["camara"].funcion()
