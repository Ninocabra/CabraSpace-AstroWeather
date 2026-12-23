# -*- coding: utf-8 -*-
"""El examen que compara formulas distintas (23-12-2026).

Lo que se protege, por orden de lo que costaria equivocarse:

* el examen RECOMIENDA y no cambia nunca la formula que se publica;
* solo cuenta lo que la sombra archivo a su hora, desde que se publica la actual;
* con dos formulas iguales casi nunca recomienda, aunque se mire cada dia, y con una
  mejora de verdad acaba recomendando;
* ganar en una cosa no tapa perder en otra;
* si algun dia se publica `capas`, la vigente se examina con SU nube, no con la de capas.
"""

import datetime as dt
import json

import numpy as np
import pytest

from astroweather import curvecontest as CC
from astroweather import formulacontest as FC
from astroweather import formulashadow, health, rooflayers
from astroweather import nightscore as NS
from astroweather import nighttruth as NT
from astroweather.archive import write_canonical
from astroweather.rooflayers import MODELS, HourInputs, LayersFit, Pairs

UTC = dt.timezone.utc
FIRST = dt.date(2026, 12, 24)
TINY = 1e-6


# --- la regla ------------------------------------------------------------------------

def _wins(h0, h1=None, v0=None, v1=None):
    """(gana, aguanta) con un poco de ruido para que haya error estandar."""
    n = len(h0)
    zero = np.zeros(n)
    series = [np.asarray(x if x is not None else zero, float) for x in (h0, h1, v0, v1)]
    return FC.verdicts({0: series[0], 1: series[1]}, {0: series[2], 1: series[3]})


def _around(mean, sd, n):
    """n valores de media y desviacion exactas en cada pareja: alternan arriba y abajo."""
    return mean + sd * np.where(np.arange(n) % 2, 1.0, -1.0)


def test_una_mejora_clara_se_recomienda_y_no_antes_del_minimo_de_noches():
    wins, _ = _wins(_around(-0.05, 0.02, 100))
    assert not wins[:FC.MIN_NIGHTS - 1].any() and wins[FC.MIN_NIGHTS - 1:].all()
    assert not _wins(_around(+0.05, 0.02, 100))[0].any()            # al reves, nunca


def test_la_vispera_sola_tambien_basta():
    assert _wins(np.zeros(100), _around(-0.05, 0.02, 100))[0][-1]


def test_segura_pero_pequena_no_compensa():
    assert not _wins(_around(-0.8 * FC.MARGIN, TINY, 150))[0].any()
    assert _wins(_around(-1.2 * FC.MARGIN, TINY, 150))[0][-1]


def test_grande_pero_ruidosa_todavia_no():
    n = 100
    error = lambda z: 0.05 / z * np.sqrt(n - 1)         # noqa: E731  desviacion para `z` errores
    assert not _wins(_around(-0.05, error(FC.Z - 0.1), n))[0][n - 1]
    assert _wins(_around(-0.05, error(FC.Z + 0.1), n))[0][n - 1]


@pytest.mark.parametrize("spoiled", ["h1", "v0", "v1"])
def test_ganar_en_una_cosa_no_tapa_perder_en_otra(spoiled):
    better = _around(-0.05, 0.02, 100)
    assert _wins(better)[0][-1]
    assert not _wins(better, **{spoiled: _around(+0.03, 0.02, 100)})[0].any()
    # Peor, pero menos que el margen o dentro de un error estandar: no veta.
    assert _wins(better, **{spoiled: _around(+0.8 * FC.MARGIN, 0.001, 100)})[0][-1]
    assert _wins(better, **{spoiled: _around(+0.03, 0.4, 100)})[0][-1]


@pytest.mark.parametrize("short", ["h1", "v0", "v1"])
def test_hacen_falta_las_noches_de_las_cuatro_medidas(short):
    better, few = _around(-0.05, 0.02, 60), np.zeros(60)
    few[:20] = np.nan                                               # se queda en 40 noches
    assert not _wins(better, **{short: few})[0].any()
    assert _wins(np.r_[better, better], **{short: np.r_[few, np.zeros(60)]})[0][-1]


def test_solo_cuentan_las_ultimas_noches_de_la_ventana():
    old, new = _around(-0.05, 0.02, 400), _around(+0.05, 0.02, FC.WINDOW)
    mean, error, n = FC.running(np.r_[old, new])
    assert n[-1] == FC.WINDOW and mean[-1] == pytest.approx(0.05)
    assert error[-1] == pytest.approx(0.02 / np.sqrt(FC.WINDOW - 1))
    assert mean[FC.WINDOW] == pytest.approx(-0.05, abs=1e-3)


@pytest.mark.parametrize("name,value,wins", [("WINDOW", 60, True), ("MIN_NIGHTS", 200, False),
                                             ("Z", 40.0, False), ("MARGIN", 0.06, False)])
def test_cada_constante_manda_de_verdad(monkeypatch, name, value, wins):
    """La simulacion las cambia para elegirlas: `WINDOW` estuvo un rato sin efecto (era el
    valor por defecto de un argumento) y todas las ventanas daban lo mismo."""
    x = np.r_[_around(+0.06, 0.02, 60), _around(-0.05, 0.02, 60)]     # empezo perdiendo
    if name != "WINDOW":
        x = _around(-0.05, 0.02, 120)
    assert _wins(x)[0][-1] != wins
    monkeypatch.setattr(FC, name, value)
    assert _wins(x)[0][-1] == wins


def test_recomendado_se_mantiene_hasta_que_deja_de_ganar():
    on = [False, True, False, False]
    assert FC.recommended_since(on, [True] * 4) == 1                # no parpadea
    assert FC.recommended_since(on, [True, True, True, False]) is None
    assert FC.recommended_since([0, 1, 0, 1, 0], [1, 1, 0, 1, 1]) == 3
    # Aguanta con menos seguridad de la que hizo falta para encenderse, pero ganando.
    noisy = np.r_[_around(-0.05, 0.02, 60), _around(-0.05, 0.6, 60)]
    wins, holds = _wins(noisy)
    assert wins[59] and not wins[-1] and holds[-1]
    gone = np.r_[_around(-0.05, 0.02, 60), _around(+0.05, 0.02, 60)]
    assert not _wins(gone)[1][-1]
    # Sigue ganando el mismo dia, pero empieza a estropear la vispera: se apaga.
    spoils = np.r_[np.zeros(60), _around(+0.1, 0.02, 60)]
    wins, holds = _wins(_around(-0.05, 0.02, 120), spoils)
    assert wins[59] and holds[59] and not holds[-1]


def _years(effect, z=None, years=400, monkeypatch=None):
    """% de anios en que se recomienda, con noches como las medidas (desviacion 0,15 por
    hora, 0,17 a 0,25 el veredicto) y una mejora media `effect` hora a hora."""
    if z is not None:
        monkeypatch.setattr(FC, "Z", z)
    rng = np.random.default_rng(3)
    shape = (years, 365)
    wins, _ = FC.verdicts({0: rng.normal(-effect, .15, shape), 1: rng.normal(-effect / 3, .17, shape)},
                          {0: rng.normal(-effect / 2, .17, shape), 1: rng.normal(0, .25, shape)})
    return 100 * wins.any(axis=-1).mean()


def test_mirar_cada_dia_no_inventa_mejoras_pero_ve_la_que_hay(monkeypatch):
    assert _years(0.0) < 3
    assert _years(0.05) > 90
    # Con los 2 errores estandar de siempre, mirar cada dia daria muchas falsas.
    assert _years(0.0, 1.96, monkeypatch=monkeypatch) > 12


# --- lo que cuenta como prueba ----------------------------------------------------------

def _entry(vigente, capas, h_vigente=None, h_capas=None, **more):
    out = {"vigente": vigente, "capas": capas, **more}
    if h_vigente is not None:
        out["horas"] = {"n": 10, "vigente": h_vigente, "capas": h_capas}
    return out


def _night(i, better="capas", published="vigente", closed=False):
    """Una noche en que `better` acierta mas: hora a hora 0,05 y 0,15 de Brier."""
    p = 0.1 if closed else 0.9
    doubt = 0.4 if closed else 0.6
    ps = {"vigente": doubt, "capas": doubt, better: p}
    hours = {"h_vigente": 0.15, "h_capas": 0.15, f"h_{better}": 0.05 + 0.02 * (i % 2)}
    entry = _entry(ps["vigente"], ps["capas"], **hours, publicada=published)
    return {"roof_opened": not closed, "shadow_json": json.dumps({str(d): entry for d in range(5)})}


def _scores(n, first=FIRST, **how):
    return {first + dt.timedelta(days=i): _night(i, closed=i % 4 == 0, **how) for i in range(n)}


def test_sin_sombra_archivada_no_hay_prueba_ninguna():
    """Las noches puntuadas de antes de la sombra no cuentan, y no se reconstruyen."""
    before = {dt.date(2026, 11, 1) + dt.timedelta(days=i):
              {"roof_opened": True, "d0_p_open": 0.2, "shadow_json": None} for i in range(50)}
    exam = FC.examine(before, "vigente", "capas")
    assert exam["decision"] == "faltan_noches" and exam["noches"] == 0
    assert exam["faltan"] == FC.MIN_NIGHTS and exam["desde"] is None
    assert "ninguna noche" in exam["frase"] and str(FC.MIN_NIGHTS) in exam["frase"]
    # Tampoco una noche sin verdad del techo, ni una de la que solo hablo una formula.
    odd = {FIRST: {**_night(0), "roof_opened": None},
           FIRST + dt.timedelta(days=1): {"roof_opened": True, "shadow_json": '{"0":{"vigente":0.5}}'}}
    assert FC.evidence(odd, "vigente", "capas") == []


def test_faltan_noches_seguir_y_cambiar():
    few = FC.examine(_scores(20), "vigente", "capas")
    assert (few["decision"], few["noches"], few["faltan"]) == ("faltan_noches", 20, FC.MIN_NIGHTS - 20)
    assert f"20 noches de {FC.MIN_NIGHTS}, faltan {FC.MIN_NIGHTS - 20}" in few["frase"]
    assert "recomiendo" not in few["frase"]

    exam = FC.examine(_scores(60), "vigente", "capas")
    assert exam["decision"] == "cambiar" and exam["faltan"] == 0
    assert exam["recomendado_desde"] == str(FIRST + dt.timedelta(days=FC.MIN_NIGHTS - 1))
    same_day = exam["por_antelacion"][0]
    assert same_day["aciertos"] == {"vigente": 60, "capas": 60} and same_day["noches"] == 60
    assert same_day["dif_hora"] == pytest.approx(-0.09)
    assert same_day["dif_hora_intervalo"][1] < 0
    assert "60 noches" in exam["frase"] and "60 % menos" in exam["frase"]
    assert "desde la noche del 06-02-2027" in exam["frase"]
    assert "recomiendo cambiar a la de capas" in exam["frase"] and "Lo decides tú" in exam["frase"]

    worse = FC.examine(_scores(60, better="vigente"), "vigente", "capas")
    assert worse["decision"] == "seguir" and worse["recomendado_desde"] is None
    assert "no va mejor: seguimos con la publicada" in worse["frase"]


def test_los_aciertos_de_la_frase_son_los_de_cada_una():
    scores = _scores(50)
    for night in list(scores)[1:4]:                 # abiertas en las que la publicada dijo que no
        entry = _entry(0.3, 0.9, 0.3, 0.05, publicada="vigente")
        scores[night]["shadow_json"] = json.dumps({"0": entry, "1": _entry(0.9, 0.9, 0.1, 0.1)})
    exam = FC.examine(scores, "vigente", "capas")
    assert exam["por_antelacion"][0]["aciertos"] == {"vigente": 47, "capas": 50}
    assert "el mismo día la de capas ha acertado 50 de 50 y la publicada (la de la nube total), 47" \
        in exam["frase"]
    assert "la víspera, 50 y 50 de 50" in exam["frase"]


def test_se_cita_la_antelacion_que_decide_y_no_la_mas_ruidosa(tmp_path):
    """El mismo dia gana por mas (0,05) pero con tanto ruido que no prueba nada; la vispera
    gana por 0,04, segura, y es la que hace recomendar."""
    scores = _scores(50)
    for i, night in enumerate(scores):
        scores[night]["shadow_json"] = json.dumps({
            "0": _entry(.9, .9, .2, .29 if i % 2 else .01), "1": _entry(.9, .9, .2, .23 if i % 2 else .09)})
        scores[night]["roof_opened"] = True
    exam = FC.examine(scores, "vigente", "capas")
    same_day, eve = exam["por_antelacion"]
    assert same_day["dif_hora"] == pytest.approx(-.05) and eve["dif_hora"] == pytest.approx(-.04)
    assert same_day["dif_hora_intervalo"][1] > 0 > eve["dif_hora_intervalo"][1]
    assert exam["decision"] == "cambiar"
    assert "Hora a hora, la víspera, la de capas se equivoca un 20 % menos" in exam["frase"]
    assert FC._record(exam, NOW)["d_brier"] == eve["dif_hora"]
    # Segura pero por debajo del margen no decide: entonces se cita la otra.
    eve["dif_hora"], eve["errores_estandar"] = -.005, -9.0
    assert FC.leading([same_day, eve]) is same_day


def test_una_nota_sin_apuntar_cual_se_publicaba_es_de_la_vigente():
    old = {FIRST: {"roof_opened": True, "shadow_json": json.dumps({"0": _entry(.7, .8, .1, .1)})}}
    assert len(FC.evidence(old, "vigente", "capas")) == 1
    assert FC.evidence(old, "capas", "vigente") == []


def test_la_cuenta_empieza_cuando_se_publica_la_de_ahora():
    """Las noches que sirvieron para elegir la formula no votan otra vez."""
    before = _scores(50, published="vigente")
    after = _scores(10, first=FIRST + dt.timedelta(days=50), better="vigente", published="capas")
    exam = FC.examine({**before, **after}, "capas", "vigente")
    assert exam["noches"] == 10 and exam["desde"] == str(FIRST + dt.timedelta(days=50))
    # Ida y vuelta: las noches de la primera vez que se publico tampoco vuelven a contar.
    back = _scores(7, first=FIRST + dt.timedelta(days=60))
    assert FC.examine({**before, **after, **back}, "vigente", "capas")["noches"] == 7
    # A 2 o mas dias no se examina: que ahi aun saliera la de antes no borra la noche.
    mixed = _scores(3)
    last = FIRST + dt.timedelta(days=2)
    entries = json.loads(mixed[last]["shadow_json"])
    entries["3"]["publicada"] = "capas"
    mixed[last]["shadow_json"] = json.dumps(entries)
    assert FC.examine(mixed, "vigente", "capas")["noches"] == 3


def test_la_vuelta_atras_es_el_mismo_examen():
    exam = FC.examine(_scores(60, better="vigente", published="capas"), "capas", "vigente")
    assert exam["decision"] == "cambiar"
    assert "recomiendo volver a la de la nube total" in exam["frase"]


# --- registrar sin cambiar nada -----------------------------------------------------------

def _store_scores(root, scores):
    write_canonical([{"site_id": "nerpio", "date": n, "origin": "diario",
                      "scored_utc": dt.datetime.combine(n + dt.timedelta(days=1), dt.time(10), UTC),
                      "roof_hours": 9.0 if r["roof_opened"] else 0.0, **r}
                     for n, r in scores.items()], dataset="night_scores", site_id="nerpio", root=root)


def _files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_recomienda_y_no_toca_nada_mas_que_el_registro(tmp_path):
    _store_scores(tmp_path, _scores(60))
    (tmp_path / "roof_calibration.json").write_text("{}", encoding="utf-8")
    (tmp_path / "roof_layers.json").write_text("{}", encoding="utf-8")
    before, now = _files(tmp_path), dt.datetime(2027, 3, 1, 10, tzinfo=UTC)
    exams = FC.run(tmp_path, now=now, write=False)
    assert _files(tmp_path) == before                               # en seco, ni el registro
    assert FC.run(tmp_path, now=now) == exams and exams[0]["decision"] == "cambiar"
    after = _files(tmp_path)
    assert {k: v for k, v in after.items() if not k.startswith("curve_decisions/")} == before
    assert rooflayers.published_formula() == rooflayers.PUBLISHED_FORMULA == "vigente"
    row, = CC.decisions(tmp_path, FC.CURVE)
    assert (row["decision"], row["champion_fitted_at"], row["challenger_fitted_at"]) == \
        ("cambiar", "vigente", "capas")
    assert row["reason"] == exams[0]["frase"] and row["n_nights"] == 60
    assert row["d_brier"] == pytest.approx(-0.09) and row["d_brier_hi"] < 0
    detail = json.loads(row["challenger_json"])
    assert detail["z"] == FC.Z and detail["por_antelacion"][1]["noches"] == 60
    # Y no se mezcla con el registro de la curva del techo.
    assert CC.last_decision(tmp_path, "techo") is None


def test_con_capas_publicada_la_aspirante_es_la_vigente(tmp_path, monkeypatch):
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", "capas")
    _store_scores(tmp_path, _scores(60, better="vigente", published="capas"))
    exam, = FC.run(tmp_path, now=dt.datetime(2027, 3, 1, 10, tzinfo=UTC), write=False)
    assert (exam["publicada"], exam["aspirante"], exam["decision"]) == ("capas", "vigente", "cambiar")


def test_el_registro_y_el_interruptor_hablan_de_las_mismas_formulas():
    assert set(FC.CANDIDATES) == set(FC.SPOKEN) == set(rooflayers.FORMULAS)
    curves = [c.curve for c in FC.CANDIDATES.values()] + [FC.CURVE]
    assert len(set(curves)) == len(curves)
    for name, candidate in FC.CANDIDATES.items():
        assert candidate.name == name and 0 < candidate.margin < 0.05
        for needed in ("load", "exam_nights", "fit", "probability"):
            assert callable(getattr(candidate, needed))


# --- la nota hora a hora de la sombra --------------------------------------------------------

NIGHT = dt.date(2026, 12, 10)


def _hours(first, probabilities):
    start = dt.datetime.combine(NIGHT, dt.time(first), UTC)
    return json.dumps([{"t": (start + dt.timedelta(hours=i)).isoformat(), "c": 90.0, "p": p, "pu": p,
                        "s": True, "l": None} for i, p in enumerate(probabilities)])


def _rows(vigente, capas, published="vigente", used="capas", when=14):
    common = {"date": NIGHT, "computed_utc": dt.datetime(2026, 12, 10, when, tzinfo=UTC), "lead_days": 0,
              "cloud_model": "ecmwf_ifs025"}
    return [{**common, "formula": "vigente", "formula_used": "vigente", "p_open": .4,
             "published": published == "vigente", "hours_json": vigente},
            {**common, "formula": "capas", "formula_used": used, "p_open": .6,
             "published": published == "capas", "hours_json": capas}]


def test_la_nota_hora_a_hora_usa_las_mismas_horas_para_las_dos():
    roof = {dt.datetime(2026, 12, 10, h, tzinfo=UTC): f
            for h, f in ((19, 1.0), (20, 1.0), (21, 0.4), (22, 0.0), (23, 1.0))}
    rows = _rows(_hours(20, [.8, .3, .5]), _hours(19, [.0, 1.0, .1]))
    entry = json.loads(formulashadow.issued(rows, NIGHT, roof))["0"]
    # Las 20 y las 21 (abierto, y cerrado con 0,4 de las lecturas): las 19 solo las tiene
    # capas, las 22 solo la vigente y las 23 ninguna.
    assert entry["horas"] == {"n": 2, "vigente": pytest.approx((.2 ** 2 + .3 ** 2) / 2),
                              "capas": pytest.approx(.1 ** 2 / 2)}
    assert entry["publicada"] == "vigente" and entry["vigente"] == .4
    assert "horas" not in json.loads(formulashadow.issued(rows, NIGHT, {}))["0"]
    assert "horas" not in json.loads(formulashadow.issued(
        rows, NIGHT, {dt.datetime(2026, 12, 11, 5, tzinfo=UTC): 1.0}))["0"]


def test_las_horas_del_techo_son_las_de_noche_astronomica():
    frame = NT.night_frames([NIGHT])[NIGHT]
    dusk = frame["dusk"].replace(minute=0, second=0, microsecond=0)
    deep = dt.datetime(2026, 12, 11, 0, tzinfo=UTC)
    samples = [(deep + dt.timedelta(minutes=5), 0, 4), (deep + dt.timedelta(minutes=20), 2, 4),
               (dt.datetime(2026, 12, 10, 12, tzinfo=UTC), 4, 4),          # de dia
               (deep + dt.timedelta(days=1), 4, 4),                        # otra noche
               (dusk - dt.timedelta(hours=1), 4, 4)]
    assert formulashadow.roof_by_hour(samples, NIGHT) == {deep: 0.5}


def test_la_nota_diaria_puntua_la_sombra_con_las_lecturas_del_techo(tmp_path):
    """De punta a punta: la sombra archivada y las lecturas del techo, por `run_daily`."""
    root = tmp_path / "data"
    root.mkdir()
    nowhere = tmp_path / "nada"
    nowhere.mkdir()
    t = dt.datetime(2026, 12, 10, 12, tzinfo=UTC)
    write_canonical([{"site_id": "nerpio", "model": "ecmwf_ifs025", "run_utc": t, "valid_utc": t,
                      "cloud_total": 10.0, "retrieved_at": t}], dataset="forecasts",
                    site_id="nerpio", root=root)
    write_canonical([{"site_id": "nerpio", "t_utc": t + dt.timedelta(hours=8, minutes=20 * i),
                      "instrument_id": "astrocamp_roofs", "instrument_type": "RoofStatus",
                      "roof_open": True, "quality_flags": "open=2/4", "retrieved_at": t}
                     for i in range(24)], dataset="measurements", site_id="nerpio", root=root)
    write_canonical([{**r, "site_id": "nerpio", "retrieved_at": r["computed_utc"]}
                     for r in _rows(_hours(20, [.5] * 4), _hours(20, [.9] * 4))],
                    dataset="formula_shadow", site_id="nerpio", root=root)
    NS.run_daily(root, now=dt.datetime(2026, 12, 11, 10, 30, tzinfo=UTC), data_repo=nowhere,
                 archive_repo=nowhere)
    row = NS.latest_scores(root)[NIGHT]
    assert row["roof_opened"] is True
    assert json.loads(row["shadow_json"])["0"]["horas"] == {"n": 4, "vigente": .25, "capas": .01}
    assert FC.examine({NIGHT: row}, "vigente", "capas")["por_antelacion"][0]["noches_con_horas"] == 1


def test_rehacer_las_notas_no_borra_lo_que_llevaba_la_sombra(tmp_path, monkeypatch):
    """La fila del relleno es la mas nueva de su noche y pasa a ser la que vale."""
    from astroweather import queries
    monkeypatch.setattr(queries, "connect", lambda root: None)
    monkeypatch.setattr(NT, "published_history", lambda repo: [])
    monkeypatch.setattr(NT, "roof_samples", lambda con, since: [
        (dt.datetime(2026, 12, 10, 21, 10, tzinfo=UTC), 2, 4)])
    monkeypatch.setattr(NS, "table_snapshots", lambda *a: [])
    monkeypatch.setattr(NS, "score", lambda nights, **k: [{"date": n} for n in nights])
    monkeypatch.setattr(formulashadow, "read", lambda *a: _rows(_hours(20, [.5] * 4), _hours(20, [.9] * 4)))
    rows = NS.backfill(tmp_path, archive=tmp_path, data_repo=tmp_path, first=NIGHT, last=NIGHT,
                       now=NOW, write=False)["rows"]
    assert json.loads(rows[0]["shadow_json"])["0"]["horas"] == {"n": 1, "vigente": .25, "capas": .01}


# --- la vigente, con SU nube, aunque se publique otra ------------------------------------------

def _publish(root, night, cloud, model):
    hours = [dt.datetime.combine(night, dt.time(17), UTC) + dt.timedelta(hours=k) for k in range(15)]
    NS.record_publication({
        "generado_utc": dt.datetime.combine(night, dt.time(14), UTC).isoformat(),
        "confianza": {"curva_ajustada_el": "x", "verdad_terreno": "techo"},
        "noches": [{"noche": night.isoformat(), "probabilidad_de_abrir": .5,
                    "veredicto_abrir": {"abierto": True, "ventana": {
                        "desde": hours[5].isoformat(), "hasta": hours[7].isoformat()}},
                    "horas_utilizables_esperadas": 8.0, "modelo_nubes": model, "verdad_terreno": "techo",
                    "horas": [{"t_utc": h.isoformat(), "nubes_previstas": cloud, "p_despejado": .5,
                               "p_utilizable": .5, "seguro_para_abrir": True, "limita": None}
                              for h in hours]}]}, root=root)
    return hours


def _curve(intercept, slope, name):
    from astroweather.roofcalibration import RoofCalibrator
    return RoofCalibrator(intercept=intercept, cloud_weight=slope, trained_on=300, brier=0.02,
                          brier_climatology=0.03, base_rate=0.6, fitted_at=name, crossing=0.5,
                          slope_low=slope, slope_high=slope, months=31, nights=40, monthly_mae=0.1,
                          monthly_mae_climatology=0.18, method="sintetica")


@pytest.mark.parametrize("shadow", ["entera", "sin la de las ultimas noches"])
def test_con_capas_publicada_la_vigente_se_examina_con_su_nube(tmp_path, monkeypatch, shadow):
    """`night_publications` lleva entonces la nube de capas (aqui, siempre 0 %): con ella las
    dos curvas dirian lo mismo todas las noches y el examen seria ciego. La de la vigente
    (90 % las cerradas, 10 % las abiertas) esta en `formula_shadow`."""
    nights = [NIGHT - dt.timedelta(days=15 - i) for i in range(16)]
    closed = {nights[i] for i in (3, 7, 11, 14)}
    lost = set(nights[-3:]) if shadow != "entera" else set()
    for night in nights:
        cloud = 90.0 if night in closed else 10.0
        late = night >= nights[6]                       # las diez ultimas, publicada la de capas
        hours = _publish(tmp_path, night, 0.0 if late else cloud,
                         "capas:ecmwf_ifs" if late else "ecmwf_ifs025")
        if late and night not in lost:
            said = json.dumps([{"t": h.isoformat(), "c": cloud, "p": .5, "pu": .5, "s": True, "l": None}
                               for h in hours])
            write_canonical([{**r, "site_id": "nerpio", "date": night, "retrieved_at": r["computed_utc"],
                              "computed_utc": dt.datetime.combine(night, dt.time(14), UTC)}
                             for r in _rows(said, _hours(20, [.5] * 4), published="capas")],
                            dataset="formula_shadow", site_id="nerpio", root=tmp_path)
    write_canonical([{"site_id": "nerpio", "date": n, "origin": "relleno", "roof_opened": n not in closed,
                      "scored_utc": dt.datetime.combine(NIGHT, dt.time(23), UTC),
                      "roof_hours": 0.0 if n in closed else 10.0} for n in nights],
                    dataset="night_scores", site_id="nerpio", root=tmp_path)
    _curve(0.4, 0.0, "plana").save(tmp_path / "roof_calibration.json")
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", "capas")
    record = CC.roof_duel(tmp_path, now=dt.datetime(2026, 12, 11, 10, 30, tzinfo=UTC),
                          data_repo=tmp_path, challenger=_curve(2.5, -5.0, "buena"), write=False)
    examined = [dt.date.fromisoformat(n) for n in json.loads(record["nights"])]
    assert not set(examined) & lost and len(examined) == min(CC.K_NIGHTS, 16 - len(lost))
    # La buena acierta las cerradas porque ve SU nube: Brier casi cero, y entra.
    assert record["decision"] == "sustituye" and record["challenger_brier"] < 0.05


def test_la_vigente_se_ajusta_sin_las_noches_ni_el_mes_del_examen(monkeypatch):
    from types import SimpleNamespace

    from astroweather import roofcalibration as RC
    monkeypatch.setattr(RC, "fit", lambda months, pairs: (months, pairs))
    first = dt.date(2026, 12, 2)
    at = lambda *day: dt.datetime(2026, 12, *day, tzinfo=UTC)               # noqa: E731
    # Las 02 UTC del dia 2 son de la noche del 1; las 22 del 2, ya del examen.
    pairs = [(at(1, 22), 10.0, 1.0), (at(2, 2), 20.0, 1.0), (at(2, 22), 30.0, 0.0)]
    months = [SimpleNamespace(year=y, month=m) for y, m in ((2025, 12), (2026, 11), (2026, 12))]
    curve = CC.RoofCurve(pairs=pairs, months=months)
    kept_months, kept_pairs = curve.fit(first)
    assert kept_pairs == pairs[:2] and kept_months == months[:2]
    assert curve.fit(None) == (months, pairs)                       # sin examen, con todo


# --- el reajuste de la de capas -----------------------------------------------------------------

def _pairs(nights=50, last=NIGHT):
    """Techo cerrado con mucha nube baja; las cinco variables bastan para saberlo."""
    rng = np.random.default_rng(0)
    out = ([], [], [], [], [])
    for i in range(nights):
        night = last - dt.timedelta(days=nights - 1 - i)
        low, gust, rain = rng.uniform(0, 100), rng.uniform(0, 12), rng.uniform(0, 60)
        for h in range(5):
            t = dt.datetime.combine(night, dt.time(19 + h), UTC)
            z = 4 - 7 * low / 100 - 0.8 * gust / 10 - rain / 100
            for lead in (0, 1):
                noisy = float(np.clip(low + rng.normal(0, 3 + 3 * lead), 0, 100))
                clouds = {m: (noisy, float(np.clip(noisy + rng.normal(0, 9), 0, 100)),
                              float(rng.uniform(0, 100)), noisy) for m in MODELS}
                for column, value in zip(out, (t, night.toordinal(), lead,
                                               float(rng.random() < 1 / (1 + np.exp(-z))),
                                               HourInputs(clouds, rain, gust))):
                    column.append(value)
    return Pairs(out[0], np.array(out[1]), np.array(out[2]), np.array(out[3]), out[4])


@pytest.fixture
def layers(tmp_path, monkeypatch):
    """Un archivo con notas y los pares de la formula de capas; devuelve (raiz, pares)."""
    pairs = _pairs()
    monkeypatch.setattr(rooflayers, "training_pairs", lambda root: pairs)
    nights = sorted(set(pairs.nights))
    opened = {n: float(pairs.open_fraction[pairs.nights == n].mean()) >= 0.5 for n in nights}
    _store_scores(tmp_path, {dt.date.fromordinal(n): {"roof_opened": opened[n]} for n in nights})
    return tmp_path, pairs


NOW = dt.datetime(2026, 12, 11, 10, 30, tzinfo=UTC)


def _flat():
    return LayersFit({k: [-1.0] + [-0.01] * 5 for k in rooflayers.SUBSETS}, "plano", "2026-09-01",
                     "2026-11-01", 40, 200)


def test_la_de_capas_se_reajusta_con_la_regla_de_la_vigente(layers):
    root, pairs = layers
    path = rooflayers.path_for(root)
    _flat().save(path)
    record = FC.refit_others(root, now=NOW)["capas"]
    assert record["decision"] == "sustituye" and record["n_nights"] == CC.K_NIGHTS
    first = dt.date.fromisoformat(json.loads(record["nights"])[0])
    entered = LayersFit.load(path)
    assert entered.fitted_at == record["challenger_fitted_at"] != "plano"
    assert dt.date.fromisoformat(entered.last_night) < first        # no vio las del examen
    row, = CC.decisions(root, "techo_capas")
    assert row["margin"] == pytest.approx(FC.LAYERS_REFIT_MARGIN)
    # Al dia siguiente la misma no se gana a si misma: se queda, y el fichero no se toca.
    before = path.read_bytes()
    _flat().save(path)
    assert FC.refit_others(root, now=NOW, write=False)["capas"]["decision"] == "sustituye"
    assert LayersFit.load(path).fitted_at == "plano" and len(CC.decisions(root, "techo_capas")) == 1
    path.write_bytes(before)
    assert FC.refit_others(root, now=NOW)["capas"]["decision"] == "se_queda"
    assert path.read_bytes() == before


def test_un_ajuste_imposible_deja_el_que_hay(layers, monkeypatch):
    root, pairs = layers
    path = rooflayers.path_for(root)
    _flat().save(path)
    before = path.read_bytes()

    def broken(*a, **k):
        raise ValueError(r"C:\ruta\secreta")

    monkeypatch.setattr(rooflayers, "fit", broken)
    record = FC.refit_others(root, now=NOW)["capas"]
    assert record["decision"] == "se_queda" and "secreta" not in record["reason"]
    assert path.read_bytes() == before


def test_si_una_formula_revienta_las_demas_se_examinan_y_el_trabajo_falla(layers, monkeypatch):
    root, _ = layers

    class Broken(FC.Layers):
        name, curve = "rota", "techo_rota"

        def load(self):
            raise OSError("disco")

    monkeypatch.setattr(FC, "CANDIDATES", {"rota": Broken, **FC.CANDIDATES})
    with pytest.raises(RuntimeError, match=r"rota \(OSError\)"):
        FC.refit_others(root, now=NOW)
    assert CC.last_decision(root, "techo_capas") is not None


# --- la salud ----------------------------------------------------------------------------------

def _decision(when, decision="faltan_noches", rival="capas", published="vigente", d=-0.05, **more):
    exam = {"decision": decision, "publicada": published, "aspirante": rival, "noches": 20}
    return {"curve": FC.CURVE, "date": when.date(), "decided_utc": when, "decision": decision,
            "reason": f"frase de {rival}", "champion_fitted_at": published,
            "challenger_fitted_at": rival, "d_brier": d, "challenger_json": json.dumps(exam), **more}


def _refit(when):
    return {"curve": "techo_capas", "date": when.date(), "decided_utc": when, "decision": "se_queda",
            "reason": "no gana"}


def test_la_salud_avisa_cuando_recomienda_y_cuando_el_examen_se_para():
    at = NOW
    day = dt.timedelta(days=1)
    calm = FC.health_block([_refit(at), _decision(at)], at)
    assert (calm["nivel"], calm["motivo"], calm["noches"]) == ("ok", "frase de capas", 20)
    assert calm["reajustes"]["capas"]["decision"] == "se_queda"
    assert FC.health_block([_refit(at), _decision(at, "seguir")], at)["nivel"] == "ok"
    assert FC.health_block([_refit(at), _decision(at, "cambiar")], at)["nivel"] == "aviso"
    # Manda la ultima, no la peor.
    assert FC.health_block([_refit(at), _decision(at - day, "cambiar"), _decision(at)], at)["nivel"] == "ok"
    old = FC.health_block([_refit(at), _decision(at - 3 * day)], at)
    assert old["nivel"] == "aviso" and "es del 08-12-2026" in old["motivo"]
    stuck = FC.health_block([_refit(at - 4 * day), _decision(at)], at)
    assert stuck["nivel"] == "aviso" and "la de capas no se examina desde el 07-12-2026" in stuck["motivo"]
    assert FC.health_block([_decision(at)], at)["nivel"] == "aviso"     # nunca se ha reajustado
    assert FC.health_block([], at)["nivel"] == "aviso"


def test_la_salud_habla_de_la_formula_que_se_publica_ahora(monkeypatch):
    """Una recomendacion de cuando se publicaba la otra ya esta cumplida: no cuenta."""
    past = [_refit(NOW), _decision(NOW, "cambiar")]
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", "capas")
    block = FC.health_block(past, NOW)
    assert block["publicada"] == "capas" and "Todavía no hay ningún examen" in block["motivo"]
    # Tampoco al volver: lo que se dijo la primera vez que se publicaba esta es de entonces.
    past.append(_decision(NOW, "cambiar", rival="vigente", published="capas"))
    assert FC.health_block(past, NOW)["decision"] == "cambiar"
    monkeypatch.setattr(rooflayers, "PUBLISHED_FORMULA", "vigente")
    assert "Todavía no hay ningún examen" in FC.health_block(past, NOW)["motivo"]


def test_el_aviso_llega_al_marcador_y_al_nivel_general(tmp_path, monkeypatch):
    good = {"nivel": "ok", "motivo": ""}
    monkeypatch.setattr(health, "score_block", lambda *a: good)
    monkeypatch.setattr(health, "sensor_block", lambda *a: good)
    monkeypatch.setattr(health, "allsky_cut_block", lambda *a: good)
    monkeypatch.setattr(health, "decision_block", lambda *a: good)
    # De `mejora/9-mantenimiento`: mientras no se junte con esta rama, no existen.
    monkeypatch.setattr(health, "source_block", lambda *a, **k: good, raising=False)
    monkeypatch.setattr(health, "credential_block", lambda *a, **k: good, raising=False)
    now = dt.datetime.combine(FIRST + dt.timedelta(days=60), dt.time(10, 30), UTC)
    _store_scores(tmp_path, _scores(60))
    refit = {**_refit(now), "site_id": "nerpio"}
    CC.log_decision(refit, tmp_path)
    FC.run(tmp_path, now=now)
    block = health.compute(tmp_path, now)
    assert block["nivel"] == "aviso"
    exam = health.marcador(block, tmp_path, now)["salud"]["formulas"]["examen"]
    assert "recomiendo cambiar a la de capas" in exam["motivo"]
    assert exam["por_antelacion"][0]["aciertos"] == {"vigente": 60, "capas": 60}
    # Media hora mas tarde nada ha cambiado: no hay otro commit de `marcador.json`.
    later = health.compute(tmp_path, now + dt.timedelta(minutes=30))
    assert health.significant(later["formulas"]["examen"]) == health.significant(exam)
    # Y sin recomendacion el nivel general no se mueve.
    calm = tmp_path / "calma"
    calm.mkdir()
    _store_scores(calm, _scores(60, better="vigente"))
    CC.log_decision(refit, calm)
    FC.run(calm, now=now)
    assert health.compute(calm, now)["nivel"] == "ok"


# --- los trabajos -------------------------------------------------------------------------------

def test_los_dos_examenes_van_detras_de_la_nota_y_antes_de_la_salud(monkeypatch, capsys):
    from astroweather import scheduler
    order = list(scheduler.JOBS)
    assert order.index("nota") < order.index("techo_curva") < order.index("formulas_ajuste") \
        < order.index("formula_examen") < order.index("salud")
    for name in ("formulas_ajuste", "formula_examen"):
        assert scheduler.JOBS[name].desde_hora_utc == 10
        assert scheduler.JOBS[name].periodo == dt.timedelta(hours=24)
    monkeypatch.setattr(FC, "run", lambda: [{"decision": "seguir", "frase": "uno"}])
    assert scheduler._job_formula_examen() == "seguir: uno"
    assert "::warning::" not in capsys.readouterr().out
    monkeypatch.setattr(FC, "run", lambda: [{"decision": "cambiar", "frase": "dos"}])
    scheduler._job_formula_examen()
    assert "::warning::[formula] dos" in capsys.readouterr().out
