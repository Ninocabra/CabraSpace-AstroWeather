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
import math
import shutil
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from astroweather import archivepush, health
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


def _legacy_watcher(root, when, reading, flag, temp=-2.5):
    return write_canonical([
        {"site_id": "nerpio", "t_utc": reading, "t_sky_ir": temp, "sky_index": 3.1, "t2m": 10.0,
         "clear_flag": flag, "instrument_type": "CloudWatcher", "instrument_id": "cloudwatcher4",
         "source": "astrocamp_cloudwatcher", "retrieved_at": when, "pipeline_version": "0.2.0"},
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
    return root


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


def test_the_independent_checker_goes_from_red_to_green(archive, capsys):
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


def test_the_tool_recognises_the_rows_the_engine_writes_today():
    """Si alguien bajase la version del motor, la herramienta desharia lo bueno."""
    assert R._version(PIPELINE_VERSION) >= R.FIXED
