# -*- coding: utf-8 -*-
"""G4 (auditoria del 02-12-2026): los JSON publicos no pueden llevar NaN ni cadenas.

`json.dumps` escribe `NaN` e `Infinity` por defecto, y eso NO es JSON: el
`JSON.parse` de la web lanza y la pagina entera deja de cargar. Y una cadena
donde la web espera un numero rompe la aritmetica del navegador sin avisar. Cada
punto de entrada de una lectura externa tiene que devolver un float finito o
None, y el escritor de ficheros publicos tiene que ser la ultima red.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import subprocess

import pytest

from astroweather import cloudmap, dome, nightview, webexport, webpublish
from astroweather.site import NERPIO
from astroweather.workers import scrape_astrocamp

MALOS = [float("nan"), float("inf"), float("-inf"), "abc", "NaN", "inf", "", [], {}]


def _estricto(texto: str):
    """JSON de verdad: sin NaN/Infinity, como lo lee un navegador."""
    def rechaza(constante):
        raise ValueError(f"constante no JSON: {constante}")
    return json.loads(texto, parse_constant=rechaza)


# --- scrape_astrocamp._number -------------------------------------------------

@pytest.mark.parametrize("texto", ["nan", "NaN", "inf", "-inf", "Infinity", "-Infinity"])
def test_scrape_number_rechaza_no_finitos(texto):
    assert scrape_astrocamp._number(texto) is None


def test_scrape_number_sigue_leyendo_numeros():
    assert scrape_astrocamp._number("12.5") == 12.5
    assert scrape_astrocamp._number("-3") == -3.0
    assert scrape_astrocamp._number("basura") is None
    assert scrape_astrocamp._number(None) is None


# --- webexport._plausible y el panel -----------------------------------------

@pytest.mark.parametrize("malo", MALOS)
def test_plausible_rechaza_lo_que_no_es_un_numero_finito(malo):
    for campo in ("temperatura", "viento_ms", "viento_dir", "margen_rocio"):
        assert webexport._plausible(campo, malo) is False


def test_plausible_cubre_la_direccion_del_viento():
    assert webexport._plausible("viento_dir", 270.0) is True
    assert webexport._plausible("viento_dir", 400.0) is False
    assert webexport._plausible("viento_dir", -5.0) is False


class _Ahora:
    """Lo que devuelve `site_now.fetch`, con campos sobreescribibles."""
    retrieved_at = dt.datetime(2026, 12, 2, 21, 0, tzinfo=dt.timezone.utc)
    t_utc = dt.datetime(2026, 12, 2, 21, 0, tzinfo=dt.timezone.utc)
    age_minutes = 1.0
    meteo_fresh = True
    sky_fresh = True
    roofs_open, roofs_total = 18, 18
    missing_note = None
    t_out, rh_out, dew_point, dew_margin = 5.0, 60.0, 1.0, 4.0
    dew_risk = "bajo"
    wind_ms, wind_dir, pressure = 3.0, 180.0, 850.0
    sky_temp, sky_index = -20.0, 10.0
    sky_clear = True
    safety_status = "ok"


def _panel(monkeypatch, **campos):
    ahora = type("A", (_Ahora,), campos)()
    monkeypatch.setattr(webexport.site_now, "fetch", lambda site=None: ahora)
    monkeypatch.setattr(webexport, "_ultimo_del_archivo", lambda c, root=None: {})
    return webexport._sensores(NERPIO)


def test_el_panel_sano_pasa_intacto(monkeypatch):
    """Control: la guarda no puede comerse un panel bueno."""
    panel = _panel(monkeypatch)
    assert panel["viento_dir"] == 180.0
    assert panel["margen_rocio"] == 4.0
    assert panel["temperatura"] == 5.0


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), "abc"])
def test_viento_dir_no_plausible_sale_none(monkeypatch, malo):
    assert _panel(monkeypatch, wind_dir=malo)["viento_dir"] is None


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), "abc"])
def test_margen_rocio_no_plausible_sale_none_y_no_se_publica_nan(monkeypatch, malo):
    # temperatura y punto de rocio malos tambien: el margen no se puede derivar.
    panel = _panel(monkeypatch, dew_margin=malo, t_out=malo, dew_point=malo)
    assert panel["margen_rocio"] is None
    _estricto(json.dumps(panel, allow_nan=False))


def test_un_margen_roto_con_temperatura_y_rocio_buenos_se_rederiva(monkeypatch):
    panel = _panel(monkeypatch, dew_margin=float("nan"))
    assert panel["margen_rocio"] == 4.0


def test_las_cadenas_numericas_se_convierten_a_float(monkeypatch):
    panel = _panel(monkeypatch, wind_ms="2.5")
    assert panel["viento_ms"] == 2.5 and isinstance(panel["viento_ms"], float)


# --- nightview._site_weather --------------------------------------------------

def _celda(**series):
    base = {"relative_humidity_2m": [70.0], "dew_point_2m": [2.0],
            "temperature_2m": [6.0], "wind_speed_10m": [4.0]}
    base.update(series)
    return [{"hourly": base}]


def test_site_weather_sano():
    salida = nightview._site_weather(_celda(), 0)
    assert salida == {"humidity": 70.0, "dew_point": 2.0, "temperature": 6.0,
                      "dew_margin": 4.0, "wind_ms": 4.0}


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), "abc"])
def test_site_weather_viento_malo_sale_none(malo):
    assert nightview._site_weather(_celda(wind_speed_10m=[malo]), 0)["wind_ms"] is None


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), "abc"])
def test_site_weather_margen_con_dato_malo_sale_none(malo):
    salida = nightview._site_weather(_celda(temperature_2m=[malo]), 0)
    assert salida["temperature"] is None and salida["dew_margin"] is None
    _estricto(json.dumps(salida, allow_nan=False))


def test_site_weather_viento_en_cadena_numerica_es_float():
    salida = nightview._site_weather(_celda(wind_speed_10m=["5.5"]), 0)
    assert salida["wind_ms"] == 5.5 and isinstance(salida["wind_ms"], float)


# --- dome.project_clouds ------------------------------------------------------

def _punto_y_celda(cover):
    punto = (0.0, 0.0, 30.0, 90.0)           # (lat, lon, distancia_km, azimut)
    celda = {"hourly": {"cloud_cover_high": [cover], "cloud_cover_mid": [0.0],
                        "cloud_cover_low": [0.0]}}
    return [punto], [celda]


def test_project_clouds_cubierta_normal_genera_parche():
    puntos, celdas = _punto_y_celda(60.0)
    parches = dome.project_clouds(puntos, celdas, 0)
    assert len(parches) == 1 and parches[0]["cover"] == 60.0


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), float("-inf"), "abc"])
def test_project_clouds_descarta_cubierta_no_finita(malo):
    puntos, celdas = _punto_y_celda(malo)
    assert dome.project_clouds(puntos, celdas, 0) == []


# --- cloudmap -----------------------------------------------------------------

@pytest.mark.parametrize("malo", [float("nan"), float("inf"), "abc"])
def test_codificar_nube_no_finita_es_sin_dato_y_no_cien_por_cien(malo):
    """`min(100.0, nan)` da 100.0 en Python: un NaN se publicaba como cielo cubierto."""
    assert cloudmap.codificar([malo]) == cloudmap.SIN_DATO
    assert cloudmap.codificar([40.0]) != cloudmap.SIN_DATO


def _respuestas(marcas, cobertura=20.0):
    r = cloudmap.rejilla(NERPIO)
    n = len(marcas)
    celda = {"hourly": {"time": list(marcas),
                        **{v: [cobertura] * n for v in cloudmap.CAMPOS.values()},
                        **{v: [3.0] * n for v in cloudmap.VIENTO.values()}}}
    return [celda for _ in range(r["nx"] * r["ny"])]


def _marcas_buenas(n=10):
    base = dt.datetime(2026, 12, 2, 0, 0)
    return [(base + dt.timedelta(hours=k)).isoformat(timespec="minutes") for k in range(n)]


def test_montar_con_marcas_buenas_las_copia():
    ahora = dt.datetime(2026, 12, 2, 3, 30, tzinfo=dt.timezone.utc)
    salida = cloudmap.montar(_respuestas(_marcas_buenas()), NERPIO, ahora)
    assert salida["horas"][0] == "2026-12-02T03:00Z"


@pytest.mark.parametrize("malo", ["no-es-una-fecha", "NaN", 7, None, float("nan")])
def test_montar_no_copia_una_marca_de_tiempo_invalida(malo):
    marcas = _marcas_buenas()
    marcas[5] = malo                       # dentro de la ventana publicada
    ahora = dt.datetime(2026, 12, 2, 3, 30, tzinfo=dt.timezone.utc)
    with pytest.raises(ValueError):
        cloudmap.montar(_respuestas(marcas), NERPIO, ahora)


def test_montar_viento_con_nan_no_revienta_ni_publica_nan():
    marcas = _marcas_buenas()
    resp = _respuestas(marcas)
    for celda in resp:
        celda["hourly"][cloudmap.VIENTO["velocidad"]] = [float("nan")] * len(marcas)
        celda["hourly"][cloudmap.VIENTO["racha"]] = [float("inf")] * len(marcas)
    ahora = dt.datetime(2026, 12, 2, 3, 30, tzinfo=dt.timezone.utc)
    salida = cloudmap.montar(resp, NERPIO, ahora)
    _estricto(json.dumps(salida, allow_nan=False))


# --- webpublish: la ultima red -----------------------------------------------

@pytest.fixture
def repo(tmp_path):
    destino = tmp_path / "datos"
    destino.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(destino)], check=True)
    for clave, valor in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "-C", str(destino), "config", clave, valor], check=True)
    return destino


def test_sanear_convierte_no_finitos_en_none_recursivamente():
    sucio = {"a": float("nan"), "b": [1.0, float("inf"), {"c": float("-inf")}],
             "d": (float("nan"), 2), "e": "texto", "f": 3, "g": True, "h": None}
    limpio, cuantos = webpublish.sanear(sucio)
    assert limpio == {"a": None, "b": [1.0, None, {"c": None}],
                      "d": [None, 2], "e": "texto", "f": 3, "g": True, "h": None}
    assert cuantos == 4


def test_sanear_no_toca_un_payload_limpio():
    limpio, cuantos = webpublish.sanear({"x": [1.5, 2], "y": {"z": "ok"}})
    assert cuantos == 0 and limpio == {"x": [1.5, 2], "y": {"z": "ok"}}


def _sucio():
    return {"generado_utc": "2026-12-02T10:00:00+00:00",
            "noches": [{"p": float("nan"), "q": float("inf")}], "ok": 0.5}


def test_publish_nunca_escribe_nan(repo, monkeypatch, caplog):
    monkeypatch.setattr(webpublish, "build", lambda *a, **k: _sucio())
    with caplog.at_level(logging.WARNING):
        assert webpublish.publish(repo=repo, push=False)
    texto = (repo / "noche.json").read_text(encoding="utf-8")
    assert "NaN" not in texto and "Infinity" not in texto
    datos = _estricto(texto)
    assert datos["noches"][0] == {"p": None, "q": None} and datos["ok"] == 0.5
    assert any("no finito" in r.getMessage() for r in caplog.records)


def test_publicar_ahora_nunca_escribe_nan(repo, monkeypatch):
    monkeypatch.setattr(webexport, "_sensores",
                        lambda site, root=None: {"viento_ms": float("nan"), "t": 3.0})
    assert webpublish.publicar_ahora(repo=repo, push=False)
    datos = _estricto((repo / "ahora.json").read_text(encoding="utf-8"))
    assert datos["sensores"] == {"viento_ms": None, "t": 3.0}


def test_publicar_nubes_nunca_escribe_nan(repo):
    payload = {"generado_utc": "2026-12-02T10:00:00+00:00", "campos": {"x": [float("nan")]}}
    assert webpublish.publicar_nubes(repo=repo, push=False, payload=payload)
    datos = _estricto((repo / "nubes.json").read_text(encoding="utf-8"))
    assert datos["campos"]["x"] == [None]


def test_publicar_marcador_nunca_escribe_nan(repo):
    payload = {"generado_utc": "2026-12-02T10:00:00+00:00", "nota": {"brier": float("inf")}}
    assert webpublish.publicar_marcador(payload=payload, repo=repo, push=False)
    datos = _estricto((repo / "marcador.json").read_text(encoding="utf-8"))
    assert datos["nota"]["brier"] is None


def test_un_payload_sucio_no_pierde_la_publicacion_entera(repo, monkeypatch):
    """El valor malo se vuelve None; el resto SIGUE publicandose y se commitea."""
    monkeypatch.setattr(webpublish, "build", lambda *a, **k: _sucio())
    assert webpublish.publish(repo=repo, push=False)
    cuenta = subprocess.run(["git", "-C", str(repo), "rev-list", "--count", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    assert cuenta == "1"


def test_la_comparacion_de_cambios_ve_igual_un_payload_sucio_repetido(repo, monkeypatch):
    """Si no se saneara antes de comparar, NaN != NaN y habria commit por latido."""
    monkeypatch.setattr(webpublish, "build", lambda *a, **k: _sucio())
    assert webpublish.publish(repo=repo, push=False)
    assert webpublish.publish(repo=repo, push=False) is None
