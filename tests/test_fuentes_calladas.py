# -*- coding: utf-8 -*-
"""Una fuente que se calla tiene que verse en `salud` (23-12-2026).

Lo que paso: el PM2.5 de AstroCamp llevaba un mes sin un dato y AEMET 18 dias
(la clave caduco el 05-12), y `salud` no decia nada porque solo miraba cinco
sensores. AEMET ademas salia en verde: el trabajo terminaba «ok» con cero filas.

Lo que se protege:

1. Mas de tres periodos sin dato nuevo -> sale, con la fecha del ultimo dato. Y
   solo entonces: con todo al dia no sale nada.
2. Un trabajo que termina «ok» sin traer nada no engana a nadie.
3. WeatherNext viaja por meses cerrados: fuera del runner no es una averia.
4. La clave caducada es rojo; renovada sin cambiar la fecha, aviso.
5. El motivo no cambia de una pasada a otra si no ha cambiado nada: se publica.
6. La sombra no falla nunca, asi que parada parecia hecha: se ve por lo que archiva.
"""

import datetime as dt
import inspect
import json
import shutil

import pytest

from astroweather import health as H
from astroweather import scheduler
from astroweather.archive import write_canonical

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
H1 = dt.timedelta(hours=1)
CADUCA = dt.date(2027, 3, 1)


@pytest.fixture(autouse=True)
def _entorno(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(scheduler, "CREDENTIAL_DEADLINES", {"AEMET_API_KEY": CADUCA})


def _fila(nombre, cuando):
    """Una fila de la fuente `nombre` como la escribe su trabajo."""
    fuente = H.SOURCES[nombre]
    comun = {"site_id": "nerpio", "retrieved_at": cuando}
    if fuente.dataset == "measurements":
        origen = fuente.sql.split("'")[1]
        return {**comun, "t_utc": cuando, "source": origen,
                **({"pm2_5": 5.0} if nombre == "polvo" else {"t2m": 4.0})}
    if fuente.dataset == "daily_observations":
        # AEMET publica cada dia con 3-4 de retraso.
        return {**comun, "date": cuando.date() - dt.timedelta(days=4), "station_id": "7067Y",
                "source": "aemet_opendata", "t_mean": 4.0}
    if fuente.dataset == "night_publications":
        return {**comun, "date": cuando.date(), "published_utc": cuando, "source": "publicar",
                "p_open": 0.5}
    if fuente.dataset == "formula_shadow":
        return _sombra(cuando)
    return {**comun, "model": fuente.sql.split("'")[1], "cloud_total": 10.0, "aod_total": 0.1,
            "member": 7 if "member IS NOT NULL" in fuente.sql else None,
            "run_utc": cuando.replace(hour=0, minute=0), "valid_utc": cuando, "lead_h": 0}


def _sombra(cuando, formula="capas", contesta=None, publicada="vigente"):
    return {"site_id": "nerpio", "date": cuando.date(), "computed_utc": cuando, "lead_days": 0,
            "formula": formula, "formula_used": contesta or formula,
            "published": formula == publicada, "p_open": 0.5, "retrieved_at": cuando}


def _escribe(root, nombre, cuando, fila=None):
    fila = fila or _fila(nombre, cuando)
    from astroweather.schema import SCHEMAS
    dataset = H.SOURCES[nombre].dataset
    fila = {k: v for k, v in fila.items() if k in SCHEMAS[dataset].names}
    ruta = write_canonical([fila], dataset=dataset, site_id="nerpio", root=root)
    # El nombre lleva la hora en que se escribio, y `salud` la usa.
    destino = ruta.with_name(f"{cuando:%Y%m%dT%H%M%SZ}_{nombre}.parquet")
    shutil.move(ruta, destino)


def _archivo(root, **edades):
    """Todas las fuentes con dato de hace una hora, menos las que se digan
    (horas de edad, o None para que no haya ninguno)."""
    for nombre in H.SOURCES:
        horas = edades.get(nombre, 1)
        if horas is not None:
            _escribe(root, nombre, NOW - horas * H1)
    return root


def _hechos(horas=1, **edades):
    """El estado del colector: cuando termino bien cada trabajo."""
    return {job: NOW - edades.get(job, horas) * H1 for job in scheduler.JOBS}


def _calladas(root, hechos=None, errores=None, now=NOW, known=None):
    return H.source_block(now, H.newest_data(root, now, known=known),
                          _hechos() if hechos is None else hechos, errores)["calladas"]


# --- 1. que se mira ------------------------------------------------------------------------

def test_todo_trabajo_esta_vigilado_o_dice_por_que_no():
    """El polvo entro en septiembre y nadie lo apunto en ninguna lista."""
    con_fuente = {s.job for s in H.SOURCES.values()}
    assert con_fuente.isdisjoint(H.JOBS_WITHOUT_SOURCE)
    assert con_fuente | set(H.JOBS_WITHOUT_SOURCE) == set(scheduler.JOBS)
    assert H.VITAL_JOBS <= set(scheduler.JOBS)
    # Sensores y fuentes comparten la lectura: un nombre repetido pisaria al otro.
    assert not set(H.SOURCES) & set(H.SENSORS)


def test_los_filtros_nombran_lo_que_escriben_los_trabajos():
    """Las filas de estas pruebas salen del propio filtro: con el nombre mal
    escrito en `SOURCES` pasarian todas y la fuente saldria callada para siempre."""
    from astroweather.workers import (archive_prediction, fetch_aemet, fetch_aerosol,
                                      fetch_astrocamp_dust, fetch_ensemble, fetch_forecast,
                                      fetch_weathernext)
    from astroweather.site import NERPIO

    def nombre(fuente):
        return H.SOURCES[fuente].sql.split("'")[1]
    assert nombre("polvo") == fetch_astrocamp_dust.SOURCE
    for estacion in fetch_aemet.STATIONS:
        fila, = fetch_aemet._to_hourly_rows([{"fint": "2026-12-05T10:00:00+0000", "ta": 1.0}],
                                            NERPIO, estacion, NOW)
        assert nombre(f"aemet_horario_{estacion}") == fila["source"]
    fila, = fetch_aemet._to_rows([{"fecha": "2026-12-01", "tmed": "4,1"}], NERPIO, "7067Y", NOW)
    assert nombre("aemet_diario") == fila["source"]
    assert nombre("eps") == fetch_ensemble.MODEL
    assert nombre("weathernext") == fetch_weathernext.MODEL
    assert nombre("prediccion") == archive_prediction.MODEL
    assert nombre("ecmwf") == fetch_forecast.SURFACE_MODEL
    fila, = fetch_aerosol.air_quality_rows(
        {"hourly": {"time": ["2026-12-05T10:00"], "aerosol_optical_depth": [0.1], "dust": [1.0],
                    "pm10": [1.0], "pm2_5": [1.0]}}, NERPIO, NOW)
    assert nombre("aerosol") == fila["model"]
    assert f'"model": "{nombre("aerosol_especies")}"' in inspect.getsource(fetch_aerosol)
    perfiles = {nombre(f) for f in ("ecmwf_025", "icon", "gfs", "meteofrance")}
    assert perfiles == set(fetch_forecast.PROFILE_MODELS)


def test_cada_clave_que_caduca_dice_que_trabajos_mata():
    from astroweather.workers import fetch_aemet
    assert set(scheduler.CREDENTIAL_DEADLINES) == set(H.CREDENTIAL_JOBS)
    for trabajos in H.CREDENTIAL_JOBS.values():
        assert set(trabajos) <= set(scheduler.JOBS)
    estaciones = {n.rsplit("_", 1)[1] for n in H.SOURCES if n.startswith("aemet_horario_")}
    assert estaciones == set(fetch_aemet.STATIONS)


def test_con_todo_al_dia_no_sale_nada(tmp_path):
    bloque = H.source_block(NOW, H.newest_data(_archivo(tmp_path), NOW), _hechos())
    assert bloque["calladas"] == {} and bloque["nivel"] == "ok"
    assert bloque["fuentes_miradas"] == len(H.SOURCES) and bloque["trabajos_mirados"] >= 20


@pytest.mark.parametrize("nombre", sorted(H.SOURCES))
def test_cada_fuente_salta_ella_sola(tmp_path, monkeypatch, nombre):
    """Control en rojo de cada una: que su filtro mire SUS filas."""
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    calladas = _calladas(_archivo(tmp_path, **{nombre: 100}))
    assert set(calladas) == {nombre}
    assert calladas[nombre]["trabajo"] == H.SOURCES[nombre].job


# --- 2. cuando salta -----------------------------------------------------------------------

@pytest.mark.parametrize("nombre, horas, nivel", [
    ("polvo", 23, None), ("polvo", 25, "aviso"), ("polvo", 24 * 8, "aviso"),        # cada 8 h
    ("eps", 35, None), ("eps", 37, "aviso"), ("eps", 71, "aviso"), ("eps", 73, "rojo"),  # 12 h
    ("ecmwf", 17, None), ("ecmwf", 19, "aviso"), ("ecmwf", 37, "rojo"),              # cada 6 h
    ("aemet_diario", 71, None), ("aemet_diario", 73, "aviso"), ("aemet_diario", 24 * 8, "aviso"),
    ("sombra", 17, None), ("sombra", 19, "aviso"), ("sombra", 24 * 8, "aviso"),      # cada 6 h
])
def test_tres_periodos_aviso_y_seis_rojo_si_es_vital(tmp_path, nombre, horas, nivel):
    calladas = _calladas(_archivo(tmp_path, **{nombre: horas}))
    assert (calladas[nombre]["nivel"] if nivel else None) == nivel
    assert set(calladas) == ({nombre} if nivel else set())


def test_el_trabajo_que_dice_ok_sin_traer_nada_no_engana(tmp_path):
    """AEMET del 05 al 23-12: `aemet_horario ok filas=0` cada 8 horas."""
    calladas = _calladas(_archivo(tmp_path, aemet_horario_7067Y=30, aemet_horario_7072Y=30,
                                  aemet_horario_7066Y=30), _hechos(aemet_horario=1))
    assert set(calladas) == {f"aemet_horario_{e}" for e in ("7067Y", "7072Y", "7066Y")}
    ultimo = NOW - 30 * H1
    assert f"{ultimo:%d-%m-%Y %H:%M}" in calladas["aemet_horario_7067Y"]["motivo"]
    assert calladas["aemet_horario_7067Y"]["ultima_utc"] == ultimo.isoformat()


def test_la_fecha_del_ultimo_dato_no_se_pierde(tmp_path):
    # Fuera de los nueve dias que se abren siempre: la encuentra en los dos meses.
    root = _archivo(tmp_path / "a", polvo=24 * 20)
    ultimo = NOW - 20 * 24 * H1
    primera = _calladas(root)
    assert primera["polvo"]["ultima_utc"] == ultimo.isoformat()
    # Y fuera de los dos meses, la recuerda del bloque de la pasada anterior.
    lejos = _archivo(tmp_path / "b", polvo=None)
    anterior = {"fuentes": {"calladas": primera}}
    recordada = _calladas(lejos, known=H._known_silent(anterior))
    assert recordada["polvo"]["ultima_utc"] == ultimo.isoformat()
    sin_memoria = _calladas(lejos)["polvo"]
    assert sin_memoria["ultima_utc"] is None and "01-11-2026" in sin_memoria["motivo"]


def test_la_fecha_de_un_trabajo_no_se_recuerda_como_dato(tmp_path):
    """`weathernext` es fuente y trabajo: fuera del runner la fuente esta bien y el
    trabajo puede salir solo, con la fecha de su ultima pasada."""
    root = _archivo(tmp_path, weathernext=None)
    _escribe(root, "weathernext", dt.datetime(2026, 11, 30, 22, tzinfo=UTC))
    calladas = _calladas(root, _hechos(weathernext=100))
    assert calladas["weathernext"]["de"] == "trabajo"
    assert H._known_silent({"fuentes": {"calladas": calladas}}) == {}


def test_al_renovar_la_clave_tarde_el_relleno_se_ve_a_la_primera(tmp_path):
    """Un hueco de dos meses entra en un fichero de la particion de su primer dia."""
    root = _archivo(tmp_path, aemet_diario=None)
    fila = {"site_id": "nerpio", "station_id": "7067Y", "source": "aemet_opendata",
            "t_mean": 4.0, "retrieved_at": NOW}
    ruta = write_canonical([{**fila, "date": dt.date(2026, 9, 30)},
                            {**fila, "date": dt.date(2026, 12, 11)}],
                           dataset="daily_observations", site_id="nerpio", root=root)
    ruta.rename(ruta.with_name(f"{NOW:%Y%m%dT%H%M%SZ}_relleno.parquet"))
    assert _calladas(root) == {}


def test_lo_recordado_no_tapa_un_dato_nuevo(tmp_path):
    """Renovada la clave, la fuente tiene que salir de la lista sola."""
    viejo = {"polvo": NOW - 400 * H1}
    assert "polvo" not in _calladas(_archivo(tmp_path), known=viejo)


@pytest.mark.parametrize("nombre", ["polvo", "eps", "aemet_diario", "noche_publicada"])
def test_un_dato_con_hora_futura_no_cuenta_como_nuevo(tmp_path, nombre):
    """Pasa: la allsky archivo filas fechadas un dia despues (20 y 22-12-2026)."""
    root = _archivo(tmp_path, **{nombre: 100})
    _escribe(root, nombre, NOW + 20 * H1)
    calladas = _calladas(root)
    assert calladas[nombre]["ultima_utc"] == (NOW - 100 * H1).isoformat()


def test_se_abre_todo_lo_escrito_en_la_semana_que_se_cuenta(tmp_path):
    """Se saltan los ficheros viejos por su nombre: que no se salte ninguno de los
    siete dias que `ultimos_dias` cuenta, ni el primero entero."""
    primero = dt.datetime.combine(NOW.date() - dt.timedelta(days=H.SENSOR_DAYS), dt.time(),
                                  tzinfo=UTC)
    for cuando in (primero - H1, primero, primero + 5 * H1, NOW):
        _escribe(tmp_path, "polvo", cuando)
    _escribe(tmp_path, "polvo", NOW - 20 * 24 * H1)
    assert f"{NOW - 20 * 24 * H1:%Y%m%d}" not in H._recent_files(tmp_path, NOW, "measurements")
    dias = {dia: n for dia, n, _ in H.measurement_scan(tmp_path, NOW)["polvo"]}
    assert dias == {primero.date(): 2, NOW.date(): 1}


# --- 3. WeatherNext, por meses cerrados ------------------------------------------------------

def test_weathernext_el_dia_1_antes_de_que_viaje_el_mes(tmp_path):
    """El fichero de diciembre lo sube la primera pasada de enero."""
    root = _archivo(tmp_path, weathernext=None)
    _escribe(root, "weathernext", dt.datetime(2026, 11, 30, 22, tzinfo=UTC))
    dia1 = dt.datetime(2027, 1, 1, 0, 5, tzinfo=UTC)
    assert "weathernext" not in _calladas(root, {}, now=dia1)
    assert _calladas(root, {}, now=dia1 + 24 * H1)["weathernext"]["nivel"] == "rojo"


@pytest.mark.parametrize("en_runner, ultimo, callada", [
    (False, dt.datetime(2026, 11, 30, 22, tzinfo=UTC), False),   # lo que hay en el clon
    (True, dt.datetime(2026, 11, 30, 22, tzinfo=UTC), True),     # alli si esta el mes en curso
    (False, dt.datetime(2026, 11, 20, 22, tzinfo=UTC), True),    # el mes cerrado, a medias
    (True, NOW - 5 * H1, False),
])
def test_weathernext_no_es_una_averia_fuera_del_runner(tmp_path, monkeypatch, en_runner,
                                                       ultimo, callada):
    if en_runner:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
    root = _archivo(tmp_path, weathernext=None)
    _escribe(root, "weathernext", ultimo)
    assert ("weathernext" in _calladas(root)) is callada


def test_el_fichero_del_mes_cerrado_no_lleva_hora_y_se_lee(tmp_path):
    root = _archivo(tmp_path, weathernext=None)
    _escribe(root, "weathernext", dt.datetime(2026, 11, 30, 22, tzinfo=UTC))
    suelto = next(root.rglob("*_weathernext.parquet"))
    suelto.rename(suelto.with_name("202611_weathernext3_month.parquet"))
    assert "202611_weathernext3_month" in H._recent_files(root, NOW, "forecasts")


# --- 4. los trabajos que no dejan nada en el archivo -----------------------------------------

def test_un_trabajo_que_no_termina_bien_sale_con_su_error(tmp_path):
    root = _archivo(tmp_path)
    assert _calladas(root, _hechos(nubes=17)) == {}
    calladas = _calladas(root, _hechos(nubes=19), {"nubes": "ReadTimeout"})
    assert set(calladas) == {"nubes"} and calladas["nubes"]["nivel"] == "aviso"
    assert calladas["nubes"]["motivo"].endswith("el trabajo falla: ReadTimeout")


def test_sin_estado_y_fallando_todo_tambien_sale(tmp_path):
    root = _archivo(tmp_path)
    assert "nubes" in _calladas(root, {}, {"nubes": "ReadTimeout"})
    # Sin estado y sin errores no se sabe nada de los trabajos: alguien mira el
    # archivo a mano, no es una averia.
    assert _calladas(root, {}) == {}


def test_el_error_no_va_y_viene_con_la_hora_del_trabajo(tmp_path, monkeypatch):
    """`nota` se intenta desde las 10 UTC: de 00 a 10 no hay fallo nuevo que
    apuntar, y el motivo publicado no puede cambiar por eso."""
    _solo_fuentes_y_claves(monkeypatch)
    root = _archivo(tmp_path)
    bien = {j: t for j, t in _hechos().items() if j != "nota"}
    (root / "estado_colector.json").write_text(json.dumps(
        {"trabajos": {"nota": (NOW - 100 * H1).isoformat()}}), encoding="utf-8")
    falla = H.compute(root, NOW, last_ok=bien, last_error={"nota": "RuntimeError"})
    H.write(falla, root)
    luego = H.compute(root, NOW + H1, last_ok=bien, last_error={})
    assert luego["fuentes"]["calladas"]["nota"]["error"] == "RuntimeError"
    assert H.significant(falla) == H.significant(luego)
    # Y cuando termina bien, se va.
    assert H._known_errors(falla, {"nota": NOW}) == {}


def test_el_trabajo_no_repite_lo_que_ya_dice_su_fuente(tmp_path):
    calladas = _calladas(_archivo(tmp_path, polvo=100), _hechos(polvo=100),
                         {"polvo": "SensorSinDatos"})
    assert set(calladas) == {"polvo"}
    assert "sin dato nuevo desde" in calladas["polvo"]["motivo"]
    assert "SensorSinDatos" in calladas["polvo"]["motivo"]


def test_los_trabajos_de_cada_pasada_no_saltan_por_el_hueco_del_reloj(tmp_path):
    """`ahora` tiene periodo de 10 min y corre cada media hora, con huecos de 2 h."""
    root = _archivo(tmp_path)
    assert _calladas(root, _hechos(ahora=2, sensores=2, tess_vivo=5.9)) == {}
    assert set(_calladas(root, _hechos(ahora=6.1))) == {"ahora"}


def test_un_trabajo_nuevo_no_salta_hasta_que_le_toca(tmp_path):
    root = _archivo(tmp_path)
    hechos = _hechos()
    del hechos["nota"]                                          # desde las 10 UTC
    antes = NOW.replace(hour=9)
    assert "nota" not in _calladas(root, {j: t - 4 * H1 for j, t in hechos.items()}, now=antes)
    assert "nunca" in _calladas(root, hechos)["nota"]["motivo"]


def test_tras_un_corte_manda_lo_que_acaba_de_correr(tmp_path, monkeypatch):
    """25-11-2026, 16:32: tres dias sin runner. El estado que lee `salud` es el de
    antes del corte, pero en esa pasada ya ha corrido todo."""
    _solo_fuentes_y_claves(monkeypatch)
    root = _archivo(tmp_path)
    (root / "estado_colector.json").write_text(json.dumps(
        {"trabajos": {j: t.isoformat() for j, t in _hechos(72).items()}}), encoding="utf-8")
    assert "ahora" in H.compute(root, NOW)["fuentes"]["calladas"]
    ahora = dict.fromkeys(scheduler.JOBS, NOW)
    assert H.compute(root, NOW, last_ok=ahora)["fuentes"]["calladas"] == {}


def test_guarded_apunta_cuando_termino_y_con_que_fallo(monkeypatch):
    monkeypatch.setattr(scheduler, "LAST_OK", {})
    monkeypatch.setattr(scheduler, "LAST_ERROR", {})
    falla = [True]

    def trabajo():
        if falla[0]:
            raise TimeoutError("https://ejemplo/?api_key=SECRETO")
    scheduler.guarded("x", trabajo)()
    assert scheduler.LAST_ERROR == {"x": "TimeoutError"} and "x" not in scheduler.LAST_OK
    falla[0] = False
    scheduler.guarded("x", trabajo)()
    assert scheduler.LAST_ERROR == {} and scheduler.LAST_OK["x"].tzinfo is not None


# --- 5. las claves ---------------------------------------------------------------------------

@pytest.mark.parametrize("dias, ultimo_dato, nivel, texto", [
    (15, None, "ok", "vale hasta"),
    (14, None, "aviso", "quedan 14 dias"),
    (0, None, "aviso", "quedan 0 dias"),
    (-1, -30, "rojo", "caduco el"),            # el ultimo dato, de antes de caducar
    (-18, None, "rojo", "caduco el"),
    (-18, 0, "aviso", "falta poner su fecha"),  # renovada, y la fecha sin tocar
])
def test_la_clave_en_salud(monkeypatch, dias, ultimo_dato, nivel, texto):
    caduca = NOW.date() + dt.timedelta(days=dias)
    monkeypatch.setattr(scheduler, "CREDENTIAL_DEADLINES", {"AEMET_API_KEY": caduca})
    dato = None if ultimo_dato is None else NOW + dt.timedelta(days=ultimo_dato)
    # Lo de otras fuentes no dice nada de esta clave.
    bloque = H.credential_block(NOW, {"aemet_horario_7067Y": dato, "polvo": NOW, "eps": NOW})
    clave = bloque["claves"]["AEMET_API_KEY"]
    assert (bloque["nivel"], clave["nivel"]) == (nivel, nivel) and texto in clave["motivo"]


def test_el_dia_que_caduca_no_cuenta_como_renovada(monkeypatch):
    """El 05-12 dio datos hasta las 11 UTC y luego dejo de responder."""
    monkeypatch.setattr(scheduler, "CREDENTIAL_DEADLINES", {"AEMET_API_KEY": dt.date(2026, 12, 5)})
    ultimo = dt.datetime(2026, 12, 5, 11, tzinfo=UTC)
    assert H.credential_block(NOW, {"aemet_horario_7066Y": ultimo})["nivel"] == "rojo"


# --- 6. el bloque entero -----------------------------------------------------------------------

def _solo_fuentes_y_claves(monkeypatch):
    """Lo demas en verde, para que el nivel general lo decida lo que se prueba."""
    verde = {"nivel": "ok", "motivo": ""}
    monkeypatch.setattr(H, "score_block", lambda *a, **k: dict(verde))
    monkeypatch.setattr(H, "sensor_block", lambda *a, **k: {"techo": dict(verde)})
    monkeypatch.setattr(H, "allsky_cut_block", lambda *a, **k: dict(verde))
    monkeypatch.setattr(H, "decision_block", lambda *a, **k: dict(verde))
    monkeypatch.setattr("astroweather.formulacontest.health_block", lambda *a: dict(verde))


@pytest.mark.parametrize("edades, dias, nivel", [
    ({}, 60, "ok"), ({"polvo": 100}, 60, "aviso"), ({"eps": 100}, 60, "rojo"),
    ({}, 5, "aviso"), ({"aemet_horario_7067Y": 100, "aemet_horario_7072Y": 100,
                        "aemet_horario_7066Y": 100, "aemet_diario": 100}, -3, "rojo")])
def test_el_nivel_general_los_cuenta(tmp_path, monkeypatch, edades, dias, nivel):
    _solo_fuentes_y_claves(monkeypatch)
    monkeypatch.setattr(scheduler, "CREDENTIAL_DEADLINES",
                        {"AEMET_API_KEY": NOW.date() + dt.timedelta(days=dias)})
    bloque = H.compute(_archivo(tmp_path, **edades), NOW, last_ok=_hechos())
    assert bloque["nivel"] == nivel, bloque
    assert bool(H.annotations(bloque)) is (nivel != "ok")


# --- 6. la sombra ----------------------------------------------------------------------------

def test_la_sombra_parada_se_dice_una_vez_y_sube_el_nivel(tmp_path, monkeypatch):
    """`run` se traga el fallo y el trabajo sale hecho: lo unico que lo delata es
    que no archiva. Nos costaria semanas de comparacion."""
    _solo_fuentes_y_claves(monkeypatch)
    bloque = H.compute(_archivo(tmp_path, sombra=30), NOW, last_ok=_hechos())
    assert set(bloque["fuentes"]["calladas"]) == {"sombra"}
    assert bloque["fuentes"]["calladas"]["sombra"]["motivo"] == \
        "sin dato nuevo desde el 14-12-2026 06:00 UTC (toca cada 6 h)"
    assert bloque["nivel"] == "aviso"
    assert H.annotations(bloque) == ["::warning::[salud] fuentes: 1 sin novedad: sombra"]
    # `formulas` compara; no repite que esta parada.
    assert not {"nivel", "motivo", "ultima_utc"} & set(bloque["formulas"])


def test_la_sombra_el_dia_del_despliegue(tmp_path, monkeypatch):
    """Antes de su primera pasada no hay nada: ni rojo, ni «desde el 01-11» como si
    llevara callada desde entonces. En cuanto archiva, desaparece."""
    _solo_fuentes_y_claves(monkeypatch)
    root = _archivo(tmp_path, sombra=None)
    hechos = {j: t for j, t in _hechos().items() if j != "sombra"}
    bloque = H.compute(root, NOW, last_ok=hechos)
    entrada = bloque["fuentes"]["calladas"]["sombra"]
    assert bloque["nivel"] == entrada["nivel"] == "aviso" and entrada["ultima_utc"] is None
    assert entrada["motivo"].startswith("ningun dato archivado, mirando desde el 01-11-2026 (toca")
    _escribe(root, "sombra", NOW)
    assert H.compute(root, NOW, last_ok=_hechos())["nivel"] == "ok"


@pytest.mark.parametrize("fila, vale", [
    (dict(formula="vigente"), False),                       # solo la publicada
    (dict(formula="capas", contesta="vigente"), False),     # la otra, cayendo a la publicada
    (dict(formula="capas"), True),
    (dict(formula="vigente", publicada="capas"), True),     # y al reves, si un dia se cambia
    (dict(formula="capas", publicada="capas"), False),
])
def test_la_sombra_que_no_sirve_para_comparar_cuenta_como_parada(tmp_path, fila, vale):
    root = _archivo(tmp_path, sombra=100)
    _escribe(root, "sombra", NOW, _sombra(NOW, **fila))
    assert _calladas(root).get("sombra") is None if vale else "sombra" in _calladas(root)


def test_la_comparacion_que_no_se_puede_calcular_no_se_calla(tmp_path, monkeypatch):
    _solo_fuentes_y_claves(monkeypatch)
    monkeypatch.setattr("astroweather.formulashadow.summary", lambda *a: 1 / 0)
    bloque = H.compute(_archivo(tmp_path), NOW, last_ok=_hechos())
    assert bloque["nivel"] == bloque["formulas"]["nivel"] == "aviso"
    assert bloque["formulas"]["motivo"] == "no se pudo calcular: ZeroDivisionError"


def test_las_anotaciones_llevan_el_nivel_de_su_parte():
    bloque = {"credenciales": {"nivel": "rojo", "motivo": "caduco"},
              "fuentes": {"nivel": "aviso", "motivo": "1 sin novedad: polvo"}}
    assert H.annotations(bloque) == ["::error::[salud] credenciales: caduco",
                                     "::warning::[salud] fuentes: 1 sin novedad: polvo"]
    assert H.annotations({"credenciales": {"nivel": "ok", "motivo": ""}}) == []


def test_una_fuente_callada_no_cambia_el_marcador_en_cada_pasada(tmp_path, monkeypatch):
    """El motivo se publica en `marcador.json`. Con la edad en horas dentro
    («ultima lectura hace 112.5 h»), el CloudWatcher caido hacia un commit por
    pasada en el repo publico: 36-39 al dia del 19 al 22-12-2026."""
    monkeypatch.setattr(H, "score_block", lambda *a, **k: {"nivel": "ok", "motivo": ""})
    monkeypatch.setattr(H, "allsky_cut_block", lambda *a, **k: {"nivel": "ok", "motivo": ""})
    root = _archivo(tmp_path, polvo=200, eps=100)
    techo = NOW - 30 * H1
    write_canonical([{"site_id": "nerpio", "t_utc": techo, "instrument_id": "astrocamp_roofs",
                      "instrument_type": "RoofStatus", "roof_open": False,
                      "quality_flags": "open=0/4", "retrieved_at": techo}],
                    dataset="measurements", site_id="nerpio", root=root)
    uno = H.compute(root, NOW, last_ok=_hechos())
    dos = H.compute(root, NOW + 0.5 * H1, last_ok=_hechos())
    assert uno["sensores"]["techo"]["nivel"] == "rojo" and "polvo" in uno["fuentes"]["calladas"]
    assert uno["sensores"]["techo"]["edad_h"] != dos["sensores"]["techo"]["edad_h"]
    assert H.significant(uno) == H.significant(dos)


def test_el_trabajo_salud_pasa_lo_de_esta_pasada_y_anota(monkeypatch, capsys):
    from astroweather import webpublish
    visto = {}

    def compute(**kw):
        visto.update(kw)
        return {"nivel": "rojo", "credenciales": {"nivel": "rojo", "motivo": "caduco"}}
    monkeypatch.setattr(H, "compute", compute)
    monkeypatch.setattr(H, "write", lambda block: None)
    monkeypatch.setattr(webpublish, "repo_path", lambda *a: None)
    monkeypatch.setattr(scheduler, "LAST_OK", {"polvo": NOW})
    monkeypatch.setattr(scheduler, "LAST_ERROR", {"nubes": "ReadTimeout"})
    scheduler._job_salud()
    assert visto == {"last_ok": {"polvo": NOW}, "last_error": {"nubes": "ReadTimeout"}}
    assert "::error::[salud] credenciales: caduco" in capsys.readouterr().out.splitlines()
