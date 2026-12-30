"""C2 (29-12-2026): las planetarias grandes se puntuan con el filtro de OIII.

Hasta ese dia compartian el de Ha con toda la banda estrecha, y la lista las
recomendaba bajo la Luna llena mientras los consejos decian "otra noche".
"""

import datetime as dt
import math
from dataclasses import replace

import numpy as np
import pytest

from astroweather.advice import _con_filtro
from astroweather.catalog import (_alias, _clase, _crudo, catalogo_completo,
                                  designacion)
from astroweather.ephem import moon_positions, night_for
from astroweather.extinction import aerosol_k, evaluate, k_at_wavelength
from astroweather.seeing import integrate
from astroweather.site import NERPIO
from astroweather.targets import (CATALOGUE, NARROWBAND_FILTERS,
                                  NARROWBAND_REFERENCE, Target, evaluate_night)

UTC = dt.timezone.utc
LUNA_LLENA = dt.datetime(2026, 8, 27, tzinfo=UTC)
LUNA_NUEVA = dt.datetime(2026, 9, 11, tzinfo=UTC)
AEROSOL = dict(aod_total=0.10, aod_dust=0.02)

# Circumpolar: se ve toda la noche en las dos fechas.
EN_OIII = Target("planetaria", 300.0, 60.0, "nebulosa planetaria", 0.5,
                 "narrowband", line_filter="OIII")
EN_HA = replace(EN_OIII, name="en Ha", line_filter=NARROWBAND_REFERENCE)


def _puntua(dia, *objetos):
    times = night_for(dia).hours(60)
    return times, {r.target.name: r for r in evaluate_night(
        list(objetos), times, usable_probability=[1.0] * len(times),
        turbulence=integrate(20.0), **AEROSOL)}


def test_las_planetarias_de_banda_estrecha_van_en_oiii_y_nadie_mas():
    por_tipo = {t.name: t for t in catalogo_completo()}
    estrechas = [t for t in por_tipo.values() if t.difficulty == "narrowband"]
    planetarias = [t for t in estrechas if t.kind in ("planetary", "nebulosa planetaria")]
    assert {"NGC 7293 (Helix)", "M27 (Dumbbell)", "M97 (Lechuza)", "NGC 0246", "NGC 1360", "NGC 1514",
            "NGC 2371"} <= {t.name for t in planetarias}
    assert {t.line_filter for t in planetarias} == {"OIII"}
    resto = [t for t in estrechas if t not in planetarias]
    assert len(resto) > 50
    assert {t.line_filter for t in resto} == {NARROWBAND_REFERENCE}


def test_las_que_no_son_de_banda_estrecha_siguen_sin_filtro():
    """Las pequenias, y M57 entre las curadas, no llevan filtro: no cambian."""
    pequena = next(o for o in _crudo() if o["t"] == "PN" and o.get("maj", 9) < 2
                   and _clase(o)[0] != "narrowband")
    assert _clase(pequena) == ("compacto_resolucion", 1.0)
    sin_filtro = [t for t in catalogo_completo() if t.difficulty != "narrowband"]
    assert all(t.filter_factor == 1.0 and t.wavelength_nm is None for t in sin_filtro)
    m57 = next(t for t in sin_filtro if t.name == "M57 (Anillo)")
    assert (m57.difficulty, m57.alpha) == ("compacto_resolucion", 1.0)


def test_las_planetarias_curadas_siguen_la_regla_de_su_tamanio():
    """M27 y M97 iban a mano y sin filtro: pasan de 2' y les toca lo que al resto."""
    por_designacion = {designacion(_alias(o)[0]): o for o in _crudo() if o["t"] == "PN"}
    vistas = {}
    for t in CATALOGUE:
        if t.kind == "planetary":
            ficha = next(por_designacion[d] for d in map(designacion, (t.name, *t.aliases))
                         if d in por_designacion)
            assert (t.difficulty, t.alpha) == _clase(ficha), t.name
            vistas[t.name] = t.filter_factor
    assert vistas == {"M57 (Anillo)": 1.0,
                      **dict.fromkeys(("M27 (Dumbbell)", "M97 (Lechuza)", "NGC 7293 (Helix)"),
                                      NARROWBAND_FILTERS["OIII"])}


def test_m27_y_m97_rinden_mas_que_sin_filtro_y_menos_que_en_ha_con_luna():
    # Primeros de abril, Luna al 86 %: suben las dos.
    dia = dt.datetime(2026, 4, 5, tzinfo=UTC)
    como_iban = {"M27 (Dumbbell)": ("normal", 0.5),
                 "M97 (Lechuza)": ("compacto_resolucion", 1.0)}
    for nombre, (clase, alpha) in como_iban.items():
        t = next(t for t in CATALOGUE if t.name == nombre)
        _, r = _puntua(dia, t, replace(t, name="Ha", line_filter=NARROWBAND_REFERENCE),
                       replace(t, name="sin filtro", difficulty=clase, alpha=alpha))
        assert r["sin filtro"].q_conditional < r[nombre].q_conditional < r["Ha"].q_conditional
        assert "h equivalentes en OIII" in r[nombre].reason


def test_el_cielo_de_la_planetaria_es_el_del_filtro_de_oiii():
    _, r = _puntua(LUNA_LLENA, EN_OIII, EN_HA)
    esperado = 2.5 * math.log10(NARROWBAND_FILTERS["OIII"] / NARROWBAND_FILTERS["Ha 3nm"])
    difs = [b["sky_mag"] - a["sky_mag"]
            for a, b in zip(r["planetaria"].trace, r["en Ha"].trace)
            if a["sky_mag"] is not None]
    assert len(difs) > 5
    assert difs == pytest.approx([esperado] * len(difs), abs=0.011)
    # Y es el mismo recorte con el que los consejos juzgan el OIII.
    assert _con_filtro(18.0, "Ha 3nm") - _con_filtro(18.0, "OIII") == pytest.approx(esperado)


def test_con_la_luna_llena_rinde_mucho_menos_que_en_ha():
    _, r = _puntua(LUNA_LLENA, EN_OIII, EN_HA)
    assert r["en Ha"].q_conditional > 1.0
    assert r["planetaria"].q_conditional < 0.5 * r["en Ha"].q_conditional


def test_sin_luna_solo_paga_la_extincion_de_su_linea():
    """Noche cerrada y sin Luna: el fondo no manda y la diferencia es solo la k."""
    times, r = _puntua(LUNA_NUEVA, EN_OIII, EN_HA)
    luna = [p.altitude for p in moon_positions(times)]
    noche = night_for(LUNA_NUEVA)
    cielo = evaluate(**AEROSOL, elevation_m=NERPIO.site_elevation, delta_h_m=NERPIO.delta_h)
    k_oiii = k_at_wavelength(cielo.k_total, 500.7, aod_site=cielo.aod_site,
                             elevation_m=NERPIO.site_elevation, angstrom=cielo.angstrom)
    assert k_oiii > cielo.k_total + 0.02
    # Y en el cenit, el aerosol en la linea de cada una (D7).
    cenit = [aerosol_k(cielo.k_total, nm, elevation_m=NERPIO.site_elevation,
                       angstrom=cielo.angstrom) for nm in (500.7, 656.3)]
    vistas = 0
    for t, alt_luna, a, b in zip(times, luna, r["planetaria"].trace, r["en Ha"].trace):
        if alt_luna > 0 or a["too_low"] or not (
                noche.dusk_astronomical <= t <= noche.dawn_astronomical):
            continue
        vistas += 1
        masa = 1 / np.sin(np.radians(a["alt"]))
        assert a["yield"] / b["yield"] == pytest.approx(
            10 ** (-0.8 * ((k_oiii - cielo.k_total) * (masa - 1) + cenit[0] - cenit[1])),
            abs=0.004)
    assert vistas >= 5


def test_el_texto_dice_el_filtro_con_que_se_puntuo():
    _, llena = _puntua(LUNA_LLENA, EN_OIII, EN_HA)
    _, nueva = _puntua(LUNA_NUEVA, EN_OIII, EN_HA)
    assert "equivalentes en OIII si despeja" in nueva["planetaria"].reason
    assert "OIII" not in nueva["en Ha"].reason
    cerradas = [p["why"] for p in llena["planetaria"].trace if p["limiting"] == "cielo"]
    assert cerradas and all("medido en OIII; con Ha sale mejor" in w for w in cerradas)
    # Pegada a la Luna no cuaja nada: ese motivo tambien nombra el filtro.
    junto = replace(EN_OIII, name="junto a la Luna", ra_deg=340.0, dec_deg=-8.0)
    _, r = _puntua(LUNA_LLENA, junto, replace(junto, name="x", line_filter=NARROWBAND_REFERENCE))
    assert r["junto a la Luna"].q_conditional <= 0.01
    assert r["junto a la Luna"].reason.startswith("en OIII el cielo no llega a 19.5")
