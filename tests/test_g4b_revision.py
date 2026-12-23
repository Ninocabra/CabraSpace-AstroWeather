# -*- coding: utf-8 -*-
"""G4b (revision externa del 03-12-2026 sobre G4): lo que G4 dejo sin cerrar.

G4 saneo `webpublish`, pero otros cinco caminos escribian JSON publico sin
pasar por `sanear()` ni `allow_nan=False`; los tipos de numpy se colaban; las
lecturas rescatadas del archivo se saltaban la coercion; las marcas de tiempo de
`cloudmap` acababan en "...ZZ"; y dos textos de `marcador.json` salian de
`str(error)` y de un BSS NaN dado por "ok". Cada test se escribio rojo antes del
arreglo.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys

import numpy as np
import pytest

from astroweather import (cloudmap, colector, health, nightscore, numeros,
                          scheduler, site_now, webexport, webpublish)
from astroweather import curvecontest as CC
from astroweather.site import NERPIO

UTC = dt.timezone.utc


def _estricto(texto: str):
    """JSON de verdad: sin NaN/Infinity, como lo lee un navegador."""
    def rechaza(constante):
        raise ValueError(f"constante no JSON: {constante}")
    return json.loads(texto, parse_constant=rechaza)


def _sucio():
    return {"generado_utc": "2026-12-03T10:00:00+00:00",
            "noches": [{"p": float("nan"), "q": float("inf")}], "ok": 0.5}


# --- H2: un solo saneador, y todos los caminos de escritura lo usan ---------------

def test_h2_sanear_y_volcar_viven_en_numeros_y_webpublish_los_sigue_exponiendo():
    assert callable(numeros.sanear) and callable(numeros.volcar)
    assert webpublish.sanear is numeros.sanear
    assert webpublish._volcar is numeros.volcar


def test_h2_webexport_write_no_escribe_nan(tmp_path):
    destino = webexport.write(tmp_path / "noche.json", payload=_sucio())
    texto = destino.read_text(encoding="utf-8")
    assert "NaN" not in texto and "Infinity" not in texto
    assert _estricto(texto)["noches"][0] == {"p": None, "q": None}


def test_h2_health_write_no_escribe_nan(tmp_path):
    ruta = health.write({"calculado_utc": "x", "nota": {"bss": float("nan")}}, tmp_path)
    assert _estricto(ruta.read_text(encoding="utf-8"))["nota"]["bss"] is None


def test_h2_escribir_estado_no_escribe_nan_aunque_salud_json_lo_traiga(tmp_path):
    # `json.loads` ACEPTA NaN: un salud.json viejo con NaN volveria a salir.
    (tmp_path / health.FILENAME).write_text('{"nota": {"bss": NaN}}', encoding="utf-8")
    ruta = colector.escribir_estado({"techo": dt.datetime(2026, 12, 3, tzinfo=UTC)}, tmp_path)
    assert _estricto(ruta.read_text(encoding="utf-8"))["salud"]["nota"]["bss"] is None


def test_h2_cloudmap_cli_no_escribe_nan(tmp_path, monkeypatch):
    payload = {"rejilla": {"nx": 1, "ny": 1}, "horas": ["2026-12-03T00:00Z"],
               "x": float("nan")}
    monkeypatch.setattr(cloudmap, "build", lambda: (payload, {"puntos": 1, "lotes": 1,
                                                              "segundos": 0.1}))
    salida = tmp_path / "nubes.json"
    monkeypatch.setattr(sys, "argv", ["cloudmap", "--salida", str(salida)])
    cloudmap.main()
    assert _estricto(salida.read_text(encoding="utf-8"))["x"] is None


def test_h2_hours_json_de_nightscore_no_escribe_nan():
    horas = [{"t": dt.datetime(2026, 12, 3, 22, tzinfo=UTC), "cloud": float("nan"),
              "p_clear": 0.5, "p_usable": float("inf"), "safe": True, "limits": []}]
    datos = _estricto(nightscore._hours_json(horas))
    assert datos[0]["c"] is None and datos[0]["pu"] is None


def test_h2_job_publish_pasa_a_record_publication_el_payload_saneado(monkeypatch, tmp_path):
    visto = {}
    monkeypatch.setattr(webexport, "build", lambda *a, **k: _sucio())
    monkeypatch.setattr(webexport, "write", lambda path=None, **k: visto.setdefault("w", k["payload"]))
    monkeypatch.setattr(webpublish, "repo_path", lambda: tmp_path)
    monkeypatch.setattr(webpublish, "publish", lambda **k: "abc123")
    monkeypatch.setattr(nightscore, "record_publication",
                        lambda payload, *a, **k: visto.setdefault("r", payload))
    monkeypatch.setattr(nightscore, "record_missing", lambda repo: 0)      # `tmp_path` no es un clon
    scheduler._job_publish()
    for clave in ("w", "r"):
        json.dumps(visto[clave], allow_nan=False)      # lanza si queda un NaN
    assert visto["r"]["noches"][0] == {"p": None, "q": None}


# --- H3: tipos de numpy ----------------------------------------------------------

def test_h3_sanear_convierte_numpy_a_tipos_de_json():
    sucio = {"f32": np.float32(1.5), "i64": np.int64(3), "b": np.bool_(True),
             "arr": np.array([1.0, np.nan, 3.0]), "nan32": np.float32("nan"),
             "anidado": [np.float64(2.5), {"x": np.int32(7)}],
             "clave": {np.int64(5): 1}}
    limpio, cuantos = numeros.sanear(sucio)
    texto = json.dumps(limpio, allow_nan=False)          # TypeError antes del arreglo
    datos = _estricto(texto)
    assert datos["f32"] == 1.5 and datos["i64"] == 3 and datos["b"] is True
    assert datos["arr"] == [1.0, None, 3.0] and datos["nan32"] is None
    assert datos["anidado"] == [2.5, {"x": 7}] and datos["clave"] == {"5": 1}
    assert cuantos == 2


def test_h3_sanear_no_cambia_bool_a_int_ni_int_a_float():
    limpio, _ = numeros.sanear({"b": np.bool_(False), "i": np.int64(0)})
    assert limpio["b"] is False and type(limpio["i"]) is int


def test_h3_finito_rechaza_np_bool_y_acepta_numpy_finito():
    assert numeros.finito(np.bool_(True)) is None
    assert numeros.finito(np.float32("nan")) is None
    assert numeros.finito(np.float32(1.5)) == 1.5
    assert numeros.finito(np.int64(4)) == 4.0
    assert numeros.finito(np.array([1.0, 2.0])) is None


def test_h3_health_r_trata_numpy_no_finito_como_ausencia():
    assert health._r(np.float32("nan")) is None
    assert health._r(np.float64("inf")) is None
    assert health._r(np.float32(1.23456)) == 1.235
    assert health._r(None) is None


# --- H4: el panel de sensores --------------------------------------------------------

class _Ahora:
    retrieved_at = dt.datetime(2026, 12, 3, 21, 0, tzinfo=UTC)
    t_utc = dt.datetime(2026, 12, 3, 21, 0, tzinfo=UTC)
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


def _panel(monkeypatch, archivo=None, **campos):
    ahora = type("A", (_Ahora,), campos)()
    monkeypatch.setattr(webexport.site_now, "fetch", lambda site=None: ahora)
    monkeypatch.setattr(webexport, "_ultimo_del_archivo",
                        lambda c, root=None: dict(archivo or {}))
    return webexport._sensores(NERPIO)


CUANDO = dt.datetime(2026, 12, 3, 20, 0, tzinfo=UTC)


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), "abc", 999.0, -999.0])
def test_h4_lo_rescatado_del_archivo_pasa_por_finito_y_plausible(monkeypatch, malo):
    panel = _panel(monkeypatch, t_out=None, dew_point=None, dew_margin=None,
                   archivo={"t2m": (malo, CUANDO), "dew_point": (malo, CUANDO)})
    assert panel["temperatura"] is None and panel["punto_rocio"] is None
    assert "temperatura" not in panel["del_archivo"]
    json.dumps(panel, allow_nan=False)


def test_h4_lo_rescatado_bueno_sigue_entrando_y_es_float(monkeypatch):
    panel = _panel(monkeypatch, t_out=None, dew_point=None, dew_margin=None,
                   archivo={"t2m": ("7.5", CUANDO)})
    assert panel["temperatura"] == 7.5 and isinstance(panel["temperatura"], float)
    assert panel["del_archivo"]["temperatura"].startswith("2026-12-03T20:00")


def test_h4_temperatura_nan_no_da_riesgo_bajo_sino_desconocido(monkeypatch):
    # El stub dice "bajo" como lo decia `dew_risk` con NaN: la web no puede verlo.
    panel = _panel(monkeypatch, t_out=float("nan"), dew_margin=float("nan"),
                   dew_risk="bajo")
    assert panel["margen_rocio"] is None
    assert panel["riesgo_rocio"] == "desconocido"


def test_h4_el_riesgo_sale_del_margen_publicado(monkeypatch):
    assert _panel(monkeypatch, dew_margin=4.0)["riesgo_rocio"] == "bajo"
    assert _panel(monkeypatch, dew_margin=2.0)["riesgo_rocio"] == "vigilar"
    assert _panel(monkeypatch, dew_margin=0.5)["riesgo_rocio"] == "crítico"


def _siteonow(**campos):
    return site_now.SiteNow(site_id="nerpio", retrieved_at=CUANDO, **campos)


def test_h4_dew_margin_y_dew_risk_con_cadenas_no_lanzan():
    s = _siteonow(t_out="5.0", dew_point="1.0")
    assert s.dew_margin == 4.0 and s.dew_risk == "bajo"
    s = _siteonow(t_out="abc", dew_point=1.0)
    assert s.dew_margin is None and s.dew_risk == "desconocido"
    assert s.dew_warning is None


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), float("-inf")])
def test_h4_dew_risk_con_no_finitos_es_desconocido(malo):
    s = _siteonow(t_out=malo, dew_point=1.0)
    assert s.dew_margin is None and s.dew_risk == "desconocido"
    s = _siteonow(t_out=5.0, dew_point=malo)
    assert s.dew_margin is None and s.dew_risk == "desconocido"


class _Con:
    def __init__(self, fila):
        self.fila = fila

    def execute(self, *_):
        return self

    def fetchone(self):
        return self.fila


@pytest.mark.parametrize("malo", [float("nan"), float("inf"), "abc", None])
def test_h4_fotometro_con_lectura_mala_no_publica_hora_ni_instrumento(monkeypatch, malo):
    from astroweather import queries
    monkeypatch.setattr(queries, "connect", lambda root=None: _Con((malo, CUANDO)))
    r = webexport._fotometro_ahora()
    assert r == {"cielo_mag_medido": None, "cielo_mag_medido_utc": None}


def test_h4_fotometro_con_lectura_buena_se_publica(monkeypatch):
    from astroweather import queries
    monkeypatch.setattr(queries, "connect", lambda root=None: _Con((21.347, CUANDO)))
    r = webexport._fotometro_ahora()
    assert r["cielo_mag_medido"] == 21.35 and r["cielo_mag_instrumento"] == "TESS stars289"
    assert r["cielo_mag_medido_utc"].startswith("2026-12-03T20:00")


# --- H5: marcas de tiempo de cloudmap ----------------------------------------------

def _respuestas(marcas, valor=20.0):
    r = cloudmap.rejilla(NERPIO)
    n = len(marcas)
    celda = {"hourly": {"time": list(marcas),
                        **{v: [valor] * n for v in cloudmap.CAMPOS.values()},
                        **{v: [3.0] * n for v in cloudmap.VIENTO.values()}}}
    return [celda for _ in range(r["nx"] * r["ny"])]


AHORA = dt.datetime(2026, 12, 2, 3, 30, tzinfo=UTC)
CANONICA = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\dZ$")


@pytest.mark.parametrize("forma", [
    "2026-12-02T{h:02d}:00",              # la del proveedor
    "2026-12-02T{h:02d}:00Z",             # ya con Z
    "2026-12-02T{h:02d}:00:00+00:00",     # con desfase explicito
    "2026-12-02T{h:02d}:00:00",           # con segundos
])
def test_h5_las_formas_iso_salen_en_la_forma_canonica_sin_ZZ(forma):
    marcas = [forma.format(h=h) for h in range(10)]
    horas = cloudmap.montar(_respuestas(marcas), NERPIO, AHORA)["horas"]
    assert horas[0] == "2026-12-02T03:00Z"
    assert all(CANONICA.match(h) for h in horas), horas


def test_h5_un_desfase_se_convierte_a_utc():
    marcas = [f"2026-12-02T{h + 1:02d}:00:00+01:00" for h in range(10)]
    horas = cloudmap.montar(_respuestas(marcas), NERPIO, AHORA)["horas"]
    assert horas[0] == "2026-12-02T03:00Z"


def test_h5_solo_fecha_sale_canonica():
    assert cloudmap._marca_valida("2026-12-02") == "2026-12-02T00:00Z"


@pytest.mark.parametrize("malo", [None, 7, float("nan"), ["2026-12-02T00:00"], {}, "NaN", "x"])
@pytest.mark.parametrize("posicion", [0, 5])
def test_h5_una_marca_no_texto_o_no_fecha_es_ValueError_limpio(malo, posicion):
    marcas = [f"2026-12-02T{h:02d}:00" for h in range(10)]
    marcas[posicion] = malo
    with pytest.raises(ValueError):
        cloudmap.montar(_respuestas(marcas), NERPIO, AHORA)


def test_h5_horas_publicadas_no_lanza_TypeError_con_marcas_no_texto():
    with pytest.raises(ValueError):
        cloudmap._horas_publicadas([None, "2026-12-02T01:00"], AHORA)


# --- H8: marcador.json -------------------------------------------------------------

def test_h8_roof_duel_no_publica_str_del_error(tmp_path, monkeypatch):
    from astroweather import roofcalibration as RC
    secreto = r"C:\Users\x\clave-secreta-123"

    def falla(*a, **k):
        raise ValueError(f"fallo en {secreto}")

    monkeypatch.setattr(RC, "fit", falla)
    rec = CC.roof_duel(tmp_path, now=dt.datetime(2026, 12, 3, 10, 30, tzinfo=UTC),
                       data_repo=tmp_path, pairs=[], months=[], write=False)
    assert rec["decision"] == "se_queda"
    assert "clave-secreta" not in rec["reason"] and "ValueError" in rec["reason"]


def _notas(probabilidades, abrio):
    from astroweather import nightscore as NS
    out = {}
    for i, (p, o) in enumerate(zip(probabilidades, abrio)):
        noche = dt.date(2026, 10, 25) - dt.timedelta(days=len(abrio) - 1 - i)
        out[noche] = {"roof_opened": o, "d0_p_open": p, "d0_open": p >= 0.5,
                      "d0_outcome": NS._outcome(p >= 0.5, o)}
    return out


def test_h8_score_block_con_p_nan_y_aciertos_no_es_ok():
    # `d0_open` dice "abre" y acierta: la rama de aviso por acierto no salta, y
    # con p NaN todas las comparaciones eran False -> "ok" con "BSS nan".
    abrio = [True] * 11 + [False] * 3
    roto = _notas([float("nan")] * 14, abrio)
    for fila, o in zip(roto.values(), abrio):
        fila["d0_open"] = o
    bloque = health.score_block(roto, dt.date(2026, 10, 26))
    assert bloque["nivel"] == "aviso"
    assert "nan" not in bloque["motivo"].lower()
    json.dumps(bloque, allow_nan=False)


def test_h8_score_block_con_climatologia_sin_varianza_no_es_ok_con_bss_nan():
    # Todas abiertas y prevision perfecta: Brier = Brier de la climatologia = 0,
    # BSS indefinido. No es "ok BSS nan".
    perfecta = _notas([1.0] * 14, [True] * 14)
    bloque = health.score_block(perfecta, dt.date(2026, 10, 26))
    assert bloque["nivel"] == "aviso"
    assert "nan" not in bloque["motivo"].lower()


def test_h8_control_score_block_sano_sigue_en_ok():
    abrio = [True] * 11 + [False] * 3
    buena = _notas([0.9] * 11 + [0.1] * 3, abrio)
    assert health.score_block(buena, dt.date(2026, 10, 26))["nivel"] == "ok"
