"""D5 (29-12-2026): con polvo o bruma, la lista y los consejos usan la misma regla.

Hasta ese dia los consejos mandaban las planetarias grandes a otra noche con k > 0,25, que
son 1,4 veces mas tiempo, y la lista las recomendaba esa misma noche.
"""

import datetime as dt
from dataclasses import replace

import pytest

from astroweather import targets
from astroweather.advice import AMBAR, LUNA_FUERTE_MAG, Conditions, evaluate as consejos
from astroweather.ephem import night_for
from astroweather.extinction import evaluate as transparencia
from astroweather.seeing import integrate
from astroweather.site import NERPIO
from astroweather.targets import (NARROWBAND_REFERENCE, Target, evaluate_night,
                                  planetary_another_night, planetary_time_factor)

UTC = dt.timezone.utc
LUNA_NUEVA = dt.datetime(2026, 9, 11, tzinfo=UTC)
GRANDE = Target("grande", 300.0, 60.0, "nebulosa planetaria", 0.5, "narrowband",
                line_filter="OIII")
EN_HA = replace(GRANDE, name="en Ha", line_filter=NARROWBAND_REFERENCE)
SIN_FILTRO = replace(GRANDE, name="sin filtro", difficulty="normal")

LIMPIA = dict(moon_up=False, sky_mag=21.7, dark_hours=9.0, seeing_tercile="normal",
              seeing_range=(1.0, 1.8), open_probability=1.0)
DUDA = dict(k_total=0.30, angstrom=0.5)          # turbia, pero se compensa con tiempo
DENSA = dict(k_total=0.62, angstrom=0.5)         # calima de las que piden otra noche


MAL_SEEING = dict(seeing_tercile="desfavorable", seeing_range=(1.8, 3.1))


def _fila(clave="planetarias", **condiciones):
    r = consejos(Conditions(**{**LIMPIA, **condiciones}))
    return next(f for f in r["objetos"] + r["adquisicion"] if f["clave"] == clave)


def _lista(total, polvo):
    times = night_for(LUNA_NUEVA).hours(60)
    return {r.target.name: r for r in evaluate_night(
        [GRANDE, EN_HA, SIN_FILTRO], times, usable_probability=[1.0] * len(times),
        turbulence=integrate(20.0), aod_total=total, aod_dust=polvo)}


@pytest.mark.parametrize("total,polvo,otra", [
    (0.05, 0.01, False), (0.20, 0.18, False), (0.33, 0.30, False), (0.45, 0.42, True),
    (0.60, 0.55, True), (0.30, None, False), (0.60, None, True)])
def test_la_lista_y_el_consejo_dicen_lo_mismo(total, polvo, otra):
    r = _lista(total, polvo)["grande"]
    t = transparencia(aod_total=total, aod_dust=polvo, elevation_m=NERPIO.site_elevation,
                      delta_h_m=NERPIO.delta_h)
    fila = _fila(k_total=t.k_total, angstrom=t.angstrom, dust_alert=t.dust_alert)
    assert r.q_expected >= 1.5                      # por horas, siempre recomendable
    assert (r.verdict == "posible") == otra
    assert ("mejor otra" in r.reason) == otra
    assert fila["resumen"].startswith("las brillantes") == otra
    assert ("another night" in fila["detalle_en"]) == otra


def test_la_regla_es_la_de_la_luna_fuerte():
    """1 mag de fondo son 2,5 veces mas tiempo: 0,385 mag de aerosol en OIII a X = 1,3."""
    assert LUNA_FUERTE_MAG == 1.0
    assert planetary_another_night(10 ** (0.4 * LUNA_FUERTE_MAG))
    assert not planetary_another_night(10 ** (0.4 * LUNA_FUERTE_MAG) - 0.01)


def test_el_tiempo_extra_solo_cuenta_el_aerosol_y_en_su_linea():
    # 0,1451*exp(-1650/7996) + 0,016 = 0,134 de aire limpio, que esta todas las noches.
    assert planetary_time_factor(0.134, 1.0) == pytest.approx(1.0, abs=0.003)
    # 0,30 de aerosol en V, a 1,3 masas de aire: 10^(0,8*0,3*1,3) = 2,05 con polvo neutro.
    assert planetary_time_factor(0.434, 0.0) == pytest.approx(2.05, abs=0.02)
    # El humo quita mas en 500,7 que en 550 nm: (500,7/550)^-1,6 = 1,162.
    assert planetary_time_factor(0.434, 1.6) == pytest.approx(2.05 ** 1.162, abs=0.02)
    assert planetary_time_factor(0.434, 0.0, airmass=2.0) == pytest.approx(3.02, abs=0.03)


def test_solo_cambian_las_de_oiii_y_nunca_sus_horas(monkeypatch):
    densa = _lista(0.60, 0.55)
    monkeypatch.setattr(targets, "planetary_another_night", lambda factor: False)
    sin_regla = _lista(0.60, 0.55)
    assert list(densa) == list(sin_regla)            # el orden de la lista
    for nombre, r in sin_regla.items():
        d = densa[nombre]
        assert (d.q_expected, d.q_conditional, d.trace) == (r.q_expected, r.q_conditional, r.trace)
        assert (d.verdict, d.reason) == (r.verdict, r.reason) or nombre == "grande"
    assert densa["en Ha"].verdict == densa["sin filtro"].verdict == "recomendado"
    assert not densa["en Ha"].another_night and not densa["sin filtro"].another_night
    r = densa["grande"]
    assert r.another_night
    assert r.reason.startswith(f"{r.q_conditional:.1f} h equivalentes en OIII si despeja")


def test_con_poco_polvo_el_consejo_dice_cuanto_tiempo_mas():
    f = _fila(**DUDA)
    normal, bajo = (f"{planetary_time_factor(0.30, 0.5, x):.1f}" for x in (1.3, 2.0))
    assert f["luz"] == AMBAR and f["resumen"] == "las grandes, con más tiempo"
    assert "otra noche" not in f["detalle"] and "another night" not in f["detalle_en"]
    assert f"el polvo pide {normal} veces" in f["detalle"] and f"{bajo} a 30°" in f["detalle"]
    assert f"dust asks for {normal} times" in f["detalle_en"]
    # Sin saber que es polvo no se le llama polvo, ni humo.
    otro = _fila(**{**DUDA, "angstrom": 1.0})
    assert "el aerosol pide" in otro["detalle"] and "polvo" not in otro["detalle"]


def test_con_mal_seeing_no_se_prometen_las_pequenas():
    assert "tienen luz de sobra" in _fila(**DUDA)["detalle"]
    f = _fila(**DUDA, **MAL_SEEING)
    assert "salen blandas" in f["detalle"] and "luz de sobra" not in f["detalle"]
    assert "come out soft" in f["detalle_en"]
    # Ni con calima densa, ni en la mitad con Luna de una noche partida.
    for f in (_fila(**DENSA, **MAL_SEEING), _fila(**_con_luna(3.8, **DUDA, **MAL_SEEING))):
        assert "blandas" in f["detalle"] and "aguantan" not in f["detalle"]
        assert "soft" in f["detalle_en"] and "hold up" not in f["detalle_en"]


def _con_luna(horas_sin, **kw):
    desde = dt.datetime(2026, 12, 28, 18, 30, tzinfo=UTC)
    return dict(moon_illumination=0.9, moon_up=True, sky_mag=18.0, sky_dark=21.75,
                sky_moon=17.4, dark_hours=11.0, moonless_hours=horas_sin,
                moonless=(desde, desde + dt.timedelta(hours=horas_sin)), **kw)


@pytest.mark.parametrize("horas", [3.8, 7.0])
def test_noche_turbia_partida_por_la_luna_dice_cuando(horas):
    """Las dos mitades salen en ambar: sin separarlas hablaba solo la larga."""
    f = _fila(**_con_luna(horas, **DUDA))
    assert f["luz"] == AMBAR and f["resumen"].startswith("sin Luna, de 19:30 a")
    sin, con = f["detalle"].split("CON LUNA:")
    assert "Las grandes salen" in sin and "otra noche" in con
    # Con la calima densa no hay horas buenas, y la culpa no es solo de la Luna.
    f = _fila(**_con_luna(horas, **DENSA))
    assert f["resumen"].startswith("las brillantes") and "el polvo pide" in f["detalle"]


def test_las_veces_del_aerosol_no_callan_las_de_la_luna():
    """Con el cielo a 18,0 el OIII no esta en rojo, pero el tiempo extra no es solo 1,5."""
    luna = dict(moon_up=True, moon_illumination=0.85, sky_mag=18.0)
    f = _fila(**DUDA, **luna)
    assert f["resumen"] == "las grandes, lejos de la Luna"
    assert "la Luna al 85 % pide más" in f["detalle"]
    assert "the Moon at 85 % asks for more" in f["detalle_en"]
    assert "Luna" not in _fila(**DUDA)["detalle"]
    assert "Las grandes salen" not in f["detalle"]
    # Partida: cuando, y sin repetir el parrafo entero en la mitad con Luna.
    partida = _fila(**{**_con_luna(3.8, **DUDA), "sky_moon": 18.0})
    assert partida["resumen"].startswith("sin Luna, de")
    assert partida["detalle"].endswith("CON LUNA: las grandes, lejos de la Luna.")
    assert partida["detalle_en"].endswith("WITH THE MOON: large ones, far from the Moon.")


def test_las_otras_filas_que_nombran_planetarias_dicen_lo_mismo():
    assert "a las grandes dales más tiempo" in _fila("oiii", **DUDA)["detalle"]
    assert "Planetarias brillantes, sí;" in _fila("oiii", **DENSA)["detalle"]
    humo = dict(k_total=0.30, angstrom=1.5)
    assert "solo en lo más alto" in _fila("dual", **humo)["detalle"]
    assert "planetarias grandes, otra noche" in _fila("dual", **{**humo, "k_total": 0.6})["detalle"]


@pytest.mark.parametrize("extra", [{}, MAL_SEEING, "luna"])
def test_con_aire_limpio_no_se_habla_de_aerosol(extra):
    extra = _con_luna(3.8) if extra == "luna" else extra
    for angstrom in (0.5, 1.5):
        con_k = _fila(k_total=0.24, angstrom=angstrom, **extra)
        assert con_k == _fila(k_total=0.14, angstrom=None, **extra)


def test_alerta_sin_dato_de_extincion_no_promete_nada():
    f = _fila(dust_alert=True, k_total=None)
    assert f["resumen"].startswith("las brillantes")
    assert "?" not in f["detalle"] + f["detalle_en"]
