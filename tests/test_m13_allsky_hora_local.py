"""M13, deshecho el 23-12-2026: la allsky NO corta a ninguna hora del reloj.

El 27-10 se concluyo que la camara paraba cada madrugada hacia las 05:00 locales y
se tiraban las horas posteriores. Era el amanecer: sus etiquetas son UTC y las
leiamos como hora de Madrid. La acota la noche cerrada (Sol < -18), y el aviso de
salud salta si deja de dar estrellas DENTRO de ella varias noches seguidas.
"""

from __future__ import annotations

import datetime as dt

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from astroweather import health
from astroweather import nighttruth as NT
from astroweather.workers.fetch_allsky import _timestamps

UTC = dt.timezone.utc


@pytest.mark.parametrize("hour", [
    dt.datetime(2026, 10, 15, 3, tzinfo=UTC),      # 05 locales: la primera que tiraba en verano
    dt.datetime(2026, 12, 15, 4, tzinfo=UTC),      # 05 locales en invierno
    dt.datetime(2026, 12, 15, 5, tzinfo=UTC)])
def test_la_noche_cerrada_cuenta_hasta_el_final(hour):
    T = NT.sensor_truths({}, {}, {hour: 400.0}, {hour: (-30.0, 0.0)}, lambda h: True)
    assert T["allsky"] == {hour: True}


def test_el_crepusculo_no_cuenta():
    hour = dt.datetime(2026, 12, 15, 6, tzinfo=UTC)
    assert NT.sensor_truths({}, {}, {hour: 400.0}, {hour: (-14.0, 0.0)}, lambda h: True)["allsky"] == {}


def test_el_salto_del_25_de_octubre_era_nuestro_cambio_de_hora():
    """Con la lectura vieja el final de las estrellas pasaba de 03:44 a 04:49 UTC de
    un dia para otro. Son etiquetas "05:44" y "05:49": la camara no salto nada."""
    ends = [_timestamps([label], when)[0] for label, when in (
        ("05:44:00", dt.datetime(2026, 10, 24, 6, 1, tzinfo=UTC)),
        ("05:49:00", dt.datetime(2026, 10, 25, 6, 1, tzinfo=UTC)))]
    assert ends[1] - ends[0] == dt.timedelta(days=1, minutes=5)


def _write_allsky(root, nights, cut_utc: dt.time | None, dead: set | None = None,
                  version=lambda night: "0.3.0"):
    """600 estrellas cada 2 min de 17 a 07 UTC; 0 desde `cut_utc` en las noches `dead`."""
    rows_t, rows_s, rows_v = [], [], []
    for n in nights:
        start = dt.datetime(n.year, n.month, n.day, 17, tzinfo=UTC)
        for i in range(0, 14 * 60, 2):
            t = start + dt.timedelta(minutes=i)
            off = cut_utc is not None and t.hour < 12 and t.time() >= cut_utc
            rows_t.append(t)
            rows_s.append(0 if off and (dead is None or n in dead) else 600)
            rows_v.append(version(n))
    d = root / "measurements" / "site=nerpio" / "year=2026" / "month=11"
    d.mkdir(parents=True)
    table = pa.table({"t_utc": pa.array(rows_t, pa.timestamp("us", tz="UTC")),
                      "instrument_type": ["ALLSKY"] * len(rows_t),
                      "instrument_id": ["indi-allsky-cam1"] * len(rows_t),
                      "retrieved_at": pa.array(rows_t, pa.timestamp("us", tz="UTC")),
                      "star_count": pa.array(rows_s, pa.int64()),
                      "pipeline_version": rows_v})
    pq.write_table(table, d / "allsky.parquet")


NOW = dt.datetime(2026, 11, 10, 12, tzinfo=UTC)
NIGHTS = [NOW.date() - dt.timedelta(days=i) for i in range(health.ALLSKY_NIGHTS, 0, -1)]


def test_el_amanecer_no_es_un_corte(tmp_path):
    # El 10-11 la noche astronomica acaba a las 05:26 UTC en Nerpio; las estrellas, despues.
    _write_allsky(tmp_path, NIGHTS, dt.time(6, 0))
    block = health.allsky_cut_block(tmp_path, NOW)
    assert (block["noches_miradas"], block["noches_con_corte"]) == (health.ALLSKY_NIGHTS, 0)
    assert block["nivel"] == "ok" and block["hora_corte_local"] is None


@pytest.mark.parametrize("cut, local", [(dt.time(1, 0), 2), (dt.time(4, 0), 5)])
def test_quedarse_sin_estrellas_antes_del_alba_avisa(tmp_path, cut, local):
    # El segundo caso (05 locales) era el "corte habitual" que se perdonaba.
    _write_allsky(tmp_path, NIGHTS, cut)
    block = health.allsky_cut_block(tmp_path, NOW)
    assert block["nivel"] == "aviso" and block["hora_corte_local"] == local
    assert block["noches_con_corte"] == block["noches_con_corte_temprano"] == health.ALLSKY_NIGHTS


def test_dos_noches_que_acaban_en_nube_no_avisan(tmp_path):
    _write_allsky(tmp_path, NIGHTS, dt.time(1, 0), dead=set(NIGHTS[2:4]))
    block = health.allsky_cut_block(tmp_path, NOW)
    assert (block["nivel"], block["noches_con_corte"]) == ("ok", 2)


def test_las_noches_con_la_hora_corrida_no_dan_un_aviso_falso(tmp_path):
    """Entre desplegar el motor y corregir el archivo, el amanecer mal fechado parecia un
    corte en noche cerrada: 4 de 7 noches el 09-12 en el archivo de verdad."""
    _write_allsky(tmp_path, NIGHTS, dt.time(4, 0), version=lambda n: "0.2.0")
    block = health.allsky_cut_block(tmp_path, NOW)
    assert (block["nivel"], block["noches_miradas"], block["noches_con_corte"]) == ("ok", 0, 0)
    assert block["motivo"] == "7 noches sin mirar: su allsky sigue guardada con la hora corrida"


def test_a_medio_corregir_solo_se_miran_las_buenas(tmp_path):
    good = set(NIGHTS[3:])
    _write_allsky(tmp_path, NIGHTS, dt.time(1, 0),
                  version=lambda n: "0.10.0" if n in good else "0.2.0")
    block = health.allsky_cut_block(tmp_path, NOW)
    assert (block["nivel"], block["noches_miradas"], block["noches_con_corte"]) == ("aviso", 4, 4)
    assert "3 noches sin mirar" in block["motivo"]


def test_una_fila_con_la_hora_corrida_no_vota(tmp_path):
    import duckdb
    since = dt.datetime(2026, 11, 1, tzinfo=UTC)
    _write_allsky(tmp_path, NIGHTS, None, version=lambda n: "0.2.0" if n == NIGHTS[0] else "0.3.0")
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.execute(f"CREATE VIEW measurements AS FROM read_parquet('{tmp_path.as_posix()}/**/*.parquet')")
    nights = {NT.night_of(h) for h in NT.allsky_hours(con, since)}
    assert nights == set(NIGHTS[1:])
