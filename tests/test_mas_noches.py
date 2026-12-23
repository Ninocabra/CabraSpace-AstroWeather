# -*- coding: utf-8 -*-
"""Las noches de mas alla de maniana, el modelo de la nube y la atribucion (23-12-2026).

Lo que se protege:

* con la formula vigente no sale ninguna noche de mas ni un campo de mas;
* un plazo sin pericia medida no se publica, y una noche que no salio de la formula de
  capas tampoco;
* las noches de mas van aparte: quien lee `noches` ve las dos de siempre;
* un fallo en ellas no deja sin publicar esta noche;
* con el plan B, el modelo que se declara es el de la fila, no el que se queria: la nube
  cruda de WeatherNext no sale nunca, ni la nuestra vuelve a entrar como si fuera ajena;
* Open-Meteo se cita con su enlace tambien con la formula vigente.
"""

import datetime as dt
import json
from types import SimpleNamespace

import pytest

from astroweather import nighttruth, rooflayers, tonight, webexport
from astroweather.archive import write_canonical
from astroweather.calibration import Calibrator
from astroweather.ephem import night_for
from astroweather.site import NERPIO
from test_formula_capas import FULL, NOW, archive, frozen  # noqa: F401 -- fixtures

UTC = dt.timezone.utc
ECMWF = Calibrator(intercept=2.0, cloud_weight=-4.0, lead_weight=0.0, trained_on=100,
                   brier=0.1, brier_climatology=0.2, base_rate=0.5,
                   fitted_at="2026-09-18", trained_on_model="ecmwf_ifs025")


# --- que plazos se publican ----------------------------------------------------------------

def test_solo_salen_los_plazos_con_pericia_clara_y_seguidos(monkeypatch):
    assert webexport._publishable_leads() == [0, 1]         # los 2 dias, medidos, no llegan
    for lead, skill in webexport.LEAD_SKILL.items():
        assert skill["siempre_abre"] < skill["aciertos"] <= skill["noches"], lead
    _clear(monkeypatch, 0, 1, 3, 4)
    assert webexport._publishable_leads() == [0, 1]         # el 3 y el 4, detras de un hueco, no
    _clear(monkeypatch, 0, 1, 2)
    assert webexport._publishable_leads() == [0, 1, 2]


def _clear(monkeypatch, *leads):
    monkeypatch.setattr(webexport, "LEAD_SKILL",
                        {d: dict(s, clara=d in leads) for d, s in webexport.LEAD_SKILL.items()})


@pytest.fixture
def layers(archive, frozen, monkeypatch):  # noqa: F811
    """La formula de capas encendida y los 2 dias ya con pericia clara."""
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", "capas")
    _clear(monkeypatch, 0, 1, 2)
    return archive


def test_la_noche_a_dos_dias_es_la_de_la_formula_de_capas(layers):
    nights, notes = webexport._nights_ahead(2, NOW, NERPIO, layers)
    assert notes == [] and len(nights) == 1
    night, day = nights[0], NOW + dt.timedelta(days=2)
    expected = tonight.report(day, NERPIO, layers, formula="capas")
    assert (night["noche"], night["antelacion_dias"]) == ("2026-12-12", 2)
    assert night["formula"] == "capas" and night["verdad_terreno"] == "techo"
    assert night["probabilidad_de_abrir"] == round(expected.opening_probability, 3) > 0
    assert night["veredicto_abrir"]["abierto"] is (expected.opening_probability >= 0.5)
    assert night["horas_utilizables_esperadas"] == round(expected.usable_hours, 1) > 0
    frame = night_for(day, NERPIO)
    hours = [dt.datetime.fromisoformat(h["t_utc"]) for h in night["horas"]]
    assert len(hours) == len(expected.hours) >= 12
    assert min(hours) >= frame.window_start and max(hours) <= frame.window_end
    assert night["crepusculo"]["ocaso"] == frame.sunset.isoformat(timespec="minutes")
    # Ligera: lo que cuesta y nadie mira a dos dias vista no va.
    assert not {"catalogo", "objetos", "recomendaciones", "cielo", "consejos"} & set(night)
    assert len(json.dumps(night)) < 8_000


def test_la_fiabilidad_es_la_medida_de_su_plazo_en_los_dos_idiomas(layers):
    night = webexport._nights_ahead(2, NOW, NERPIO, layers)[0][0]
    trust, table = night["fiabilidad"], webexport.LEAD_SKILL[2]
    assert (trust["aciertos"], trust["noches"]) == (table["aciertos"], table["noches"])
    assert trust["texto"] == ("Con la previsión de las 15 UTC, a 2 días acierta 69 de 80 noches; "
                              "decir siempre «abre», 59.")
    for number in ("15 UTC", "2 days", "69", "80", "59"):
        assert number in trust["texto_en"]
    assert webexport._reliability(9) is None


def test_un_plazo_que_deja_de_tener_pericia_desaparece(layers, monkeypatch):
    _clear(monkeypatch, 0, 1)
    assert webexport._nights_ahead(2, NOW, NERPIO, layers) == ([], [])


def test_si_cayo_a_la_vigente_no_se_publica_y_se_dice(layers):
    rooflayers.path_for(layers).unlink()
    nights, notes = webexport._nights_ahead(2, NOW, NERPIO, layers)
    assert nights == []
    assert len(notes) == 1 and "a 2 días no se publica" in notes[0] and "ajuste" in notes[0]


def test_un_fallo_en_ella_no_tumba_las_demas(layers, monkeypatch):
    monkeypatch.setattr(webexport, "report",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("roto")))
    nights, notes = webexport._nights_ahead(2, NOW, NERPIO, layers)
    assert nights == [] and "RuntimeError" in notes[0]


# --- lo que se publica entero ----------------------------------------------------------------

def _build(monkeypatch, root, formula, made):
    """`webexport.build` a las 14 UTC del 10-12, con las noches enteras ya hechas."""
    nights = iter([{"noche": f"2026-12-{10 + i}", "formula": f, "modelo_nubes": model,
                    "formula_aviso": None, "horas": [], "recomendaciones": [],
                    "cielo": {"seeing": {"origen": "ecmwf"},
                              "transparencia": {"origen": "cams", "especies": True}}}
                   if f else None for i, (f, model) in enumerate(made)])

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(webexport, "dt", SimpleNamespace(
        datetime=Clock, timedelta=dt.timedelta, timezone=dt.timezone, date=dt.date))
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", formula)
    monkeypatch.setattr(webexport, "_night", lambda *a, **k: next(nights))
    monkeypatch.setattr(webexport, "_sensores", lambda *a, **k: None)
    monkeypatch.setattr(webexport, "_cupula", lambda *a, **k: None)
    monkeypatch.setattr(webexport, "wind_correction", lambda *a, **k: {"applied": True})
    monkeypatch.setattr(webexport, "load_calibrator", lambda *a, **k: None)
    return webexport.build(nights=len(made), root=root)


CAPAS = ("capas", "capas:" + FULL)


def test_con_la_vigente_no_sale_ni_una_noche_ni_un_campo_de_mas(archive, frozen, monkeypatch):  # noqa: F811
    monkeypatch.setattr(webexport, "_nights_ahead", lambda *a, **k: pytest.fail("no se piden"))
    payload = _build(monkeypatch, archive, "vigente",
                     [("vigente", "ecmwf_ifs025"), ("vigente", "weathernext3")])
    assert "noches_siguientes" not in payload
    assert all(not {"antelacion_dias", "fiabilidad"} & set(n) for n in payload["noches"])


def test_con_capas_van_aparte_y_quien_lee_noches_ve_las_dos_de_siempre(
        layers, monkeypatch):
    payload = _build(monkeypatch, layers, "capas", [CAPAS, CAPAS])
    assert [n["noche"] for n in payload["noches"]] == ["2026-12-10", "2026-12-11"]
    assert [n["noche"] for n in payload["noches_siguientes"]] == ["2026-12-12"]
    assert [n["antelacion_dias"] for n in payload["noches"]] == [0, 1]
    assert [n["fiabilidad"]["aciertos"] for n in payload["noches"]] == [76, 72]
    parsed = nighttruth.parse_publication(json.loads(json.dumps(payload)))
    assert [str(n["night"]) for n in parsed["nights"]] == ["2026-12-10", "2026-12-11"]


def test_hoy_con_la_pericia_medida_no_sale_ninguna_de_mas(archive, frozen, monkeypatch):  # noqa: F811
    payload = _build(monkeypatch, archive, "capas", [CAPAS, CAPAS])
    assert payload["noches_siguientes"] == []
    assert not any("no se publica" in a for a in payload["confianza"]["avisos"])


def test_si_no_sale_ninguna_la_lista_va_vacia_y_el_motivo_en_los_avisos(
        archive, frozen, monkeypatch):  # noqa: F811
    monkeypatch.setattr(webexport, "_nights_ahead", lambda *a, **k: ([], ["La noche a 2 días no se publica: x."]))
    payload = _build(monkeypatch, archive, "capas", [CAPAS, CAPAS])
    assert payload["noches_siguientes"] == []
    assert "La noche a 2 días no se publica: x." in payload["confianza"]["avisos"]


def test_la_noche_que_cayo_a_la_vigente_no_presume_de_la_pericia_de_capas(
        archive, frozen, monkeypatch):  # noqa: F811
    payload = _build(monkeypatch, archive, "capas", [CAPAS, ("vigente", "weathernext3")])
    assert payload["noches"][0]["fiabilidad"]["noches"] == 83
    assert "fiabilidad" not in payload["noches"][1]


def test_si_falta_la_de_hoy_la_de_maniana_no_ocupa_su_plazo(archive, frozen, monkeypatch):  # noqa: F811
    payload = _build(monkeypatch, archive, "capas", [(None, None), CAPAS])
    assert [n["antelacion_dias"] for n in payload["noches"]] == [1]


# --- el modelo de la nube con el plan B ----------------------------------------------------

def _only(root, *models):
    """Un archivo con la noche del 10-12 y la nube SOLO de esos (modelo, nube, pasada)."""
    rows = []
    night = night_for(NOW, NERPIO)
    for h in rooflayers.slots(night.window_start, night.window_end):
        for model, cloud, run in models:
            rows.append({"site_id": "nerpio", "model": model, "member": None, "run_utc": run,
                         "valid_utc": h, "lead_h": int((h - run).total_seconds() // 3600),
                         "cloud_total": cloud})
    write_canonical(rows, dataset="forecasts", site_id="nerpio", root=root)
    write_canonical([{"site_id": "nerpio", "t_utc": NOW, "instrument_id": "astrocamp_roofs",
                      "quality_flags": "open=3/9", "retrieved_at": NOW}],
                    dataset="measurements", site_id="nerpio", root=root)
    return root


EARLY, LATE = NOW.replace(hour=0), NOW.replace(hour=12)


@pytest.fixture
def curve(monkeypatch, frozen):  # noqa: F811
    monkeypatch.setattr(tonight, "load_calibrator", lambda: ECMWF)
    monkeypatch.setattr(tonight, "wind_correction", lambda root=None: {"factor": 1.0})


def test_el_plan_b_con_weathernext_se_declara_y_no_publica_su_nube(tmp_path, curve):
    found = tonight.report(NOW, NERPIO, _only(tmp_path, ("weathernext3", 37.0, LATE)))
    assert found.hours and found.cloud_from_plan_b
    assert found.cloud_model == "weathernext3" and found.curve_model == "ecmwf_ifs025"
    hours = [webexport._hour(h, truth=found.cloud_truth) for h in found.hours]
    assert {h["nubes_previstas"] for h in hours} == {None}
    assert all(h["p_despejado"] is not None for h in hours)
    assert "se está aplicando a otro (weathernext3)" in found.calibration_note


def test_el_plan_b_con_otro_modelo_dice_cual_y_si_publica_la_nube(tmp_path, curve):
    found = tonight.report(NOW, NERPIO, _only(tmp_path, ("icon_seamless", 41.0, EARLY)))
    assert found.cloud_model == "icon_seamless"
    assert {webexport._hour(h)["nubes_previstas"] for h in found.hours} == {41.0}


def test_sin_curva_tampoco_sale_la_nube_de_weathernext(tmp_path, curve, monkeypatch):
    monkeypatch.setattr(tonight, "load_calibrator", lambda: None)
    found = tonight.report(NOW, NERPIO, _only(tmp_path, ("weathernext3", 37.0, LATE)))
    assert found.cloud_model == "weathernext3"
    assert {webexport._hour(h)["nubes_previstas"] for h in found.hours} == {None}


def test_el_plan_b_no_se_lee_a_si_mismo(tmp_path, curve):
    """Lo publicado se archiva como modelo `astroweather` con la hora de la pasada: era
    siempre la fila mas nueva, y podia llevar la nube cruda de WeatherNext de antes."""
    found = tonight.report(NOW, NERPIO, _only(
        tmp_path, ("icon_seamless", 41.0, EARLY), ("astroweather", 37.0, LATE)))
    assert found.cloud_model == "icon_seamless"
    assert {h.cloud_total for h in found.hours} == {41.0}


def test_con_varios_modelos_en_la_noche_se_nombran_todos(tmp_path, curve, monkeypatch):
    hour = night_for(NOW, NERPIO).window_start.replace(minute=0, second=0, microsecond=0)
    rows = [(hour + dt.timedelta(hours=i), cloud, None, None, None, None, None, 6, None, model)
            for i, (cloud, model) in enumerate(((20.0, "icon_seamless"), (30.0, "weathernext3")))]
    monkeypatch.setattr(tonight, "_forecast_rows",
                        lambda site, a, b, root=None, model=None, **k: [] if model else rows)
    root = _only(tmp_path, ("icon_seamless", 20.0, EARLY))
    found = tonight.report(NOW, NERPIO, root)
    assert found.cloud_model == "icon_seamless+weathernext3"
    assert [webexport._hour(h)["nubes_previstas"] for h in found.hours] == [20.0, None]
    entry = webexport._atribucion_capas([{"modelo_nubes": found.cloud_model}])[1]
    assert "ninguna noche publicada" not in entry["uso"]


# --- la atribucion ----------------------------------------------------------------------------

@pytest.mark.parametrize("entries", [
    webexport._atribucion(), webexport._atribucion_capas([{"modelo_nubes": "capas:" + FULL}])])
def test_open_meteo_se_cita_con_lo_que_pide_su_licencia(entries):
    found = [a for a in entries if "Open-Meteo" in a["fuente"]]
    assert len(found) == 1
    entry = found[0]
    assert entry["enlace"] == "https://open-meteo.com/"
    for text in (entry["cita"], entry["cita_en"]):
        assert entry["enlace_texto"] in text                # la web lo convierte en el enlace
        assert "CC BY 4.0" in text and entry["terminos"] in text
    assert "modificados" in entry["cita"] and "modified" in entry["cita_en"]
    assert any("WeatherNext" in a["fuente"] for a in entries)
