"""La correccion del historico de los sensores (`tools/rehacer_sensores.py`).

Se monta un archivo como el que dejo el codigo viejo -- crudo en paquetes diarios y
Parquet con las horas y los veredictos equivocados -- y se exige que la correccion lo
arregle, que no pierda nada, que repetirla no cambie nada y que ni el runner ni un PC
con la copia vieja la deshagan. El arbitro es `tools/comprobar_sensores.py`, que no
comparte codigo con lo que comprueba.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import math
import shutil
import subprocess
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from astroweather import archivepush, health, skybackground
from astroweather import nightscore as NS
from astroweather import nighttruth as NT
from astroweather.archive import PIPELINE_VERSION, store_raw, write_canonical
from astroweather.queries import connect

UTC = dt.timezone.utc
TOOLS = Path(__file__).parents[1] / "tools"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R = _load("rehacer_sensores")
CHECK = _load("comprobar_sensores")

# Recogidas de la allsky: verano tras la medianoche local (fechaba en el futuro), la
# noche del cambio de hora de octubre, e invierno a mediodia y tras la medianoche local.
SKY = [dt.datetime(2026, 9, 1, 22, 31, 15, tzinfo=UTC),
       dt.datetime(2026, 9, 2, 2, 1, 9, tzinfo=UTC),
       dt.datetime(2026, 10, 25, 3, 0, 12, tzinfo=UTC),
       dt.datetime(2026, 12, 5, 12, 1, 7, tzinfo=UTC),
       dt.datetime(2026, 12, 5, 23, 31, 20, tzinfo=UTC)]


def _payload(when, points=300):
    times = [when - dt.timedelta(seconds=9 + 60 * i) for i in range(points)][::-1]
    return {"message": "", "chart_data": {
        "sqm": [{"x": f"{t:%H:%M:%S}", "y": 1000.0 + i} for i, t in enumerate(times)],
        "stars": [{"x": f"{t:%H:%M:%S}", "y": i} for i, t in enumerate(times)]}}


def _legacy_sky(root, when, payload):
    labels = [p["x"] for p in payload["chart_data"]["sqm"]]
    rows = [{"site_id": "nerpio", "t_utc": t, "sky_mag_raw": -2.5 * math.log10(1000.0 + i),
             "star_count": i, "instrument_type": "ALLSKY", "instrument_id": "indi-allsky-cam1",
             "source": "astrocamp_allsky", "quality_flags": "zero_point_arbitrario",
             "retrieved_at": when, "pipeline_version": "0.2.0"}
            for i, t in enumerate(R.legacy_timestamps(labels, when))]
    return write_canonical(rows, dataset="measurements", site_id="nerpio", root=root)


def _page(when, sky, log, reading):
    line = f"<tr><td>{when:%Y-%m-%d %H:%M:%S}<td>Status: Safe.  Sky1(4) is {log}..</tr>" if log else ""
    return ("<table><tr><th>Humidity (1)</th><td bgcolor=green>Dry</td>"
            f"<th>Sky (4)</th><td bgcolor=red>{sky}</td></tr></table>"
            "<table><tr><th>Cloud<th>Date time<th>SkyTemp<th>Temp<th>S.I.</tr>"
            f"<tr><td>4<td>{reading:%Y-%m-%d %H:%M:%S}<td>-2.5<td>10.0<td>3.1</tr></table>"
            f"<table><tr><th>Date time<th>AstroCamp Safety log</tr>{line}</table>")


def _legacy_watcher(root, when, reading, flag, temp=-2.5, version="0.2.0"):
    return write_canonical([
        {"site_id": "nerpio", "t_utc": reading, "t_sky_ir": temp, "sky_index": 3.1, "t2m": 10.0,
         "clear_flag": flag, "instrument_type": "CloudWatcher", "instrument_id": "cloudwatcher4",
         "source": "astrocamp_cloudwatcher", "retrieved_at": when, "pipeline_version": version},
        {"site_id": "nerpio", "t_utc": when, "roof_open": False, "quality_flags": "open=0/4",
         "instrument_type": "RoofStatus", "instrument_id": "astrocamp_roofs",
         "source": "astrocamp_roofs", "retrieved_at": when, "pipeline_version": "0.2.0"}],
        dataset="measurements", site_id="nerpio", root=root)


# (minuto de la recogida, veredicto del sensor, log, lo que guardo el codigo viejo)
WATCHER = [(0, "Cloudy", None, None), (10, "Cloudy", "Clear", True), (20, "Clear", None, True),
           (30, "Cloudy", "Cloudy", False)]
WATCHER_DAY = dt.datetime(2026, 12, 5, 21, 0, 30, tzinfo=UTC)


@pytest.fixture
def archive(tmp_path):
    root, loose = tmp_path / "archivo", tmp_path / "suelto"
    for when in SKY:
        payload = _payload(when)
        store_raw(payload, source="astrocamp_allsky", site_id="nerpio", retrieved_at=when, root=loose)
        _legacy_sky(root, when, payload)
    for minute, sky, log, stored in WATCHER:
        when = WATCHER_DAY + dt.timedelta(minutes=minute)
        reading = when - dt.timedelta(seconds=40)
        store_raw(_page(when, sky, log, reading), source="astrocamp_cloudhtml", site_id="nerpio",
                  retrieved_at=when, suffix="html", root=loose)
        _legacy_watcher(root, when, reading, stored)
    write_canonical([{"site_id": "nerpio", "model": "ecmwf_ifs025", "run_utc": SKY[0],
                      "valid_utc": SKY[0], "cloud_total": 10.0, "retrieved_at": SKY[0]}],
                    dataset="forecasts", site_id="nerpio", root=root)
    for source in ("astrocamp_allsky", "astrocamp_cloudhtml"):
        place = Path("raw") / "site=nerpio" / f"source={source}"
        archivepush.bundle_days(loose / place, root / place, today="20270101")
    _floor(root, FLOOR)
    return root


# Lejos de la constante de respaldo (21,71): confundirlos se come toda la tolerancia.
FLOOR = 22.4


def _floor(root, value):
    (Path(root) / "sky_floor.json").write_text(json.dumps({"suelo": value}), encoding="utf-8")


def _commit(root):
    """El archivo como repo: su commit es lo que "habia" para el comprobador."""
    def git(*args):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t",
                        "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
                       check=True, capture_output=True)
    if not (root / ".git").exists():
        git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-q", "--allow-empty", "-m", "archivo")


@pytest.fixture
def repo(archive):
    _commit(archive)
    return archive


def _check(root, capsys, *args):
    """(codigo de salida, lo que imprime) del comprobador."""
    capsys.readouterr()
    code = CHECK.main(["--archivo", str(root), *args])
    return code, capsys.readouterr().out


def _tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in Path(root).rglob("*") if p.is_file()}


def _flags(root):
    return [r[0] for r in connect(root).execute(
        "SELECT clear_flag FROM measurements WHERE instrument_type = 'CloudWatcher' "
        "ORDER BY t_utc").fetchall()]


def _sky_times(root):
    return {t.astimezone(UTC) for (t,) in connect(root).execute(
        "SELECT t_utc FROM measurements WHERE instrument_type = 'ALLSKY'").fetchall()}


def _true_times():
    return {(when - dt.timedelta(seconds=9 + 60 * i)) for when in SKY for i in range(300)}


# --- el algoritmo viejo, congelado ---------------------------------------------------

def test_the_frozen_legacy_algorithm_is_the_one_that_wrote_the_archive():
    """Valores leidos del archivo de verdad (recogida del 01-09 a las 22:31:15 UTC)."""
    when = dt.datetime(2026, 9, 1, 22, 31, 15, tzinfo=UTC)
    assert R.legacy_timestamps(["22:31:03"], when) == [
        dt.datetime(2026, 9, 2, 20, 31, 3, tzinfo=UTC)], "22 h en el futuro"


@pytest.mark.parametrize("when", SKY)
def test_the_label_comes_back_from_the_stored_row(when):
    labels = [p["x"] for p in _payload(when)["chart_data"]["sqm"]]
    assert R.recover_labels(R.legacy_timestamps(labels, when), when) == labels


def test_the_hour_that_march_skips_is_not_guessed():
    """02:30 y 03:30 daban el MISMO instante: la fila sola no sabe cual fue."""
    when = dt.datetime(2027, 3, 28, 3, 31, tzinfo=UTC)
    for label in ("02:30:00", "03:30:00"):
        assert R.recover_labels(R.legacy_timestamps([label], when), when) is None


# --- la correccion ----------------------------------------------------------------------

def test_dry_run_counts_and_writes_nothing(archive):
    before = _tree(archive)
    out = R.run(archive, apply=False)
    assert _tree(archive) == before
    assert out["allsky"]["filas a corregir desde crudo"] == 1500
    assert out["allsky"]["filas que estaban en el futuro"] > 0
    assert out["cloudwatcher"]["lecturas a corregir: nulo -> nublado"] == 1
    assert out["cloudwatcher"]["lecturas a corregir: despejado -> nublado"] == 1
    assert out["por_escribir"] == len(SKY) + 2


def test_the_independent_checker_goes_from_red_to_green(repo, capsys):
    archive = repo
    assert CHECK.main(["--archivo", str(archive)]) == 1
    text = capsys.readouterr().out
    for defect in ("NUBLADO PERDIDO", "NUBLADO INVERTIDO", "POSTERIOR A SU RECOGIDA",
                   "LECTURA EN OTRA HORA"):
        assert defect in text
    R.run(archive, apply=True)
    assert CHECK.main(["--archivo", str(archive)]) == 0


def test_every_reading_ends_at_its_hour_with_its_verdict(archive):
    R.run(archive, apply=True)
    assert _sky_times(archive) == _true_times()
    assert _flags(archive) == [False, False, True, False]


def test_a_second_run_changes_nothing(archive):
    R.run(archive, apply=True)
    once = _tree(archive)
    out = R.run(archive, apply=True)
    assert _tree(archive) == once
    assert out["reescritos"] == [] and out["nuevos"] == []


def test_only_the_hour_changes_and_no_file_is_renamed(archive):
    files = {p: pq.ParquetFile(p).read() for p in (archive / "measurements").rglob("*.parquet")}
    out = R.run(archive, apply=True)
    assert len(out["reescritos"]) == len(SKY)
    for path, old in files.items():
        new = pq.ParquetFile(path).read()
        assert new.schema == old.schema and new.num_rows == old.num_rows
        same = [c for c in old.column_names if c not in ("t_utc", "pipeline_version")]
        assert new.select(same).equals(old.select(same))
        if path not in out["reescritos"]:
            assert new.equals(old), "un fichero que no es de la allsky no se toca"
    assert not list(archive.rglob("*.tmp"))


def test_an_old_pc_and_the_next_pass_cannot_undo_it(archive, tmp_path):
    """`mirror_tree` sube lo que falte POR NOMBRE. Un PC con los ficheros viejos en su
    `data/` devolveria al archivo cualquiera que se hubiese borrado o renombrado."""
    old_pc = tmp_path / "data_de_otro_pc"
    shutil.copytree(archive / "measurements", old_pc / "measurements")
    R.run(archive, apply=True)
    assert archivepush.mirror_tree(old_pc / "measurements", archive / "measurements") == []
    # Y una pasada nueva del runner relee la misma lectura: sigue nublada.
    when = WATCHER_DAY + dt.timedelta(minutes=1)
    _legacy_watcher(archive, when, WATCHER_DAY - dt.timedelta(seconds=40), None)
    assert _flags(archive) == [False, False, True, False]
    assert _sky_times(archive) == _true_times()


def test_health_reads_the_files_directly_and_sees_it_too(archive):
    """`health` no pasa por la vista sin repetidos: abre las particiones de los meses."""
    now = dt.datetime(2026, 12, 5, 21, 40, tzinfo=UTC)
    before = health.sensor_block(archive, now)["cloudwatcher"]
    R.run(archive, apply=True)
    after = health.sensor_block(archive, now)["cloudwatcher"]
    assert before["ultima_utc"] is not None and after["edad_h"] <= before["edad_h"]
    con = connect(archive)
    con.execute("SELECT 1")
    counted = R._connect(archive).execute(
        "SELECT count(DISTINCT t_utc) FROM stored WHERE instrument_type = 'CloudWatcher' "
        "AND clear_flag IS NOT NULL").fetchone()[0]
    assert counted == len(WATCHER)


def test_the_last_scrape_of_a_reading_still_decides(archive):
    """La misma lectura raspada dos veces: primero "Cloudy" (guardada nula) y luego
    "Clear". Corregir la primera no puede hacerla ganar a la segunda."""
    reading = dt.datetime(2026, 12, 6, 1, 0, 0, tzinfo=UTC)
    loose = archive.parent / "suelto2"
    for minute, sky, stored in ((1, "Cloudy", None), (6, "Clear", True)):
        when = reading + dt.timedelta(minutes=minute)
        store_raw(_page(when, sky, None, reading), source="astrocamp_cloudhtml", site_id="nerpio",
                  retrieved_at=when, suffix="html", root=loose)
        _legacy_watcher(archive, when, reading, stored)
    place = Path("raw") / "site=nerpio" / "source=astrocamp_cloudhtml"
    archivepush.bundle_days(loose / place, archive / place, today="20270101")
    R.run(archive, apply=True)
    assert _flags(archive)[-1] is True


# --- lo que no se puede reconstruir ---------------------------------------------------------

def _without_raw(archive, source, day):
    for bundle in (archive / "raw").rglob(f"source={source}/**/{day}.tar.xz"):
        bundle.unlink()


def test_a_cloudwatcher_null_without_raw_stays_and_is_counted(archive):
    _without_raw(archive, "astrocamp_cloudhtml", "20261205")
    before = _flags(archive)
    out = R.run(archive, apply=True)
    assert _flags(archive) == before == [None, True, True, False]
    assert out["cloudwatcher"]["lecturas sin crudo, sin tocar"] == 4
    assert out["cloudwatcher"]["  de ellas, nulas"] == 1


def test_allsky_without_raw_is_undone_from_its_own_row(archive):
    _without_raw(archive, "astrocamp_allsky", "20261205")
    out = R.run(archive, apply=True)
    assert out["allsky"]["ficheros a corregir desde la propia fila (sin crudo)"] == 2
    assert _sky_times(archive) == _true_times()
    # Sin crudo que lo desmienta, lo unico que impide correr las horas OTRA vez es la
    # version que se le puso a cada fila.
    once = _tree(archive)
    again = R.run(archive, apply=True)
    assert _tree(archive) == once and again["reescritos"] == []
    assert _sky_times(archive) == _true_times()


def _one_sky_file(archive, when):
    for path in (archive / "measurements").rglob("*.parquet"):
        table = pq.ParquetFile(path).read()
        if (table["instrument_type"][0].as_py() == "ALLSKY"
                and table["retrieved_at"][0].as_py().astimezone(UTC) == when):
            return path, table
    raise AssertionError("no esta")


def _overwrite(path, table, column, values):
    i = table.schema.get_field_index(column)
    import pyarrow as pa
    pq.write_table(table.set_column(i, table.schema.field(i),
                                    pa.array(values, table.schema.field(i).type)), path)


@pytest.mark.parametrize("with_raw", [True, False])
def test_a_file_that_does_not_fit_is_left_alone(archive, with_raw):
    """Una hora que el algoritmo viejo no pudo escribir: no se sabe que es, no se toca."""
    path, table = _one_sky_file(archive, SKY[3])
    times = table["t_utc"].to_pylist()
    _overwrite(path, table, "t_utc", [times[0] - dt.timedelta(days=3)] + times[1:])
    if not with_raw:
        _without_raw(archive, "astrocamp_allsky", "20261205")
    before = path.read_bytes()
    out = R.run(archive, apply=True)
    assert path.read_bytes() == before
    word = "que no casan con su crudo" if with_raw else "sin crudo ni demostracion"
    assert out["allsky"][f"filas {word}, sin tocar"] == 300


def test_a_file_whose_values_are_not_those_of_the_raw_is_left_alone(archive):
    path, table = _one_sky_file(archive, SKY[3])
    stars = table["star_count"].to_pylist()
    _overwrite(path, table, "star_count", [stars[0] + 1] + stars[1:])
    before = path.read_bytes()
    out = R.run(archive, apply=True)
    assert path.read_bytes() == before
    assert out["allsky"]["ficheros que no casan con su crudo, sin tocar"] == 1


def test_a_reading_that_is_not_in_its_raw_is_left_alone(archive):
    when = dt.datetime(2026, 12, 5, 22, 0, 30, tzinfo=UTC)
    reading = when - dt.timedelta(seconds=40)
    loose = archive.parent / "suelto3"
    store_raw(_page(when, "Cloudy", None, reading), source="astrocamp_cloudhtml",
              site_id="nerpio", retrieved_at=when, suffix="html", root=loose)
    place = Path("raw") / "site=nerpio" / "source=astrocamp_cloudhtml"
    shutil.copytree(loose / place, archive / place, dirs_exist_ok=True)      # suelto, en .gz
    _legacy_watcher(archive, when, reading, None, temp=-20.0)
    out = R.run(archive, apply=True)
    assert out["cloudwatcher"]["lecturas que no casan con su crudo, sin tocar"] == 1
    assert _flags(archive)[-1] is None


def test_one_impossible_capture_does_not_stop_the_rest(archive):
    """H5: una captura cuya ultima etiqueta no cuadra con su recogida la rechaza el lector
    con una excepcion. Se cuenta y se deja; las demas se corrigen. Con crudo y sin el."""
    loose = archive.parent / "suelto5"
    odd = [dt.datetime(2026, 12, 7, 12, 1, 7, tzinfo=UTC), dt.datetime(2026, 12, 8, 12, 1, 7, tzinfo=UTC)]
    for when in odd:
        payload = _payload(when + dt.timedelta(minutes=6))
        store_raw(payload, source="astrocamp_allsky", site_id="nerpio", retrieved_at=when, root=loose)
        _legacy_sky(archive, when, payload)
    place = Path("raw") / "site=nerpio" / "source=astrocamp_allsky"
    archivepush.bundle_days(loose / place, archive / place, today="20270101")
    _without_raw(archive, "astrocamp_allsky", "20261208")
    out = R.run(archive, apply=True)
    assert out["allsky"]["ficheros que el lector rechaza, sin tocar"] == 2
    assert out["allsky"]["ficheros a corregir desde crudo"] == len(SKY)
    # Lo que se deja con la hora corrida no cuenta como verdad.
    hours = NT.allsky_hours(connect(archive), dt.datetime(2026, 12, 6, 12, tzinfo=UTC))
    assert hours == {}


# --- el comprobador ------------------------------------------------------------------------------

def test_the_checker_sees_a_shifted_capture_that_has_no_raw(repo, capsys):
    """H2: sin crudo y corrida una hora HACIA ATRAS no es futura ni se puede comparar."""
    archive = repo
    R.run(archive, apply=True)
    assert CHECK.main(["--archivo", str(archive)]) == 0
    when = dt.datetime(2026, 12, 7, 12, 1, 7, tzinfo=UTC)
    _legacy_sky(archive, when, _payload(when))
    capsys.readouterr()
    assert CHECK.main(["--archivo", str(archive)]) == 1
    assert "RECOGIDA SIN CRUDO Y A DESTIEMPO = 1" in capsys.readouterr().out


def test_the_checker_ignores_the_strip_of_a_frozen_watcher(repo):
    """H3: el aparato se para y la franja cambia horas despues: ya no habla de esa lectura."""
    archive = repo
    R.run(archive, apply=True)
    reading = WATCHER_DAY - dt.timedelta(seconds=40)                     # guardada nublada
    loose = archive.parent / "suelto6"
    store_raw(_page(WATCHER_DAY + dt.timedelta(hours=2), "Clear", None, reading),
              source="astrocamp_cloudhtml", site_id="nerpio",
              retrieved_at=WATCHER_DAY + dt.timedelta(hours=2), suffix="html", root=loose)
    place = Path("raw") / "site=nerpio" / "source=astrocamp_cloudhtml"
    for path in (loose / place).rglob("*.gz"):
        _bundle(archive / place / "year=2026" / "month=12" / "20261206.tar.xz", path)
    assert CHECK.main(["--archivo", str(archive)]) == 0


def test_the_checker_asks_nothing_of_a_reading_saved_already_stale(repo):
    """H3: el motor guarda nulo lo que ya estaba caducado al recogerlo, y hace bien."""
    archive = repo
    R.run(archive, apply=True)
    when = WATCHER_DAY + dt.timedelta(hours=3)
    reading = when - dt.timedelta(minutes=40)
    loose = archive.parent / "suelto8"
    store_raw(_page(when, "Cloudy", None, reading), source="astrocamp_cloudhtml", site_id="nerpio",
              retrieved_at=when, suffix="html", root=loose)
    _legacy_watcher(archive, when, reading, None)
    place = Path("raw") / "site=nerpio" / "source=astrocamp_cloudhtml"
    for path in (loose / place).rglob("*.gz"):
        _bundle(archive / place / "year=2026" / "month=12" / "20261206.tar.xz", path)
    assert CHECK.main(["--archivo", str(archive)]) == 0


@pytest.mark.parametrize("version, sky, flag, code", [
    # Otra recogida posterior con la misma version: es la fila vigente y manda SU pagina.
    (PIPELINE_VERSION, "Clear", True, 0), (PIPELINE_VERSION, "Cloudy", True, 1),
    # Posterior pero de la version vieja: los lectores siguen viendo la corregida, que dice
    # nublado como la pagina de la que salio. Aqui se la comparaba con esta otra.
    ("0.2.0", "Clear", True, 0)])
def test_the_checker_compares_the_row_in_force_with_its_own_scrape(repo, version, sky, flag, code):
    R.run(repo, apply=True)
    reading = WATCHER_DAY - dt.timedelta(seconds=40)
    when = WATCHER_DAY + dt.timedelta(minutes=5)
    loose = repo.parent / "suelto7"
    store_raw(_page(when, sky, None, reading), source="astrocamp_cloudhtml", site_id="nerpio",
              retrieved_at=when, suffix="html", root=loose)
    _legacy_watcher(repo, when, reading, flag, version=version)
    place = Path("raw") / "site=nerpio" / "source=astrocamp_cloudhtml"
    for path in (loose / place).rglob("*.gz"):
        _bundle(repo / place / "year=2026" / "month=12" / "20261206.tar.xz", path)
    assert CHECK.main(["--archivo", str(repo)]) == code


# Perder filas. El comprobador es la puerta antes de subir el archivo corregido.

def _of(root, kind, when):
    """El fichero en que se guardo una recogida (no el que anade la correccion)."""
    for path in (root / "measurements").rglob("*.parquet"):
        row = pq.ParquetFile(path).read().slice(0, 1).to_pylist()
        if (R.TAG not in path.name and row and row[0]["instrument_type"] == kind
                and row[0]["retrieved_at"] == when):
            return path
    raise AssertionError(f"no hay fichero de {kind} de {when}")


def _delete(path):
    path.unlink()


def _empty(path):
    pq.write_table(pq.ParquetFile(path).read().slice(0, 0), path)


def _halve(path):
    table = pq.ParquetFile(path).read()
    pq.write_table(table.slice(0, table.num_rows // 2), path)


@pytest.mark.parametrize("raw", ["con crudo", "sin crudo"])
@pytest.mark.parametrize("damage", [_delete, _empty, _halve])
@pytest.mark.parametrize("kind, when", [("ALLSKY", SKY[3]), ("CloudWatcher", WATCHER_DAY)])
def test_losing_rows_is_red_with_and_without_raw(archive, capsys, kind, when, damage, raw):
    if raw == "sin crudo":
        for source in ("astrocamp_allsky", "astrocamp_cloudhtml"):
            _without_raw(archive, source, "20261205")
    _commit(archive)
    R.run(archive, apply=True)
    code, text = _check(archive, capsys)
    assert code == 0, text
    # La otra mitad del fichero del CloudWatcher es del techo, que tampoco se puede perder.
    damage(_of(archive, kind, when))
    code, text = _check(archive, capsys)
    assert code == 1 and "FILAS PERDIDAS" in text.splitlines()[-1]


def test_each_sensor_answers_for_its_own_rows(repo, capsys):
    """Un fichero del CloudWatcher trae ademas la fila del techo."""
    path = _of(repo, "CloudWatcher", WATCHER_DAY)
    R.run(repo, apply=True)
    table = pq.ParquetFile(path).read()
    pq.write_table(table.take([1, 0]), path)               # otro fichero, las mismas filas
    code, text = _check(repo, capsys)
    assert code == 0, text
    pq.write_table(table.slice(1), path)
    code, text = _check(repo, capsys)
    assert code == 1 and text.splitlines()[-1].endswith("MAL: cloudwatcher: FILAS PERDIDAS = 1")
    pq.write_table(table.slice(0, 1), path)
    code, text = _check(repo, capsys)
    assert code == 1
    assert text.splitlines()[-1].endswith("MAL: partida: FILAS PERDIDAS DE OTROS SENSORES = 1")


def test_losing_every_row_of_the_allsky_is_red(repo, capsys):
    R.run(repo, apply=True)
    for path in list((repo / "measurements").rglob("*.parquet")):
        if "ALLSKY" in pq.ParquetFile(path).read()["instrument_type"].to_pylist():
            path.unlink()
    code, text = _check(repo, capsys)
    assert code == 1
    assert "allsky: FILAS PERDIDAS = 1500" in text
    assert "allsky: CAPTURA QUE ESTABA Y YA NO ESTA = 5" in text


def test_a_file_cut_short_is_red_and_says_so(repo, capsys):
    R.run(repo, apply=True)
    path = _of(repo, "ALLSKY", SKY[3])
    for left in (b"", path.read_bytes()[:500]):
        path.write_bytes(left)
        code, text = _check(repo, capsys)
        assert code == 1 and "no se pueden leer" in text and path.name in text.splitlines()[-1]


def test_a_repeated_row_that_loses_its_copy_is_red(repo, capsys):
    """Dos recogidas guardan las mismas lecturas: perder una se nota aunque quede la otra."""
    R.run(repo, apply=True)
    path = _of(repo, "ALLSKY", SKY[3])
    table = pq.ParquetFile(path).read()
    pq.write_table(pa.concat_tables([table, table.slice(0, 1)]), path)
    _commit(repo)
    pq.write_table(table, path)
    code, text = _check(repo, capsys)
    assert code == 1 and "allsky: FILAS PERDIDAS = 1" in text


def test_a_value_changed_in_a_capture_without_raw_is_red(archive, capsys):
    _without_raw(archive, "astrocamp_allsky", "20261205")
    _commit(archive)
    R.run(archive, apply=True)
    path = _of(archive, "ALLSKY", SKY[3])
    table = pq.ParquetFile(path).read()
    i = table.column_names.index("star_count")
    stars = pa.array([7777] + table["star_count"].to_pylist()[1:], table.schema.field(i).type)
    pq.write_table(table.set_column(i, table.schema.field(i), stars), path)
    code, text = _check(archive, capsys)
    assert code == 1 and "allsky: FILAS PERDIDAS = 1" in text


def test_what_was_already_missing_is_counted_and_is_not_red(archive, capsys):
    """Una captura y una lectura con crudo cuyas filas faltaban desde el primer dia."""
    _of(archive, "ALLSKY", SKY[0]).unlink()
    _of(archive, "CloudWatcher", WATCHER_DAY).unlink()
    _commit(archive)
    R.run(archive, apply=True)
    code, text = _check(archive, capsys)
    assert code == 0, text
    assert "cloudwatcher: lecturas frescas del crudo que ya faltaban = 1" in text
    assert "allsky: capturas con lecturas que ya faltaban = 1" in text
    # Y una perdida DE AHORA no se esconde entre las viejas.
    _of(archive, "ALLSKY", SKY[1]).unlink()
    _of(archive, "CloudWatcher", WATCHER_DAY + dt.timedelta(minutes=20)).unlink()
    code, text = _check(archive, capsys)
    assert code == 1 and "capturas con lecturas que ya faltaban = 1" in text
    assert "lecturas frescas del crudo que ya faltaban = 1" in text


@pytest.mark.parametrize("version, code", [
    ("0.2.0", 1), (None, 1), ("rara", 1), ("0.3", 1), ("0.3.0", 0), ("0.10.0", 0), ("1.0.0", 0)])
def test_an_allsky_row_that_readers_ignore_is_red(repo, capsys, version, code):
    R.run(repo, apply=True)
    path = _of(repo, "ALLSKY", SKY[3])
    table = pq.ParquetFile(path).read()
    i = table.column_names.index("pipeline_version")
    values = pa.array([version] + table["pipeline_version"].to_pylist()[1:], pa.string())
    pq.write_table(table.set_column(i, "pipeline_version", values), path)
    got, text = _check(repo, capsys)
    assert got == code
    assert ("FILA CON UNA VERSION QUE NO CUENTA = 1" in text) == bool(code)
    # El mismo criterio que los lectores, sin compartir codigo con ellos.
    import duckdb
    assert duckdb.execute(f"SELECT {NT.ALLSKY_DATED} FROM (SELECT ?::VARCHAR AS pipeline_version)",
                          [version]).fetchone()[0] == (not code)


def test_the_starting_point_is_the_last_commit_shared_with_the_remote(repo, tmp_path, capsys):
    """Con la correccion ya en un commit local y sin subir, sigue siendo lo de antes."""
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(tmp_path / "remoto.git")],
                   check=True, capture_output=True)
    pc = tmp_path / "pc"
    subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false",
                    str(tmp_path / "remoto.git"), str(pc)], check=True, capture_output=True)
    R.run(pc, apply=True)
    _of(pc, "ALLSKY", SKY[3]).unlink()
    _commit(pc)
    code, text = _check(pc, capsys)
    assert code == 1 and "allsky: FILAS PERDIDAS = 300" in text
    # Contra su propio commit no hay nada que ver, salvo la captura que tiene crudo.
    code, text = _check(pc, capsys, "--desde", "HEAD")
    assert code == 0 and "0 ficheros cambiados" in text


def test_without_a_starting_point_it_is_not_green(archive, tmp_path, capsys):
    R.run(archive, apply=True)
    code, text = _check(archive, capsys)
    assert code == 1 and "no hay commit de partida" in text
    _commit(archive)
    assert _check(archive, capsys)[0] == 0
    code, text = _check(archive, capsys, "--desde", "no-existe")
    assert code == 1 and "no hay commit de partida" in text
    # Una copia suelta DENTRO de otro repo: ese repo no sabe nada de ella.
    inside = archive / "copia"
    shutil.copytree(archive / "measurements", inside / "measurements")
    shutil.copytree(archive / "raw", inside / "raw")
    code, text = _check(inside, capsys)
    assert code == 1 and "no hay measurements/" in text


def test_the_checker_writes_nothing(repo):
    R.run(repo, apply=True)
    before = _tree(repo)
    CHECK.main(["--archivo", str(repo)])
    assert _tree(repo) == before


def _bundle(target, path):
    """Un paquete diario con una captura suelta (`archive.store_raw` la deja en gzip)."""
    import gzip
    import io
    import tarfile
    body = gzip.decompress(path.read_bytes())
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target, "w:xz") as tar:
        info = tarfile.TarInfo(path.name.removesuffix(".gz"))
        info.size = len(body)
        tar.addfile(info, io.BytesIO(body))


# --- las notas ----------------------------------------------------------------------------------

NIGHT = dt.date(2026, 12, 5)


def _stored_score(root, **changes):
    from astroweather.schema import SCHEMAS
    row = {name: None for name in SCHEMAS[NS.DATASET].names}
    row.update({"site_id": "nerpio", "date": NIGHT, "origin": "diario",
                "scored_utc": dt.datetime(2026, 12, 6, 10, tzinfo=UTC), "pipeline_version": NS.VERSION,
                "dark_hours": 11.5, "moon": 0.1, "roof_hours": 9.0, "roof_source": "tabla limpio",
                "roof_opened": True, "roof_samples": 30, "roof_table_hours": 9.0,
                "roof_table_quality": "limpio", "roof_dark_hours": 8.0, "d0_p_open": 0.8,
                "d0_open": True, "d0_expected_h": 6.0, "phot_hours": 0, "consensus_hours": 0,
                "d0_published_utc": dt.datetime(2026, 12, 5, 15, tzinfo=UTC),
                # Con la verdad mala: nueve horas de allsky que no existieron.
                "sky_hours": 9, "sky_clear_frac": 0.0, "cw_hours": 1, "cw_clear_frac": 1.0})
    row.update(changes)
    write_canonical([NS._finish(row)], dataset=NS.DATASET, site_id="nerpio", root=root)


def test_scores_get_the_new_sensor_truth_and_keep_everything_else(archive):
    _stored_score(archive, cw_clear_frac=0.0)
    old = NS.latest_scores(archive)[NIGHT]
    out = R.run(archive, apply=True, now=dt.datetime(2026, 12, 23, 12, tzinfo=UTC))
    new = NS.latest_scores(archive)[NIGHT]
    assert new["origin"] == "correccion" and new["scored_utc"] > old["scored_utc"]
    # CloudWatcher: 20:59 nublado (antes nulo: la hora no contaba) y, a las 21, dos
    # nublados y un despejado.
    assert (new["cw_hours"], new["cw_clear_frac"]) == (2, 0.0)
    # La allsky midio de 18:31 a 23:31: menos horas que las guardadas, y mandan las buenas.
    assert 0 < new["sky_hours"] < old["sky_hours"] and new["sky_clear_frac"] > 0.5
    touched = set(R.SENSOR_KEYS) | {"vote", "scored_utc", "origin"}
    assert {k: v for k, v in new.items() if k not in touched} == \
           {k: v for k, v in old.items() if k not in touched}
    assert new["d0_outcome"] == "acierto"
    # Los dos decian nublado; con la allsky en su hora, empatan y no hay voto.
    assert (old["vote"], new["vote"]) == ("nublada", None)
    assert out["notas"]["noches con otra verdad de sensores"] == 1
    # Y otro dia, sin nada que cambiar, no se escribe otra fila.
    once = _tree(archive)
    again = R.run(archive, apply=True, now=dt.datetime(2026, 12, 24, 12, tzinfo=UTC))
    assert _tree(archive) == once and again["notas"]["noches iguales"] == 1


def test_the_next_daily_pass_keeps_the_corrected_score(archive, tmp_path):
    """`nightscore.run_daily` rehace las ultimas noches y las funde con lo guardado."""
    _stored_score(archive)
    now = dt.datetime(2026, 12, 6, 12, tzinfo=UTC)
    R.run(archive, apply=True, now=now)
    fixed = NS.latest_scores(archive)[NIGHT]
    nowhere = tmp_path / "no-es-un-repo"
    nowhere.mkdir()
    NT.astropy_offline()
    NS.run_daily(archive, now=now + dt.timedelta(hours=1), data_repo=nowhere, archive_repo=nowhere)
    after = NS.latest_scores(archive)[NIGHT]
    assert {k: after[k] for k in R.SENSOR_KEYS} == {k: fixed[k] for k in R.SENSOR_KEYS}
    assert after["vote"] == fixed["vote"]


# El fotometro es el control: esta correccion no lo toca, y las horas suyas que votan en el
# consenso hay que recalcularlas con el suelo de ESE archivo.
PHOT_HOURS = [dt.datetime(2026, 12, 5, h, tzinfo=UTC) for h in (19, 20, 21, 22)]


def _photometer(root, hours=PHOT_HOURS):
    """Un cielo que sigue al modelo despejado con el suelo `FLOOR`."""
    from astroweather.calibration import CLEAR_LEVEL_CENTRE
    from astroweather.skymodel import predict
    times = [h + dt.timedelta(minutes=m) for h in hours for m in range(0, 60, 5)]
    skybackground._suelo_fichero.cache_clear()
    skybackground._suelo_actual.cache_clear()
    skybackground._serie_suelo.cache_clear()
    write_canonical([{"site_id": "nerpio", "t_utc": t, "instrument_type": "TESS",
                      "sky_mag_raw": p.predicted_mag + CLEAR_LEVEL_CENTRE, "instrument_id": "stars289",
                      "source": "tess", "retrieved_at": SKY[4]}
                     for t, p in zip(times, predict(times, root=root))],
                    dataset="measurements", site_id="nerpio", root=root)


@pytest.fixture
def lit(archive):
    """El archivo de siempre, con fotometro y una nota que lo recoge bien."""
    NT.astropy_offline()
    _photometer(archive)
    _stored_score(archive, phot_hours=4, phot_clear_frac=1.0)
    return archive


def test_the_photometer_is_read_with_the_floor_of_its_own_archive(lit, tmp_path, caplog):
    """H1: el suelo se leia siempre de `data/`; sin el, de una constante y sin decirlo."""
    from astroweather.calibration import observed_clear_hours
    truth = observed_clear_hours(since="2026-12-05", root=lit)
    assert truth == {h.replace(tzinfo=None): True for h in PHOT_HOURS}
    (lit / "sky_floor.json").unlink()
    skybackground._suelo_fichero.cache_clear()
    skybackground._suelo_actual.cache_clear()
    skybackground._serie_suelo.cache_clear()
    assert not any(observed_clear_hours(since="2026-12-05", root=lit).values()), \
        "con la constante sale otra verdad: por eso no puede ser callada"
    assert "se usa la constante" in caplog.text


@pytest.mark.parametrize("content", [None, "{roto", '{"suelo": 3}', "{}"])
def test_without_the_floor_the_scores_are_refused_and_nothing_is_written(lit, content):
    (lit / "sky_floor.json").unlink()
    if content is not None:
        (lit / "sky_floor.json").write_text(content, encoding="utf-8")
    skybackground._suelo_fichero.cache_clear()
    before = _tree(lit)
    for apply in (False, True):
        with pytest.raises(SystemExit, match="sky_floor.json"):
            R.run(lit, apply=apply)
    assert _tree(lit) == before
    assert R.run(lit, apply=True, scores=False)["reescritos"], "los sensores solos, si"


def test_a_floor_that_does_not_reproduce_the_photometer_stops_everything(lit):
    _floor(lit, 21.71)
    skybackground._suelo_fichero.cache_clear()
    skybackground._suelo_actual.cache_clear()
    before = _tree(lit)
    with pytest.raises(SystemExit, match="1 noches de 1 con las mismas horas: 2026-12-05"):
        R.run(lit, apply=True)
    assert _tree(lit) == before


def test_the_photometer_of_the_score_never_moves(archive):
    NT.astropy_offline()
    _photometer(archive)
    _stored_score(archive, phot_hours=4, phot_clear_frac=0.9995)     # a un redondeo de 1
    lit = archive
    R.run(lit, apply=True)
    new = NS.latest_scores(lit)[NIGHT]
    assert new["origin"] == "correccion"
    assert new["phot_hours"] == 4
    assert new["phot_clear_frac"] == pytest.approx(0.9995, abs=1e-6), "se copia, no se rehace"
    # A las 20 y 21 UTC el CloudWatcher dice nublado y los otros dos, despejado; a las 22
    # coinciden dos; a las 19 empatan (la allsky aun no pasa de 100 estrellas).
    assert (new["consensus_hours"], new["consensus_clear_frac"]) == (3, 1.0)
    assert new["vote"] == "despejada"


def test_a_night_with_photometer_data_newer_than_its_score_is_left_alone(archive):
    NT.astropy_offline()
    _photometer(archive)
    _stored_score(archive, phot_hours=3, phot_clear_frac=1.0)
    old = NS.latest_scores(archive)[NIGHT]
    out = R.run(archive, apply=True)
    assert NS.latest_scores(archive)[NIGHT] == old
    assert out["notas"]["noches con lecturas del fotometro posteriores a su nota, sin tocar"] == 1
    assert out["reescritos"], "los sensores se corrigen igual"


# --- entre desplegar el motor y corregir el archivo (H4) -------------------------------------------

def _sensors(row):
    return {k: row[k] for k in (*R.SENSOR_KEYS, "phot_hours", "phot_clear_frac", "vote")}


def test_what_the_runner_scores_before_or_during_the_correction_is_cured(lit, tmp_path):
    nowhere = tmp_path / "no-es-un-repo"
    nowhere.mkdir()
    twin = tmp_path / "gemelo"
    shutil.copytree(lit, twin)
    day = dt.datetime(2026, 12, 6, 12, tzinfo=UTC)
    R.run(twin, apply=True, now=day)
    good = _sensors(NS.latest_scores(twin)[NIGHT])

    # El motor nuevo puntua con la allsky aun corrida: no la mira y no inventa horas.
    NS.run_daily(lit, now=day, data_repo=nowhere, archive_repo=nowhere)
    window = NS.latest_scores(lit)[NIGHT]
    assert (window["sky_hours"], window["sky_clear_frac"]) == (9, 0.0), "lo guardado, sin mover"
    R.run(lit, apply=True, now=day + dt.timedelta(hours=1))
    assert _sensors(NS.latest_scores(lit)[NIGHT]) == good

    # Una pasada que leyo el archivo ANTES y sube DESPUES tapa la nota buena; el motor no
    # la recupera (`merge` no pierde horas) y repetir la herramienta, si.
    late = {**{k: v for k, v in window.items() if k in good or k in ("site_id", "date")},
            "scored_utc": day + dt.timedelta(hours=2), "origin": "diario"}
    write_canonical([late], dataset=NS.DATASET, site_id="nerpio", root=lit)
    assert _sensors(NS.latest_scores(lit)[NIGHT]) != good
    R.run(lit, apply=True, now=day + dt.timedelta(days=1))
    assert _sensors(NS.latest_scores(lit)[NIGHT]) == good


def test_the_tool_recognises_the_rows_the_engine_writes_today():
    """Si alguien bajase la version del motor, la herramienta desharia lo bueno."""
    assert R._version(PIPELINE_VERSION) >= R.FIXED
