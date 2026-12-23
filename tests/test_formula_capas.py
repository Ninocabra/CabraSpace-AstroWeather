# -*- coding: utf-8 -*-
"""La formula de capas, su interruptor y la sombra (23-12-2026).

Lo que se protege, por orden de lo que costaria equivocarse:

* con el interruptor en `vigente` no cambia nada de lo publicado;
* la formula nueva solo usa lo que se sabia en cada momento, y un ajuste nunca ve
  la noche que predice;
* si falta un dato, o sale un ajuste medido y declarado, o sale la vigente entera
  diciendolo: nunca un numero peor en silencio;
* el viento no descuenta dos veces y la lluvia sigue cerrando;
* la sombra no puede tumbar una pasada.
"""

import datetime as dt
import json
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from astroweather import formulashadow, gates, health, rooflayers, scheduler, tonight, webexport
from astroweather import nightscore as NS
from astroweather.archive import write_canonical
from astroweather.roofcalibration import RoofCalibrator
from astroweather.rooflayers import MODELS, HourInputs, LayersFit, Pairs, Unavailable
from astroweather.site import NERPIO

UTC = dt.timezone.utc
REPO = Path(__file__).resolve().parent.parent
NOW = dt.datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
FULL = rooflayers.subset_key(MODELS)
WEIGHTS = [3.0, -4.0, -3.0, -1.0, -3.0, -2.5]


def _fit(**changes) -> LayersFit:
    base = LayersFit(coefficients={k: list(WEIGHTS) for k in rooflayers.SUBSETS},
                     fitted_at="2026-12-09T10:00:00+00:00", first_night="2026-08-27",
                     last_night="2026-12-08", nights=100, hours=800,
                     out_of_sample={"0": {"brier": 0.1, "climatology": 0.25, "hours": 700,
                                          "nights": 80, "models": FULL}})
    return replace(base, **changes)


def _clouds(low=10.0, mid=10.0, high=10.0, total=20.0, models=MODELS):
    return {m: (low, mid, high, total) for m in models}


# --- un archivo de mentira ---------------------------------------------------------

def _retrieval(root, seen, *, models=MODELS, low=10.0, mid=10.0, high=10.0, gust=3.0,
               prob=0.0, rain=0.0, days=7, overrides=None, run=None, extra=()):
    """Una recogida de `seen`: horas de `days` dias desde las 00Z de ese dia."""
    day = seen.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = []
    for model in (*models, *extra):
        values = {"cloud_low": low, "cloud_mid": mid, "cloud_high": high,
                  "cloud_total": max(low, mid, high), **(overrides or {}).get(model, {})}
        for h in range(24 * days):
            valid = day + dt.timedelta(hours=h)
            row = {"site_id": NERPIO.site_id, "model": model, "run_utc": run or day,
                   "valid_utc": valid, "lead_h": max(0, h), "retrieved_at": seen, **values}
            if model == rooflayers.SURFACE_MODEL:
                row.update(gust10m=gust, wind10m=gust / 2, prob_precip=prob,
                           precipitation=rain, cape=0.0)
            rows.append(row)
    write_canonical(rows, dataset="forecasts", site_id=NERPIO.site_id, root=root)


@pytest.fixture
def archive(tmp_path):
    _retrieval(tmp_path, NOW - dt.timedelta(hours=2), extra=("ecmwf_ifs025",))
    write_canonical([{"site_id": NERPIO.site_id, "t_utc": NOW - dt.timedelta(days=2),
                      "instrument_id": "astrocamp_roofs", "quality_flags": "open=3/9",
                      "retrieved_at": NOW}],
                    dataset="measurements", site_id=NERPIO.site_id, root=tmp_path)
    _fit().save(rooflayers.path_for(tmp_path))
    return tmp_path


class _Clock(dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)


@pytest.fixture
def frozen(monkeypatch):
    # Solo en `tonight`: astropy y duckdb necesitan el datetime de verdad.
    monkeypatch.setattr(tonight, "dt", SimpleNamespace(
        datetime=_Clock, timedelta=dt.timedelta, timezone=dt.timezone, date=dt.date))


# --- el interruptor -----------------------------------------------------------------

def test_el_interruptor_esta_en_vigente_y_en_un_solo_sitio():
    assert rooflayers.PUBLISHED_FORMULA == rooflayers.FORMULA_CURRENT
    asignaciones = [p.name for p in (REPO / "astroweather").rglob("*.py")
                    if re.search(r"^\s*PUBLISHED_FORMULA\s*=", p.read_text(encoding="utf-8"), re.M)]
    assert asignaciones == ["rooflayers.py"]


def test_un_interruptor_mal_escrito_no_publica_otra_cosa(monkeypatch):
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", "capa")
    with pytest.raises(ValueError):
        rooflayers.published_formula()


def test_con_vigente_no_se_toca_la_formula_nueva(archive, frozen, monkeypatch):
    monkeypatch.setattr(tonight, "_layers_report",
                        lambda *a, **k: pytest.fail("la vigente no pasa por aqui"))
    found = tonight.report(NOW, root=archive)
    assert found.formula == "vigente" and found.formula_warning is None
    assert all(h.culprit is None for h in found.hours)


# --- lo que se sabia en cada momento ------------------------------------------------

def _at(root, hour, when):
    return rooflayers.inputs_at([(hour, when)], root)[0]


def test_manda_la_recogida_y_no_la_etiqueta_de_pasada(tmp_path):
    """La recogida de las 20 UTC lleva la MISMA pasada (00Z) que la de las 12: a las 15
    todavia no existia."""
    noon, evening = NOW.replace(hour=12), NOW.replace(hour=20)
    _retrieval(tmp_path, noon, low=10.0, gust=3.0)
    _retrieval(tmp_path, evening, low=90.0, gust=12.0)
    hour = NOW.replace(hour=22)
    before = _at(tmp_path, hour, NOW.replace(hour=15))
    after = _at(tmp_path, hour, NOW.replace(hour=21))
    assert (before.clouds["gfs_seamless"][0], before.gust) == (10.0, 3.0)
    assert (after.clouds["gfs_seamless"][0], after.gust) == (90.0, 12.0)


def test_una_recogida_de_hace_mas_de_un_dia_no_vale(tmp_path):
    seen = NOW - dt.timedelta(hours=20)
    _retrieval(tmp_path, seen)
    hour = NOW.replace(hour=22)
    assert set(_at(tmp_path, hour, NOW).clouds) == set(MODELS)
    late = _at(tmp_path, hour, NOW + dt.timedelta(hours=5))
    assert late.clouds == {} and late.gust is None and late.rain is None


@pytest.mark.parametrize("broken", [
    {"cloud_low": 0.0},                                                      # una capa vacia
    {"cloud_low": 0.8, "cloud_mid": 0.8, "cloud_high": 0.8, "cloud_total": 0.8},  # escala 0-1
    {"cloud_low": 6.0, "cloud_mid": 6.0, "cloud_high": 6.0, "cloud_total": 6.0},  # octavos
])
def test_una_recogida_rota_se_descarta_y_vale_la_anterior(tmp_path, broken):
    _retrieval(tmp_path, NOW - dt.timedelta(hours=8), low=80.0, mid=80.0, high=80.0)
    _retrieval(tmp_path, NOW - dt.timedelta(hours=2), low=80.0, mid=80.0, high=80.0,
               overrides={"icon_seamless": broken})
    found = _at(tmp_path, NOW.replace(hour=22), NOW)
    assert found.clouds["icon_seamless"][:3] == (80.0, 80.0, 80.0)


def test_sin_otra_recogida_el_modelo_roto_falta_y_se_dice(archive, frozen):
    for p in archive.rglob("forecasts/**/*.parquet"):
        p.unlink()
    _retrieval(archive, NOW - dt.timedelta(hours=2), low=80.0,
               overrides={"icon_seamless": {"cloud_low": 0.0}})
    found = tonight.report(NOW, root=archive, formula="capas")
    assert found.formula == "capas" and "icon_seamless" in found.formula_warning
    assert "icon_seamless" not in found.cloud_model
    assert "AVISO" in found.calibration_note


def test_un_cielo_despejado_de_verdad_no_es_una_recogida_rota(tmp_path):
    """Las cuatro a cero: nadie ve nubes, no hay nada que descartar."""
    _retrieval(tmp_path, NOW - dt.timedelta(hours=2), low=0.0, mid=0.0, high=0.0)
    assert set(_at(tmp_path, NOW.replace(hour=22), NOW).clouds) == set(MODELS)


# --- el ajuste ----------------------------------------------------------------------

def _pairs(nights=60, seed=0, first=dt.date(2026, 9, 1), hours=6, leads=(0, 1, 2), sign=-1.0):
    rng = np.random.default_rng(seed)
    out = ([], [], [], [], [])
    for n in range(nights):
        night = first + dt.timedelta(days=n)
        base = rng.uniform(0, 100, 3)
        gust, rain = rng.uniform(0, 15), rng.uniform(0, 100)
        for h in range(hours):
            t = dt.datetime(night.year, night.month, night.day, 20, tzinfo=UTC) + dt.timedelta(hours=h)
            z = 3 + sign * (4 * base[0] + 3 * base[1] + base[2] + 3 * rain) / 100 + sign * 2.5 * gust / 10
            opened = float(rng.random() < 1 / (1 + np.exp(-z)))
            for d in leads:
                noisy = np.clip(base + rng.normal(0, 4 + 4 * d, 3), 0, 100)
                clouds = {m: (*np.clip(noisy + rng.normal(0, 3, 3), 0, 100), float(noisy.max()))
                          for m in MODELS}
                for column, value in zip(out, (t, night.toordinal(), d, opened,
                                               HourInputs(clouds, rain, gust))):
                    column.append(value)
    return Pairs(out[0], np.array(out[1]), np.array(out[2]), np.array(out[3]), out[4])


def test_el_ajuste_recupera_el_signo_y_guarda_las_cinco_combinaciones(tmp_path):
    fitted = rooflayers.fit(_pairs())
    assert set(fitted.coefficients) == set(rooflayers.SUBSETS) and len(rooflayers.SUBSETS) == 5
    assert all(rooflayers.physical(w) for w in fitted.coefficients.values())
    assert fitted.nights == 60 and fitted.hours == 360      # horas, no horas x antelaciones
    assert fitted.out_of_sample["0"]["brier"] < fitted.out_of_sample["0"]["climatology"]
    path = fitted.save(tmp_path / "x.json")
    assert LayersFit.load(path) == fitted
    assert not list(tmp_path.glob("*.tmp"))


def test_no_se_ajusta_con_pocas_noches_ni_al_reves():
    with pytest.raises(ValueError):
        rooflayers.fit(_pairs(nights=10))
    with pytest.raises(ValueError):                # mas nube, mas abierto: imposible
        rooflayers.fit(_pairs(sign=1.0))


def test_la_nota_fuera_de_muestra_no_ve_la_noche_ni_las_que_aun_no_habian_pasado():
    """A 2 dias, la noche N se predice al empezar la N-2, que aun no ha pasado: cambiar
    el techo de N-2, N-1 y N no puede mover su probabilidad. Cambiar el de N-3, si."""
    pairs = _pairs()
    target = int(np.unique(pairs.nights)[45])
    rows = np.flatnonzero((pairs.nights == target) & (pairs.lead_days == 2))

    def predicted(*nights):
        flipped = np.isin(pairs.nights, nights)
        other = replace(pairs, open_fraction=np.where(flipped, 1.0 - pairs.open_fraction,
                                                      pairs.open_fraction))
        index, p, _ = rooflayers.prequential(other, MODELS, 20)
        return np.array([p[index == r][0] for r in rows])

    assert len(rows) == 6
    np.testing.assert_array_equal(predicted(target, target - 1, target - 2), predicted())
    assert not np.allclose(predicted(target - 3), predicted())


@pytest.mark.parametrize("damage", [
    lambda d: d["coefficients"].pop(FULL),
    lambda d: d["coefficients"][FULL].__setitem__(5, 2.0),      # mas viento, mas abierto
    lambda d: d["coefficients"][FULL].__setitem__(1, float("nan")),
    lambda d: d["coefficients"][FULL].pop(),
    lambda d: d.update(variables=["nube"]),
    lambda d: d.update(version=99),
])
def test_un_fichero_de_ajuste_estropeado_es_como_no_tenerlo(tmp_path, damage):
    path = _fit().save(tmp_path / "x.json")
    assert LayersFit.load(path) is not None
    data = json.loads(path.read_text(encoding="utf-8"))
    damage(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    assert LayersFit.load(path) is None
    path.write_text("{", encoding="utf-8")
    assert LayersFit.load(path) is None


# --- predecir, y lo que falta ---------------------------------------------------------

HOURS = [NOW.replace(hour=20), NOW.replace(hour=21)]


def test_la_probabilidad_es_la_logistica_de_las_cinco_variables():
    x = HourInputs(_clouds(low=50, mid=20, high=80), rain=10.0, gust=6.0)
    night = rooflayers.predict_night(HOURS, [x, x], 0, _fit())
    z = 3.0 - 4 * .5 - 3 * .2 - 1 * .8 - 3 * .1 - 2.5 * .6
    assert night.hours[0].probability == pytest.approx(1 / (1 + np.exp(-z)))
    assert night.cloud_model == "capas:" + FULL and night.missing == ()


@pytest.mark.parametrize("inputs,lead,fitted,reason", [
    (HourInputs(_clouds(), 0.0, 3.0), 0, None, "fichero de ajuste"),
    (HourInputs(_clouds(), 0.0, 3.0), 5, _fit(), "5"),
    (HourInputs(_clouds(), 0.0, 3.0), -1, _fit(), "-1"),
    (HourInputs(_clouds(), None, 3.0), 0, _fit(), "lluvia"),
    (HourInputs(_clouds(), 0.0, None), 0, _fit(), "racha"),
    (HourInputs(_clouds(models=MODELS[:2]), 0.0, 3.0), 0, _fit(), "meteofrance_seamless"),
    (HourInputs(_clouds(models=MODELS[:3]), 0.0, 3.0), 0,
     _fit(coefficients={FULL: WEIGHTS}), "no hay ajuste"),
])
def test_si_falta_algo_no_hay_numero_y_se_dice_que(inputs, lead, fitted, reason):
    with pytest.raises(Unavailable, match=reason):
        rooflayers.predict_night(HOURS, [inputs, inputs], lead, fitted)


def test_la_noche_entera_usa_una_sola_combinacion_de_modelos():
    """Un modelo que solo llega a media noche no entra en ninguna hora."""
    coefficients = {k: list(WEIGHTS) for k in rooflayers.SUBSETS}
    coefficients[rooflayers.subset_key(MODELS[:3])] = [1.0, -1.0, -1.0, -1.0, -1.0, -1.0]
    night = rooflayers.predict_night(
        HOURS, [HourInputs(_clouds(), 0.0, 3.0), HourInputs(_clouds(models=MODELS[:3]), 0.0, 3.0)],
        0, _fit(coefficients=coefficients))
    assert night.missing == ("meteofrance_seamless",)
    assert night.hours[0].probability == night.hours[1].probability


def test_la_ventana_del_examen_son_dos_horas_seguidas():
    """El techo no se lee todas las horas: las 20 y las 03 no son una ventana."""
    def pairs(*clock):
        hours = [NOW.replace(hour=20) + dt.timedelta(hours=h) for h in clock]
        n = len(hours)
        return Pairs(hours, np.full(n, NOW.date().toordinal()), np.zeros(n, int), np.ones(n),
                     [HourInputs(_clouds(low=10.0 * i), 0.0, 3.0) for i in range(n)])
    chance = lambda *clock: rooflayers.night_probability(_fit(), pairs(*clock), NOW.date(), 0)  # noqa: E731
    assert chance(0, 7) is None and chance(0) is None and chance() is None
    second = rooflayers.predict_night(HOURS, [HourInputs(_clouds(low=10.0), 0.0, 3.0)] * 2, 0, _fit())
    assert chance(0, 1) == pytest.approx(second.hours[0].probability)       # la mas floja
    assert chance(0, 1, 2) == chance(0, 1) > chance(0, 5, 6)


def test_quien_limita_es_quien_mas_resta():
    w = np.array(WEIGHTS)
    assert rooflayers.culprit(w, [.3, .3, .3, 0, .4]) == "nubes"      # las tres suman
    assert rooflayers.culprit(w, [.1, 0, 0, .1, 1.4]) == "viento"
    assert rooflayers.culprit(w, [.1, 0, 0, .9, .3]) == "lluvia"


# --- la noche en `tonight` --------------------------------------------------------------

def test_todas_las_noches_llevan_la_misma_vara(archive, frozen):
    for lead in range(4):
        found = tonight.report(NOW + dt.timedelta(days=lead), root=archive, formula="capas")
        assert (found.formula, found.cloud_truth) == ("capas", "techo")
        assert found.cloud_model == found.curve_model == "capas:" + FULL
        assert found.curve_fitted_at == _fit().fitted_at
        assert "techo real" in found.calibration_note
        assert all(h.calibrated for h in found.hours)


@pytest.mark.parametrize("breakage", ["sin_ajuste", "ilegible", "sin_dos_modelos", "revienta"])
def test_si_no_se_puede_sale_la_vigente_entera_y_se_dice(archive, frozen, monkeypatch, breakage):
    expected = tonight.report(NOW, root=archive, formula="vigente")
    if breakage == "sin_ajuste":
        rooflayers.path_for(archive).unlink()
    elif breakage == "ilegible":
        rooflayers.path_for(archive).write_text('{"coefficients": {', encoding="utf-8")
    elif breakage == "sin_dos_modelos":
        real = rooflayers.inputs_at
        monkeypatch.setattr(rooflayers, "inputs_at", lambda *a, **k: [
            replace(x, clouds=_clouds(models=MODELS[:2])) for x in real(*a, **k)])
    else:
        monkeypatch.setattr(rooflayers, "inputs_at", lambda *a, **k: 1 / 0)
    found = tonight.report(NOW, root=archive, formula="capas")
    assert found.formula == "vigente" and found.formula_warning
    assert found.calibration_note.endswith("Sale la fórmula vigente.")
    assert found.calibration_note.startswith(expected.calibration_note)
    assert found.hours == expected.hours
    assert (found.cloud_model, found.cloud_truth, found.curve_fitted_at) == (
        expected.cloud_model, expected.cloud_truth, expected.curve_fitted_at)


def test_el_ajuste_es_el_de_la_raiz_y_no_el_de_esta_maquina(archive, frozen, monkeypatch, tmp_path_factory):
    """Con `root=`, nada de coger callando el fichero de `DATA_ROOT`: el de otra maquina
    puede ser de hace semanas."""
    elsewhere = tmp_path_factory.mktemp("otra_maquina")
    _fit().save(rooflayers.path_for(elsewhere))
    monkeypatch.setattr(rooflayers, "DATA_ROOT", elsewhere)
    rooflayers.path_for(archive).unlink()
    found = tonight.report(NOW, root=archive, formula="capas")
    assert found.formula == "vigente" and "no hay fichero de ajuste" in found.formula_warning


def test_un_ajuste_roto_se_rehace_y_queda_en_el_log(archive, monkeypatch, caplog):
    monkeypatch.setattr(rooflayers, "refit", lambda root=None: _fit())
    path = rooflayers.path_for(archive)
    path.write_text("{", encoding="utf-8")
    with caplog.at_level("INFO"):
        assert rooflayers.ensure(archive) == _fit()
    levels = {r.levelname: r.getMessage() for r in caplog.records}
    assert "no se puede usar" in levels["ERROR"] and "REHECHA" in levels["WARNING"]
    assert LayersFit.load(path) == _fit()


def test_la_puerta_ve_la_misma_racha_que_la_formula(archive, frozen):
    """Sin factor: 12 m/s cerraban con la vigente, y con capas ni cierran ni desaparecen."""
    _retrieval(archive, NOW - dt.timedelta(hours=1), gust=12.0, extra=("ecmwf_ifs025",))
    found = tonight.report(NOW, root=archive, formula="capas")
    assert found.formula == "capas"
    for hour in found.hours:
        assert hour.safety.safe_to_open and hour.usable_probability == hour.clear_probability
        assert "43 km/h" in " ".join(r.reason for r in hour.safety.risks if r.name == "viento")
    old = tonight.report(NOW, root=archive, formula="vigente")
    assert not any(h.safety.safe_to_open for h in old.hours)


def test_las_fuentes_compartidas_no_cambian_nada(archive, frozen):
    """La sombra lee el archivo una vez para diez informes: tienen que ser los mismos."""
    days = [NOW, NOW + dt.timedelta(days=1), NOW + dt.timedelta(days=4)]
    sources = tonight.Sources(days, NOW, root=archive)
    for day in days:
        for formula in rooflayers.FORMULAS:
            assert (tonight.report(day, root=archive, formula=formula, sources=sources)
                    == tonight.report(day, root=archive, formula=formula))


# --- las puertas -------------------------------------------------------------------------

def _verdict(gust, inside, **more):
    return gates.evaluate(t_utc=NOW, hours_ahead=6.0, gust=gust,
                          weather_in_probability=inside, **more)


def test_con_capas_el_viento_ni_cierra_ni_descuenta_pero_se_cuenta():
    verdict = _verdict(12.0, True)
    assert verdict.safe_to_open and "43 km/h" in verdict.summary
    assert gates.probability_usable(0.6, verdict) == 0.6
    current = _verdict(12.0, False)
    assert not current.safe_to_open and gates.probability_usable(0.6, current) == 0.0


def test_el_temporal_cierra_tambien_con_capas():
    assert _verdict(gates.GUST_EXTREME - 0.1, True).safe_to_open
    extreme = _verdict(gates.GUST_EXTREME, True)
    assert not extreme.safe_to_open and extreme.blocking[0].name == "viento"


def test_la_lluvia_sigue_cerrando_igual_con_capas():
    for inside in (True, False):
        assert not _verdict(2.0, inside, precipitation=0.5).safe_to_open
        assert not _verdict(2.0, inside, precipitation_probability=60.0).safe_to_open
        assert not _verdict(2.0, inside, observed_rain=True).safe_to_open


def test_la_vigilancia_de_lluvia_no_descuenta_dos_veces_y_la_de_tormenta_si():
    def usable(inside, **more):
        verdict = gates.evaluate(t_utc=NOW, hours_ahead=12.0, gust=9.0,
                                 weather_in_probability=inside, **more)
        return gates.probability_usable(1.0, verdict)
    assert usable(True, precipitation_probability=60.0) == 1.0
    assert usable(False, precipitation_probability=60.0) == pytest.approx(0.85 ** 2)
    assert usable(True, cape=600.0) == pytest.approx(0.85)


def _hour(probability, culprit, gust=9.0):
    verdict = _verdict(gust, True)
    return tonight.HourForecast(
        t_utc=NOW, cloud_total=10.0, clear_probability=probability,
        usable_probability=gates.probability_usable(probability, verdict),
        moon_altitude=-10.0, safety=verdict, calibrated=True, culprit=culprit)


def test_limita_sigue_contando_que_hay_viento():
    assert _hour(0.3, "viento").limiting == "viento"
    assert _hour(0.3, "nubes").limiting == "nubes"       # hay viento, pero mandan las nubes
    assert _hour(0.8, "nubes").limiting == "viento"      # se puede abrir, con vigilancia
    assert _hour(0.8, "nubes", gust=26.0).limiting == "viento"


# --- lo que se publica ---------------------------------------------------------------------

def test_los_textos_de_la_vigente_no_cambian():
    assert webexport._definicion_probabilidad("techo", "vigente") == \
        webexport._definicion_probabilidad("techo")
    assert "0,85" in webexport._definicion_probabilidad("techo")


def test_con_capas_la_definicion_y_los_campos_hablan_del_techo():
    text = webexport._definicion_probabilidad("techo", "capas")
    assert "techo" in text and "0,85" not in text and "despejado" not in text.lower()
    fields = webexport._campos_hora_capas()
    assert set(webexport.CAMPOS_HORA) <= set(fields)
    assert "TODAS" in fields["p_despejado"]


def _published(monkeypatch, root, formula, nights):
    """`webexport.build` con las noches ya hechas: [(formula, modelo_nubes, aviso)]."""
    made = iter([{
        "noche": f"2026-12-{10 + i}", "formula": f, "modelo_nubes": model, "formula_aviso": warning,
        "horas": [], "recomendaciones": [],
        "cielo": {"seeing": {"origen": "ecmwf"},
                  "transparencia": {"origen": "cams", "especies": True}}}
        for i, (f, model, warning) in enumerate(nights)])
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", formula)
    monkeypatch.setattr(webexport, "_night", lambda *a, **k: next(made))
    monkeypatch.setattr(webexport, "wind_correction", lambda *a, **k: {
        "factor": 1.0, "n": 29, "applied": False, "ratio": 0.55, "bias": -1.8, "why": "pocos"})
    monkeypatch.setattr(webexport, "load_calibrator", lambda *a, **k: None)
    return webexport.build(nights=len(nights), root=root)


LAYERS = ("capas", "capas:" + FULL, None)


def test_con_vigente_no_se_publica_nada_de_capas(archive, monkeypatch):
    payload = _published(monkeypatch, archive, "vigente",
                         [("vigente", "ecmwf_ifs025", None), ("vigente", "weathernext3", None)])
    assert payload["campos_hora"] == webexport.CAMPOS_HORA
    assert payload["atribucion"] == webexport._atribucion()
    assert payload["confianza"]["formula"] == "vigente"
    assert payload["confianza"]["formula_capas"] is None
    assert payload["confianza"]["calibrado"] is False
    text = " ".join(payload["confianza"]["avisos"])
    assert "capas" not in text and "NO está calibrada" in text and "OPTIMISTA" in text.upper()


def test_con_capas_se_declara_la_nueva_y_se_cita_a_open_meteo(archive, monkeypatch):
    payload = _published(monkeypatch, archive, "capas", [LAYERS, LAYERS])
    trust, text = payload["confianza"], " ".join(payload["confianza"]["avisos"])
    assert (trust["formula"], trust["verdad_terreno"], trust["calibrado"]) == ("capas", "techo", True)
    assert trust["curva_ajustada_el"] == _fit().fitted_at
    assert trust["modelo_calibrado"] == "capas:" + FULL
    assert trust["bss_sobre_climatologia"] == pytest.approx(0.6)
    assert "100 noches" in text and "90 km/h" in text and "optimista" not in text.lower()
    first, second = payload["atribucion"]
    assert "Open-Meteo" in first["fuente"] and "CC BY 4.0" in first["cita"]
    assert second["cita"] == webexport._atribucion()[0]["cita"]
    assert "ninguna noche publicada" in second["uso"]


def test_si_una_noche_cae_a_la_vigente_se_cuentan_las_dos(archive, monkeypatch):
    payload = _published(monkeypatch, archive, "capas",
                         [LAYERS, ("vigente", "weathernext3", "falta la racha")])
    text = " ".join(payload["confianza"]["avisos"])
    assert "Noche del 2026-12-11: falta la racha." in text
    assert "optimista" in text.lower()                      # el viento de la vigente, tambien
    assert "Open-Meteo" in payload["atribucion"][0]["fuente"]
    assert payload["atribucion"][1] == webexport._atribucion()[0]


def test_si_caen_todas_se_describe_la_vigente(archive, monkeypatch):
    payload = _published(monkeypatch, archive, "capas",
                         [("vigente", "ecmwf_ifs025", "sin ajuste")])
    assert payload["atribucion"] == webexport._atribucion()
    assert payload["confianza"]["formula_capas"] is None
    assert "Noche del 2026-12-10: sin ajuste." in payload["confianza"]["avisos"]


# --- la sombra ---------------------------------------------------------------------------------

def test_la_sombra_archiva_las_dos_formulas_de_cinco_noches(archive, frozen):
    assert "10 filas" in formulashadow.run(root=archive, now=NOW)
    import duckdb
    rows = duckdb.sql(f"""
        SELECT date, lead_days, formula, formula_used, published, p_open, reason, hours_json
        FROM read_parquet('{(archive / 'formula_shadow').as_posix()}/**/*.parquet')
        ORDER BY lead_days, formula""").fetchall()
    assert [(r[1], r[2]) for r in rows] == [(d, f) for d in range(5) for f in ("capas", "vigente")]
    assert {r[2] for r in rows if r[4]} == {"vigente"}
    tonight_layers = tonight.report(NOW, root=archive, formula="capas")
    assert rows[0][5] == pytest.approx(tonight_layers.opening_probability, abs=1e-3)
    hours = json.loads(rows[0][7])
    assert len(hours) == len(tonight_layers.hours) and hours[0]["c"] == 10.0
    assert all(r[3] == r[2] for r in rows)


def test_la_sombra_guarda_la_vigente_si_capas_no_se_puede_usar(archive, frozen, monkeypatch):
    rooflayers.path_for(archive).unlink()        # y sin noches de techo no se puede ajustar
    assert "5 de capas salieron con la vigente" in formulashadow.run(root=archive, now=NOW)
    rows = formulashadow.read(archive, NOW.date(), NOW.date())
    assert {r["formula"]: r["formula_used"] for r in rows} == {
        "capas": "vigente", "vigente": "vigente"}
    entry = json.loads(formulashadow.issued(rows, NOW.date()))["0"]
    assert entry["caida"] is True and entry["capas"] == entry["vigente"]


@pytest.mark.parametrize("where", ["night_layers", "Sources", "write_canonical", "ensure"])
def test_la_sombra_no_lanza_nunca(archive, frozen, monkeypatch, where):
    from astroweather import archive as archive_module
    owner = {"night_layers": rooflayers, "ensure": rooflayers, "Sources": tonight,
             "write_canonical": archive_module}[where]
    def boom(*a, **k):
        raise RuntimeError("roto")
    monkeypatch.setattr(owner, where, boom)
    assert isinstance(formulashadow.run(root=archive, now=NOW), str)


def _archived_clouds(root, formula):
    import duckdb
    rows = duckdb.sql(f"""
        SELECT hours_json FROM read_parquet('{(root / 'formula_shadow').as_posix()}/**/*.parquet')
        WHERE formula = '{formula}'""").fetchall()
    return {h["c"] for (text,) in rows for h in json.loads(text)}


@pytest.mark.parametrize("curve", ["weathernext3", "ecmwf_ifs025", None])
def test_la_nube_de_weathernext_no_entra_en_la_sombra(archive, frozen, monkeypatch, curve):
    """Ni con su propia curva ni por el plan B: sin el modelo de la curva, la vigente coge
    la pasada mas nueva de cualquiera y sigue diciendo que la nube es de `ecmwf_ifs025`."""
    for path in archive.rglob("forecasts/**/*.parquet"):
        path.unlink()
    _retrieval(archive, NOW - dt.timedelta(hours=2))        # sin ecmwf_ifs025
    _retrieval(archive, NOW - dt.timedelta(hours=1), models=("weathernext3",), low=33.0, mid=33.0,
               high=33.0, run=NOW.replace(hour=12))
    monkeypatch.setattr(tonight, "load_calibrator", lambda: curve and RoofCalibrator(
        intercept=1.0, cloud_weight=-3.3, trained_on=500, brier=0.02, brier_climatology=0.04,
        base_rate=0.55, fitted_at="2026-12-01T00:00:00+00:00", crossing=0.30, slope_low=-7.5,
        slope_high=-0.3, months=31, nights=56, monthly_mae=0.123,
        monthly_mae_climatology=0.181, method="horario", trained_on_model=curve))
    assert tonight.report(NOW, root=archive, formula="vigente").hours[0].cloud_total == 33.0
    formulashadow.run(root=archive, now=NOW)
    assert _archived_clouds(archive, "vigente") == {None}
    assert _archived_clouds(archive, "capas") == {10.0}


def _shadow_rows(night, when, vigente, capas, used="capas"):
    common = {"date": night, "computed_utc": when, "lead_days": (night - when.date()).days}
    return [{**common, "formula": "vigente", "formula_used": "vigente", "p_open": vigente},
            {**common, "formula": "capas", "formula_used": used, "p_open": capas}]


def test_se_puntua_lo_que_decia_a_la_hora_de_decidir():
    night = dt.date(2026, 12, 10)
    at = lambda day, hour: dt.datetime(2026, 12, day, hour, tzinfo=UTC)  # noqa: E731
    rows = (_shadow_rows(night, at(10, 9), .2, .3) + _shadow_rows(night, at(10, 15), .4, .6)
            + _shadow_rows(night, at(10, 21), .9, .9)                   # ya es tarde
            + _shadow_rows(night, at(9, 15), .1, .7))
    rows += _shadow_rows(night, at(10, 16), .5, .5)[:1]                 # pasada a medias
    issued = json.loads(formulashadow.issued(rows, night))
    assert issued == {"0": {"vigente": .4, "capas": .6}, "1": {"vigente": .1, "capas": .7}}
    assert formulashadow.issued([], night) is None


def test_una_sombra_parada_no_puntua_lo_de_hace_dias_como_dicho_hoy():
    night = dt.date(2026, 12, 10)
    rows = _shadow_rows(night, dt.datetime(2026, 12, 6, 14, tzinfo=UTC), .2, .3)
    assert json.loads(formulashadow.issued(rows, night)) == {"4": {"vigente": .2, "capas": .3}}


def _scores(n, vigente=.7, capas=.9):
    nights = [dt.date(2026, 12, 1) + dt.timedelta(days=i) for i in range(n)]
    return {d: {"roof_opened": i % 4 != 0, "shadow_json": json.dumps(
        {"0": {"vigente": vigente if i % 4 else 1 - vigente,
               "capas": capas if i % 4 else 1 - capas}})} for i, d in enumerate(nights)}


def test_el_resumen_compara_las_dos_con_su_intervalo():
    scores = _scores(12)
    scores[dt.date(2026, 12, 31)] = {"roof_opened": None, "shadow_json": '{"0": {}}'}
    scores[dt.date(2026, 12, 30)] = {"roof_opened": True, "shadow_json": None}
    block = formulashadow.summary(scores)
    zero = block["por_antelacion"][0]
    assert (zero["noches"], zero["noches_abiertas"]) == (12, 9)
    assert zero["aciertos"] == {"vigente": 12, "capas": 12}
    assert zero["brier"] == {"vigente": 0.09, "capas": 0.01}
    assert zero["dif_brier"] == pytest.approx(-0.08)          # negativo: gana capas
    assert zero["dif_brier_ic95"][0] <= -0.08 <= zero["dif_brier_ic95"][1]
    assert block["por_antelacion"][4] == {"dias": 4, "noches": 0}
    few = formulashadow.summary(_scores(9))["por_antelacion"][0]
    assert few["dif_brier_ic95"] is None


def test_si_la_sombra_se_para_lo_dice_la_salud(archive, frozen, monkeypatch):
    """Con lo que archiva `run` de verdad: una fila escrita a mano a la medida del
    filtro de `health.SOURCES` no probaria que el filtro las reconoce."""
    def silent(hours):
        now = NOW + dt.timedelta(hours=hours)
        done = dict.fromkeys(scheduler.JOBS, now)       # `run` no falla nunca: siempre hecho
        return health.source_block(now, health.newest_data(archive, now), done)["calladas"].get("sombra")

    assert "ningun dato archivado" in silent(0)["motivo"]
    with monkeypatch.context() as broken:
        broken.setattr(rooflayers, "night_layers", lambda *a, **k: 1 / 0)
        assert "salieron con la vigente" in formulashadow.run(root=archive, now=NOW)
    assert silent(0)["nivel"] == "aviso"                # hay filas, y ninguna es de capas
    formulashadow.run(root=archive, now=NOW)
    assert silent(0) is None and silent(17) is None     # va cada 6 h
    assert silent(19)["motivo"].startswith("sin dato nuevo desde el 10-12-2026 14:00 UTC")


def test_la_nota_del_dia_guarda_la_sombra_y_no_la_pierde(archive, monkeypatch):
    night = NOW.date()
    monkeypatch.setattr(formulashadow, "read", lambda *a: _shadow_rows(
        night, NOW, .4, .6))
    rows = [{"date": night}]
    NS._add_shadow(rows, archive)
    assert json.loads(rows[0]["shadow_json"]) == {"0": {"vigente": .4, "capas": .6}}
    monkeypatch.setattr(formulashadow, "read", lambda *a: 1 / 0)
    broken = [{"date": night, "shadow_json": None}]
    NS._add_shadow(broken, archive)                              # no lanza
    assert broken[0]["shadow_json"] is None


def _score_row(**changes):
    from astroweather.schema import SCHEMAS
    row = dict.fromkeys(SCHEMAS["night_scores"].names)
    row.update(site_id=NERPIO.site_id, date=NOW.date(), scored_utc=NOW, origin="diario",
               roof_opened=True, roof_hours=5.0, retrieved_at=NOW)
    return {k: v for k, v in {**row, **changes}.items() if k in SCHEMAS["night_scores"].names}


def test_las_notas_viejas_sin_la_columna_se_siguen_leyendo(tmp_path):
    """Los Parquet de antes no tienen `shadow_json`: se leen, y la nota nueva la gana."""
    import pyarrow.parquet as pq
    old = write_canonical([_score_row()], dataset="night_scores", site_id=NERPIO.site_id,
                          root=tmp_path)
    pq.write_table(pq.read_table(old, partitioning=None).drop(["shadow_json"]), old)
    stored = NS.latest_scores(tmp_path)[NOW.date()]
    assert stored.get("shadow_json") is None
    text = '{"0":{"capas":0.6,"vigente":0.4}}'
    merged = NS.merge(_score_row(shadow_json=text), stored)
    assert merged["shadow_json"] == text
    assert NS.merge(_score_row(), merged)["shadow_json"] == text      # y no se pierde
    write_canonical([_score_row(shadow_json=text, scored_utc=NOW + dt.timedelta(days=1))],
                    dataset="night_scores", site_id=NERPIO.site_id, root=tmp_path)
    block = formulashadow.summary(NS.latest_scores(tmp_path))
    assert block["por_antelacion"][0]["noches"] == 1


# --- donde corre y donde se guarda ----------------------------------------------------------

def test_la_sombra_corre_despues_de_publicar_y_viaja_al_archivo():
    from astroweather.archivepush import LOOSE, MIRRORED
    from astroweather.scheduler import JOBS
    order = list(JOBS)
    assert order.index("sombra") > max(order.index(j) for j in ("prediccion", "publicar", "ahora"))
    assert JOBS["sombra"].periodo == JOBS["publicar"].periodo
    assert "formula_shadow" in MIRRORED and "roof_layers.json" in LOOSE
    workflow = (REPO / ".github/workflows/colector.yml").read_text(encoding="utf-8")
    links = workflow[workflow.index("night_publications night_scores"):]
    assert "formula_shadow" in links[:300]
    assert "roof_layers.json" in workflow
