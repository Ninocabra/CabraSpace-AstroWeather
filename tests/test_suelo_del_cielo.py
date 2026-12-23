"""El ajuste diario del suelo del cielo no se acumula (23-12-2026).

El modelo lee el suelo de la SERIE, por fecha, y el sesgo se le restaba al numero que
habia escrito el ajuste de ayer. Como ese numero ya no entraba en la cuenta, la misma
correccion se sumaba cada dia: de 21,73 a 22,52, y vuelta a empezar al pasar de lo
plausible. Tres vueltas entre octubre y diciembre.

Aqui el Sol, la Luna y el modelo son los de verdad; solo el fotometro es de mentira, y
lee siempre `DARKER` mag mas oscuro que lo que el modelo dice con la serie.
"""

import datetime as dt
import json
import types

import pytest

from astroweather import archive, skybackground, verification
from astroweather.skybackground import FLOOR_FICHERO, NATURAL_FLOOR_MAG, epoch_floor
from astroweather.skymodel import predict

UTC = dt.timezone.utc
SERIES = [{"centro": "2019-09-23T20:00:00+00:00", "suelo": 21.585, "n": 1477},
          {"centro": "2026-08-17T20:00:00+00:00", "suelo": 22.056, "n": 1300}]
DARKER = 0.03
# Alrededor de tres lunas nuevas: de sobra para las 200 horas limpias que se piden.
HOURS = [new_moon + dt.timedelta(days=day, hours=hour)
         for new_moon in (dt.datetime(2026, 10, 10, tzinfo=UTC), dt.datetime(2026, 11, 9, tzinfo=UTC),
                          dt.datetime(2026, 12, 8, tzinfo=UTC))
         for day in range(-6, 7) for hour in range(-5, 5)]


def _forget():
    for cached in (skybackground._suelo_fichero, skybackground._suelo_actual, skybackground._serie_suelo):
        cached.cache_clear()


def _write(folder, **content):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / FLOOR_FICHERO).write_text(json.dumps(content), encoding="utf-8")
    _forget()


def _read(folder):
    return json.loads((folder / FLOOR_FICHERO).read_text(encoding="utf-8"))


def _photometer(monkeypatch, readings):
    """`connect(...)` devuelve estas lecturas horarias, pida lo que pida la consulta."""
    rows = [(t.replace(tzinfo=None), m) for t, m in readings]
    fake = types.SimpleNamespace(execute=lambda _sql: types.SimpleNamespace(fetchall=lambda: rows))
    monkeypatch.setattr("astroweather.queries.connect", lambda root=None: fake)
    monkeypatch.setattr(verification, "connect", lambda root=None: fake)


@pytest.fixture
def site(tmp_path, monkeypatch):
    """Un archivo con su serie, y un `data/` con OTRO suelo, que nadie debe mirar."""
    root = tmp_path / "archivo"
    monkeypatch.setattr(archive, "DATA_ROOT", tmp_path / "data")
    _write(tmp_path / "data", suelo=21.0, serie=[{**p, "suelo": 21.0} for p in SERIES])
    _write(root, suelo=22.006, medido=True, serie=SERIES)
    _photometer(monkeypatch, [(p.t_utc, p.predicted_mag + DARKER) for p in predict(HOURS, root=root)])
    yield root
    _forget()


EXPECTED = pytest.approx(22.056 + DARKER, abs=0.0015)


def test_medir_diez_dias_lo_mismo_da_diez_veces_lo_mismo(site):
    floors = [skybackground.fit_epoch_floor(root=site)["suelo"] for _ in range(10)]
    assert floors == [EXPECTED] * 10
    assert len(set(floors)) == 1
    assert _read(site)["serie"] == SERIES, "el ajuste diario no toca la deriva"


def test_llamado_como_en_produccion_no_se_acumula(site, monkeypatch):
    """Sin `root`, sobre `data/`: es como lo lanza el colector y donde se veia el fallo.
    Con otro `root`, el codigo de antes acertaba de rebote (leia de un sitio y escribia
    en otro), asi que las pruebas de abajo solas no lo habrian visto."""
    monkeypatch.setattr(archive, "DATA_ROOT", site)
    _forget()
    floors = [skybackground.fit_epoch_floor()["suelo"] for _ in range(10)]
    assert floors == [EXPECTED] * 10 and len(set(floors)) == 1


@pytest.mark.parametrize("yesterday", [21.73, 22.006, 22.49, 22.524, None])
def test_da_igual_lo_que_se_escribiera_ayer(site, yesterday):
    """22,524 es el ultimo valor antes de una de las caidas: al leerlo se rechaza."""
    _write(site, suelo=yesterday, serie=SERIES)
    assert skybackground.fit_epoch_floor(root=site)["suelo"] == EXPECTED
    assert epoch_floor(root=site) == EXPECTED, "lo que lee el recomendador"


def test_sin_serie_se_llega_en_una_pasada_y_ahi_se_queda(site):
    """El primer dia de una maquina nueva: el modelo usa la constante y el sesgo es grande."""
    _write(site)
    first = skybackground.fit_epoch_floor(root=site)
    assert first["suelo_del_modelo"] == NATURAL_FLOOR_MAG
    floors = [first["suelo"]] + [skybackground.fit_epoch_floor(root=site)["suelo"] for _ in range(4)]
    assert floors == [pytest.approx(22.056 + DARKER, abs=0.01)] * 5


def test_un_suelo_imposible_no_se_escribe(site, monkeypatch, caplog):
    """Escribirlo es quedarse con la constante sin decirlo: al leerlo se descarta."""
    _photometer(monkeypatch, [(p.t_utc, 22.58) for p in predict(HOURS, root=site)])
    before = (site / FLOOR_FICHERO).read_bytes()
    out = skybackground.fit_epoch_floor(root=site)
    assert not out["medido"] and "imposible" in out["porque"]
    assert "se queda el anterior" in caplog.text
    assert (site / FLOOR_FICHERO).read_bytes() == before
    assert epoch_floor(root=site) == 22.006


def test_la_serie_se_mide_con_el_suelo_de_su_archivo(site):
    """Con el de `data/` (21,0) saldria corrida un punto entero, y se llevaria por
    delante lo demas que hay en el fichero."""
    out = skybackground.fit_floor_series(root=site, ventana_dias=400, paso_dias=30)
    assert out["serie"] and all(p["sesgo"] == pytest.approx(-DARKER, abs=0.0015) for p in out["serie"])
    # Dentro de +-200 dias de noviembre, la serie vale 22,056 menos lo que baja hacia 2019.
    assert all(21.95 < p["suelo"] < 22.10 for p in out["serie"])
    assert _read(site)["suelo"] == 22.006


def test_repetir_la_serie_no_la_mueve(site, monkeypatch):
    """Con el suelo subiendo y todas las horas antes del centro de la ventana."""
    _write(site, suelo=22.0, serie=[{"centro": "2026-10-01T00:00:00+00:00", "suelo": 21.8},
                                    {"centro": "2026-12-20T00:00:00+00:00", "suelo": 22.1}])
    _photometer(monkeypatch, [(p.t_utc, p.predicted_mag + DARKER) for p in predict(HOURS, root=site)])
    runs = [[p["suelo"] for p in skybackground.fit_floor_series(root=site, ventana_dias=400,
                                                                paso_dias=30)["serie"]] for _ in range(4)]
    assert len(runs[0]) >= 1 and all(21.85 < v < 22.10 for v in runs[0])
    for again in runs[1:]:
        assert again == pytest.approx(runs[0], abs=0.0015)


def test_el_sesgo_del_fotometro_tambien_usa_el_suelo_de_su_archivo(site):
    assert verification.photometer_bias(root=site)["sesgo"] == pytest.approx(-DARKER, abs=0.0015)
