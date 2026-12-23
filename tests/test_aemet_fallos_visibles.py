# -*- coding: utf-8 -*-
"""Si AEMET rechaza la peticion, el trabajo FALLA (23-12-2026).

El 05-12-2026 caduco la clave y `aemet_horario` siguio diciendo «ok, filas=0»
cada ocho horas durante 18 dias. El 28-11 un limite de peticiones se comio un dia
de `aemet` igual: «ok, filas=0» y hasta manana. Los textos de estas pruebas son
los que devolvio AEMET esos dias, sacados del log de Actions.
"""

import datetime as dt

import pytest

from astroweather import scheduler
from astroweather.archive import write_canonical
from astroweather.workers import fetch_aemet

CADUCADA = {"estado": 401, "descripcion": "La API Key ha expirado. Genere una nueva API Key"}
LIMITE = {"estado": 429, "descripcion": "Se ha alcanzado uno de los limites de uso. "
                                        "Vuelva a intentarlo el proximo minuto."}
SIN_DATOS = {"estado": 404, "descripcion": "No hay datos que satisfagan esos criterios"}
BIEN = {"estado": 200, "datos": "https://opendata.aemet.es/opendata/sh/abc"}
HORARIO = [{"fint": "2026-12-05T10:00:00+0000", "ta": 4.1, "hr": 60.0}]
DIARIO = [{"fecha": "2026-12-01", "tmed": "4,1"}]


class _Resp:
    status_code = 200
    encoding = None

    def __init__(self, cuerpo):
        self._cuerpo = cuerpo

    def json(self):
        return self._cuerpo


@pytest.fixture
def aemet(monkeypatch):
    """AEMET de mentira: contesta los sobres de `sobres`, uno por peticion (el
    ultimo se repite), y apunta lo que se pide y lo que se archiva."""
    estado = {"sobres": [], "datos": HORARIO, "pedidas": [], "filas": []}

    def get(url, **kw):
        if not url.startswith(fetch_aemet.BASE):
            return _Resp(estado["datos"])
        estado["pedidas"].append(url)
        i = min(len(estado["pedidas"]), len(estado["sobres"])) - 1
        return _Resp(estado["sobres"][i])
    monkeypatch.setattr(fetch_aemet.requests, "get", get)
    monkeypatch.setattr(fetch_aemet.time, "sleep", lambda s: None)
    monkeypatch.setattr(fetch_aemet, "_api_key", lambda: "KEY")
    monkeypatch.setattr(fetch_aemet, "store_raw", lambda *a, **k: None)
    monkeypatch.setattr(fetch_aemet, "write_canonical",
                        lambda filas, **k: estado["filas"].extend(filas))
    return estado


def _un_dia():
    return fetch_aemet.run(start=dt.date(2026, 12, 1), end=dt.date(2026, 12, 5))


@pytest.mark.parametrize("sobre", [
    CADUCADA,
    {**CADUCADA, "estado": 200 + 1},                      # aunque cambie el numero...
    {"estado": 401, "descripcion": "No autorizado"},      # ...o el texto
    {"estado": 403},
])
@pytest.mark.parametrize("corre", [fetch_aemet.run_hourly, _un_dia])
def test_la_clave_rechazada_tumba_el_trabajo_a_la_primera(aemet, sobre, corre):
    aemet["sobres"] = [sobre]
    with pytest.raises(fetch_aemet.ClaveRechazada):
        corre()
    # Sin insistir con las otras estaciones: eran 7,5 s por pasada para nada.
    assert len(aemet["pedidas"]) == 1


@pytest.mark.parametrize("corre", [fetch_aemet.run_hourly, _un_dia])
def test_el_limite_de_peticiones_se_reintenta(aemet, corre):
    aemet["sobres"] = [LIMITE]
    with pytest.raises(fetch_aemet.AemetSinRespuesta, match="limites de uso"):
        corre()


def test_el_trabajo_no_marca_su_fecha_y_se_reintenta_en_la_pasada_siguiente(aemet, tmp_path,
                                                                            monkeypatch):
    """La consecuencia que importa, por el camino de verdad: `colector.pasada`."""
    from astroweather import colector
    monkeypatch.setattr(scheduler, "TALLY", {})
    monkeypatch.setattr(colector, "TALLY", scheduler.TALLY)
    ahora = dt.datetime(2026, 12, 5, 20, 1, tzinfo=dt.timezone.utc)
    aemet["sobres"] = [CADUCADA]
    resumen = colector.pasada(ahora=ahora, root=tmp_path, only={"aemet_horario"})
    assert resumen["fallidos"] == ["aemet_horario"]
    assert scheduler.LAST_ERROR["aemet_horario"] == "ClaveRechazada"
    # Media hora despues, con la clave renovada, vuelve sola.
    aemet["sobres"] = [BIEN]
    resumen = colector.pasada(ahora=ahora + dt.timedelta(minutes=30), root=tmp_path,
                              only={"aemet_horario"})
    assert resumen["ejecutados"] == ["aemet_horario"] and len(aemet["filas"]) == 3


@pytest.mark.parametrize("sobre", [
    {"estado": 429, "descripcion": "Limite de peticiones excedido para su API Key"},
    {"estado": 404, "descripcion": "No hay datos para esa estacion con su API Key"},
])
def test_nombrar_la_clave_no_es_rechazarla(aemet, sobre):
    aemet["sobres"] = [sobre, BIEN, BIEN]
    assert fetch_aemet.run_hourly() == 2


def test_que_no_haya_datos_no_es_un_error(aemet):
    """Una estacion apagada contesta 404: el trabajo esta bien, y de que calla la
    fuente se ocupa `salud`. Si fallara, se reintentaria 48 veces al dia."""
    aemet["sobres"] = [SIN_DATOS]
    assert fetch_aemet.run_hourly() == 0
    assert len(aemet["pedidas"]) == len(fetch_aemet.STATIONS)
    assert _un_dia() == 0


def test_una_estacion_que_falla_no_tira_las_otras(aemet, capsys):
    aemet["sobres"] = [BIEN, LIMITE, BIEN]
    assert fetch_aemet.run_hourly() == 2 and len(aemet["filas"]) == 2
    avisos = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::warning::[aemet]")]
    assert len(avisos) == 1 and "7072Y" in avisos[0]


def test_el_relleno_de_anios_no_se_cae_por_una_ventana(aemet):
    aemet["sobres"], aemet["datos"] = [SIN_DATOS, LIMITE, BIEN], DIARIO
    assert fetch_aemet.run(start=dt.date(2025, 1, 1), end=dt.date(2026, 6, 1)) == 1


# --- al renovar la clave, el hueco se rellena solo -------------------------------------------

def _dias(root, *fechas, estacion="7067Y"):
    write_canonical([{"site_id": "nerpio", "date": f, "station_id": estacion, "t_mean": 4.0,
                      "source": "aemet_opendata",
                      "retrieved_at": dt.datetime(2026, 12, 4, 19, tzinfo=dt.timezone.utc)}
                     for f in fechas], dataset="daily_observations", site_id="nerpio", root=root)


@pytest.mark.parametrize("ultimo, hoy, desde", [
    (dt.date(2026, 12, 1), dt.date(2026, 12, 23), dt.date(2026, 12, 2)),     # el hueco entero
    (dt.date(2026, 12, 19), dt.date(2026, 12, 23), dt.date(2026, 12, 16)),   # un dia normal
    (dt.date(2024, 1, 1), dt.date(2026, 12, 23), dt.date(2026, 6, 26)),      # con tope
])
def test_se_pide_desde_el_ultimo_dia_archivado(tmp_path, ultimo, hoy, desde):
    _dias(tmp_path, ultimo - dt.timedelta(days=5), ultimo)
    _dias(tmp_path, hoy, estacion="OTRA")                    # no cuenta: no es la nuestra
    assert scheduler._aemet_start(hoy, tmp_path) == desde
    assert len(list(fetch_aemet._chunks(desde, hoy))) <= 2


def test_sin_archivo_se_pide_la_semana(tmp_path):
    assert scheduler._aemet_start(dt.date(2026, 12, 23), tmp_path) == dt.date(2026, 12, 16)
    _dias(tmp_path, dt.date(2026, 12, 1), estacion="OTRA")   # archivo, pero sin la nuestra
    assert scheduler._aemet_start(dt.date(2026, 12, 23), tmp_path) == dt.date(2026, 12, 16)


def test_el_hueco_no_se_salta_si_falla_su_primera_ventana(aemet, monkeypatch):
    """Dos ventanas: si la vieja falla y entra la nueva, el ultimo dia archivado
    pasa por encima del hueco y nadie vuelve a pedirlo."""
    visto = []

    def inicio(hoy):
        visto.append(hoy)
        return hoy - dt.timedelta(days=250)               # dos ventanas sea el dia que sea
    monkeypatch.setattr(scheduler, "_aemet_start", inicio)
    aemet["sobres"], aemet["datos"] = [LIMITE, BIEN], DIARIO
    with pytest.raises(fetch_aemet.AemetSinRespuesta):
        scheduler._job_aemet()
    assert aemet["filas"] == [] and len(aemet["pedidas"]) == 1
    hoy = dt.datetime.now(dt.timezone.utc).date()
    assert visto == [hoy] and str(hoy - dt.timedelta(days=250)) in aemet["pedidas"][0]


def test_el_inicio_no_monta_todas_las_vistas(tmp_path, monkeypatch):
    """`queries.connect` tarda ~10 s, y con AEMET fallando se pagaria 48 veces al dia."""
    from astroweather import queries
    monkeypatch.setattr(queries, "connect", lambda *a, **k: pytest.fail("vistas completas"))
    _dias(tmp_path, dt.date(2026, 12, 1))                 # sin medidas ni previsiones
    assert scheduler._aemet_start(dt.date(2026, 12, 23), tmp_path) == dt.date(2026, 12, 2)
