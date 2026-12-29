"""D7 (29-12-2026): lo que el aerosol quita YA en el cenit cuenta en las horas de todos.

Hasta ese dia la referencia era el cenit de ESA noche, `10^(-0.8 k (X-1))`: con calima, un
objeto en el cenit rendia lo mismo que en la noche mas limpia del anio.
"""

import datetime as dt
from dataclasses import replace

import numpy as np
import pytest

from astroweather import targets
from astroweather.ephem import night_for
from astroweather.extinction import aerosol_time_factor, evaluate, k_at_wavelength, total_k
from astroweather.queries import night_inputs
from astroweather.seeing import integrate
from astroweather.site import NERPIO
from astroweather.targets import CATALOGUE, Target, evaluate_night, hourly_yield
from astroweather.webexport import LIMITA_CODIGO

UTC = dt.timezone.utc
LUNA_NUEVA = dt.datetime(2026, 9, 11, tzinfo=UTC)
TIMES = night_for(LUNA_NUEVA).hours(60)
EN_OIII = Target("en OIII", 300.0, 60.0, "nebulosa planetaria", 0.5, "narrowband", line_filter="OIII")
EN_HA = replace(EN_OIII, name="en Ha", line_filter="Ha 3nm")
SIN_FILTRO = replace(EN_OIII, name="sin filtro", difficulty="normal")
COMPACTO = replace(EN_OIII, name="compacto", difficulty="compacto_resolucion", alpha=1.0)
TODOS = [EN_OIII, EN_HA, SIN_FILTRO, COMPACTO]
K_LIMPIA = total_k(0.0, NERPIO.site_elevation)


def _lista(total, polvo=None, objetos=TODOS, serie=None, site=NERPIO):
    return {r.target.name: r for r in evaluate_night(
        objetos, TIMES, usable_probability=[1.0] * len(TIMES), turbulence=integrate(20.0),
        aod_total=total, aod_dust=polvo, serie=serie, site=site)}


def _aire(total, polvo=None):
    return evaluate(aod_total=total, aod_dust=polvo, elevation_m=NERPIO.site_elevation,
                    delta_h_m=NERPIO.delta_h)


def _pares(a, b):
    """Las muestras utiles de dos trazas del mismo objeto, con su masa de aire."""
    for x, y in zip(a.trace, b.trace):
        if not x["too_low"] and x["yield"] > 0.2:
            yield 1 / np.sin(np.radians(x["alt"])), x["yield"], y["yield"]


def test_sin_aerosol_la_cuenta_es_la_de_antes():
    """Bit a bit: con cielo perfecto y sin nitidez, lo unico que queda es la extincion."""
    for masa in np.linspace(1.0, 2.36, 200):
        nuevo = hourly_yield(airmass=masa, sky_mag=23.0, seeing_arcsec=2.0, alpha=0.0,
                             k_total=K_LIMPIA, k_aerosol_zenith=0.0)
        assert nuevo == 10 ** (-0.8 * K_LIMPIA * (masa - 1.0))


def test_sin_aerosol_nadie_paga_nada_en_el_cenit(monkeypatch):
    """Con AOD 0, identica a la de antes de D7, que es la misma sin el termino del cenit."""
    r, con_bruma = _lista(0.0, 0.0), _lista(0.20)
    # Tambien en otro sitio: la referencia es SU aire limpio, no el de Nerpio.
    costa = replace(NERPIO, site_elevation=0.0)
    en_costa = _lista(0.0, 0.0, site=costa)
    monkeypatch.setattr(targets, "hourly_yield",
                        lambda k_aerosol_zenith, **k: hourly_yield(**k))
    assert {n: (x.q_expected, x.trace) for n, x in _lista(0.0, 0.0).items()} == {
        n: (x.q_expected, x.trace) for n, x in r.items()}
    assert {n: x.trace for n, x in _lista(0.0, 0.0, site=costa).items()} == {
        n: x.trace for n, x in en_costa.items()}
    for n, x in _lista(0.20).items():               # y el control si se mueve
        assert x.q_expected > 1.1 * con_bruma[n].q_expected
    assert all("aerosol" not in x.reason for x in r.values())
    assert all(p["limiting"] != "aerosol" for x in r.values() for p in x.trace)


def test_sin_dato_de_aerosol_no_se_inventa_perdida():
    sin_dato, cero = _lista(None), _lista(0.0, 0.0)
    for n, x in sin_dato.items():
        assert (x.q_conditional, x.verdict, x.reason, x.trace) == (
            cero[n].q_conditional, cero[n].verdict, cero[n].reason, cero[n].trace)


def test_sin_archivo_se_cuenta_el_supuesto_declarado(tmp_path):
    """El producto no pasa None: `night_inputs` pone un aire limpio corriente y lo dice."""
    f = night_inputs(TIMES[0], TIMES[-1], root=tmp_path)
    assert f["aod_source"] == "supuesto"
    k = _aire(f["aod_total"], f["aod_dust"]).k_total
    factor = aerosol_time_factor(k, airmass=1.0, wavelength_nm=550.0, elevation_m=NERPIO.site_elevation)
    assert 1.0 < factor < 1.13


def test_mas_aerosol_menos_horas_para_todos():
    noches = [_lista(aod, aod / 2, CATALOGUE) for aod in (0.0, 0.1, 0.3, 0.6)]
    for n, limpia in noches[0].items():
        horas = [x[n].q_conditional for x in noches]
        assert horas == sorted(horas, reverse=True)
        if limpia.q_conditional > 0.1:
            assert horas[0] > horas[1] > horas[2] > horas[3]
        assert len({x[n].hours_above_minimum for x in noches}) == 1


@pytest.mark.parametrize("nombre,linea", [("en OIII", 500.7), ("en Ha", 656.3),
                                          ("sin filtro", 550.0), ("compacto", 550.0)])
def test_cada_uno_paga_en_la_linea_de_su_filtro(nombre, linea):
    """La masa de aire va como iba; en el cenit, el aerosol en la linea de su filtro."""
    total = 0.40                                    # sin polvo desglosado: alpha 1
    aire = _aire(total)
    aerosol_v = aire.k_total - K_LIMPIA
    k = (k_at_wavelength(aire.k_total, 500.7, aod_site=aire.aod_site,
                         elevation_m=NERPIO.site_elevation, angstrom=aire.angstrom)
         - k_at_wavelength(K_LIMPIA, 500.7, aod_site=0.0, elevation_m=NERPIO.site_elevation)
         if nombre == "en OIII" else aerosol_v)
    cenit = aerosol_v * (linea / 550.0) ** -aire.angstrom
    pares = list(_pares(_lista(0.0)[nombre], _lista(total)[nombre]))
    assert len(pares) >= 4
    for masa, limpia, turbia in pares:
        assert turbia / limpia == pytest.approx(10 ** (-0.8 * (k * (masa - 1) + cenit)), abs=0.005)


@pytest.mark.parametrize("nombre,linea", [("en OIII", 500.7), ("sin filtro", 550.0)])
def test_la_lista_pierde_justo_lo_que_dicen_los_consejos(nombre, linea):
    """`aerosol_time_factor` es lo que citan los consejos: ni una vez menos ni una mas."""
    aire = _aire(0.45, 0.42)
    for masa, limpia, turbia in _pares(_lista(0.0)[nombre], _lista(0.45, 0.42)[nombre]):
        veces = aerosol_time_factor(aire.k_total, airmass=masa, wavelength_nm=linea,
                                    elevation_m=NERPIO.site_elevation, angstrom=aire.angstrom)
        assert limpia / turbia == pytest.approx(veces, rel=0.02)


def test_cuenta_el_aerosol_de_cada_hora_y_no_la_mediana():
    """Cada muestra rinde lo mismo que en una noche entera con el aerosol de esa hora."""
    aod = [0.6 * i / (len(TIMES) - 1) for i in range(len(TIMES))]
    # El polvo va al reves, para que tambien cambie el exponente de Angstrom.
    polvo = [v * (1 - i / len(TIMES)) for i, v in enumerate(aod)]
    serie = {t: {"aod_total": v, "aod_dust": p} for t, v, p in zip(TIMES, aod, polvo)}
    rampa = _lista(0.30, serie=serie)
    vistas = 0
    for i in range(0, len(TIMES), 2):
        for n, plana in _lista(aod[i], polvo[i]).items():
            assert rampa[n].trace[i]["yield"] == plana.trace[i]["yield"]
            vistas += plana.trace[i]["yield"] > 0.2
    assert vistas >= 8


def test_el_motivo_dice_que_ya_esta_descontado():
    cero, limpia, turbia = _lista(0.0), _lista(0.03, 0.01), _lista(0.40, 0.10)
    for n in ("sin filtro", "en Ha", "en OIII"):
        en = " en OIII" if n == "en OIII" else ""
        assert limpia[n].reason == f"{limpia[n].q_conditional:.1f} h equivalentes{en} si despeja"
        quita = 100 * (1 - turbia[n].q_conditional / cero[n].q_conditional)
        assert turbia[n].reason == (f"{turbia[n].q_conditional:.1f} h equivalentes{en} si despeja, "
                                    f"ya descontado el {quita:.0f} % que quita el aerosol")
    otra = _lista(0.60, 0.55)["en OIII"]
    assert otra.another_night and "ya contado el aerosol" in otra.reason


def test_el_aerosol_no_se_disfraza_de_cielo_brillante():
    """Un objeto con 0,3-1 h limpias que baja de 0,3 por bruma: la culpa no es del cielo."""
    bajo = replace(SIN_FILTRO, name="bajo", ra_deg=275.0, dec_deg=-22.0)
    limpia, turbia = (_lista(*a, objetos=[bajo])["bajo"] for a in ((0.0, 0.0), (0.9, 0.85)))
    assert limpia.q_conditional >= 0.3 > turbia.q_conditional
    assert "cielo" not in turbia.reason and "aerosol" in turbia.reason


def test_la_hora_que_solo_estorba_el_aerosol_lo_dice_y_la_web_la_entiende():
    r = _lista(0.40, 0.10)["sin filtro"]
    quita = 100 * (1 - 10 ** (-0.8 * (_aire(0.40, 0.10).k_total - K_LIMPIA)))
    horas = [p for p in r.trace if p["limiting"] == "aerosol"]
    assert horas and all(p["why"] == f"el aerosol se lleva {quita:.0f} % ya en el cenit" for p in horas)
    # Y la que ademas va baja sigue diciendo la altura, sin callarse el aerosol.
    bajas = [p for p in r.trace if p["limiting"] == "altura" and not p["too_low"]]
    assert bajas and all(p["why"].endswith(f"aparte, un {quita:.0f} % ya en el cenit") for p in bajas)
    # La web solo sabe pintar estas letras: una nueva saldria sin color.
    assert {LIMITA_CODIGO[p["limiting"]] for p in r.trace} <= set("clfan")

