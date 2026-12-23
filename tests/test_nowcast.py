# -*- coding: utf-8 -*-
"""La noche en curso: la prevision publicada, corregida con el techo de ahora.

Cada caso del encargo tiene su prueba y todas pasan por el codigo que publica
(`tonight_block` o `publicar_ahora`), con la efemeride de verdad.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import subprocess
import tarfile

import numpy as np
import pytest

from astroweather import ephem, nightscore, nowcast as N, webexport, webpublish

UTC = dt.timezone.utc
# Ocaso 16:44, noche astronomica de 18:23 a 05:37 UTC (hora de Nerpio: +1).
NIGHT = dt.date(2026, 12, 5)


def _t(day, hour, minute=0, second=0):
    return dt.datetime(2026, 12, day, hour, minute, second, tzinfo=UTC)


def _frame(night=NIGHT):
    return ephem.night_for(dt.datetime(night.year, night.month, night.day, 12, tzinfo=UTC))


def _entry(night, p, *, gates=None, hours=17, first=15):
    """Una noche de `noche.json`. `p`: numero o funcion de la hora de la casilla."""
    start = dt.datetime(night.year, night.month, night.day, first, tzinfo=UTC)
    slots = []
    for i in range(hours):
        t = start + dt.timedelta(hours=i)
        gate = (gates or {}).get(t)
        slots.append({"t_utc": t.isoformat(), "nubes_previstas": 10, "p_despejado": 0.9,
                      "p_utilizable": 0.0 if gate else (p(t) if callable(p) else p),
                      "seguro_para_abrir": gate is None, "limita": gate or "nubes"})
    return {"noche": night.isoformat(), "horas": slots}


def _repo(path, *nights, generated="2026-12-05T14:36:00+00:00"):
    path.mkdir(parents=True, exist_ok=True)
    (path / "noche.json").write_text(json.dumps(
        {"generado_utc": generated, "noches": list(nights)}), encoding="utf-8")
    return path


def _panel(read, opened, total=18, safety="auto", **extra):
    if safety == "auto":
        safety = "Safe" if opened else "Unsafe"
    return {"leido_utc": read.isoformat(), "medido_utc": read.isoformat(), "fresco": True,
            "cielo_fresco": True, "techos_abiertos": opened, "techos_total": total,
            "estado_seguridad": safety, **extra}


def _rescued(read, opened, *, live, safety="auto", **extra):
    """El panel de `_sensores` cuando la pagina de `live` vino sin techos y el
    estado sale de la fila del archivo de `read`."""
    return {**_panel(live, opened, safety=safety), "techos_abiertos": None, "techos_total": None,
            "techos_estado_archivo": opened > 0, "techos_abiertos_archivo": opened,
            "techos_total_archivo": 18, "del_archivo": {"techos": read.isoformat()}, **extra}


@pytest.fixture
def block(tmp_path):
    """El bloque de una pasada, con una prevision igual toda la noche (o la que se diga)."""
    def make(now, panel, p=0.6, gates=None, night=NIGHT, **frame):
        repo = _repo(tmp_path / "datos", _entry(night, p, gates=gates, **frame))
        return N.tonight_block(panel, data_repo=repo, root=tmp_path / "archivo", now=now)
    return make


def _hours(b):
    return {h["t_utc"][11:16]: (h["p_publicada"], h["p_corregida"]) for h in b["horas"]}


# --- lo basico: hacia donde empuja y hasta donde llega ---------------------------

def test_cerrado_dos_horas_baja_lo_que_queda_y_se_apaga_con_las_horas(block):
    """El caso que dio pie a esto: a las 23 h locales, techo cerrado y un 80 % previsto."""
    b = block(_t(5, 22, 1), _panel(_t(5, 22), 0), p=0.8)
    assert b["corregida"] is True and b["motivo"] is None
    q = [h["p_corregida"] for h in b["horas"]]
    assert q[0] < 0.10                                # ahora mismo, casi seguro que no
    assert q == sorted(q) and len(set(q)) == len(q)   # y sube hacia la publicada
    assert 0.7 < q[-1] < 0.8
    assert all(h["p_publicada"] == 0.8 for h in b["horas"])
    assert b["probabilidad_restante"] < b["probabilidad_restante_publicada"]
    assert b["horas_esperadas_restantes"] < b["horas_esperadas_restantes_publicadas"]


def test_abierto_sube_lo_cercano_y_deja_lo_lejano(block):
    b = block(_t(5, 20, 1), _panel(_t(5, 20), 18), p=0.4)
    q = [h["p_corregida"] for h in b["horas"]]
    assert q[0] > 0.95
    assert q == sorted(q, reverse=True)
    assert 0.4 < q[-1] < 0.5


def test_muy_lejos_es_la_publicada():
    for is_open in (True, False):
        for p in (0.02, 0.3, 0.72, 0.97):
            assert N.corrected(p, 48, is_open) == pytest.approx(p, abs=1e-4)


def test_la_evidencia_solo_empuja_hacia_su_lado():
    """Un techo cerrado no puede SUBIR una hora al 1 %, ni uno abierto bajar una al 99 %."""
    for lead in (0, 0.5, 2, 6):
        for p in (0.0, 0.001, 0.01, 0.5, 0.99, 1.0):
            assert N.corrected(p, lead, False) <= p
            assert N.corrected(p, lead, True) >= p


def test_techo_abierto_y_nube_prevista_entrando(block):
    """La nube prevista para dentro de seis horas sigue mandando en esas horas."""
    b = block(_t(5, 19, 1), _panel(_t(5, 19), 18),
              p=lambda t: 0.9 if t < _t(6, 1) else 0.05)
    h = _hours(b)
    assert h["20:00"][1] > 0.95
    assert h["01:00"][1] < 0.35 and h["04:00"][1] < 0.12
    assert b["ventana"]["hasta"] == "2026-12-06T01:00+00:00"


# --- antes de que abran ----------------------------------------------------------

def test_cerrado_antes_de_que_suelan_abrir_no_dice_nada(block):
    sunset = _frame().sunset
    for minutes in (1, 15, 29):
        now = sunset + dt.timedelta(minutes=minutes)
        b = block(now, _panel(now, 0))
        assert b["motivo"] == "aun_no_abren" and b["corregida"] is False
        assert all(h["p_corregida"] == h["p_publicada"] for h in b["horas"])


def test_cerrado_media_hora_despues_del_ocaso_ya_cuenta_aunque_sea_crepusculo(block):
    frame = _frame()
    now = frame.sunset + dt.timedelta(minutes=31)
    assert now < frame.dusk_astronomical
    b = block(now, _panel(now, 0))
    assert b["corregida"] is True
    assert b["horas"][0]["p_corregida"] < b["horas"][0]["p_publicada"]


def test_abierto_al_ocaso_si_cuenta(block):
    now = _frame().sunset + dt.timedelta(minutes=1)
    b = block(now, _panel(now, 18))
    assert b["corregida"] is True and b["horas"][0]["p_corregida"] > 0.6


# --- lecturas que no valen --------------------------------------------------------

@pytest.mark.parametrize("panel, reason", [
    (None, "sin_lectura"),
    ({}, "sin_lectura"),
    ({"estado_seguridad": "Unsafe", "techos_abiertos": None, "techos_total": None}, "sin_lectura"),
    (_panel(_t(5, 20, 29), 0), "lectura_vieja"),                       # 91 minutos
    (_panel(_t(5, 22, 30), 0), "lectura_vieja"),                       # del futuro
    (_panel(_t(5, 22), 0, safety="Safe"), "lectura_contradictoria"),
    (_panel(_t(5, 22), 18, safety="Unsafe"), "lectura_contradictoria"),
    (_panel(_t(5, 22), 1, safety="Safe"), "lectura_contradictoria"),   # 1 de 18
    (_panel(_t(5, 22), 1, safety="Unsafe"), "lectura_contradictoria"),
    (_panel(_t(5, 22), 1, safety=None), "lectura_contradictoria"),
    # Sin el Safe/Unsafe no se sabe si se contradice: no se supone que no.
    (_panel(_t(5, 22), 17, safety=None), "sin_seguridad"),
    (_panel(_t(5, 22), 0, safety=None), "sin_seguridad"),
    (_panel(_t(5, 22), 0, safety="Desconocido"), "sin_seguridad"),
    (_rescued(_t(5, 21, 58), 18, live=_t(5, 22), safety=None), "sin_seguridad"),
    # El techo del archivo se juzga como uno en vivo: 1 de 18 no es "abierto"...
    (_rescued(_t(5, 21, 58), 1, live=_t(5, 22)), "lectura_contradictoria"),
    # ...y si no consta cuantos habia, "alguno abierto" no dice cual de los dos es.
    (_rescued(_t(5, 21, 58), 18, live=_t(5, 22), techos_abiertos_archivo=None), "sin_lectura"),
    (_rescued(_t(5, 21, 58), 18, live=_t(5, 22), techos_total_archivo=0), "sin_lectura"),
    # El "Safe" es de AHORA y el techo de hace media hora: no son la misma lectura.
    (_rescued(_t(5, 21, 30), 18, live=_t(5, 22)), "sin_seguridad"),
    (_rescued(_t(5, 21, 30), 0, live=_t(5, 22)), "sin_seguridad"),
    (_rescued(_t(5, 21, 54, 59), 18, live=_t(5, 22)), "sin_seguridad"),
    # El "Safe" de una pagina congelada es de cuando se congelo.
    (_rescued(_t(5, 21, 58), 18, live=_t(5, 22), medido_utc=_t(5, 19).isoformat(),
              fresco=False, cielo_fresco=False), "sin_seguridad"),
    (_rescued(_t(5, 21, 58), 18, live=_t(5, 22), leido_utc=None), "sin_seguridad"),
    # Pagina congelada: se bajo ahora, pero la estacion lleva tres horas parada.
    (_panel(_t(5, 22), 0, medido_utc=_t(5, 19).isoformat(), fresco=False,
            cielo_fresco=False), "lectura_vieja"),
    # Congelada y sin estacion: nada dice de cuando es.
    (_panel(_t(5, 22), 0, medido_utc=None, fresco=False, cielo_fresco=False), "lectura_vieja"),
    # Sin techos en la pagina: el del archivo, con SU hora.
    ({"techos_estado_archivo": False, "del_archivo": {"techos": _t(5, 19).isoformat()}},
     "lectura_vieja"),
])
def test_una_lectura_que_no_vale_deja_la_publicada_tal_cual(block, panel, reason):
    b = block(_t(5, 22, 0), panel, p=lambda t: 0.3 + 0.03 * (t.hour % 10))
    assert (b["corregida"], b["motivo"]) == (False, reason)
    assert all(h["p_corregida"] == h["p_publicada"] for h in b["horas"])
    assert b["probabilidad_restante"] == b["probabilidad_restante_publicada"]
    assert "Vale la previsión" in b["texto"] and "The forecast stands" in b["texto_en"]


def test_89_minutos_todavia_vale_y_pesa_menos_que_una_fresca(block):
    now = _t(5, 22)
    old = block(now, _panel(now - dt.timedelta(minutes=89), 0))
    fresh = block(now, _panel(now, 0))
    assert old["corregida"] and fresh["corregida"]
    assert old["observacion"]["antiguedad_min"] == 89.0
    for a, b in zip(old["horas"], fresh["horas"]):
        assert b["p_corregida"] < a["p_corregida"] < a["p_publicada"]


@pytest.mark.parametrize("opened, state", [(18, "abierto"), (17, "abierto"), (0, "cerrado")])
def test_el_techo_del_archivo_de_la_misma_pasada_si_vale(block, opened, state):
    """El archivo y la web bajan la pagina por separado, con segundos entre las dos."""
    b = block(_t(5, 22), _rescued(_t(5, 21, 55), opened, live=_t(5, 22)))
    assert b["corregida"] is True and b["observacion"]["techo"] == state
    assert (b["observacion"]["techos_abiertos"], b["observacion"]["techos_total"]) == (opened, 18)
    # La edad es la del techo, no la de la pagina.
    assert b["observacion"]["antiguedad_min"] == 5.0


def test_todos_cerrados_se_sabe_sin_la_cuenta(block):
    """`roof_open` = False quiere decir ninguno, y eso no necesita el recuento."""
    b = block(_t(5, 22), _rescued(_t(5, 21, 58), 0, live=_t(5, 22), techos_abiertos_archivo=None,
                                  techos_total_archivo=None))
    assert b["corregida"] is True and b["observacion"]["techo"] == "cerrado"


def test_con_la_estacion_parada_y_los_detectores_vivos_la_pagina_vale(block):
    b = block(_t(5, 22), _panel(_t(5, 22), 0, medido_utc=_t(5, 18).isoformat(), fresco=False))
    assert b["corregida"] is True and b["observacion"]["antiguedad_min"] == 0.0


def test_diecisiete_de_dieciocho_es_abierto(block):
    b = block(_t(5, 22), _panel(_t(5, 22), 17))
    assert b["corregida"] is True and b["horas"][0]["p_corregida"] > 0.9


# --- lo que falta se dice: nunca un valor de repuesto callado -----------------------

TOTALS = ("probabilidad_restante", "probabilidad_restante_publicada", "horas_esperadas_restantes",
          "horas_esperadas_restantes_publicadas", "ventana")


@pytest.mark.parametrize("break_it", [
    lambda hours: hours.pop(10),                                 # no viene la hora
    lambda hours: hours[10].update(p_utilizable=None),           # viene sin probabilidad
    lambda hours: hours[10].update(p_utilizable="alta"),
    lambda hours: hours[10].pop("seguro_para_abrir"),            # sin saber si hay puerta
    lambda hours: hours[10].update(t_utc="ayer"),
    # Una hora de cada dos no es una prevision cada 2 h, falten o vengan vacias.
    lambda hours: hours.__delitem__(slice(0, None, 2)),
    lambda hours: [h.update(p_utilizable=None) for h in hours[::2]],
    lambda hours: [h.update(p_utilizable=None) for i, h in enumerate(hours) if i % 3],
])
def test_si_a_la_prevision_le_falta_una_hora_se_dice_y_no_se_corrige(tmp_path, break_it):
    entry = _entry(NIGHT, 0.6)
    break_it(entry["horas"])
    b = N.tonight_block(_panel(_t(5, 22), 0), data_repo=_repo(tmp_path / "datos", entry),
                        root=tmp_path, now=_t(5, 22))
    assert (b["corregida"], b["motivo"]) == (False, "prevision_incompleta")
    assert b["horas"] and all(h["p_corregida"] == h["p_publicada"] for h in b["horas"])
    assert [b[k] for k in TOTALS] == [None] * 5
    assert b["horas_oscuras_restantes"] == 7.6           # de la efemeride, no de lo que vino
    assert "le faltan datos" in b["texto"] and "is missing data" in b["texto_en"]


def test_una_prevision_cada_tres_horas_no_es_una_con_huecos():
    """Noche de 19:35 a 04:25: la casilla de las 03 a las 06 no cuenta (su punto
    medio ya es de dia) aunque la de las 03 a las 04 si seria de noche."""
    frame = ephem.Night(**{**vars(_frame()), "dusk_astronomical": _t(5, 19, 35),
                           "dawn_astronomical": _t(6, 4, 25)})
    hours = [{"t": _t(5, 18) + dt.timedelta(hours=3 * k), "p": 0.6, "safe": True, "limits": ""}
             for k in range(5)]

    def make(now, hours=hours):
        return N.build_block((now, hours), N.Observation(now, "abierto", 18, 18, True), now, frame)
    b = make(_t(5, 22))
    assert b["corregida"] is True and list(_hours(b)) == ["21:00", "00:00"]
    assert b["horas_oscuras_restantes"] == 5.0
    assert make(_t(6, 3, 5)) is None                                    # se acabo, no "falta"
    assert make(_t(5, 22), hours[:2] + hours[3:])["motivo"] == "prevision_incompleta"


def test_una_hora_que_ya_paso_o_de_dia_puede_faltar(tmp_path):
    entry = _entry(NIGHT, 0.6)
    entry["horas"] = [h for h in entry["horas"]
                      if _t(5, 22) <= N._when(h["t_utc"]) < _t(6, 6)]
    b = N.tonight_block(_panel(_t(5, 22), 0), data_repo=_repo(tmp_path / "datos", entry),
                        root=tmp_path, now=_t(5, 22))
    assert b["corregida"] is True and len(b["horas"]) == 8


def test_sin_seguridad_archivada_no_se_ajusta_en_silencio(tmp_path):
    with pytest.raises(ValueError, match="ningun Safe/Unsafe"):
        N.refit(tmp_path)
    # Lo mismo con paquetes que ya no traen paginas legibles.
    folder = tmp_path / "raw" / f"site={N.NERPIO.site_id}" / "source=astrocamp_cloudhtml"
    folder.mkdir(parents=True)
    tarfile.open(folder / "20261205.tar.xz", "w:xz").close()
    with pytest.raises(ValueError, match="ningun Safe/Unsafe"):
        N.safety_history(tmp_path)


def test_ni_lecturas_sin_seguridad_ni_horas_sin_puerta_entran_en_el_ajuste():
    now = _t(5, 20)
    for safe, gate, pairs in ((True, True, 1), (None, True, 0), (True, None, 0)):
        hours = [{"t": _t(5, h), "p": 0.6, "safe": gate, "limits": ""} for h in (20, 21)]
        one = N.Pass(NIGHT, now, N.Observation(now, "abierto", 18, 18, safe), now, hours,
                     [(_t(5, 21, 5), True)])
        assert len(N.training_pairs([one], {NIGHT: _frame()})) == pairs


# --- la puerta sigue cerrando -------------------------------------------------------

@pytest.mark.parametrize("opened", [0, 18])
def test_la_lluvia_prevista_sigue_cerrando_con_el_techo_abierto(block, opened):
    rain = {_t(5, 23): "lluvia", _t(6, 0): "lluvia"}
    b = block(_t(5, 22, 1), _panel(_t(5, 22), opened), p=0.7, gates=rain)
    h = _hours(b)
    assert h["23:00"] == (0.0, 0.0) and h["00:00"] == (0.0, 0.0)
    assert [x["seguro_para_abrir"] for x in b["horas"][:4]] == [True, False, False, True]
    if opened:
        assert h["01:00"][1] > 0.7
        assert "Aun así, de 00:00 a 01:00 la previsión de lluvia da la hora por cerrada" in b["texto"]
        assert b["ventana"]["desde"] == "2026-12-06T01:00+00:00"
    else:
        assert "Aun así" not in b["texto"] and "Even so" not in b["texto_en"]
        assert "cerrado a las 23:00. De 00:00 a 01:00 la previsión de lluvia" in b["texto"]


def test_una_hora_cerrada_por_puerta_no_sube_aunque_traiga_probabilidad():
    """Si otra formula publicara p > 0 en una hora con puerta, tampoco se sube."""
    f = _frame()
    hours = [{"t": _t(5, 22) + dt.timedelta(hours=k), "p": 0.2, "safe": k > 0,
              "limits": "nubes" if k else "lluvia"} for k in range(8)]
    left, _, _ = N.correct_hours(hours, N.Observation(_t(5, 22), "abierto", 18, 18, True),
                                 _t(5, 22), sunset=f.sunset, dusk=f.dusk_astronomical,
                                 dawn=f.dawn_astronomical)
    assert left[0]["q"] == 0.2 and left[1]["q"] > 0.8


# --- medianoche, cambio de hora y fin de noche ----------------------------------------

def test_noche_partida_por_la_medianoche(tmp_path):
    """Desde las 00 UTC `noche.json` empieza por la noche SIGUIENTE: la de ahora
    sale de la ultima captura archivada, no de la noche que no es."""
    archive, repo = tmp_path / "archivo", tmp_path / "datos"
    tonight, tomorrow = _entry(NIGHT, 0.61), _entry(dt.date(2026, 12, 6), 0.11)
    for generated, p in (("2026-12-05T14:36:00+00:00", 0.50), ("2026-12-05T20:35:00+00:00", 0.61)):
        nightscore.record_publication({"generado_utc": generated,
                                       "noches": [_entry(NIGHT, p), tomorrow]}, root=archive)
    _repo(repo, tonight, tomorrow, generated="2026-12-05T20:35:00+00:00")
    before = N.tonight_block(_panel(_t(5, 23, 31), 18), data_repo=repo, root=archive,
                             now=_t(5, 23, 31))
    later = _repo(repo, tomorrow, _entry(dt.date(2026, 12, 7), 0.12),
                  generated="2026-12-06T02:33:00+00:00") / "noche.json"
    # La de las 02:33 tambien se archiva, y no lleva esta noche.
    nightscore.record_publication(json.loads(later.read_text(encoding="utf-8")), root=archive)
    after = N.tonight_block(_panel(_t(6, 2, 35), 18), data_repo=repo, root=archive,
                            now=_t(6, 2, 35))
    for b in (before, after):
        assert b["noche"] == "2026-12-05"
        assert {h["p_publicada"] for h in b["horas"]} == {0.61}
        assert b["prevision_utc"] == "2026-12-05T20:35:00+00:00"
    assert before["horas"][0]["t_utc"] == "2026-12-05T23:00:00+00:00"
    # La ventana cruza la medianoche de un tiron.
    assert before["ventana"]["desde"] == "2026-12-05T23:31+00:00"
    assert before["ventana"]["hasta"] == "2026-12-06T05:37+00:00"
    assert after["horas"][0]["t_utc"] == "2026-12-06T02:00:00+00:00"


def test_una_captura_del_futuro_no_se_mira(tmp_path):
    for generated, p in (("2026-12-05T14:36:00+00:00", 0.5), ("2026-12-05T23:50:00+00:00", 0.9)):
        nightscore.record_publication({"generado_utc": generated, "noches": [_entry(NIGHT, p)]},
                                      root=tmp_path)
    when, hours = N.published_tonight(NIGHT, _t(5, 22), data_repo=None, root=tmp_path)
    assert when == _t(5, 14, 36) and {h["p"] for h in hours} == {0.5}


def test_sin_prevision_para_esta_noche_no_se_inventa_una(tmp_path, caplog):
    repo = _repo(tmp_path / "datos", _entry(dt.date(2026, 12, 6), 0.6))
    with caplog.at_level(logging.WARNING, logger="astroweather.nowcast"):
        b = N.tonight_block(_panel(_t(5, 22), 0), data_repo=repo, root=tmp_path, now=_t(5, 22))
    assert "ninguna prevision publicada" in caplog.text
    # Se dice en el bloque: `null` es "no es de noche", y no es lo mismo.
    assert (b["corregida"], b["motivo"], b["horas"]) == (False, "sin_prevision", [])
    assert [b[k] for k in TOTALS] == [None] * 5 and b["prevision_utc"] is None
    assert b["observacion"]["techo"] == "cerrado" and b["horas_oscuras_restantes"] == 7.6
    assert b["texto"] == "No hay previsión publicada para lo que queda de noche."
    dawn = _frame().dawn_astronomical
    assert N.tonight_block(_panel(dawn, 0), data_repo=repo, root=tmp_path, now=dawn) is None


@pytest.mark.parametrize("night, now, clock", [
    # 25-10-2026: a las 03:00 locales vuelven a ser las 02:00.
    (dt.date(2026, 10, 24), dt.datetime(2026, 10, 24, 23, 31, tzinfo=UTC), "01:31"),
    # 28-03-2027: de las 02:00 se pasa a las 03:00.
    (dt.date(2027, 3, 27), dt.datetime(2027, 3, 27, 23, 31, tzinfo=UTC), "00:31"),
])
def test_la_noche_del_cambio_de_hora(block, night, now, clock):
    b = block(now, _panel(now, 18), p=0.7, night=night, first=16)
    stamps = [N._when(h["t_utc"]) for h in b["horas"]]
    assert all(y - x == dt.timedelta(hours=1) for x, y in zip(stamps, stamps[1:]))
    dawn = _frame(night).dawn_astronomical
    # Un solo tramo hasta el final: la hora que se repite (o que falta) no lo parte.
    assert N._when(b["ventana"]["hasta"]) == dawn.replace(second=0, microsecond=0)
    assert f"Techo abierto a las {clock}." in b["texto"]
    # La casilla en la que cambia el reloj lo dice: sin eso, "De 02:00 a 02:00".
    span = {10: "02:00 a 02:00", 3: "01:00 a 03:00"}[stamps[1].month]
    assert f"De {span} (cambio de hora), " in b["texto"]
    assert "(clock change), " in b["texto_en"]
    assert dawn.astimezone(N.LOCAL).strftime("%H:%M") in b["texto"]


def test_fin_de_noche(block):
    dawn = _frame().dawn_astronomical
    b = block(dawn - dt.timedelta(minutes=20), _panel(dawn - dt.timedelta(minutes=20), 18))
    assert len(b["horas"]) == 1 and b["horas_oscuras_restantes"] == 0.3
    assert b["ventana"]["hasta"] == dawn.isoformat(timespec="minutes")
    assert block(dawn, _panel(dawn, 18)) is None
    assert block(_t(6, 11), _panel(_t(6, 11), 0)) is None


def test_las_casillas_que_solo_rozan_la_noche_no_cuentan(block):
    """La regla de `noche.json`: cuenta la casilla cuyo punto medio es de noche. El
    29-10 la noche va de 18:42 a 05:04: ni la de las 18 ni la de las 05."""
    night = dt.date(2026, 10, 29)
    dawn = _frame(night).dawn_astronomical
    assert (dawn.hour, dawn.minute) == (5, 4)
    now = dt.datetime(2026, 10, 29, 18, 1, tzinfo=UTC)
    b = block(now, _panel(now, 18), night=night)
    assert b["horas"][0]["t_utc"][11:16] == "19:00" and b["horas"][-1]["t_utc"][11:16] == "04:00"
    end = dawn - dt.timedelta(minutes=2)
    assert block(end, _panel(end, 18), night=night) is None


def test_de_dia_no_hay_bloque_y_empieza_al_ocaso(block):
    sunset = _frame().sunset
    assert block(sunset - dt.timedelta(minutes=1), _panel(sunset, 0)) is None
    b = block(sunset, _panel(sunset, 0))
    # Solo las casillas de noche astronomica, las mismas que cuentan en `noche.json`.
    assert b["horas"][0]["t_utc"] == "2026-12-05T18:00:00+00:00"
    assert b["horas"][-1]["t_utc"] == "2026-12-06T05:00:00+00:00"


def test_la_casilla_en_curso_se_mide_en_lo_que_le_queda(block):
    """A las 22:50 quedan 10 min de la casilla de las 22: pesa la lectura de ahora."""
    early, late = (block(_t(5, 22, m), _panel(_t(5, 22, m), 0)) for m in (1, 50))
    assert late["horas"][0]["t_utc"] == early["horas"][0]["t_utc"]
    assert late["horas"][0]["p_corregida"] < early["horas"][0]["p_corregida"]
    # El centro de lo que queda (22:55) esta a cinco minutos de la lectura.
    assert late["horas"][0]["p_corregida"] == round(N.corrected(0.6, 5 / 60, False), 3)


# --- la ventana y los textos ------------------------------------------------------------

def test_la_ventana_es_el_tramo_mas_largo_y_no_salta_huecos():
    def slot(hour, q, day=5):
        t = _t(day, hour)
        return {"t": t, "start": t, "end": t + dt.timedelta(hours=1),
                "slot_end": t + dt.timedelta(hours=1), "left_h": 1.0, "q": q}
    left = [slot(20, .9), slot(21, .2), slot(22, .6), slot(23, .5), slot(0, .7, 6), slot(3, .9, 6)]
    w = N.longest_window(left)
    assert (w["desde"], w["hasta"]) == (_t(5, 22), _t(6, 1))
    assert w["p_media"] == pytest.approx(0.6)
    assert N.longest_window([slot(20, .49)]) is None


def test_el_porcentaje_redondea_como_el_navegador():
    """`Math.round` sube el medio punto; `round` de Python lo manda al par."""
    assert [N._percent(p) for p in (0.125, 0.145, 0.174, 0.175, 0.995)] == [13, 14, 17, 18, 100]


def test_textos_en_los_dos_idiomas_con_la_hora_de_nerpio(block):
    b = block(_t(5, 22, 1), _panel(_t(5, 22), 0), p=0.7)
    q = N._percent(b["horas"][1]["p_corregida"])
    assert b["texto"].startswith("Techo cerrado a las 23:00. De 00:00 a 01:00, "
                                 f"{q} % de probabilidad de que esté abierto "
                                 "(la previsión decía 70 %).")
    assert b["texto_en"].startswith("Roof closed at 23:00. From 00:00 to 01:00, "
                                    f"{q}% chance that it is open (the forecast said 70%).")


# --- ahora.json ----------------------------------------------------------------------------

@pytest.fixture
def data_repo(tmp_path):
    path = _repo(tmp_path / "datos", _entry(NIGHT, 0.6))
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    for key, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "-C", str(path), "config", key, value], check=True)
    return path


def _strict(path):
    def reject(constant):
        raise ValueError(constant)
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject)


@pytest.fixture
def clock(monkeypatch):
    """Congela el reloj de `nowcast` (y solo ese)."""
    state = {"now": _t(5, 22, 1)}

    class Frozen(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return state["now"].astimezone(tz)

    fake = type("dt", (), {**{k: getattr(dt, k) for k in ("date", "timedelta", "timezone")},
                           "datetime": Frozen})
    monkeypatch.setattr(N, "dt", fake)
    return state


def test_ahora_lleva_el_bloque_y_los_campos_de_siempre(data_repo, monkeypatch, clock, tmp_path):
    panel = _panel(_t(5, 22), 0)
    monkeypatch.setattr(webexport, "_sensores", lambda site, root=None: dict(panel))
    assert webpublish.publicar_ahora(repo=data_repo, root=tmp_path, push=False)
    published = _strict(data_repo / "ahora.json")
    assert list(published) == ["leido_utc", "sensores", "noche_en_curso"]
    assert published["sensores"] == panel
    assert published["noche_en_curso"]["corregida"] is True


def test_de_dia_el_bloque_es_null(data_repo, monkeypatch, clock, tmp_path):
    clock["now"] = _t(5, 12)
    monkeypatch.setattr(webexport, "_sensores", lambda site, root=None: _panel(_t(5, 12), 0))
    assert webpublish.publicar_ahora(repo=data_repo, root=tmp_path, push=False)
    published = _strict(data_repo / "ahora.json")
    assert "noche_en_curso" in published and published["noche_en_curso"] is None


def test_un_fallo_no_tumba_ahora_json(data_repo, monkeypatch, clock, tmp_path, caplog):
    """Un `noche.json` roto revienta el calculo DE VERDAD, sin simularlo."""
    (data_repo / "noche.json").write_text("{a medias", encoding="utf-8")
    monkeypatch.setattr(webexport, "_sensores", lambda site, root=None: _panel(_t(5, 22), 0))
    with caplog.at_level(logging.ERROR, logger="astroweather.webpublish"):
        assert webpublish.publicar_ahora(repo=data_repo, root=tmp_path, push=False)
    published = _strict(data_repo / "ahora.json")
    assert "noche_en_curso" not in published
    assert published["sensores"]["techos_abiertos"] == 0
    assert "noche en curso sin calcular" in caplog.text and "JSONDecodeError" in caplog.text


def test_mismos_sensores_y_misma_noche_no_hacen_commit_pero_otra_prevision_si(
        data_repo, monkeypatch, clock, tmp_path):
    monkeypatch.setattr(webexport, "_sensores", lambda site, root=None: _panel(_t(5, 22), 0))
    publish = lambda: webpublish.publicar_ahora(repo=data_repo, root=tmp_path, push=False)  # noqa: E731
    assert publish()
    assert publish() is None
    _repo(data_repo, _entry(NIGHT, 0.3))
    assert publish()
    assert _strict(data_repo / "ahora.json")["noche_en_curso"]["horas"][0]["p_publicada"] == 0.3


# --- rehacer el pasado y ajustar --------------------------------------------------------------

def test_el_replay_solo_usa_lo_que_se_sabia_entonces(tmp_path):
    for generated, p in (("2026-12-05T14:36:00+00:00", 0.5), ("2026-12-05T21:00:00+00:00", 0.9)):
        nightscore.record_publication({"generado_utc": generated, "noches": [_entry(NIGHT, p)]},
                                      root=tmp_path)
    readings = [(_t(5, 12), 0, 18), (_t(5, 20, 31), 0, 18), (_t(5, 21, 1), 18, 18),
                (_t(5, 21, 31), 1, 18), (_t(6, 5, 50), 18, 18)]
    passes = N.replay(tmp_path, readings=readings, safety={_t(5, 21, 1): True})
    assert [p.now for p in passes] == [_t(5, 20, 31), _t(5, 21, 1), _t(5, 21, 31)]
    assert [{h["p"] for h in p.hours} for p in passes] == [{0.5}, {0.9}, {0.9}]
    assert [p.obs.safe for p in passes] == [None, True, None]
    # La verdad son solo las lecturas POSTERIORES y de noche; un techo de 18 es abierto.
    assert passes[0].later == [(_t(5, 21, 1), True), (_t(5, 21, 31), True)]
    assert passes[2].later == []


def test_los_pares_de_ajuste_saltan_puertas_lecturas_que_no_cuentan_y_repetidas():
    frames = {NIGHT: _frame()}
    hours = [{"t": _t(5, h), "p": 0.6, "safe": h != 22, "limits": ""} for h in (20, 21, 22, 23)]
    later = [(_t(5, 21, 5), True), (_t(5, 21, 15), True), (_t(5, 21, 35), False),
             (_t(5, 22, 5), True), (_t(5, 23, 5), False)]

    def one(minute, safe):
        now = _t(5, 20, minute)
        return N.Pass(NIGHT, now, N.Observation(now, "abierto", 18, 18, safe), now, hours, later)
    # La de las 20:10 repite media hora y la de las 20:35 se contradice.
    pairs = N.training_pairs([one(1, True), one(10, True), one(35, False)], frames)
    assert [(round(p[2], 2), p[3], p[4]) for p in pairs] == [
        (1.07, True, True), (1.57, True, False), (3.07, True, False)]


def _synthetic(params, a, b, nights=400, seed=5):
    rng = np.random.default_rng(seed)
    pairs = []
    for k in range(nights):
        for _ in range(30):
            p, lead, is_open = rng.uniform(.05, .95), rng.uniform(.5, 8), bool(rng.random() < .5)
            level, memory = ((params.open_level, params.open_memory_h) if is_open
                             else (params.closed_level, params.closed_memory_h))
            w = np.exp(-lead / memory)
            z = (1 - w) * (a + b * np.log(p / (1 - p))) + w * level
            pairs.append((dt.date(2025, 1, 1) + dt.timedelta(days=k), p, lead, is_open,
                          bool(rng.random() < 1 / (1 + np.exp(-z)))))
    return pairs


TRUTH = N.Params(3.5, -2.5, 4.0, 1.5)


@pytest.mark.parametrize("a, b", [(0.0, 1.0), (0.9, 0.6), (-0.9, 1.4)])
def test_el_ajuste_recupera_los_numeros_aunque_la_prevision_este_sesgada(monkeypatch, a, b):
    """Sin punto de partida, para ver solo la maquinaria."""
    monkeypatch.setattr(N, "PRIOR", tuple((center, 1e6) for center, _ in N.PRIOR))
    got = N.fit(_synthetic(TRUTH, a, b), fitted_at="2026-01-01")
    assert got.open_level == pytest.approx(3.5, abs=0.4)
    assert got.closed_level == pytest.approx(-2.5, abs=0.4)
    assert got.open_memory_h == pytest.approx(4.0, abs=0.7)
    assert got.closed_memory_h == pytest.approx(1.5, abs=0.3)
    assert (got.nights, got.pairs, got.fitted_at) == (400, 12000, "2026-01-01")


def test_con_pocas_noches_la_memoria_se_queda_cerca_de_las_dos_horas():
    """El lado seguro: con 25 noches manda antes la prevision que con 400."""
    few, many = (N.fit(_synthetic(TRUTH, 0, 1, nights=n)).open_memory_h for n in (25, 400))
    assert 2.0 <= few < many < 4.0


def test_con_pocas_noches_no_se_ajusta():
    with pytest.raises(ValueError, match="hacen falta 20 noches"):
        N.fit(_synthetic(N.PARAMS, 0, 1, nights=19))


def test_las_constantes_publicadas_llevan_procedencia_y_signo():
    assert N.PARAMS.open_level > 0 > N.PARAMS.closed_level
    assert 0.5 < N.PARAMS.closed_memory_h < 8 and 0.5 < N.PARAMS.open_memory_h < 8
    assert N.PARAMS.nights >= N.FIT_MIN_NIGHTS and N.PARAMS.fitted_at and N.PARAMS.last_night
