# -*- coding: utf-8 -*-
"""Tests del semaforo de la noche (29-08-2026).

Lo que protegen es que el semaforo SEPA CONTRADECIRSE segun la noche: si con
Luna llena y con Luna nueva pintara lo mismo, seria decoracion. Y que la
contradiccion sea la correcta -- el error tipico de la banda estrecha es dar por
hecho que el OIII hereda el indulto del Halfa, y aqui no lo hereda.
"""

import dataclasses
import datetime as dt
import re

import pytest

from astroweather.advice import (
    AMBAR, ROJO, VERDE, Conditions, _lista, evaluate, limitante,
)

LLENA = dict(moon_illumination=0.97, moon_up=True, sky_mag=17.1,
             seeing_tercile="favorable", seeing_range=(0.7, 1.3),
             k_total=0.20, dark_hours=7.8, open_probability=0.88)
NUEVA = dict(moon_illumination=0.02, moon_up=False, sky_mag=21.7,
             seeing_tercile="normal", seeing_range=(1.2, 1.9),
             k_total=0.16, dark_hours=8.0, open_probability=0.90)


def _luces(**kwargs):
    salida = evaluate(Conditions(**kwargs))
    return {f["clave"]: f["luz"] for f in salida["adquisicion"] + salida["objetos"]}


def test_a_full_moon_hands_the_night_to_halpha_and_takes_it_from_broadband():
    luces = _luces(**LLENA)

    assert luces["rgb"] == ROJO
    assert luces["luminancia"] == ROJO
    assert luces["ha"] == VERDE
    assert luces["ifn"] == ROJO


def test_oiii_does_not_inherit_the_pardon_of_halpha():
    """El error tipico de la banda estrecha, y la razon de que el OIII tenga
    fila propia: cae en el azul, donde Rayleigh va como lambda^-4."""
    luces = _luces(**LLENA)

    assert luces["ha"] == VERDE
    assert luces["oiii"] == ROJO
    # Y el dual, que es medio y medio, queda en ambar por eso mismo.
    assert luces["dual"] == AMBAR


def test_a_new_moon_says_the_opposite():
    luces = _luces(**NUEVA)

    assert luces["rgb"] == VERDE
    assert luces["luminancia"] == VERDE
    assert luces["oiii"] == VERDE
    assert luces["galaxias"] == VERDE


def test_a_full_moon_that_never_rises_is_not_a_problem():
    """La fase sola mandaba a rojo noches limpias: lo que molesta es la Luna
    ARRIBA, y el semaforo tiene que saber la diferencia."""
    arriba = _luces(**{**LLENA, "moon_up": True, "sky_mag": 17.1})
    abajo = _luces(**{**LLENA, "moon_up": False, "sky_mag": 21.6})

    assert arriba["rgb"] == ROJO
    assert abajo["rgb"] == VERDE


CALIMA = dict(dust_alert=True, aod=0.31, k_total=0.45, angstrom=0.5)
HUMO = dict(dust_alert=False, aod=0.25, k_total=0.40, angstrom=1.5)


def test_dust_is_neutral_and_no_filter_dodges_it():
    """Hasta el 28-12-2026 esto exigia OIII rojo e IR verde con calima, "porque el
    aerosol dispersa mas en azul". Eso es el HUMO: el polvo sahariano (alfa 0,4 en
    `extinction.py`) quita casi lo mismo en todas las bandas."""
    luces = _luces(**{**NUEVA, **CALIMA})

    assert {luces[f] for f in ("rgb", "luminancia", "ha", "oiii", "sii", "dual",
                               "ir")} == {AMBAR}


def test_dust_does_not_leave_the_faint_families_green():
    """Con calima el cielo esta OSCURO (el aerosol tapa tambien el fondo natural), asi
    que la puerta de brillo sola pintaba la IFN de "condiciones de sobra"."""
    luces = _luces(**{**NUEVA, **CALIMA})

    assert luces["ifn"] == ROJO
    assert luces["reflexion"] == luces["galaxias"] == AMBAR


def test_smoke_is_what_punishes_the_blue():
    fila = _fila("oiii", **{**NUEVA, **HUMO})

    assert fila["luz"] == AMBAR and "humo" in fila["resumen"]
    assert _luces(**{**NUEVA, **HUMO})["ha"] == VERDE


def test_the_seeing_decides_the_planets_and_the_moon_does_not():
    malo = _luces(**{**LLENA, "seeing_tercile": "desfavorable",
                     "seeing_range": (2.4, 3.9)})
    bueno = _luces(**LLENA)

    assert malo["planetaria"] == ROJO
    # Con Luna llena y seeing bueno la planetaria sigue verde: no vive del fondo.
    assert bueno["planetaria"] == VERDE


def test_clusters_are_stars_not_a_surface():
    """`SKY_GATE` mide cuanto fondo aguanta una SUPERFICIE, y un globular
    brillante se saca con Luna llena. Pasarlos por esa puerta los pintaba en
    rojo, y eso es falso."""
    luces = _luces(**LLENA)

    assert luces["cumulos"] == AMBAR
    assert luces["galaxias"] == ROJO      # esa si es superficie


def test_emission_is_amber_because_the_two_filters_disagree():
    """La fila que cruza las dos: en Halfa verde y en OIII rojo, asi que la
    familia entera queda en 'si, pero solo por un canal'."""
    salida = evaluate(Conditions(**LLENA))
    emision = next(f for f in salida["objetos"] if f["clave"] == "emision")

    assert emision["luz"] == AMBAR
    assert "Hα" in emision["resumen"]


def test_every_light_carries_its_numbers():
    """Un veredicto sin su cuenta no se puede discutir."""
    salida = evaluate(Conditions(**LLENA))
    for fila in salida["adquisicion"] + salida["objetos"]:
        assert fila["luz"] in (VERDE, AMBAR, ROJO)
        assert fila["resumen"] and fila["detalle"]
        assert any(c.isdigit() for c in fila["detalle"]), fila["clave"]
        assert "\n" not in fila["detalle"], "el detalle va en una linea"


def test_the_equipment_warnings_only_appear_when_measured():
    """Sin sensores no se inventan avisos; con ellos, salen con su numero."""
    sin = evaluate(Conditions(**LLENA))["avisos"]
    con = evaluate(Conditions(**{**LLENA, "dew_margin": 0.6, "wind": 9.0}))["avisos"]

    assert sin == []
    claves = {a["clave"]: a["luz"] for a in con}
    assert claves["rocio"] == ROJO
    assert claves["viento"] == ROJO


def test_the_headline_names_what_to_do_and_what_not_to():
    resumen = evaluate(Conditions(**LLENA))["resumen"]

    assert "Hα" in resumen
    assert "RGB" in resumen           # sin destrozar las siglas


def test_every_row_is_always_present():
    """Ensenar solo lo que va mal es mas corto y menos util: quien mira esto
    esta decidiendo un plan y necesita ver tambien lo que si puede hacer."""
    for condiciones in (LLENA, NUEVA):
        salida = evaluate(Conditions(**condiciones))
        assert len(salida["adquisicion"]) == 9      # + fotometria, 26-09-2026
        assert len(salida["objetos"]) == 9      # + transitos y variables, 26-09-2026


def test_infrared_is_green_exactly_when_there_is_something_to_get_through():
    """El IR gana con Luna (la calima, no: el polvo es neutro). Sin nada de eso su
    ventaja desaparece, y decir que siempre es buena idea seria vender humo."""
    from astroweather.advice import Conditions, evaluate, VERDE, AMBAR

    def luz(**kw):
        salida = evaluate(Conditions(**kw))
        return next(f for f in salida["adquisicion"] if f["clave"] == "ir")["luz"]

    assert luz(**LLENA) == VERDE                                   # Luna alta
    assert luz(**NUEVA) == AMBAR                                   # nada que atravesar


def test_the_limiting_factor_names_a_tile_of_the_summary():
    """La casilla que la pagina pinta en rojo sale de aqui, para que no pueda
    discrepar del semaforo."""
    from astroweather.advice import Conditions, evaluate

    assert evaluate(Conditions(**LLENA))["limitante"] == "luna"
    assert evaluate(Conditions(**NUEVA))["limitante"] is None
    assert evaluate(Conditions(**{**NUEVA, "dust_alert": True,
                                 "aod": 0.31}))["limitante"] == "transparencia"
    assert evaluate(Conditions(**{**NUEVA, "seeing_tercile": "desfavorable"}
                               ))["limitante"] == "seeing"


def test_the_headline_lists_every_green_not_a_sample():
    """Si el resumen no es exhaustivo no es un resumen, es una muestra: obliga
    a abrir las dos filas para saber si te has perdido algo."""
    from astroweather.advice import Conditions, evaluate, VERDE

    salida = evaluate(Conditions(**LLENA))
    verdes = [f["etiqueta"] for f in salida["adquisicion"] + salida["objetos"]
              if f["luz"] == VERDE]

    for etiqueta in verdes:
        assert etiqueta.lower() in salida["resumen"].lower(), etiqueta


def _fila(clave, **kw):
    salida = evaluate(Conditions(**kw))
    return next(f for f in salida["adquisicion"] + salida["objetos"]
                if f["clave"] == clave)


def test_photometry_asks_for_a_stable_sky_not_a_dark_one():
    """La Luna llena tumba la banda ancha pero NO la fotometria de estrellas
    brillantes: se mide contra comparativas del mismo campo. Lo que si la
    tumba son las nubes a ratos, que no atenuan igual a todas."""
    assert _fila("rgb", **LLENA)["luz"] == ROJO
    assert _fila("fotometria", **LLENA)["luz"] == AMBAR
    assert _fila("fotometria", **NUEVA)["luz"] == VERDE
    assert _fila("fotometria", **{**NUEVA, "open_probability": 0.4})["luz"] == ROJO


def test_dust_allows_differential_but_not_absolute_photometry():
    fila = _fila("fotometria", **{**NUEVA, "dust_alert": True, "k_total": 0.40})
    assert fila["luz"] == AMBAR
    assert "absoluta" in fila["resumen"]


def test_poor_seeing_warns_about_scintillation_on_bright_stars():
    fila = _fila("fotometria", **{**NUEVA, "seeing_tercile": "desfavorable"})
    assert fila["luz"] == AMBAR
    assert "centelleo" in fila["resumen"]


def test_a_transit_needs_it_whole():
    """Un hueco en la entrada o la salida deja el ajuste sin atar; una noche
    corta puede no tener sitio para tránsito y linea base."""
    assert _fila("transitos", **NUEVA)["luz"] == VERDE
    assert _fila("transitos", **{**NUEVA, "open_probability": 0.4})["luz"] == ROJO
    assert _fila("transitos", **{**NUEVA, "open_probability": 0.55})["luz"] == AMBAR
    assert _fila("transitos", **{**NUEVA, "dark_hours": 3.5})["luz"] == AMBAR
    # La Luna no cambia el brillo de una anfitriona brillante.
    assert _fila("transitos", **LLENA)["luz"] == VERDE


def test_slow_variables_survive_a_broken_night_and_fast_ones_do_not():
    fila = _fila("variables", **{**NUEVA, "open_probability": 0.4})
    assert fila["luz"] == AMBAR
    assert "lentas" in fila["resumen"]
    assert _fila("variables", **NUEVA)["luz"] == VERDE
    assert _fila("variables", **LLENA)["resumen"] == "las débiles no"


# --------------------------------------------- LA NOCHE PARTIDA POR LA LUNA ---
UTC = dt.timezone.utc
# La noche real del 28-12-2026: la Luna (69 %) sale a las 23:21 de Nerpio.
PARTIDA = dict(moon_illumination=0.69, moon_up=True, moon_altitude_max=54.0,
               sky_mag=20.12, sky_dark=21.75, sky_moon=19.06,
               moonless=(dt.datetime(2026, 12, 28, 18, 31, tzinfo=UTC),
                         dt.datetime(2026, 12, 28, 22, 21, tzinfo=UTC)),
               moonless_hours=3.8, dark_hours=11.3, k_total=0.165,
               seeing_tercile="normal", seeing_range=(1.0, 1.6), open_probability=0.9)


def test_a_split_night_says_when_and_not_just_what():
    """Se publico "luminancia, OIII e IFN: hoy no" con 3,8 h a 21,75 mag/arcsec²."""
    salida = evaluate(Conditions(**PARTIDA))
    filas = {f["clave"]: f for f in salida["adquisicion"] + salida["objetos"]}

    for clave in ("rgb", "luminancia", "oiii", "galaxias", "reflexion", "ifn"):
        assert filas[clave]["luz"] == AMBAR, clave
        assert "19:31 a 23:21" in filas[clave]["resumen"], clave      # hora de Nerpio
    assert filas["ha"]["luz"] == VERDE and "con Luna" in filas["ha"]["resumen"]
    assert salida["resumen"].startswith("Sin Luna de 19:31 a 23:21")
    assert "uminancia" not in salida["resumen"].split("Hoy no")[-1] or \
        "Hoy no" not in salida["resumen"]


def test_a_moonless_spell_too_short_does_not_change_the_plan():
    corta = {**PARTIDA, "moonless_hours": 0.7}
    assert _fila("luminancia", **corta)["luz"] == ROJO
    assert "Sin Luna de" not in evaluate(Conditions(**corta))["resumen"]


def test_a_night_almost_free_of_moon_is_green():
    assert _fila("luminancia", **{**PARTIDA, "moonless_hours": 9.5})["luz"] == VERDE


def test_the_moonless_spell_warns_when_it_is_the_cloudy_part():
    fila = _fila("luminancia", **{**PARTIDA, "moonless_hours": 9.5,
                                  "moonless_usable": 0.2})
    assert fila["luz"] == AMBAR and "20 %" in fila["detalle"]


def test_the_moon_is_not_the_limit_of_a_night_it_barely_touches():
    assert evaluate(Conditions(**PARTIDA))["limitante"] == "luna"
    assert evaluate(Conditions(**{**PARTIDA, "moonless_hours": 9.5}))["limitante"] is None


@pytest.mark.parametrize("sky", [17.0, 18.0, 19.0, 19.9, 20.3, 20.65, 20.8, 21.2])
@pytest.mark.parametrize("illumination", [0.3, 0.5, 0.6, 0.9])
def test_galaxies_are_never_greener_than_the_luminance_they_need(sky, illumination):
    """Publicado el 28-12-2026: galaxias verde con RGB y luminancia en ambar."""
    luces = _luces(**{**LLENA, "moon_illumination": illumination, "sky_mag": sky})
    orden = [VERDE, AMBAR, ROJO]
    assert orden.index(luces["galaxias"]) >= orden.index(luces["rgb"])


def test_crossing_one_percent_of_phase_changes_nothing():
    """Con el corte en la fase, del 54,9 al 55,0 % cambiaban ocho filas."""
    noche = {**LLENA, "sky_mag": 20.8}
    assert _luces(**{**noche, "moon_illumination": 0.549}) == \
        _luces(**{**noche, "moon_illumination": 0.551})


def test_oiii_is_judged_through_its_filter():
    """La misma puerta y el mismo factor que `targets`: a 18,3 aguanta, a 17,1 no."""
    assert _fila("oiii", **{**LLENA, "sky_mag": 18.3})["luz"] == AMBAR
    assert _fila("oiii", **{**LLENA, "sky_mag": 17.1})["luz"] == ROJO


def test_the_time_penalty_is_the_ratio_of_backgrounds():
    """20,1 contra 21,7 son 1,6 mag: 10^(0,4 * 1,6) = 4,4 veces."""
    fila = _fila("luminancia", **{**LLENA, "sky_mag": 20.1})
    assert re.search(r"unas 4\b", fila["detalle"])
    assert "Apilar no" not in fila["detalle"]


# --------------------------------------------------------- CLAROS Y OBJETIVOS ---
def test_two_clear_hours_are_not_a_night_for_a_transit():
    """`open_probability` es la mejor ventana de 2 h: con 0,85 y nueve horas cubiertas
    salia "cielo estable, noche para una curva"."""
    corta = {**NUEVA, "clear_run_hours": 2.0}
    assert _fila("transitos", **corta)["luz"] == ROJO
    assert _fila("variables", **corta)["luz"] == AMBAR
    assert _fila("fotometria", **corta)["luz"] == AMBAR
    assert _fila("transitos", **{**NUEVA, "clear_run_hours": 8.0})["luz"] == VERDE


def test_a_closed_night_raises_the_cloud_warning_to_red():
    avisos = {a["clave"]: a["luz"]
              for a in evaluate(Conditions(**{**NUEVA, "open_probability": 0.1}))["avisos"]}
    assert avisos["nubes"] == ROJO


def test_planetary_imaging_needs_something_to_point_at():
    """El titular decia a la vez "adelante con planetaria" y "hoy no: planetas"."""
    nada = {**LLENA, "moon_altitude_max": 12.0, "planets_up": ()}
    luces = _luces(**nada)
    assert luces["planetaria"] == luces["planetas"] == ROJO
    # Una Luna nueva alta no es un objetivo.
    assert _luces(**{**nada, "moon_altitude_max": 60.0,
                     "moon_illumination": 0.01})["planetas"] == ROJO


def test_planetary_nebulae_follow_oiii():
    assert _luces(**LLENA)["oiii"] == ROJO
    assert _luces(**LLENA)["planetarias"] == AMBAR


def test_planets_are_named_in_english_and_with_their_hour():
    fila = _fila("planetas", **{**LLENA, "planets_up": (
        ("Júpiter", 65.0, dt.datetime(2026, 12, 29, 3, 10, tzinfo=UTC)),)})
    assert "Júpiter (65° a las 04:10)" in fila["detalle"]
    assert "Jupiter (65° at 04:10)" in fila["detalle_en"]


def test_infrared_talks_about_what_a_silicon_sensor_sees():
    for noche in (LLENA, NUEVA, {**NUEVA, "humidity": 95.0}, {**NUEVA, **CALIMA}):
        detalle = _fila("ir", **noche)["detalle"]
        assert "banda J" not in detalle and "filtro llega" not in detalle


def test_every_condition_has_a_consumer():
    """Un campo que nadie lee es un dato que se calcula para nada, o un nombre mal
    escrito en quien lo rellena."""
    import inspect
    from astroweather import advice
    fuente = inspect.getsource(advice)
    for campo in dataclasses.fields(Conditions):
        assert re.search(rf"\b(?:c|self)\.{campo.name}\b", fuente), campo.name


@pytest.mark.parametrize("humidity", [70.0, 85.0, 95.0])
def test_filter_and_object_agree_on_humidity(humidity):
    luces = _luces(**{**NUEVA, "humidity": humidity})
    assert luces["luminancia"] == luces["ifn"] == luces["galaxias"]
    assert luces["luminancia"] == (AMBAR if humidity > 92 else VERDE)


def test_the_plan_names_only_what_the_moon_forbids():
    """Con once nombres el titular no se leia: los que solo mejoran van en su fila."""
    plan = evaluate(Conditions(**PARTIDA))["resumen"].split(".")[0]
    assert "OIII" in plan and "Luminancia" in plan and "galaxias" in plan
    assert "cúmulos" not in plan and "Fotometría" not in plan


def test_with_smoke_the_dark_hours_are_not_sold_to_the_blue():
    """05-10-2026: RGB y OIII en ambar por el humo, y el Hα mandaba darles la noche."""
    luces = _luces(**{**NUEVA, **HUMO})
    assert (luces["ha"], luces["sii"], luces["dual"]) == (VERDE, VERDE, AMBAR)
    for clave in ("ha", "sii"):
        detalle = _fila(clave, **{**NUEVA, **HUMO})["detalle"]
        assert "banda ancha" not in detalle


def test_a_red_ifn_does_not_say_go_ahead_with_the_bright():
    fila = _fila("ifn", **{**NUEVA, **HUMO})
    assert fila["luz"] == ROJO and "sí." not in fila["detalle"]
    assert "yes." not in fila["detalle_en"]


def test_the_list_says_e_before_an_i():
    assert _lista(["galaxias", "IFN"]) == "galaxias e IFN"
    assert _lista(["galaxias", "cúmulos"]) == "galaxias y cúmulos"
    assert _lista(["a", "IFN"], en=True) == "a and IFN"


POLVO_CALLADO = dict(k_total=0.294, dust_alert=False, angstrom=0.48)


def _partida(horas_sin, oscuras=11.0, **kw):
    """Noche que empieza sin Luna y la tiene fuerte el resto."""
    desde = dt.datetime(2026, 12, 28, 18, 30, tzinfo=dt.timezone.utc)
    return {**NUEVA, "moon_illumination": 0.70, "moon_up": True, "sky_mag": 21.7,
            "sky_dark": 21.75, "sky_moon": 19.1, "dark_hours": oscuras,
            "moonless": (desde, desde + dt.timedelta(hours=horas_sin)),
            "moonless_hours": horas_sin, **kw}


@pytest.mark.parametrize("extra", [
    HUMO, POLVO_CALLADO, dict(humidity=95.0),
    dict(moon_up=True, moon_illumination=0.35, sky_mag=21.0)])
def test_dual_band_is_never_greener_than_its_weak_channel(extra):
    luces = _luces(**{**NUEVA, **extra})
    assert luces["oiii"] == AMBAR and luces["dual"] == AMBAR


def test_dust_below_the_alert_is_still_dust():
    """AOD 0,14 casi todo polvo: la alerta (0,15) calla y se escribia "humo, no polvo"."""
    for clave in ("rgb", "oiii", "planetarias", "emision", "dual"):
        fila = _fila(clave, **{**NUEVA, **POLVO_CALLADO})
        assert fila["luz"] == AMBAR, clave
        assert "humo" not in fila["detalle"] and "haze" not in fila["detalle_en"], clave


def test_a_thin_crescent_does_not_touch_the_ifn():
    luces = _luces(**{**NUEVA, "moon_up": True, "moon_illumination": 0.05, "sky_mag": 21.7})
    assert luces["ifn"] == luces["reflexion"] == VERDE


@pytest.mark.parametrize("horas", [0.0, 1.0])
def test_an_empty_moonless_spell_is_never_announced(horas):
    for f in evaluate(Conditions(**_partida(horas)))["adquisicion"]:
        assert "Sin Luna de" not in f["detalle"], f["clave"]


def test_infrared_says_when_and_yields_when_the_moon_hardly_shows():
    assert _fila("ir", **_partida(5.0))["resumen"] == "para las horas con Luna"
    assert _fila("ir", **_partida(9.5))["luz"] == AMBAR


def test_the_limiting_factor_does_not_jump_at_half_the_night():
    """La mediana de toda la noche pasa de 19,1 a 21,75 al cruzar la mitad."""
    for horas in (5.4, 5.6, 6.0):
        c = Conditions(**_partida(horas, seeing_tercile="desfavorable"))
        assert limitante(c) == "luna", horas


def test_the_clear_spell_quoted_for_the_moonless_hours_falls_inside_them():
    """28-12-2026: "SIN LUNA, de 19:31 a 23:21: el claro va de 22:00 a 06:50"."""
    base = _partida(8.0, oscuras=11.0)
    desde = base["moonless"][0]
    claro = (desde + dt.timedelta(hours=1), desde + dt.timedelta(hours=11))
    sin = Conditions(**base, clear_run=claro, clear_run_hours=10.0).sin_luna()
    assert sin.clear_run == (claro[0], base["moonless"][1])
    fuera = (desde + dt.timedelta(hours=9), desde + dt.timedelta(hours=11))
    sin = Conditions(**base, clear_run=fuera, clear_run_hours=2.0).sin_luna()
    assert sin.clear_run is None


def test_the_moonless_half_never_quotes_the_phase_of_the_moon():
    for f in evaluate(Conditions(**_partida(5.0)))["adquisicion"]:
        sin = f["detalle"].partition("SIN LUNA")[2].partition("CON LUNA")[0]
        assert "70 %" not in sin, f["clave"]


@pytest.mark.parametrize("sky,moon", [(21.3, 0.26), (20.9, 0.35), (20.3, 0.5), (19.0, 0.7)])
def test_technique_and_family_give_the_same_light_under_the_moon(sky, moon):
    fila = {**NUEVA, "moon_up": True, "moon_illumination": moon, "sky_mag": sky}
    luces = _luces(**fila)
    assert luces["luminancia"] == luces["reflexion"] and luces["rgb"] == luces["galaxias"]
    for clave in ("rgb", "luminancia"):
        assert "sin Luna que" not in _fila(clave, **fila)["detalle"]


def test_a_moon_that_costs_nothing_is_not_the_limit():
    c = Conditions(**{**NUEVA, "moon_up": True, "moon_illumination": 0.26, "sky_mag": 21.6})
    assert limitante(c) is None
    assert limitante(dataclasses.replace(c, sky_mag=21.3)) == "luna"


def test_an_unknown_extinction_is_not_printed_as_a_question_mark():
    assert "k=?" not in _fila("oiii", **{**NUEVA, "k_total": None})["detalle"]


@pytest.mark.parametrize("aire", [HUMO, POLVO_CALLADO, dict(k_total=0.45, dust_alert=True)])
def test_emission_is_never_a_no_while_halpha_works(aire):
    """Luna llena y humo: "Adelante con Hα... Hoy no: nebulosas de emisión"."""
    luces = _luces(**{**LLENA, **aire})
    assert luces["oiii"] == ROJO and luces["emision"] == AMBAR


@pytest.mark.parametrize("horas,oscuras", [(2.8, 5.3), (2.5, 11.3)])
def test_a_clear_night_never_mentions_cloud_because_of_the_moon(horas, oscuras):
    base = _partida(horas, oscuras=oscuras)
    desde = base["moonless"][0]
    base.update(clear_run=(desde, desde + dt.timedelta(hours=oscuras)), clear_run_hours=oscuras)
    for clave in ("fotometria", "variables"):
        fila = _fila(clave, **base)
        assert "claro seguido" not in fila["detalle"], clave
        assert fila["resumen"].startswith("sin Luna"), clave


def test_dust_is_not_charged_with_the_clean_air():
    """k = 0,45 son 0,13 de aire limpio y 0,32 de polvo: 25 %, no 34."""
    assert "25 %" in _fila("rgb", **{**NUEVA, "k_total": 0.45, "dust_alert": True})["detalle"]


def test_luminance_has_no_blue_channel_to_advise_about():
    for aire in (HUMO, dict(k_total=0.45, dust_alert=True)):
        fila = _fila("luminancia", **{**NUEVA, **aire})
        assert "canal azul" not in fila["detalle"] and "calibra" not in fila["detalle"]
        assert "Luna" not in fila["detalle"]


def test_the_headline_does_not_reserve_a_cloudy_spell():
    resumen = evaluate(Conditions(**_partida(3.8, moonless_usable=0.10)))
    assert "nublado (10 %" in resumen["resumen"] and "resérvalo" not in resumen["resumen"]
    assert "cloudy (10 %" in resumen["resumen_en"]


def test_a_red_light_shows_the_decimal_that_explains_it():
    """20-08-2026: "pide 20.9 y hay 20.9", en rojo."""
    noche = {**NUEVA, "moon_up": True, "moon_illumination": 0.57, "sky_mag": 20.86}
    assert _fila("reflexion", **noche)["resumen"] == "pide 20.9 y hay 20.86"
    assert "20.86" in _fila("luminancia", **noche)["detalle"]
    assert _fila("reflexion", **{**noche, "sky_mag": 20.896})["resumen"] == "pide 20.9 y hay 20.89"


def test_a_short_clear_spell_is_not_sold_as_a_long_series():
    """28-12-2026: "el claro va de 22:00 a 23:21 (1,4 h). Es la noche de las series"."""
    base = _partida(3.8)
    desde = base["moonless"][0]
    base.update(clear_run=(desde + dt.timedelta(hours=2.4), desde + dt.timedelta(hours=11)),
                clear_run_hours=8.6)
    for clave in ("variables", "fotometria"):
        detalle = _fila(clave, **base)["detalle"]
        assert "(1.4 h" in detalle, clave
        assert "series continuas" not in detalle and "Sin nubes a ratos" not in detalle, clave


def test_no_clear_spell_is_never_a_green_light():
    """Sin claro en las horas sin Luna, fotometria decia "estable, y esta noche lo parece"."""
    from astroweather.advice import _fotometria, _variables
    ocaso = dt.datetime(2026, 12, 28, 18, 30, tzinfo=dt.timezone.utc)
    for claro in (None, (ocaso, ocaso + dt.timedelta(minutes=2))):
        noche = Conditions(**{**NUEVA, "dark_hours": 3.8, "clear_run": claro,
                              "clear_run_hours": 5.0})
        for fila in (_fotometria(noche), _variables(noche)):
            assert fila["luz"] == AMBAR and "ningún claro" in fila["detalle"], fila


@pytest.mark.parametrize("fase", [0.10, 0.26])
@pytest.mark.parametrize("sin_luna,hasta", [((2.5, 11.0), 4.5), ((3.2, 11.5), 3.2)])
def test_a_harmless_moon_does_not_shorten_the_clear_spell(fase, sin_luna, hasta):
    """Una Luna que no molesta partia la noche y el claro de 4,5 h se publicaba de 2."""
    ocaso = dt.datetime(2026, 12, 28, 18, 30, tzinfo=dt.timezone.utc)
    mas = lambda h: ocaso + dt.timedelta(hours=h)
    noche = {**NUEVA, "moon_illumination": fase, "moon_up": True, "sky_mag": 21.7,
             "sky_dark": 21.75, "sky_moon": 21.6, "dark_hours": 11.5,
             "moonless": (mas(sin_luna[0]), mas(sin_luna[1])),
             "moonless_hours": sin_luna[1] - sin_luna[0],
             "clear_run": (ocaso, mas(hasta)), "clear_run_hours": hasta}
    for clave in ("variables", "fotometria"):
        fila = _fila(clave, **noche)
        assert fila["luz"] == VERDE and f"({hasta:.1f} h" in fila["detalle"], fila


def test_a_cloudy_headline_says_whether_to_bother_and_with_what():
    """24-11-2026: con un 0 % decia "plan corto y tomas cortas"."""
    noche = {**NUEVA, "moon_up": True, "moon_illumination": 1.0, "sky_mag": 16.6}
    perdida = evaluate(Conditions(**{**noche, "open_probability": 0.0}))["resumen"]
    dudosa = evaluate(Conditions(**{**noche, "open_probability": 0.35}))["resumen"]
    assert perdida.startswith("No cuentes con esta noche (0 %") and "plan corto" not in perdida
    assert "plan corto" in dudosa
    for titular in (perdida, dudosa):
        assert "Si abre un rato: Hα" in titular and "Luminancia" not in titular
