# -*- coding: utf-8 -*-
"""Lo que se publica cuando la fuente del sitio NO responde.

AstroCamp se cayo el 31-08-2026 a las 10:22 UTC y no volvio en toda la tarde.
Lo que el panel haga en ese caso no es un detalle de presentacion: es la
diferencia entre "no lo se" y un numero inventado, y este proyecto ya se ha
tropezado cuatro veces con esa frontera en un solo dia.

La regla: se conserva la ultima lectura, viaja CUANDO se midio, y lo que no se
pueda fechar con honestidad no se publica.
"""

import datetime as dt

import pytest

from astroweather import nowcast, site_now, webexport
from astroweather.archive import write_canonical
from astroweather.site import NERPIO


UTC = dt.timezone.utc


@pytest.fixture
def sin_sitio(monkeypatch):
    """AstroCamp no responde: `site_now.fetch` revienta."""
    def revienta(site=None):
        raise RuntimeError("ConnectTimeout")
    monkeypatch.setattr(webexport.site_now, "fetch", revienta)


def _archivo(monkeypatch, valores):
    """`valores` es {columna: (valor, hora)}."""
    monkeypatch.setattr(webexport, "_ultimo_del_archivo",
                        lambda columnas, root=None: {c: v for c, v in valores.items()
                                                     if c in columnas})


def test_sin_respuesta_los_techos_conservan_su_ultimo_estado(sin_sitio, monkeypatch):
    cuando = dt.datetime(2026, 8, 31, 10, 22, 36, tzinfo=UTC)
    _archivo(monkeypatch, {"roof_open": (False, cuando)})
    panel = webexport._sensores(NERPIO)
    assert panel["incompleto"] == "sin respuesta"
    # La cuenta de hace ocho horas no se publica como si fuera la de ahora.
    assert panel["techos_total"] is None
    assert panel["techos_estado_archivo"] is False
    assert panel["del_archivo"]["techos"] == cuando.isoformat(timespec="seconds")


def _fila_de_techos(root, cuando, abiertos, flags="auto"):
    """La fila que escribe `scrape_astrocamp.to_rows`, en un archivo de verdad."""
    fila = {"site_id": NERPIO.site_id, "t_utc": cuando, "roof_open": abiertos > 0,
            "instrument_type": "RoofStatus", "instrument_id": "astrocamp_roofs",
            "source": "astrocamp_roofs", "retrieved_at": cuando,
            "quality_flags": (f"open={abiertos}/18;Internet (1)=Online" if flags == "auto"
                              else flags)}
    write_canonical([fila], dataset="measurements", site_id=NERPIO.site_id, root=root)
    # `queries.connect` pide que haya tambien previsiones, como en el archivo.
    write_canonical([{"site_id": NERPIO.site_id, "model": "m", "run_utc": cuando,
                      "valid_utc": cuando, "retrieved_at": cuando}],
                    dataset="forecasts", site_id=NERPIO.site_id, root=root)


@pytest.mark.parametrize("abiertos", [0, 1, 17])
def test_con_el_estado_del_techo_viaja_su_cuenta_y_no_se_confunde_con_la_viva(
        sin_sitio, tmp_path, abiertos):
    """1 de 18 se archiva como `roof_open` = True, igual que 18 de 18: sin la cuenta,
    quien lea el panel no puede saber si el observatorio esta abierto."""
    cuando = dt.datetime.now(UTC).replace(microsecond=0) - dt.timedelta(minutes=20)
    _fila_de_techos(tmp_path, cuando - dt.timedelta(minutes=30), 18)
    _fila_de_techos(tmp_path, cuando, abiertos)
    # Otro instrumento, mas reciente y con sus propias marcas: no es de techos.
    despues = cuando + dt.timedelta(minutes=5)
    write_canonical([{"site_id": NERPIO.site_id, "t_utc": despues, "t2m": 5.0,
                      "instrument_type": "WeatherStation", "instrument_id": "otra",
                      "source": "otra", "retrieved_at": despues, "quality_flags": "recortado"}],
                    dataset="measurements", site_id=NERPIO.site_id, root=tmp_path)
    panel = webexport._sensores(NERPIO, tmp_path)
    assert (panel["techos_abiertos_archivo"], panel["techos_total_archivo"]) == (abiertos, 18)
    # Lo que la web ya lee, igual que antes.
    assert panel["techos_estado_archivo"] is (abiertos > 0)
    assert panel["techos_abiertos"] is None and panel["techos_total"] is None
    assert dt.datetime.fromisoformat(panel["del_archivo"]["techos"]) == cuando


@pytest.mark.parametrize("flags", [None, "", "Internet (1)=Online", "open=19/18", "open=3/0"])
def test_una_fila_sin_cuenta_no_coge_la_de_otra_hora(sin_sitio, tmp_path, flags):
    cuando = dt.datetime.now(UTC).replace(microsecond=0) - dt.timedelta(minutes=20)
    _fila_de_techos(tmp_path, cuando - dt.timedelta(minutes=30), 18)
    _fila_de_techos(tmp_path, cuando, 1, flags=flags)
    panel = webexport._sensores(NERPIO, tmp_path)
    assert panel["techos_estado_archivo"] is True
    assert "techos_abiertos_archivo" not in panel and "techos_total_archivo" not in panel


@pytest.mark.parametrize("abiertos, hace_min, juicio", [
    (18, 2, (True, None)),
    (1, 2, (None, "lectura_contradictoria")),
    (18, 30, (None, "sin_seguridad")),           # el "Safe" es de media hora despues
])
def test_la_pagina_sin_techos_de_punta_a_punta(monkeypatch, tmp_path, abiertos, hace_min, juicio):
    """La fila archivada, `_sensores` con una pagina viva a la que le falta la tabla
    de techos, y lo que concluye `nowcast`."""
    ahora = dt.datetime.now(UTC).replace(microsecond=0)
    cuando = ahora - dt.timedelta(minutes=hace_min)
    _fila_de_techos(tmp_path, cuando, abiertos)
    pagina = site_now.summarise({
        "meteo": [{"t_utc": ahora, "t_out": 5.0}], "roofs": {},
        "safety_log": [{"t_utc": ahora - dt.timedelta(hours=3),
                        "message": "Status: Safe.  SunAlt(1) is Night.."}]}, retrieved_at=ahora)
    monkeypatch.setattr(webexport.site_now, "fetch", lambda site=None: pagina)
    panel = webexport._sensores(NERPIO, tmp_path)
    assert panel["estado_seguridad"] == "Safe" and panel["fresco"] is True
    obs = nowcast.observation_from_panel(panel)
    assert (obs.read_utc, obs.roofs_open, obs.roofs_total) == (cuando, abiertos, 18)
    assert nowcast.evidence(obs, ahora, ahora - dt.timedelta(hours=4)) == juicio


def test_si_el_sitio_responde_no_se_rescatan_los_techos(monkeypatch):
    """La guarda no puede quedarse encendida: con respuesta, manda la respuesta."""
    class Ahora:
        retrieved_at = dt.datetime(2026, 8, 31, 21, 0, tzinfo=UTC)
        t_utc = dt.datetime(2026, 8, 31, 21, 0, tzinfo=UTC)
        age_minutes = 1.0
        meteo_fresh = True
        sky_fresh = True
        roofs_open, roofs_total = 18, 18
        missing_note = None
        t_out = rh_out = dew_point = dew_margin = None
        dew_risk = "desconocido"
        wind_ms = wind_dir = pressure = sky_temp = sky_index = None
        sky_clear = safety_status = None

    monkeypatch.setattr(webexport.site_now, "fetch", lambda site=None: Ahora())
    _archivo(monkeypatch, {"roof_open": (True, dt.datetime(2026, 8, 30, tzinfo=UTC))})
    panel = webexport._sensores(NERPIO)
    assert panel["techos_total"] == 18
    assert "techos_estado_archivo" not in panel
    assert "techos" not in panel["del_archivo"]


def test_el_margen_de_rocio_no_resta_dos_horas_distintas(sin_sitio, monkeypatch):
    """El fallo real del 31-08, con sus numeros.

    La temperatura se rescataba de AEMET -- viva, 16:00 UTC -- y el punto de
    rocio de AstroCamp -- muerta desde las 10:21 --, y la resta daba 25,8 grados
    de margen mezclando dos medidas separadas casi seis horas: un numero
    plausible y sin significado, en el campo que avisa de condensacion.
    """
    _archivo(monkeypatch, {
        "t2m": (34.6, dt.datetime(2026, 8, 31, 16, 0, tzinfo=UTC)),
        "dew_point": (8.8, dt.datetime(2026, 8, 31, 10, 21, 8, tzinfo=UTC)),
    })
    panel = webexport._sensores(NERPIO)
    assert panel["temperatura"] == 34.6 and panel["punto_rocio"] == 8.8
    assert panel["margen_rocio"] is None, "no se puede restar entre dos instantes"


def test_con_las_dos_mitades_a_la_misma_hora_si_se_deriva(sin_sitio, monkeypatch):
    """Y al reves: si son del mismo momento, la resta es legitima."""
    cuando = dt.datetime(2026, 8, 31, 10, 21, 8, tzinfo=UTC)
    _archivo(monkeypatch, {"t2m": (20.0, cuando), "dew_point": (8.0, cuando)})
    panel = webexport._sensores(NERPIO)
    assert panel["margen_rocio"] == 12.0
