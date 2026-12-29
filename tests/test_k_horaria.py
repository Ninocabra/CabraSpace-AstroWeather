# -*- coding: utf-8 -*-
"""La extincion de CADA HORA llega a la fisica, y no la mediana de la noche.

Hasta el 01-09-2026 `evaluate_night` calculaba UNA transparencia con la mediana
de la noche. Desde el 29-12-2026 la k de la hora entra solo en la perdida por
masa de aire: la luz de la Luna va con la k de serie, porque contra el fotometro
la de la hora empeora (0,157 -> 0,178 mag). Las cifras de abajo son de antes de
eso. La perdida es exponencial en k, asi que colapsar a la mediana no es "aproximado":
por Jensen no da lo mismo ni de lejos. Medido con una rampa de AOD 0,05 -> 0,35
de la misma mediana que un 0,20 plano, 35 objetos del catalogo se mueven una
mediana del 3,1 % y hasta un 19 %, EN LAS DOS DIRECCIONES -- ganan los que
tienen su ventana en la parte limpia y pierden los que la tienen en la sucia.
Esa es exactamente la informacion que la mediana borraba.

El dato existia desde el 31-08: `queries.night_series` lo publicaba y `_hour` lo
sacaba a la web hora a hora. Lo que seguia comiendose la mediana era el modelo.
"""

import datetime as dt
import statistics

import astropy.units as u
import pytest
from astropy.coordinates import AltAz, SkyCoord
from astropy.time import Time

from astroweather.ephem import location, moon_positions, night_for
from astroweather.hourly import at_times
from astroweather.seeing import integrate
from astroweather.site import NERPIO
from astroweather.skymodel import predict
from astroweather.targets import CATALOGUE, Target, evaluate_night

UTC = dt.timezone.utc
NEW_MOON = dt.datetime(2026, 9, 11, tzinfo=UTC)


@pytest.fixture(scope="module")
def noche():
    times = night_for(NEW_MOON).hours(60)
    return times, len(times)


def _serie(times, valores):
    return {t: {"aod_total": v, "aod_dust": None, "jet_speed": None}
            for t, v in zip(times, valores)}


def _correr(times, serie=None, aod_total=0.20):
    return {r.target.name: r.q_conditional for r in evaluate_night(
        CATALOGUE, times, usable_probability=[0.8] * len(times),
        turbulence=integrate(20.0), aod_total=aod_total, aod_dust=0.02,
        serie=serie)}


# --------------------------------------------------------------------------
# El ayudante: interpolar, sostener los bordes y no inventarse zonas horarias
# --------------------------------------------------------------------------

def test_interpola_linealmente_entre_muestras_horarias():
    """A mitad de camino entre dos muestras, el valor de en medio.

    La rejilla de la noche va a diez minutos dentro de la oscuridad y las
    muestras del archivo son horarias: sin interpolar, cada cambio de hora mete
    un escalon que el aerosol no tiene.
    """
    base = dt.datetime(2026, 9, 1, 22, tzinfo=UTC)
    serie = _serie([base, base + dt.timedelta(hours=1)], [0.10, 0.20])
    medio = base + dt.timedelta(minutes=30)
    assert at_times(serie, "aod_total", [medio])[0] == pytest.approx(0.15)


def test_fuera_del_tramo_se_sostiene_el_extremo_y_no_se_extrapola():
    """Prolongar la recta se va a AOD negativo, que no significa nada."""
    base = dt.datetime(2026, 9, 1, 22, tzinfo=UTC)
    serie = _serie([base, base + dt.timedelta(hours=1)], [0.30, 0.10])
    antes = base - dt.timedelta(hours=5)
    despues = base + dt.timedelta(hours=5)
    assert at_times(serie, "aod_total", [antes, despues]) == [0.30, 0.10]


def test_lo_ingenuo_se_lee_como_utc_y_no_como_hora_local():
    """`datetime.timestamp()` sobre un naive asume la zona de la maquina.

    En Nerpio son dos horas en verano: sobre una serie horaria, dos muestras
    enteras de deslizamiento, y en silencio.
    """
    base = dt.datetime(2026, 9, 1, 22, tzinfo=UTC)
    serie = _serie([base, base + dt.timedelta(hours=1)], [0.10, 0.20])
    ingenuo = dt.datetime(2026, 9, 1, 22, 30)
    assert at_times(serie, "aod_total", [ingenuo])[0] == pytest.approx(0.15)


def test_sin_muestras_del_campo_devuelve_la_mediana_declarada():
    """La serie ANADE resolucion; cuando no la hay, se publica lo de siempre."""
    base = dt.datetime(2026, 9, 1, 22, tzinfo=UTC)
    serie = _serie([base], [0.10])                 # trae aod_total, no aod_dust
    assert at_times(serie, "aod_dust", [base], fallback=0.03) == [0.03]
    assert at_times({}, "aod_total", [base], fallback=0.07) == [0.07]


# --------------------------------------------------------------------------
# El modelo: que la k horaria LLEGUE, y que su ausencia no cambie nada
# --------------------------------------------------------------------------

def test_sin_serie_sale_exactamente_lo_de_antes(noche):
    """La red de seguridad: sin serie, el informe es el que era.

    Vale para las noches viejas del archivo y para cualquier fallo de la
    consulta. Si esto se rompe, el cambio ha dejado de ser una mejora de
    resolucion y se ha convertido en otra cosa.
    """
    times, _ = noche
    assert _correr(times, serie=None) == _correr(times, serie={})


def test_una_serie_constante_reproduce_la_mediana(noche):
    """Sin variacion que aportar, la maquinaria nueva no puede mover nada.

    Separa el efecto FISICO (la k se mueve) del efecto de haber metido tuberia
    nueva: si una serie plana a 0,20 no diera lo mismo que un 0,20 plano, lo que
    estariamos midiendo seria la tuberia.
    """
    times, n = noche
    plano = _correr(times, serie=None)
    constante = _correr(times, serie=_serie(times, [0.20] * n))
    for nombre, q in plano.items():
        assert constante[nombre] == pytest.approx(q, rel=1e-12), nombre


def test_la_misma_mediana_repartida_distinto_NO_da_lo_mismo(noche):
    """El test que el codigo viejo no podia pasar.

    Una rampa 0,05 -> 0,35 tiene mediana 0,20 exacta, asi que el modelo antiguo
    la veia igual que un 0,20 plano: las dos noches puntuaban identico. Y no son
    iguales -- la extincion entra exponenciada -- ni lo son en una
    sola direccion: unos objetos suben y otros bajan segun donde caiga su
    ventana. Que haya de los DOS signos es la prueba de que esto es informacion
    y no un sesgo global.
    """
    times, n = noche
    rampa = [0.05 + 0.30 * i / (n - 1) for i in range(n)]
    assert statistics.median(rampa) == pytest.approx(0.20)

    plano = _correr(times, serie=None)
    variable = _correr(times, serie=_serie(times, rampa))

    cambios = [(variable[k] - plano[k]) / plano[k]
               for k, q in plano.items() if q > 0.01]
    assert len(cambios) > 20, "el catalogo tiene que dar suficientes objetos"
    assert max(abs(c) for c in cambios) > 0.05, "el efecto no puede ser ruido"
    assert any(c > 0 for c in cambios) and any(c < 0 for c in cambios), (
        "unos objetos ganan y otros pierden: eso es lo que la mediana borraba")


def test_la_serie_llega_desde_el_producto_hasta_la_fisica(noche):
    """De punta a punta: ensuciar UNA hora mueve esa hora y solo esa.

    Sube el AOD en una sola hora del centro de la noche y comprueba que las
    trazas anteriores no se enteran. Es la comprobacion de que la serie se
    evalua DONDE se le pregunta y no se promedia por el camino.

    La hora se coge del CENTRO y no del final a proposito: la ultima muestra de
    la rejilla cae en el amanecer, con el cielo ya a 5 mag, donde todo rinde
    cero y ningun aerosol puede cambiar nada. Un test que ensuciase esa hora
    pasaria a verde el dia que la serie dejara de llegar.
    """
    times, n = noche
    medio = n // 2

    def correr(serie):
        return {r.target.name: [h.get("yield") for h in r.trace]
                for r in evaluate_night(
                    CATALOGUE, times, usable_probability=[0.8] * n,
                    turbulence=integrate(20.0), aod_total=0.05, aod_dust=0.02,
                    serie=serie)}

    serie = _serie(times, [0.05] * n)
    limpia = correr(serie)
    serie[times[medio]]["aod_total"] = 0.60
    sucia = correr(serie)

    movidos = [nombre for nombre in limpia if limpia[nombre] != sucia[nombre]]
    assert movidos, "ensuciar una hora de la noche tiene que mover algo"
    for nombre in movidos:
        assert limpia[nombre][:medio] == sucia[nombre][:medio], (
            "%s: las horas anteriores no han cambiado de aerosol" % nombre)
        assert limpia[nombre][medio] != sucia[nombre][medio], (
            "%s: la hora ensuciada tiene que ser la que se mueve" % nombre)


# --------------------------------------------------------------------------
# La luz de la Luna NO lleva la k de la hora (medido el 29-12-2026)
# --------------------------------------------------------------------------

FULL_MOON = dt.datetime(2026, 8, 27, tzinfo=UTC)


def test_el_aerosol_no_mueve_el_fondo_con_luna_pero_si_el_rendimiento():
    """Con mas aerosol el objeto pierde luz; el cielo con Luna se queda igual."""
    times = night_for(FULL_MOON).hours(60)

    def correr(aod):
        # Por la SERIE horaria y con otra mediana, que es como llega en produccion.
        return {r.target.name: r for r in evaluate_night(
            CATALOGUE, times, usable_probability=[0.8] * len(times),
            turbulence=integrate(20.0), aod_total=0.20, aod_dust=0.02,
            serie=_serie(times, [aod] * len(times)))}

    limpia, sucia = correr(0.03), correr(0.50)
    luna = [p.altitude > 5 for p in moon_positions(times, NERPIO)]
    horas = rinden = 0
    for nombre, r in limpia.items():
        for i, (a, b) in enumerate(zip(r.trace, sucia[nombre].trace)):
            if a["sky_mag"] is None or not luna[i]:
                continue
            horas += 1
            assert a["sky_mag"] == b["sky_mag"], (nombre, i)
            if a["yield"] > 0.05 and a["alt"] < 60:
                rinden += 1
                assert b["yield"] < a["yield"], (nombre, i)
    assert horas > 50 and rinden > 5, "la prueba no ha visto horas con Luna"


@pytest.mark.parametrize("aod", [0.0, 0.10, 0.50])
def test_en_el_cenit_la_lista_ve_el_mismo_cielo_que_predict(aod):
    """La Luna que se resta es la que `predict` sumo: en el cenit, nada cambia."""
    times = night_for(FULL_MOON).hours(60)
    medio = len(times) // 2
    cuando = times[medio]
    assert moon_positions([cuando], NERPIO)[0].altitude > 20
    cenit = SkyCoord(AltAz(alt=89.9 * u.deg, az=0 * u.deg, obstime=Time(cuando),
                           location=location(NERPIO))).icrs
    objeto = Target("cenit", cenit.ra.deg, cenit.dec.deg, "galaxy", 0.5, "normal", "")
    [r] = evaluate_night([objeto], times, usable_probability=[0.8] * len(times),
                         turbulence=integrate(20.0), aod_total=aod, aod_dust=0.0)
    assert r.trace[medio]["alt"] > 89
    esperado = predict([cuando], NERPIO)[0].predicted_mag
    assert r.trace[medio]["sky_mag"] == pytest.approx(esperado, abs=0.02)


@pytest.mark.parametrize("dia", [dt.datetime(2026, 1, 4, tzinfo=UTC),    # tras la llena
                                 dt.datetime(2026, 12, 21, tzinfo=UTC)])  # antes de ella
def test_en_el_cenit_coincide_con_predict_toda_la_noche_no_solo_a_media(dia):
    """La fase de cada hora: con la de media noche sobraban hasta 0,07 mag."""
    times = night_for(dia).hours(60)
    luna = moon_positions(times, NERPIO)
    cielos = predict(times, NERPIO)
    vistas = []
    for i, cuando in enumerate(times):
        if luna[i].altitude < 10 or not cielos[i].is_night:
            continue
        cenit = SkyCoord(AltAz(alt=89.9 * u.deg, az=0 * u.deg, obstime=Time(cuando),
                               location=location(NERPIO))).icrs
        objeto = Target("cenit", cenit.ra.deg, cenit.dec.deg, "galaxy", 0.5, "normal", "")
        [r] = evaluate_night([objeto], times, usable_probability=[0.8] * len(times),
                             turbulence=integrate(20.0), aod_total=0.10, aod_dust=0.0)
        assert r.trace[i]["sky_mag"] == pytest.approx(cielos[i].predicted_mag, abs=0.011), i
        vistas.append(abs(i - len(times) // 2))
    assert len(vistas) > 4 and max(vistas) >= 4, "sin horas lejos de la media noche"


def test_la_luna_de_cada_hora_lleva_la_fase_de_esa_hora(monkeypatch):
    """En el cenit una fase de menos se cancela sola: aqui se mira la que entra."""
    from astroweather import targets as T

    vistas, original = [], T.moon_brightness

    def espia(**k):
        vistas.append((k["moon_altitude_deg"], k["phase_angle_deg"]))
        return original(**k)

    monkeypatch.setattr(T, "moon_brightness", espia)
    times = night_for(dt.datetime(2026, 1, 4, tzinfo=UTC)).hours(60)
    # La Polar: siempre por encima del minimo, asi que entran todas las horas.
    polar = Target("Polar", 37.95, 89.26, "galaxy", 0.5, "normal", "")
    evaluate_night([polar], times, usable_probability=[0.8] * len(times),
                   turbulence=integrate(20.0), aod_total=0.10, aod_dust=0.0)
    fases = [c.moon_phase_angle for c in predict(times, NERPIO)]
    assert max(fases) - min(fases) > 4
    assert len(vistas) == 2 * len(times)            # la del cenit y la del objeto
    for i, (luna, fase) in enumerate(zip(moon_positions(times, NERPIO), fases)):
        assert vistas[2 * i:2 * i + 2] == [(luna.altitude, fase)] * 2, i


def test_el_halo_de_la_cupula_lleva_la_misma_luna_que_la_lista():
    from astroweather.dome import moon_glow_profile
    from astroweather.moonsky import moon_brightness

    halo = moon_glow_profile(20.0, 45.0)
    assert len(halo) == 7
    for punto in halo:
        luna = moon_brightness(phase_angle_deg=20.0, separation_deg=punto["sep"],
                               moon_altitude_deg=45.0, target_altitude_deg=60.0,
                               extinction_k=0.18)
        assert punto["mag"] == round(luna.physical_mag, 2)
