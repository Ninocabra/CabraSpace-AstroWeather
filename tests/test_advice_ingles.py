"""El panel ingles tiene que estar EN INGLES, incluido lo que redacta el motor.

La pagina traducia sus rotulos pero el contenido de "Que hacer esta noche" viaja
ya redactado dentro del JSON, asi que hasta el 31-08-2026 la version inglesa
enseñaba consejos en castellano. Traducir aguas abajo no era posible: el texto
lleva los numeros de la noche dentro, y recomponer la frase en el navegador
seria la misma frase calculada en dos sitios con dos reglas.

Estos tests barren MUCHAS noches distintas a proposito: cada rama de cada regla
redacta su propio texto, y una rama sin traducir solo aparece la noche en que se
dispara. Un unico caso de ejemplo no habria cazado nada.
"""

import datetime as dt
import itertools

import pytest

from astroweather.advice import Conditions, evaluate


def _noches():
    """Combinaciones que recorren las ramas de las 15 reglas."""
    for luna, cielo, seeing, polvo, hum, rocio, viento, oscuras in itertools.product(
            (0.0, 0.6, 0.95), (17.5, 21.4), ("favorable", "desfavorable"),
            (False, True), (40.0, 95.0), (1.0, 12.0), (1.0, 9.0), (3.0, 8.0)):
        yield Conditions(
            moon_illumination=luna, moon_altitude_max=40.0, moon_up=luna > 0.0,
            sky_mag=cielo, seeing_tercile=seeing, seeing_range=(0.9, 1.6),
            aod=0.3 if polvo else 0.05, k_total=0.4 if polvo else 0.2,
            dust_alert=polvo, open_probability=0.4, dark_hours=oscuras,
            humidity=hum, dew_margin=rocio, wind=viento,
            planets_up=[("Marte", 45.0)])



def _noches_partidas():
    """Las ramas nuevas del 28-12-2026: Luna a medias, humo, claros cortos y viento."""
    desde = dt.datetime(2026, 12, 28, 18, 31, tzinfo=dt.timezone.utc)
    for luna, horas, usable, turbio, claro, abierta in itertools.product(
            (0.3, 0.7), (0.7, 3.8, 9.5), (0.2, 0.9), (None, "polvo", "humo"),
            (2.0, 9.0), (0.4, 0.9)):
        yield Conditions(
            moon_illumination=luna, moon_altitude_max=50.0, moon_up=True,
            sky_mag=20.1, sky_dark=21.75, sky_moon=19.1,
            moonless=(desde, desde + dt.timedelta(hours=horas)), moonless_hours=horas,
            moonless_usable=usable, seeing_tercile="normal", seeing_range=(0.9, 1.6),
            aod=0.3 if turbio else 0.05, k_total=0.4 if turbio else 0.17,
            dust_alert=turbio == "polvo", angstrom=0.5 if turbio == "polvo" else 1.5,
            open_probability=abierta, dark_hours=11.3, clear_run_hours=claro,
            clear_run=(desde, desde + dt.timedelta(hours=claro)),
            planets_up=(("Júpiter", 65.0, desde),))


# Repartidas entre las de siempre: varias pruebas miran solo las primeras.
CASOS = [c for par in itertools.zip_longest(_noches(), _noches_partidas())
         for c in par if c is not None]


def test_hay_bastantes_noches_que_barrer():
    """Si el barrido se queda corto, los demas tests dejan de proteger."""
    assert len(CASOS) > 200


@pytest.mark.parametrize("c", CASOS)
def test_ninguna_fila_sale_sin_ingles(c):
    salida = evaluate(c)
    for fila in salida["adquisicion"] + salida["objetos"] + salida["avisos"]:
        assert fila["etiqueta_en"], fila["clave"]
        assert fila["resumen_en"], fila["clave"]
        assert fila["detalle_en"], fila["clave"]
        # Sin entrada en ETIQUETAS_EN la etiqueta cae al castellano y el
        # test de arriba no lo ve (26-09-2026: "tránsitos de exoplanetas").
        if fila["clave"] not in ("ha", "oiii", "sii", "dual"):
            assert fila["etiqueta_en"] != fila["etiqueta"], fila["clave"]


@pytest.mark.parametrize("c", CASOS[:64])
def test_el_ingles_no_es_el_castellano_copiado(c):
    """Una traduccion olvidada que copie el original pasaria el test de arriba."""
    salida = evaluate(c)
    for fila in salida["adquisicion"] + salida["objetos"] + salida["avisos"]:
        assert fila["detalle_en"] != fila["detalle"], fila["clave"]


@pytest.mark.parametrize("c", CASOS[:64])
def test_el_titular_tambien_viaja_en_ingles(c):
    salida = evaluate(c)
    assert salida["resumen_en"]
    assert salida["resumen_en"] != salida["resumen"]


def test_las_referencias_llevan_las_dos_versiones():
    for ref in evaluate(CASOS[0])["referencias"]:
        assert ref["tema_en"] and ref["dice_en"]
        assert ref["dice_en"] != ref["dice"]


@pytest.mark.parametrize("c", CASOS[:32])
def test_el_titular_ingles_nombra_lo_mismo_que_el_castellano(c):
    """Los dos titulares salen de los MISMOS semaforos.

    No se comparan palabras -- son idiomas distintos -- sino la estructura: si
    uno dice "hoy no" el otro tambien, porque la lista de rojos es la misma.
    """
    salida = evaluate(c)
    assert ("Hoy no:" in salida["resumen"]) == ("Not today:" in salida["resumen_en"])


# Palabras que solo existen en el lado castellano y que NO pueden aparecer en la
# prosa inglesa. "desfavorable" se colo de verdad: el tercil del seeing es un
# valor interno en castellano y "favorable" se escribe casi igual en los dos
# idiomas, asi que disimulaba a sus dos hermanos.
CASTELLANAS = ("desfavorable", "sin dato", "desconocido", "sin banda",
               "la Luna", " el cielo", "noche", "Júpiter", " de la ", " hora ")


@pytest.mark.parametrize("c", CASOS[:96])
def test_no_se_cuela_castellano_en_el_ingles(c):
    salida = evaluate(c)
    todo = salida["adquisicion"] + salida["objetos"] + salida["avisos"]
    for fila in todo:
        texto = (fila["resumen_en"] + " " + fila["detalle_en"]).lower()
        for palabra in CASTELLANAS:
            assert palabra.lower() not in texto, (fila["clave"], palabra)
