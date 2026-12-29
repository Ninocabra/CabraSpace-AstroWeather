"""La noche, en un JSON que la web puede leer sola (SPEC v8 seccion 6.2).

Decidido el 28-08-2026: exportacion ESTATICA. Sin servidor, sin VPS y sin CORS
-- un fichero que se genera aqui y que la pagina lee. La alternativa era montar
una API para un sitio con un observatorio y un usuario, y no sale a cuenta.

Lo que sale es el PRODUCTO, no el archivo: las dos preguntas que el sistema
existe para responder.

    1. Estaran abiertos los techos esta noche, o la siguiente?
    2. Que condiciones tengo, y que merece la pena apuntar?

Y una regla que no se salta: **nada se publica sin su incertidumbre**. Por eso
cada bloque lleva de donde sale su numero -- si el aerosol viene de CAMS o de un
supuesto, si el seeing viene del ECMWF o de una constante -- y hay una lista de
avisos que la pagina debe poder enseñar. Un numero sin su porque no se publica,
y la unica forma de que eso sobreviva a la exportacion es que viaje DENTRO de
ella.
"""

from __future__ import annotations

import argparse
import datetime as dt
import itertools
import json
import logging
import re
import statistics
from pathlib import Path

from .advice import Conditions, evaluate as evaluate_advice
from . import rooflayers
from .roofcalibration import load_calibrator
from .ephem import moon_illumination, night_for, sun_positions
from .extinction import evaluate as evaluate_transparency
from .gates import GUST_EXTREME
from .numeros import finito, volcar
from .queries import DATA_ROOT, night_inputs, night_series, night_surface
from .seeing import integrate
from . import site_now
from .site import NERPIO, Site
from .skymodel import predict
from .catalog import candidatos
from .targets import CATALOGUE, MIN_ALTITUDE, evaluate_night
from .tonight import report
from .verification import wind_correction

# Cuantos objetos se publican. La lista curada tiene diez; sacar los tres
# mejores es una recomendacion, sacar los diez es un listado.
TOP_TARGETS = 3
DEFAULT_PATH = DATA_ROOT / "web" / "noche.json"

logger = logging.getLogger("astroweather.webexport")

# LO FIABLE QUE ES CADA PLAZO, MEDIDO: noches juzgadas, aciertos de "Abierto"/"Cerrado",
# aciertos de decir siempre "abre", y si la formula de capas bate CON CLARIDAD a los dos
# rivales, "siempre abre" y la frecuencia del mes (el IC95, por bloques de noches seguidas,
# excluye el cero en los dos). Sale de `tools/lead_skill.py` con el archivo del 23-12-2026:
# noches del 17-09 al 21-12-2026, ajuste solo con noches anteriores y la prevision que habia
# a las 15 UTC. Los 2 dias se quedan en la puerta (69 contra 59, [-0,025, +0,275]).
# Esta es la UNICA llave de los plazos: para abrir uno, repetir la medida con mas noches
# (`docs/mas_noches_2026-12.md`) y cambiar la tabla entera.
LEAD_SKILL_TO = "2026-12-21"
LEAD_SKILL = {
    0: {"noches": 83, "aciertos": 76, "siempre_abre": 62, "desde": "2026-09-17", "clara": True},
    1: {"noches": 81, "aciertos": 72, "siempre_abre": 60, "desde": "2026-09-18", "clara": True},
    2: {"noches": 80, "aciertos": 69, "siempre_abre": 59, "desde": "2026-09-19", "clara": False},
    3: {"noches": 79, "aciertos": 66, "siempre_abre": 58, "desde": "2026-09-20", "clara": False},
    4: {"noches": 78, "aciertos": 63, "siempre_abre": 57, "desde": "2026-09-21", "clara": False},
}


def _publishable_leads() -> list[int]:
    """Los plazos con pericia clara, seguidos desde el 0: detras de uno que no la tiene
    no se publica ninguno."""
    return list(itertools.takewhile(lambda d: LEAD_SKILL[d]["clara"], sorted(LEAD_SKILL)))


def _reliability(lead_days: int) -> dict | None:
    """`fiabilidad` de una noche: la medida de su plazo, en numeros y en una frase."""
    skill = LEAD_SKILL.get(lead_days)
    if skill is None:
        return None
    when, when_en = {0: ("el mismo día", "on the day"),
                     1: ("un día antes", "one day ahead")}.get(
        lead_days, (f"a {lead_days} días", f"{lead_days} days ahead"))
    right, total, always = skill["aciertos"], skill["noches"], skill["siempre_abre"]
    return {
        **{k: skill[k] for k in ("noches", "aciertos", "siempre_abre", "desde")},
        "hasta": LEAD_SKILL_TO,
        "texto": f"Con la previsión de las 15 UTC, {when} acierta {right} de {total} noches; "
                 f"decir siempre «abre», {always}.",
        "texto_en": f"With the 15 UTC forecast, {when_en}, it is right on {right} of {total} "
                    f"nights; always saying “opens”, on {always}.",
    }


def _is_weathernext(model: str | None) -> bool:
    """Si en ese nombre de modelo (o de varios unidos con "+") entra WeatherNext."""
    return "weathernext" in (model or "")


def _hour(hour, serie: dict | None = None, site: Site | None = None,
          truth: str | None = None) -> dict:
    """Una hora de la noche. Con seeing y transparencia SUYOS si se tienen.

    `truth` es la verdad terreno de la curva de ESTA noche
    (`NightReport.cloud_truth`): decide como se llama la probabilidad (M8).

    Hasta el 31-08-2026 el seeing y la transparencia solo salian por noche:
    un tercil y un AOD, la mediana de la ventana entera. Y las dos cosas se
    mueven dentro de la misma noche -- medido esta noche sobre el archivo, el
    AOD va de 0,12 a las 20:00 a 0,27 al amanecer, MAS DEL DOBLE, y la mediana
    publicada (0,19) no describe ninguno de los dos extremos. Con un solo
    numero, "noche transparente" tapaba una noche que se enturbia segun avanza.

    Las claves nuevas son OPCIONALES a proposito: si no hay serie -- archivo
    ausente, filas que faltan -- la hora sale como salia. Esto aniade
    resolucion, no la sustituye.
    """
    # La nube cruda de WeatherNext NO se publica: sus terminos solo permiten
    # difundir lo derivado (la probabilidad, el veredicto), no el dato. El modelo es el
    # de ESTA hora, tambien con el plan B (`tonight._forecast_rows`).
    cruda_publicable = not _is_weathernext(getattr(hour, "cloud_model", None))
    p = (round(hour.clear_probability, 3)
         if hour.clear_probability is not None else None)
    salida = {
        "t_utc": hour.t_utc.isoformat(),
        "nubes_previstas": hour.cloud_total if cruda_publicable else None,
        # EL NOMBRE VIEJO SE QUEDA (M8, 27-10-2026). Desde el 05-09 el numero
        # de esta noche sale de la curva del techo y es la probabilidad de que
        # el techo este ABIERTO, no de cielo despejado; la noche siguiente
        # (WeatherNext) si es de cielo despejado. La web publica
        # (`astroweather.js`, `nubeHora`) lee `p_despejado`, asi que no se
        # renombra: se anade al lado el campo con el nombre de lo que de verdad
        # es, y el otro sale nulo. Significado de cada uno: `campos_hora`.
        "p_despejado": p,
        "p_techo_abierto": p if truth == "techo" else None,
        "p_cielo_despejado": p if truth == "fotometro" else None,
        "p_utilizable": round(hour.usable_probability, 3),
        "limita": hour.limiting,
        "seguro_para_abrir": hour.safety.safe_to_open,
        "porque": hour.safety.summary,
    }
    punto = (serie or {}).get(
        hour.t_utc.replace(minute=0, second=0, microsecond=0))
    if not punto or site is None:
        return salida

    jet = punto.get("jet_speed")
    if jet:
        turbulencia = integrate(jet)
        salida["seeing_arcsec"] = round(turbulencia.seeing_arcsec, 2)
        salida["seeing_tercil"] = turbulencia.tercile
    aod_total = punto.get("aod_total")
    if aod_total is not None:
        transparencia = evaluate_transparency(
            aod_total=aod_total, aod_dust=punto.get("aod_dust"),
            elevation_m=site.site_elevation, delta_h_m=site.delta_h)
        salida["aod"] = round(transparencia.aod_site, 3)
        salida["k_total"] = round(transparencia.k_total, 3)
    return salida


# El corte del veredicto binario. Al 50 % por la razon de siempre: es el umbral
# que minimiza los fallos cuando los dos errores cuestan lo mismo, y ninguna
# otra cifra se podria defender sin una matriz de costes que nadie ha medido.
UMBRAL_ABRIR = 0.5


def _veredicto_abrir(probabilidad: float, ventana=None) -> dict:
    """Abierto o cerrado, con la regla dentro y la ventana en la que se apoya.

    La regla viaja con el veredicto porque la palabra sola es mas rotunda que
    el numero del que sale: quien lee "ABIERTO" tiene derecho a saber que eso
    significa "al menos la mitad de las veces". Y la VENTANA viaja por lo que
    paso el 2026-09-04: se publico "Abierto 92 %" con 100 % de nubes previstas
    de 21 a 23 UTC, porque el numero era el de la hora de las 03. La palabra
    vendia la noche entera y la linea de nubes decia lo contrario. Ahora el
    numero es el de las dos horas seguidas mas seguras, y se dice cuales.
    """
    abierto = probabilidad >= UMBRAL_ABRIR
    return {
        "abierto": bool(abierto),
        "umbral": UMBRAL_ABRIR,
        "ventana": ({"desde": ventana[0].isoformat(timespec="minutes"),
                     "hasta": ventana[1].isoformat(timespec="minutes")}
                    if ventana else None),
        # Con tildes: esto se lee en la pagina, no en el codigo. Y sin repetir
        # lo que ya dice `probabilidad_definicion`, que viaja al lado en el
        # mismo globo.
        "regla": (
            f"Se dice Abierto cuando la probabilidad que va debajo llega al "
            f"{UMBRAL_ABRIR:.0%}, y Cerrado por debajo de esa cifra. Es un "
            f"corte sobre ESE mismo número, no una segunda opinión, así que "
            f"la palabra y el porcentaje no pueden discrepar. El número es el "
            f"de la hora más floja de la mejor ventana de dos horas seguidas, "
            f"y la ventana va al lado: Abierto quiere decir Abierto AHÍ."),
    }


# LA CITA QUE EXIGE WEATHERNEXT. Sus terminos de uso (seccion 4(b), version
# del 03-09-2026) piden, al publicar algo derivado de sus datos o resultados
# obtenidos con ellos, citar el producto de Google por el que se accede y este
# texto literal. Viaja SIEMPRE en el JSON: el marcador y la curva usan
# WeatherNext aunque una noche concreta salga del ECMWF.
WEATHERNEXT_TERMS_URL = "https://storage.googleapis.com/weathernext-public/terms-of-use.pdf"
WEATHERNEXT_CITATION = (
    "WeatherNext 3, accedido a través de Google Earth Engine. "
    "\u00a9 2024-6 Google LLC, whose machine learning models were used to create "
    "the experimental data made available under the following licence terms "
    + WEATHERNEXT_TERMS_URL + ". This data is intended for experimental modelling "
    "only and is not intended, validated, or approved for real world use.")


# La de Open-Meteo, que da el veredicto de esta noche con las dos formulas (el ECMWF de
# la vigente, los cuatro modelos de la de capas). Su licencia, leida el 23-12-2026, es CC BY
# 4.0 y pide credito, un ENLACE a open-meteo.com junto a donde se ven los datos, enlace a la
# licencia y decir que se han modificado. `enlace_texto` es el trozo de la cita que la web
# convierte en ese enlace.
OPEN_METEO_URL = "https://open-meteo.com/"
OPEN_METEO_TERMS_URL = "https://open-meteo.com/en/licence"
OPEN_METEO_LINK_TEXT = "Weather data by Open-Meteo.com"
OPEN_METEO_CITATION = (
    OPEN_METEO_LINK_TEXT + " (CC BY 4.0, " + OPEN_METEO_TERMS_URL + "): modelos ECMWF IFS, "
    "NOAA GFS, DWD ICON y Météo-France, modificados por CabraSpace.")
OPEN_METEO_CITATION_EN = (
    OPEN_METEO_LINK_TEXT + " (CC BY 4.0, " + OPEN_METEO_TERMS_URL + "): ECMWF IFS, NOAA GFS, "
    "DWD ICON and Météo-France models, modified by CabraSpace.")


def _open_meteo_attribution(use: str) -> dict:
    return {"fuente": "Open-Meteo (ECMWF IFS, NOAA GFS, DWD ICON y Météo-France)",
            "uso": use,
            "cita": OPEN_METEO_CITATION,
            "cita_en": OPEN_METEO_CITATION_EN,
            "enlace": OPEN_METEO_URL,
            "enlace_texto": OPEN_METEO_LINK_TEXT,
            "terminos": OPEN_METEO_TERMS_URL}


def _atribucion_capas(salidas: list[dict]) -> list[dict]:
    """Con la formula de capas, el veredicto es de los modelos de Open-Meteo. WeatherNext
    queda para la lluvia y el marcador, salvo que alguna noche haya caido a la vigente y
    salga de el: entonces su entrada es la de siempre."""
    weathernext = dict(_atribucion()[0])
    if not any(_is_weathernext(n["modelo_nubes"]) for n in salidas):
        weathernext["uso"] = ("cuando su pasada es la mas reciente, la lluvia de las puertas de "
                              "seguridad; y la comparación con las demás fórmulas. No da la "
                              "probabilidad de ninguna noche publicada. No se publican sus "
                              "valores: solo lo derivado de ellos.")
    return [_open_meteo_attribution(
        "la probabilidad de techo abierto de las noches con la fórmula de capas: "
        "nube baja, media y alta, probabilidad de lluvia y racha."), weathernext]


def _atribucion() -> list[dict]:
    return [{"fuente": "WeatherNext 3 (Google DeepMind), vía Google Earth Engine",
             "uso": ("probabilidad de cielo despejado de las noches siguientes a la "
                     "de hoy y, cuando su pasada es la mas reciente, la lluvia de "
                     "las puertas de seguridad. No se publican sus valores: solo "
                     "lo derivado de ellos."),
             "cita": WEATHERNEXT_CITATION,
             "terminos": WEATHERNEXT_TERMS_URL},
            _open_meteo_attribution(
                "la probabilidad de techo abierto de esta noche (la nube del ECMWF o, si falta, la "
                "del modelo que dice `modelo_nubes`), la racha, la lluvia y el riesgo de tormenta "
                "de las puertas de seguridad, el viento en altura del seeing y las nubes de la "
                "cúpula.")]


# El significado de las probabilidades de cada hora, publicado una vez en el
# JSON (M8, 27-10-2026). Con tildes: se lee en la pagina o en el JSON crudo.
CAMPOS_HORA = {
    "p_despejado": ("Nombre de legado, se mantiene porque la web lo lee. Es la "
                    "probabilidad de la curva de esa noche, sea cual sea su verdad "
                    "terreno (ver `verdad_terreno` de la noche): desde el 05-09-2026, "
                    "esta noche es P(techo abierto) y la siguiente P(cielo despejado). "
                    "Siempre igual a `p_techo_abierto` o a `p_cielo_despejado`."),
    "p_techo_abierto": ("Probabilidad de que el techo de AstroCamp esté ABIERTO a esa "
                        "hora, con la curva calibrada contra el techo real. Nulo si la "
                        "noche no usa esa curva."),
    "p_cielo_despejado": ("Probabilidad de cielo despejado a esa hora, con la curva "
                          "calibrada contra el fotómetro (la de WeatherNext o la de "
                          "respaldo). Nulo si la noche usa la curva del techo."),
    "p_utilizable": ("La probabilidad de arriba multiplicada por 0,85 por cada riesgo "
                     "en vigilancia, y cero si una puerta de seguridad la bloquea."),
}


def _campos_hora_capas() -> dict:
    """Los mismos campos cuando se publica la formula de capas (`rooflayers.py`). Una
    noche que haya caido a la vigente lo dice en su `formula`."""
    return {**CAMPOS_HORA,
            "p_despejado": ("Nombre de legado, se mantiene porque la web lo lee. Es la "
                            "probabilidad de esa noche, sea cual sea su verdad terreno (ver "
                            "`verdad_terreno` y `formula` de la noche). Con la fórmula de capas "
                            "es P(techo abierto) TODAS las noches, igual a `p_techo_abierto`."),
            "p_techo_abierto": ("Probabilidad de que el techo de AstroCamp esté ABIERTO a esa "
                                "hora, ajustada contra el techo real. Con la fórmula de capas ya "
                                "cuenta la nube por capas, la lluvia y el viento previstos."),
            "p_utilizable": ("La probabilidad de arriba, y cero si una puerta de seguridad (lluvia, "
                             "tormenta o viento de temporal) la bloquea. Con la fórmula de capas el "
                             "viento y la probabilidad de lluvia no vuelven a descontar, porque ya "
                             "van dentro; solo un riesgo de tormenta en vigilancia la multiplica por "
                             "0,85. Con la vigente, cada riesgo en vigilancia."),
            "limita": ("Lo que más resta a esa hora: la puerta que la cierra o, si la "
                       "probabilidad no llega al 50 %, la causa que más pesa en la fórmula "
                       "(nubes, lluvia o viento).")}


def _definicion_probabilidad(truth: str | None = None,
                             formula: str = rooflayers.FORMULA_CURRENT) -> str:
    """Que significa EXACTAMENTE el numero, y depende de contra que se calibro.

    Con la curva del techo (roofcalibration.py) la probabilidad por hora ES la
    de que el observatorio este abierto, con sus decisiones dentro; con la del
    fotometro es la de cielo despejado, y decir "no de que abran" era cierto.
    Un mismo texto para las dos seria falso en una.
    """
    if formula == rooflayers.FORMULA_LAYERS:
        return ("Probabilidad de que el techo de AstroCamp esté ABIERTO a esa hora, "
                "ajustada contra lo que el observatorio hizo de verdad, dadas la nube "
                "baja, media y alta (media de varios modelos), la lluvia y el viento "
                "previstos. Es la misma magnitud para esta noche y para las siguientes. "
                "El viento ya está dentro: baja la probabilidad y solo cierra la hora por "
                "sí mismo si es de temporal. La lluvia prevista sí la cierra. Para la "
                "noche se toma la hora más floja de la mejor ventana de DOS horas "
                "seguidas: una sola hora buena a las 03 no abre una noche.")
    comun = (" Por hora se multiplica por 0,85 por cada riesgo en vigilancia, y es "
             "cero si una puerta de seguridad la bloquea. Para la noche se toma la "
             "hora más floja de la mejor ventana de DOS horas seguidas: una sola "
             "hora buena a las 03 no abre una noche.")
    truth = truth or getattr(load_calibrator(), "truth", "fotometro")
    if truth == "techo":
        return ("Probabilidad de que el techo de AstroCamp esté ABIERTO a esa hora "
                "dada la nube prevista, calibrada contra lo que el observatorio "
                "hizo de verdad: 31 meses de horas abiertas y las noches de techo "
                "medidas minuto a minuto. Lleva dentro sus decisiones (abren 30-60 "
                "min después de que su detector de nubes pase a despejado)."
                + comun)
    return ("Probabilidad de que haya CONDICIONES para abrir, no de que abran: "
            "el techo lo abren personas y un techo cerrado no significa mal "
            "tiempo. Por hora es la probabilidad de cielo despejado." + comun)


def _twilight(night) -> dict:
    """Cuando se va el Sol de verdad y cuando vuelve. La duracion sola no sirve para
    planificar: lo que se planifica es a que hora empieza."""
    def minute(moment):
        return moment.isoformat(timespec="minutes") if moment else None

    return {"astronomico_desde": minute(night.dusk_astronomical),
            "astronomico_hasta": minute(night.dawn_astronomical),
            "ocaso": minute(night.sunset),
            "orto": minute(night.sunrise)}


def _window(night_report) -> dict | None:
    window = night_report.best_window
    return ({"desde": window[0].isoformat(), "hasta": window[1].isoformat(),
             "p_media": round(window[2], 3)} if window else None)


def _night_ahead(day: dt.datetime, lead_days: int, site: Site,
                 root=None) -> tuple[dict | None, str | None]:
    """Una noche de mas alla de maniana, LIGERA: (noche, None) o (None, por que no sale).

    Solo si salio de la formula de capas, que es la unica con la pericia medida a ese
    plazo (`LEAD_SKILL`); si cayo a la vigente no se publica. Y sin catalogo, seeing ni
    recomendaciones: nadie elige objeto para dentro de dos noches, y es lo que cuesta.
    Las claves que lleva se llaman y significan igual que en `noches`.
    """
    found = report(day, site, root)
    if not found.hours:
        return None, "no hay previsión que llegue hasta ella"
    if found.formula != rooflayers.FORMULA_LAYERS:
        return None, found.formula_warning or "no ha salido de la fórmula de capas"
    night = night_for(day, site)
    return {
        "noche": found.night.isoformat(),
        "antelacion_dias": lead_days,
        "fiabilidad": _reliability(lead_days),
        "crepusculo": _twilight(night),
        "oscuridad_astronomica_h": round(found.dark_hours, 1),
        "luna_iluminacion": round(found.moon_illumination, 3),
        "probabilidad_de_abrir": round(found.opening_probability, 3),
        "veredicto_abrir": _veredicto_abrir(found.opening_probability, found.verdict_window),
        "horas_utilizables_esperadas": round(found.usable_hours, 1),
        "mejor_ventana": _window(found),
        "modelo_nubes": found.cloud_model,
        "verdad_terreno": found.cloud_truth,
        "formula": found.formula,
        "formula_aviso": found.formula_warning,
        "horas": [_hour(h, None, site, found.cloud_truth) for h in found.hours],
    }, None


def _nights_ahead(first: int, now: dt.datetime, site: Site, root=None) -> tuple[list, list]:
    """Las noches ligeras desde el plazo `first`, y los avisos de las que no salen. Un
    fallo aqui no puede dejar sin publicar esta noche y la de maniana."""
    nights, notes = [], []
    for lead in _publishable_leads():
        if lead < first:
            continue
        day = now + dt.timedelta(days=lead)
        try:
            found, why = _night_ahead(day, lead, site, root)
        except Exception as error:          # noqa: BLE001 -- se anota y se dice en el JSON
            logger.exception("la noche a %d dias no se pudo calcular", lead)
            found, why = None, f"fallo interno ({type(error).__name__})"
        if found:
            nights.append(found)
        else:
            notes.append(f"La noche a {lead} días no se publica: {why}.")
    return nights, notes


def _night(day: dt.datetime, site: Site, root=None, *,
           with_catalogue: bool = True) -> dict | None:
    night_report = report(day, site, root)
    if not night_report.hours:
        return None

    night = night_for(day, site)
    # La MISMA rejilla que la vista de la cupula (`nightview`), y por la misma
    # razon: fina donde se planifica, gruesa donde no se observa. Con una hora
    # de paso el recomendador esta limitado por la discretizacion, no por el
    # modelo -- M13 salia a 2,74 h de SNR contra 3,14 con cualquier paso mas
    # fino, un 13 % (medido el 2026-08-29 sobre la noche del 11-09). Y sobre
    # todo: el numero que se PUBLICA y el que se DIBUJA salen ahora de la misma
    # rejilla, asi que no pueden discrepar.
    times = night.adaptive_hours(10, 30, site)
    forecast = night_inputs(times[0], times[-1], site.site_id, root)
    # La MISMA fuente sin colapsar, para que cada hora publique su seeing y su
    # transparencia. La ventana se toma de las horas del informe y no de la
    # rejilla, porque el informe llega mas lejos por los dos lados.
    horas_informe = [h.t_utc for h in night_report.hours] or list(times)
    serie_horaria = night_series(min(horas_informe), max(horas_informe),
                                 site.site_id, root)
    turbulence = integrate(forecast["jet_speed"])
    transparency = evaluate_transparency(
        aod_total=forecast["aod_total"], aod_dust=forecast["aod_dust"],
        elevation_m=site.site_elevation, delta_h_m=site.delta_h)

    # El informe viene con marcas EN PUNTO (las del proveedor) y la rejilla del
    # recomendador arranca en el ocaso, que no cae en punto: buscar por igualdad
    # exacta fallaba siempre y dejaba E[Q] en cero. Se empareja por la hora.
    #
    # M6 (26-10-2026): E[Q] solo cuenta la noche astronomica. La curva del techo
    # se ajusta con horas de Sol < -18 grados, asi que su probabilidad en el
    # crepusculo es una extrapolacion; el rendimiento SI se calcula en
    # crepusculo (la rejilla es la misma de la web) pero se pesa con 0 alli. La
    # casilla que cruza -18 grados vale entera para las muestras que caen
    # dentro de la noche astronomica y 0 para las de fuera, o sea en proporcion
    # a lo que tiene de noche.
    usable = {h.t_utc.replace(minute=0, second=0, microsecond=0):
              (h.usable_probability if w > 0 else 0.0)
              for h, w in zip(night_report.hours, night_report.dark_weights)}
    dusk, dawn = night.dusk_astronomical, night.dawn_astronomical
    # Con catalogo grande solo en la primera noche: la segunda no lleva trazas
    # ni ranking, asi que no hace falta puntuar mil objetos para ella.
    universo = _suben_esta_noche(times, site) if with_catalogue else list(CATALOGUE)
    targets = evaluate_night(
        universo, times,
        usable_probability=[
            (usable.get(t.replace(minute=0, second=0, microsecond=0), 0.0)
             if (dusk is None or dawn is None or dusk <= t <= dawn) else 0.0)
            for t in times],
        turbulence=turbulence, aod_total=forecast["aod_total"],
        aod_dust=forecast["aod_dust"], serie=serie_horaria, site=site)

    calibracion = _calibracion_fotometro()
    ordenados = sorted(targets, key=lambda t: (-t.q_expected, -t.q_conditional,
                                              t.target.name))
    # EL CIELO DE LA NOCHE, EN DOS NUMEROS QUE NO SON EL MISMO, y hasta hoy se
    # confundian en uno solo -- y encima con el signo cambiado.
    #
    # `mag_cenit_mas_oscuro` salia de un `min()` sobre magnitudes, y en
    # magnitudes por segundo de arco al cuadrado MAS GRANDE ES MAS OSCURO: 21,9
    # es cielo negro y 17 es cielo con Luna alta. O sea que el campo llamado "lo
    # mas oscuro" publicaba el instante MAS BRILLANTE de la noche. La noche del
    # 30-08-2026 el panel decia 17,05 cuando el cielo llegaba a 20,19, y el
    # fotometro habia medido 20,30 la noche anterior con MAS Luna: el numero
    # parecia una contradiccion con la medida y era un signo.
    #
    # `nightview.py` calcula esto mismo con `max()` y `higher_is_better=True`
    # desde siempre. Dos ficheros, el mismo concepto, signos opuestos, y el que
    # se publicaba era el malo.
    #
    # Y son dos numeros porque uno solo no describe una noche con Luna: el mejor
    # instante (20,19, justo al cerrar el crepusculo con la Luna aun baja) y el
    # tipico (17,63, con la Luna arriba) se llevan tres magnitudes, que es un
    # factor 16 de fondo. Publicar solo el mejor invita a creer que el cielo
    # esta asi toda la noche.
    # CON LA k DE SERIE A PROPOSITO, no con la prevista de la noche. Parece mejor usar la
    # de verdad y es peor: contra el fotometro, 835 h con Luna de 409 noches, el error
    # mediano sube de 0,189 a 0,210 mag, y con Luna gruesa y k >= 0,22 de 0,187 a 0,254
    # (28-12-2026). La ley de dispersion lunar se ajusto con esa k dentro.
    skies = predict(times, site) if night.window_start else []
    de_noche = [s.predicted_mag for s in skies if s.is_night]
    darkest = max(de_noche) if de_noche else None
    typical = statistics.median(de_noche) if de_noche else None

    return {
        "noche": night_report.night.isoformat(),
        "oscuridad_astronomica_h": round(night_report.dark_hours, 1),
        "crepusculo": _twilight(night),
        "luna_iluminacion": round(night_report.moon_illumination, 3),
        # La respuesta a la pregunta 1, que es la que manda.
        "probabilidad_de_abrir": round(night_report.opening_probability, 3),
        # Y la misma respuesta MOJADA. Un 47 % no le dice a nadie si conviene
        # subir al observatorio: obliga a poner el umbral en la cabeza de quien
        # lee, y cada uno lo pone donde quiere. Asi que el motor lo pone, y lo
        # pone donde toca -- al 50 %, que es el corte que minimiza los fallos
        # cuando equivocarse por arriba cuesta lo mismo que por abajo.
        # NO es una segunda opinion: es un corte sobre el numero de arriba, asi
        # que no pueden discrepar nunca.
        "veredicto_abrir": _veredicto_abrir(night_report.opening_probability,
                                            night_report.verdict_window),
        # DESDE M6 (26-10-2026) esto es la suma DENTRO de la noche astronomica
        # (casillas con el Sol < -18 grados a la media hora, la que cruza
        # contada en proporcion), y por tanto nunca pasa de
        # `oscuridad_astronomica_h`. Antes sumaba toda la ventana de producto
        # (ocaso -1 h a orto +1 h) y con la curva horaria de M1 daba 11,9 h en
        # una noche de 10,3: la curva se ajusta solo con horas oscuras y en
        # crepusculo era extrapolar. La cuenta de antes, crepusculo incluido,
        # sigue en `horas_utilizables_rejilla` (campo nuevo, aditivo).
        "horas_utilizables_esperadas": round(night_report.usable_hours, 1),
        "horas_utilizables_oscuras": _horas_oscuras(night_report, night),
        "horas_utilizables_rejilla": round(night_report.usable_hours_grid, 1),
        # Que significa EXACTAMENTE la probabilidad de arriba, dentro del JSON:
        # sin esto, "probabilidad de que la noche sea utilizable" se lee como
        # "probabilidad de que abran el techo", y no es eso.
        "probabilidad_definicion": _definicion_probabilidad(night_report.cloud_truth,
                                                            night_report.formula),
        # De que modelo sale la nube de ESTA noche y contra que se calibro: a
        # partir de manana puede ser WeatherNext contra el fotometro, y hoy el
        # ECMWF contra el techo. Dos noches, dos significados de "probabilidad".
        "modelo_nubes": night_report.cloud_model,
        "verdad_terreno": night_report.cloud_truth,
        # Que formula dio la probabilidad de ESTA noche (`rooflayers.FORMULAS`) y, si
        # se queria la de capas y no se pudo o le falta un modelo, por que.
        "formula": night_report.formula,
        "formula_aviso": night_report.formula_warning,
        "mejor_ventana": _window(night_report),
        "horas": [_hour(h, serie_horaria, site, night_report.cloud_truth)
                  for h in night_report.hours],
        # Y la pregunta 2.
        "cielo": {
            "mag_cenit_mas_oscuro": round(darkest, 2) if darkest else None,
            # Lo mismo, corregido contra el fotometro. NO es un retoque
            # cosmetico: el modelo se mide 0,27 mag pesimista en esta epoca, y
            # esa correccion sale de comparar prediccion y medida en el MISMO
            # sitio del que salen los datos. Se publican los dos numeros porque
            # el crudo es lo que usa el recomendador y el corregido es lo que
            # mejor describe el cielo.
            "mag_cenit_corregido": (round(darkest + calibracion["sesgo"] * -1, 2)
                                    if darkest and calibracion.get("aplicable")
                                    else None),
            # Lo TIPICO de la noche, que en noche con Luna es lo que de verdad
            # se va a encontrar: la mediana sobre la oscuridad astronomica.
            "mag_cenit_tipico": round(typical, 2) if typical else None,
            "mag_cenit_tipico_corregido": (round(typical + calibracion["sesgo"] * -1, 2)
                                           if typical and calibracion.get("aplicable")
                                           else None),
            "calibracion_fotometro": calibracion,
            "seeing": {
                "tercil": turbulence.tercile,
                "rango_arcsec": [round(turbulence.range_arcsec[0], 1),
                                 round(turbulence.range_arcsec[1], 1)],
                "jet_ms": round(turbulence.jet_speed, 0),
                "origen": forecast["jet_source"],
                # Se publica en terciles y NUNCA en arcosegundos sueltos: el
                # modelo predijo 1,21" donde se midieron 3,16".
                "calibrado": False,
            },
            "transparencia": {
                "aod": round(transparency.aod_site, 3),
                "k_total": round(transparency.k_total, 3),
                "veredicto": transparency.verdict,
                "origen": forecast["aod_source"],
                # LAS DOS JUNTAS O NINGUNA. `calima: false` a solas es
                # indistinguible de "no tenemos el desglose", y esa confusion
                # no es teorica: del 27-08 al 01-09-2026 el producto publico
                # que no habia calima seis dias seguidos porque `netCDF4` no
                # estaba declarado en el runner y las especies de CAMS no
                # llegaban. La noche del 01-09 tenia polvo por encima del
                # umbral en TODAS las horas.
                #
                # Con `especies` al lado, un `false` significa "lo hemos
                # mirado" y su ausencia significa "no lo sabemos". Que es todo
                # lo que hay que decir.
                "calima": transparency.dust_alert,
                "especies": transparency.species_resolved,
            },
        },
        # `evaluate_night` devuelve en orden de CATALOGO, no de calidad: cortar
        # los primeros publicaba los peores. Y un objeto con cero horas no es
        # una recomendacion, asi que si no hay ninguno la lista va vacia y el
        # motivo se dice aparte -- mejor que fingir tres.
        "recomendaciones": [
            {
                "objeto": t.target.name,
                "clase": t.target.difficulty,
                "horas_si_despeja": round(t.q_conditional, 1),
                "horas_esperadas": round(t.q_expected, 1),
                "veredicto": t.verdict,
                "porque": t.reason,
            }
            for t in sorted(targets,
                            key=lambda t: (t.q_expected, t.q_conditional),
                            reverse=True)[:TOP_TARGETS]
            if t.q_conditional > 0
        ],
        # El CATALOGO entero, para que la web pueda buscar en el y dibujar la
        # cupula de cualquier objeto sin recalcular nada. La traza va a un punto
        # de cada tres -- suficiente para trazar el arco y una tercera parte del
        # peso -- y solo mientras el objeto esta por encima del horizonte.
        # Solo en la primera noche: el buscador y la cupula son de HOY, y las
        # trazas de la segunda duplicaban el peso del fichero (38 kB de 44) sin
        # que nadie las mire.
        # Los mejores, con su traza completa: son los que la cupula dibuja y los
        # carriles detallan.
        "objetos": ([_objeto(t) for t in ordenados[:CON_TRAZA]]
                    if with_catalogue else []),
        # EL CATALOGO ENTERO DE LA NOCHE, y "entero" quiere decir incluyendo lo
        # que puntua cero. Un objeto con cero horas no es un objeto sin
        # respuesta: es un objeto con una respuesta mala Y SU MOTIVO, que es
        # justo lo que alguien quiere leer cuando lo busca. Publicando solo los
        # que pasaban de cero, el buscador de la web no encontraba M31 con Luna
        # llena -- el motor SI lo habia puntuado ("el cielo no baja de 20.0
        # mag/arcsec2: esta clase no cuaja") -- lo mandaba a SIMBAD y lo pintaba
        # como objeto externo diciendo "el motor NO lo ha puntuado". Mentia.
        # Sin trazas: nombre, coordenadas, horas y veredicto es todo lo que hace
        # falta para buscarlo, situarlo en la cupula y decir como le va.
        "catalogo": ([{"nombre": t.target.name, "tipo": t.target.kind,
                       "clase": t.target.difficulty,
                       # Con coordenadas: asi el buscador puede coger cualquiera
                       # y situarlo en la cupula aunque no lleve traza, con la
                       # misma geometria que los objetos de fuera.
                       "ra": t.target.ra_deg, "dec": t.target.dec_deg,
                       # Seis y no cuatro: el orden de `catalog._alias` pone
                       # primero la designacion cruda y las formas Messier, asi
                       # que cortando a cuatro se quedaban fuera "NGC 224" y
                       # "NGC224" justo en los objetos que la gente busca por
                       # su numero.
                       "alias": list(t.target.aliases)[:6],
                       "horas_si_despeja": round(t.q_conditional, 1),
                       "horas_esperadas": round(t.q_expected, 1),
                       "altura_maxima": round(t.max_altitude, 0),
                       "separacion_luna": round(t.min_moon_separation, 0),
                       "veredicto": t.verdict,
                       # El porque viaja con cada uno por la misma regla que
                       # gobierna el resto del fichero: un numero sin su motivo
                       # no se publica, y el motivo de un cero es el mas util.
                       "porque": t.reason}
                      for t in ordenados]
                     if with_catalogue else []),
        "catalogo_evaluado": len(universo) if with_catalogue else 0,
        # Lo que un astrofotografo te diria al oido, con los numeros dentro.
        # Al semaforo va lo TIPICO y no un extremo: sus textos dicen "el fondo de
        # cielo se queda en X", y eso solo es cierto de un valor representativo.
        # Con el mejor instante recomendaria galaxias por veinte minutos de
        # cielo bueno; con el peor, las condenaria por veinte minutos de cielo
        # malo. (Verificado: sobre la noche del 30-08 los semaforos salen los
        # mismos con la mediana que con el minimo de antes, y distintos con el
        # maximo -- o sea que esto arregla el numero que se cita sin cambiar el
        # consejo.)
        "consejos": evaluate_advice(_condiciones(
            night_report, turbulence, transparency, typical, times, site,
            skies, root)),
    }


# "aerosol" (D7) sale como "n", "nada", hasta que la web tenga letra y color para el:
# una letra que no conoce la pinta sin color y la escribe tal cual.
LIMITA_CODIGO = {"cielo": "c", "luna": "l", "fondo": "f", "altura": "a",
                 "ninguno": "n", "aerosol": "n"}


# Cuantos objetos se publican con su traza completa: los que la cupula puede
# dibujar hora a hora y los carriles detallar. El resto de lo evaluado va en
# `catalogo` sin traza -- la altura se recalcula en el navegador con el mismo
# tiempo sidereo, que es geometria -- y por eso ya no hay tope: el buscador
# tiene que poder encontrar cualquier cosa que el motor haya mirado esta noche.
CON_TRAZA = 40


def _suben_esta_noche(times, site) -> list:
    """Los candidatos que pasan del minimo de altura en algun momento.

    Prefiltro puramente GEOMETRICO, y por eso no puede cambiar ningun veredicto:
    lo que nunca sube del minimo puntua cero por definicion. Sirve para no
    pasarle 1.774 objetos al recomendador cuando 800 de ellos estan bajo el
    horizonte toda la noche.

    Y va vectorizado: una sola transformacion de astropy para todo el catalogo
    (1.774 x 59) tarda menos de un segundo, mientras que hacerlo objeto a objeto
    dentro del recomendador serian 35 ms cada uno.
    """
    import numpy as np
    from astropy.coordinates import AltAz, EarthLocation, SkyCoord
    from astropy.time import Time
    import astropy.units as u

    objetivos = list(candidatos())
    lugar = EarthLocation(lat=site.latitude * u.deg, lon=site.longitude * u.deg,
                          height=site.site_elevation * u.m)
    cuando = Time([t.astimezone(dt.timezone.utc) for t in times])
    coords = SkyCoord(ra=[t.ra_deg for t in objetivos] * u.deg,
                      dec=[t.dec_deg for t in objetivos] * u.deg)
    alturas = np.asarray(coords[:, None].transform_to(
        AltAz(obstime=cuando, location=lugar)).alt.deg)
    pico = alturas.max(axis=1)
    return [objetivo for objetivo, alto in zip(objetivos, pico) if alto >= MIN_ALTITUDE]


def _suelo_publicado() -> dict:
    """El suelo en uso y de donde sale, para que se pueda auditar."""
    try:
        import json
        from .archive import DATA_ROOT
        from .skybackground import FLOOR_FICHERO, NATURAL_FLOOR_MAG, epoch_floor
        ruta = DATA_ROOT / FLOOR_FICHERO
        datos = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
        return {"en_uso": epoch_floor(), "constante": NATURAL_FLOOR_MAG,
                "medido": bool(datos.get("medido")),
                "n": datos.get("n"), "ventana_dias": datos.get("ventana_dias"),
                "ajustado_el": datos.get("ajustado_el")}
    except Exception:
        return {}


def _calibracion_fotometro() -> dict:
    """Envoltorio para poder sustituirlo en los tests sin tocar la BD."""
    try:
        from .verification import photometer_bias
        return photometer_bias()
    except Exception:
        return {"aplicable": False, "porque": "no medible"}


def _horas_oscuras(night_report, night) -> float | None:
    """Horas utilizables esperadas DENTRO de la oscuridad astronomica.

    Desde M6 (26-10-2026) es la MISMA cuenta que `horas_utilizables_esperadas`
    (`NightReport.usable_hours`): las dos van por la noche astronomica, y el
    campo se queda por compatibilidad con quien ya lo leia. Antes sumaba la
    probabilidad entera de las casillas cuya marca caia entre el ocaso y el
    orto astronomicos, y la casilla que cruza -18 grados podia hacer pasar la
    suma de las horas de oscuridad.
    """
    if not (night.dusk_astronomical and night.dawn_astronomical):
        return 0.0
    return round(night_report.usable_hours, 1)


def _objeto(resultado) -> dict:
    """Un objeto del catalogo, con lo que hace falta para buscarlo y pintarlo.

    La traza sale de `resultado.trace`, que ya trae altura y azimut de CADA
    muestra -- tambien de las que estan bajo el minimo -- y esta sobre la misma
    rejilla adaptativa que usa `nightview` para los marcos de la cupula. Asi el
    punto `i` de la traza ES el marco `i` del deslizador, sin remuestrear nada
    y sin una segunda pasada de efemerides.

    Es lo que estaba roto hasta hoy: la traza venia de otra rejilla y recortada
    a los tramos sobre el horizonte, el marcador se buscaba "por tiempo mas
    cercano" y se quedaba clavado media noche.
    """
    alt, az, rend, limita, sep = [], [], [], [], []
    for paso in resultado.trace:
        alt.append(paso.get("alt"))
        az.append(paso.get("az"))
        rend.append(round(float(paso.get("yield") or 0.0), 3))
        limita.append("-" if paso.get("too_low")
                      else LIMITA_CODIGO.get(paso.get("limiting"), "n"))
        # La separacion a la Luna YA la calculaba el recomendador para cada
        # muestra y se tiraba: solo sobrevivia el minimo de la noche. Y es la
        # que cambia -- la Luna se mueve y el objeto tambien -- asi que el
        # numero util es el de CADA momento, no el peor de todos.
        sep.append(paso.get("moon_sep"))

    return {
        "nombre": resultado.target.name,
        "tipo": resultado.target.kind,
        "clase": resultado.target.difficulty,
        "ra": resultado.target.ra_deg,
        "dec": resultado.target.dec_deg,
        "nota": resultado.target.note,
        # Otros nombres por los que alguien lo buscaria. La pagina en ingles
        # buscaba "Veil" y no encontraba el Velo.
        "alias": list(resultado.target.aliases),
        "horas_si_despeja": round(resultado.q_conditional, 1),
        "horas_esperadas": round(resultado.q_expected, 1),
        "horas_sobre_minimo": round(resultado.hours_above_minimum, 1),
        "altura_maxima": round(resultado.max_altitude, 1),
        "separacion_luna": round(resultado.min_moon_separation, 1),
        "mejor_hora": (resultado.best_hour.isoformat(timespec="minutes")
                       if resultado.best_hour else None),
        "veredicto": resultado.verdict,
        "porque": resultado.reason,
        # Arrays paralelos y no una lista de objetos: son 44 objetos por 59
        # marcos, y con claves repetidas el fichero se iba al triple.
        "alt": alt, "az": az, "rend": rend, "limita": "".join(limita),
        "sep_luna": sep,
        # Los tres instantes que se marcan en el perfil. El paso por el
        # meridiano se detecta por el azimut cruzando el sur (o el norte para
        # circumpolares altas), que es la definicion, y no se confunde con el
        # maximo cuando el objeto culmina fuera de la ventana de la noche.
        **_hitos(alt, az),
    }


def _hitos(alt: list, az: list) -> dict:
    """Maximo, minimo y paso por el meridiano, en indices de marco."""
    validos = [i for i, a in enumerate(alt) if a is not None]
    if not validos:
        return {"i_max": None, "i_min": None, "i_meridiano": None}
    i_max = max(validos, key=lambda i: alt[i])
    # El minimo UTIL es el mas bajo estando por encima del horizonte: marcar
    # -4 grados no ayuda a planificar, solo dice que el objeto se ha puesto.
    arriba = [i for i in validos if alt[i] > 0]
    i_min = min(arriba, key=lambda i: alt[i]) if arriba else None
    meridiano = None
    for j in range(1, len(validos)):
        a, b = validos[j - 1], validos[j]
        if alt[a] is None or alt[b] is None:
            continue
        # Distancia angular al sur, con el signo: cambia de lado al cruzar.
        antes = (az[a] - 180.0 + 180.0) % 360.0 - 180.0
        ahora = (az[b] - 180.0 + 180.0) % 360.0 - 180.0
        if antes <= 0 < ahora or ahora <= 0 < antes:
            if abs(antes) < 90 and abs(ahora) < 90:      # cruce por el SUR
                meridiano = b if abs(ahora) < abs(antes) else a
                break
    if meridiano is None and alt[i_max] is not None:
        # Circumpolar o culminacion al norte: el maximo ES el paso.
        meridiano = i_max
    return {"i_max": i_max, "i_min": i_min, "i_meridiano": meridiano}


def _partir_por_luna(skies: list) -> dict:
    """La noche astronomica, partida en horas con Luna y sin ella.

    `moonless` es el tramo SEGUIDO mas largo sin Luna, y solo se rellena si hay de las
    dos cosas: con Luna toda la noche, o ninguna, no hay nada que repartir.
    """
    noche = [s for s in skies if s.is_night]
    vacio = {"moon_up": False, "moon_altitude_max": None, "moonless": None,
             "moonless_hours": 0.0, "sky_dark": None, "sky_moon": None}
    if not noche:
        return vacio
    con = [s for s in noche if s.moon_altitude > 0]
    vacio["moon_altitude_max"] = max(s.moon_altitude for s in noche)
    if not con:
        return {**vacio, "sky_dark": statistics.median(s.predicted_mag for s in noche)}
    tramos, actual = [], []
    for s in noche + [None]:
        if s is not None and s.moon_altitude <= 0:
            actual.append(s)
        elif actual:
            tramos.append(actual)
            actual = []
    luna = {**vacio, "moon_up": True,
            "sky_moon": statistics.median(s.predicted_mag for s in con)}
    if not tramos:
        return luna
    mejor = max(tramos, key=lambda t: t[-1].t_utc - t[0].t_utc)
    desde, hasta = mejor[0].t_utc, mejor[-1].t_utc
    return {**luna, "moonless": (desde, hasta),
            "moonless_hours": (hasta - desde).total_seconds() / 3600,
            "sky_dark": statistics.median(s.predicted_mag for s in mejor)}


def _claro_seguido(night_report) -> tuple[tuple | None, float | None]:
    """El bloque seguido mas largo con probabilidad >= 0,5, y sus horas.

    `best_window` termina en la MARCA de su ultima casilla; aqui cuenta entera, recortada
    a la noche astronomica."""
    ventana = night_report.best_window
    if ventana is None:
        return None, (0.0 if night_report.hours else None)
    paso = dt.timedelta(hours=night_report.step_hours)
    desde, hasta = night_report._clip_to_darkness(ventana[0], ventana[1] + paso)
    return (desde, hasta), max(0.0, (hasta - desde).total_seconds() / 3600)


def _planetas_de_noche(times, site) -> tuple:
    """Planetas que pasan de 30 grados con el Sol por debajo de -6, y a que hora.

    La rejilla empieza una hora antes del ocaso y acaba una despues del orto: sin mirar
    el Sol, un planeta de mediodia contaba como objetivo de la noche."""
    from .skyobjects import planet_positions
    from .targets import Target
    oscuro = [t for t, sol in zip(times, sun_positions(times, site)) if sol.altitude < -6]
    if not oscuro:
        return ()
    arriba = []
    for planeta in planet_positions(oscuro[len(oscuro) // 2], site):
        alturas, _, _ = Target(planeta["name"], planeta["ra"], planeta["dec"],
                               "planet", 1.0, "normal").positions(oscuro, site)
        i = int(alturas.argmax())
        if alturas[i] >= 30.0:
            arriba.append((planeta["name"], round(float(alturas[i]), 1), oscuro[i]))
    return tuple(sorted(arriba, key=lambda p: -p[1]))


def _superficie(times, skies, site, root) -> dict:
    """Humedad, margen de rocio y viento de la noche DE LA QUE SE HABLA.

    Hasta el 28-12-2026 salian del sensor en el momento de publicar, tambien para la
    noche de maniana: una tarde ventosa ponia en rojo la noche siguiente, y a mediodia
    el rocio de la madrugada no existia. Ahora es la prevision sin su sesgo, y el sensor
    solo manda con la noche en curso, que es cuando mide lo que se pregunta.
    """
    oscuras = [s.t_utc for s in skies if s.is_night] or list(times)
    prevista = night_surface(oscuras[0], oscuras[-1], site.site_id, root)
    if not oscuras[0] <= dt.datetime.now(dt.timezone.utc) <= oscuras[-1]:
        return prevista
    try:
        ahora = site_now.fetch(site=site)
        fresco = ahora.meteo_fresh
    except Exception:
        return prevista            # la pagina de AstroCamp se cae a ratos
    if not fresco:
        return prevista
    medida = {campo: valor if _plausible(clave, valor) else None for campo, clave, valor in (
        ("humidity", "humedad", ahora.rh_out), ("dew_margin", "margen_rocio", ahora.dew_margin),
        ("wind", "viento_ms", ahora.wind_ms))}
    margenes = [m for m in (medida["dew_margin"], prevista["dew_margin"]) if m is not None]
    return {"humidity": prevista["humidity"] if medida["humidity"] is None else medida["humidity"],
            "wind": prevista["wind"] if medida["wind"] is None else medida["wind"],
            # Lo que falta de noche puede ser peor que lo de ahora: manda el menor.
            "dew_margin": min(margenes) if margenes else None}


def _condiciones(night_report, turbulence, transparency, fondo_tipico, times, site,
                 skies=(), root=None):
    """Traduce la noche al vocabulario de la base de consejos."""
    luna = _partir_por_luna(skies)
    usable = None
    if luna["moonless"]:
        desde, hasta = luna["moonless"]
        dentro = [h.usable_probability for h in night_report.hours
                  if desde - dt.timedelta(minutes=30) <= h.t_utc <= hasta]
        usable = sum(dentro) / len(dentro) if dentro else None
    try:
        planetas = _planetas_de_noche(times, site)
    except Exception:
        logger.exception("no se pudo mirar que planetas suben esta noche")
        planetas = ()
    claro, claro_horas = _claro_seguido(night_report)
    return Conditions(
        moon_illumination=night_report.moon_illumination,
        sky_mag=fondo_tipico,
        seeing_tercile=turbulence.tercile,
        seeing_range=turbulence.range_arcsec,
        aod=transparency.aod_site,
        k_total=transparency.k_total,
        dust_alert=transparency.dust_alert,
        angstrom=transparency.angstrom,
        open_probability=night_report.opening_probability,
        dark_hours=night_report.dark_hours,
        planets_up=planetas,
        moonless_usable=usable,
        clear_run=claro,
        clear_run_hours=claro_horas,
        **luna,
        **_superficie(times, skies, site, root),
    )


def verificacion_viento() -> dict:
    """Envoltorio para poder sustituirlo en los tests sin tocar la BD."""
    try:
        return wind_correction()
    except Exception:
        return {"factor": 1.0, "applied": False}


# Columnas del archivo con las que se puede tapar un hueco de la descarga en
# vivo, y a que campo del panel corresponden. Solo lo que el scraper guarda
# cada 5 minutos: no se rellena nada que no se este midiendo de verdad.
# Rango fisicamente posible de cada lectura. Un sensor que devuelve cero no
# esta diciendo "cero": esta diciendo que no ha leido, y publicarlo tal cual es
# lo que hizo que el panel ensenara "viento 0 km/h" con la pagina a medias.
# SPEC 5 ya lo pedia -- "descartar por frescura y rango fisico" -- y hasta hoy
# solo se aplicaba al fotometro.
RANGOS = {
    "temperatura": (-25.0, 45.0),
    "humedad": (1.0, 100.0),
    "punto_rocio": (-40.0, 30.0),
    "viento_ms": (0.0, 60.0),
    "presion": (700.0, 950.0),
    "cielo_ir": (-60.0, 30.0),
    "cielo_indice": (-50.0, 100.0),
    # Direccion en grados y margen de rocio (temperatura - punto de rocio): no
    # se rescatan del archivo, pero un valor fuera de rango no se publica.
    "viento_dir": (0.0, 360.0),
    "margen_rocio": (-70.0, 75.0),
}


def _redondeado(valor, decimales: int) -> float | None:
    """`round` de un float finito, o None si lo que llego no lo es."""
    numero = finito(valor)
    return None if numero is None else round(numero, decimales)


def _plausible(campo: str, valor) -> bool:
    """Si el valor cae dentro de lo que ese sensor puede medir de verdad.

    Un NaN, un infinito o una cadena NO son plausibles (G4, 02-12-2026): con
    `float(valor)` a secas una cadena lanzaba y un NaN pasaba cualquier
    comparacion como "falso" por casualidad, no por diseno.
    """
    numero = finito(valor)
    if numero is None:
        return False
    minimo, maximo = RANGOS.get(campo, (float("-inf"), float("inf")))
    return minimo <= numero <= maximo


DESDE_ARCHIVO = {
    "temperatura": "t2m", "humedad": "rh", "viento_ms": "wind",
    "presion": "station_pressure", "punto_rocio": "dew_point",
    "cielo_ir": "t_sky_ir", "cielo_indice": "sky_index",
}


# El recuento de techos, pero SOLO el de la fila que trae `roof_open`: la columna
# `quality_flags` la llevan tambien los demas instrumentos.
CUENTA_TECHOS = "CASE WHEN roof_open IS NOT NULL THEN quality_flags END"

# Cuanto hacia atras se rescata una lectura cuando la fuente no responde.
#
# ERAN SEIS HORAS Y SE QUEDABAN CORTAS EN EL CASO QUE IMPORTA. El 31-08-2026 la
# pagina de AstroCamp llevaba caida desde las 10:22 UTC; a las 18:02 el rescate
# no alcanzaba, y el panel publico solo temperatura y humedad -- que venian de
# AEMET, otra fuente que sigue viva y que no da viento ni presion ni nubes. O
# sea que el sensor se quedaba en blanco justo cuando la caida se hacia larga,
# que es justo cuando hace falta saber cual fue la ultima lectura.
#
# Siete dias, y no "sin limite", porque un dato de hace un mes ya no describe
# nada aunque se etiquete. Lo que hace honesto ensenar una lectura vieja no es
# el plazo: es que viaje CUANDO se midio y que la pagina lo grite.
RESCATE_HORAS = 24 * 7


def _ultimo_del_archivo(columnas: list[str], root=None) -> dict:
    """El valor mas reciente de cada columna, con su hora. Vacio si no hay."""
    if not columnas:
        return {}
    try:
        from .queries import connect
        conexion = connect(root)
        salida = {}
        for columna in columnas:
            fila = conexion.execute(f"""
                SELECT {columna}, t_utc FROM measurements
                WHERE {columna} IS NOT NULL
                  AND t_utc > now() - INTERVAL {RESCATE_HORAS} HOUR
                ORDER BY t_utc DESC LIMIT 1
            """).fetchone()
            if fila:
                salida[columna] = (fila[0], fila[1])
        return salida
    except Exception:
        return {}


def _cuenta_de_techos(flags) -> tuple[int, int] | None:
    """(abiertos, total) de los `quality_flags` de una fila de techos
    ("open=17/18;..."), o None si no lo dicen o no puede ser."""
    encontrado = re.match(r"open=(\d+)/(\d+)(?:;|$)", str(flags or ""))
    if not encontrado:
        return None
    abiertos, total = int(encontrado[1]), int(encontrado[2])
    return (abiertos, total) if 0 < total and abiertos <= total else None


def _sensores(site: Site, root=None) -> dict | None:
    """El sitio ahora mismo. None si la pagina de AstroCamp no responde.

    La pagina VUELVE INCOMPLETA a ratos, y eso no es una hipotesis: el
    29-08-2026 se publico un panel con dos casillas y `incompleto` diciendo que
    faltaban "estaciones meteo, techos y registro de seguridad" -- mientras el
    techo estaba abierto de verdad, 18 de 18. Publicar el hueco tal cual hacia
    que la pagina pintase AUSENCIA DE DATO como si fuera dato: "0/18 techos" no
    es "cero techos abiertos", es "no lo se", y se leen igual.

    Asi que lo que falta se completa desde NUESTRO archivo, que el scraper
    llena cada 5 minutos, y cada valor dice de donde sale y de cuando es. Lo
    que no se pueda completar se queda a None y la pagina tiene que callarse,
    no poner un cero.
    """
    try:
        ahora = site_now.fetch(site=site)
    except Exception:
        ahora = None

    # La hora del fotograma de la allsky. Va aqui y no en la noche porque
    # caduca igual que los sensores: `ahora.json` se reescribe cada pocos
    # minutos y `noche.json` cada seis horas. Si la camara no contesta se queda
    # a None y la pagina se calla, como con todo lo demas de este bloque.
    try:
        from .workers.fetch_allsky import frame_utc
        fotograma = frame_utc()
    except Exception:
        fotograma = None

    panel = {
        "allsky_utc": fotograma.isoformat(timespec="seconds") if fotograma else None,
        "leido_utc": (ahora.retrieved_at.isoformat(timespec="seconds")
                      if ahora else None),
        "medido_utc": (ahora.t_utc.isoformat(timespec="seconds")
                       if ahora and ahora.t_utc else None),
        "antiguedad_min": _redondeado(getattr(ahora, "age_minutes", None), 1),
        "fresco": bool(ahora and ahora.meteo_fresh),
        "temperatura": getattr(ahora, "t_out", None),
        "humedad": getattr(ahora, "rh_out", None),
        "punto_rocio": getattr(ahora, "dew_point", None),
        "margen_rocio": _redondeado(getattr(ahora, "dew_margin", None), 1),
        "riesgo_rocio": "desconocido",   # se deriva del margen PUBLICADO, mas abajo
        "viento_ms": getattr(ahora, "wind_ms", None),
        "viento_dir": getattr(ahora, "wind_dir", None),
        "presion": getattr(ahora, "pressure", None),
        "cielo_ir": getattr(ahora, "sky_temp", None),
        "cielo_indice": getattr(ahora, "sky_index", None),
        "cielo_fresco": bool(ahora and ahora.sky_fresh),
        "cielo_despejado": getattr(ahora, "sky_clear", None),
        # 0/0 NO es "ningun techo abierto": es que no vino el bloque. Se
        # publica None para que la pagina no pueda confundirlos.
        "techos_abiertos": (ahora.roofs_open if ahora and ahora.roofs_total else None),
        "techos_total": (ahora.roofs_total if ahora and ahora.roofs_total else None),
        "estado_seguridad": getattr(ahora, "safety_status", None),
        "incompleto": getattr(ahora, "missing_note", None) if ahora else "sin respuesta",
    }

    # Lo que entra de fuera se coacciona a float finito ANTES de mirar nada
    # (G4): una cadena o un NaN no pueden llegar al JSON ni a una resta.
    for campo in (*DESDE_ARCHIVO, "viento_dir", "margen_rocio", "antiguedad_min"):
        panel[campo] = finito(panel.get(campo))
    # `margen_rocio` y `viento_dir` no se rescatan del archivo, pero tampoco se
    # publican fuera de rango; el margen se vuelve a derivar mas abajo si se puede.
    for campo in ("viento_dir", "margen_rocio"):
        if not _plausible(campo, panel[campo]):
            panel[campo] = None
    # Se sustituye lo que falta Y lo que no puede ser: un cero de viento con la
    # pagina a medias no es calma, es una lectura que no llego.
    faltan = [campo for campo in DESDE_ARCHIVO
              if not _plausible(campo, panel.get(campo))]
    for campo in faltan:
        panel[campo] = None
    archivo = _ultimo_del_archivo([DESDE_ARCHIVO[c] for c in faltan], root)
    completados = {}
    for campo in faltan:
        valor = archivo.get(DESDE_ARCHIVO[campo])
        if valor is None:
            continue
        # Lo rescatado pasa por la misma puerta que lo vivo (G4b): un NaN, una
        # cadena o un valor fuera de rango del archivo no se publica.
        rescatado = finito(valor[0])
        if not _plausible(campo, rescatado):
            continue
        panel[campo] = rescatado
        completados[campo] = valor[1].isoformat(timespec="seconds")
    # EL MARGEN DE ROCIO ES UNA RESTA, Y UNA RESTA EXIGE LA MISMA HORA. Con
    # AstroCamp caida el 31-08-2026 la temperatura se rescataba de AEMET (16:00
    # UTC, viva) y el punto de rocio de AstroCamp (10:21, muerta): la resta daba
    # 25,8 grados de margen mezclando dos instantes separados casi seis horas.
    # Un numero perfectamente plausible y sin ningun significado, en un campo
    # que avisa de condensacion.
    #
    # Se deriva solo si las dos partes son del MISMO momento. Si no, se calla:
    # lo que falta aqui no es un dato, es su simultaneidad, y eso no se rescata.
    def _cuando(campo):
        return completados.get(campo) or panel.get("medido_utc")

    if (panel["temperatura"] is not None and panel["punto_rocio"] is not None
            and panel["margen_rocio"] is None
            and _cuando("temperatura") == _cuando("punto_rocio")):
        panel["margen_rocio"] = round(panel["temperatura"] - panel["punto_rocio"], 1)
    # El riesgo sale del margen que SE PUBLICA, no del de `site_now` (G4b): con
    # temperatura NaN este decia "bajo" mientras `margen_rocio` iba a null, y un
    # margen rederivado del archivo se quedaba en "desconocido".
    panel["riesgo_rocio"] = site_now.dew_risk_of(panel["margen_rocio"])
    # LOS TECHOS TAMBIEN, pero en OTRAS claves: `techos_abiertos` y `techos_total`
    # son lo que dice la pagina ahora, y se quedan a None. Lo rescatado es el
    # estado (`techos_estado_archivo`, si habia ALGUNO abierto) y cuando.
    #
    # Y, desde el 23-12-2026, cuantos: `roof_open` es True igual con 1 de 18 que con
    # 18 de 18, y con 1 de 18 el observatorio no esta abierto. La cuenta va en los
    # `quality_flags` de esa misma fila; si no la trae, o es de otra hora, no se pone.
    #
    # Y es la casilla que mas pesa de la pagina, asi que la etiqueta de la web
    # importa mas aqui que en ningun otro sitio: un "abierto" de hace ocho horas
    # sin decir que es de hace ocho horas se lee como "el observatorio esta
    # funcionando esta noche".
    if panel["techos_total"] is None:
        filas = _ultimo_del_archivo(["roof_open", CUENTA_TECHOS], root)
        historico, flags = filas.get("roof_open"), filas.get(CUENTA_TECHOS)
        if historico is not None:
            panel["techos_estado_archivo"] = bool(historico[0])
            completados["techos"] = historico[1].isoformat(timespec="seconds")
            cuenta = (_cuenta_de_techos(flags[0])
                      if flags is not None and flags[1] == historico[1] else None)
            if cuenta:
                panel["techos_abiertos_archivo"], panel["techos_total_archivo"] = cuenta

    # Que se completo y de cuando: sin esto el panel diria "18 grados" sin decir
    # que ese 18 es de hace veinte minutos.
    panel["del_archivo"] = completados
    # EL FOTOMETRO MANDA. Es medida y todo lo demas de esta pagina es
    # estimacion, asi que el fondo de cielo de AHORA sale de el y no del modelo.
    panel.update(_fotometro_ahora(root))
    return panel


def _fotometro_ahora(root=None) -> dict:
    """La ultima lectura valida del fotometro, con su hora.

    Hasta hoy la mas reciente que teniamos era de mas de un dia antes, porque
    `fetch_tess` rellena por meses. Ahora hay un trabajo en vivo cada diez
    minutos y esto lo lee del archivo, que es donde ese trabajo lo deja.
    """
    try:
        from .queries import connect
        fila = connect(root).execute("""
            SELECT sky_mag_raw, t_utc FROM measurements
            WHERE instrument_type = 'TESS' AND sky_mag_raw IS NOT NULL
              AND t_utc > now() - INTERVAL 3 HOUR
            ORDER BY t_utc DESC LIMIT 1
        """).fetchone()
    except Exception:
        return {}
    if not fila:
        return {"cielo_mag_medido": None, "cielo_mag_medido_utc": None}
    # Sin lectura finita no se publica la hora ni el instrumento: una marca de
    # tiempo con la medida a null diria que se midio algo (G4b).
    lectura = _redondeado(fila[0], 2)
    if lectura is None or fila[1] is None:
        return {"cielo_mag_medido": None, "cielo_mag_medido_utc": None}
    return {"cielo_mag_medido": lectura,
            "cielo_mag_medido_utc": fila[1].isoformat(timespec="seconds"),
            "cielo_mag_instrumento": "TESS stars289"}


# Lo que la cupula necesita y lo que NO. `nightview.build()` da 623 kB: de
# ellos, `lanes` son 536 -- las trazas de solo diez objetos, que aqui ya viajan
# en `objetos` para los 44 y alineadas con los marcos -- y `galaxy` son 58 de la
# version antigua de la Via Lactea, la de 2.600 puntos a mano que el 28-08 se
# sustituyo por la panoramica. Ninguno de los dos se publica.
CUPULA_FUERA = ("lanes", "galaxy", "roof", "advice")


def _cupula(site: Site) -> dict | None:
    """La noche entera, lista para pintar. None si algo no responde.

    Sale de `nightview`, que es exactamente lo que come el mockup de la cupula:
    asi la web pinta la MISMA noche que la vista interna, con la misma fisica y
    los mismos numeros, en vez de una version parecida que acabaria
    discrepando. Lo que se pinta por pixel -- el fondo natural, la Via Lactea,
    la dispersion lunar, el crepusculo, la nube iluminada -- se calcula en el
    navegador a partir de estos datos, y esa es la unica fisica que corre ahi:
    es un RENDER, no una segunda opinion sobre la noche.
    """
    try:
        from .nightview import build as build_nightview
        cupula = build_nightview(site=site)
    except Exception:
        return None
    return {clave: valor for clave, valor in cupula.items()
            if clave not in CUPULA_FUERA}


def _curva_techo_publicada(calibrator) -> dict | None:
    """Los parametros de la curva del techo y de donde salio cada uno, para
    que el JSON no publique un cruce y una pendiente sin su procedencia."""
    if calibrator is None or getattr(calibrator, "truth", "fotometro") != "techo":
        return None
    return {
        "metodo": calibrator.method,
        "cruce_nube": round(calibrator.crossing, 2),
        "pendiente": round(calibrator.cloud_weight, 2),
        "pendiente_p10_p90": [round(calibrator.slope_low, 2),
                              round(calibrator.slope_high, 2)],
        "meses": calibrator.months,
        "noches": calibrator.nights,
        "noches_objetivo": calibrator.nights_target,
        "mae_mensual": round(calibrator.monthly_mae, 3),
        "mae_mensual_climatologia": round(calibrator.monthly_mae_climatology, 3),
        "mae_fuera_de_muestra": (round(calibrator.held_out_mae, 3)
                                 if calibrator.held_out_mae is not None else None),
    }


def _formula_capas_publicada(fitted) -> dict | None:
    """Los coeficientes de la formula de capas y con que se ajustaron."""
    if fitted is None:
        return None
    return {
        "ajustada_el": fitted.fitted_at,
        "noches": fitted.nights,
        "horas": fitted.hours,
        "desde": fitted.first_night,
        "hasta": fitted.last_night,
        "variables": list(fitted.variables),
        "coeficientes": {k: [round(v, 3) for v in w] for k, w in fitted.coefficients.items()},
        "fuera_de_muestra": fitted.out_of_sample,
    }


def _avisos_formula_capas(fitted, salidas: list[dict]) -> list[str]:
    """Los avisos cuando se publica la formula de capas: que es, y que noches no la llevan."""
    avisos = []
    if fitted is not None:
        nota = fitted.out_of_sample.get("0")
        avisos.append(
            f"La probabilidad sale de la fórmula de capas: nube baja, media y alta de "
            f"cuatro modelos, lluvia y viento, ajustada contra el techo real con "
            f"{fitted.nights} noches ({fitted.first_night} a {fitted.last_night})"
            + (f"; hora a hora y fuera de muestra, Brier {nota['brier']:.3f} contra "
               f"{nota['climatology']:.3f} de decir siempre la media" if nota else "")
            + "."
            + ("" if fitted.covers_a_year else " Aún no ha visto un año entero: en las "
               "estaciones que le faltan es una extrapolación."))
        avisos.append("Con la fórmula de capas el viento no cierra la hora por sí mismo: ya baja "
                      "la probabilidad, con la racha prevista sin corregir. Solo la cierra por "
                      f"encima de {GUST_EXTREME * 3.6:.0f} km/h.")
    for noche in salidas:
        if noche.get("formula_aviso"):
            avisos.append(f"Noche del {noche['noche']}: {noche['formula_aviso']}.")
    return avisos


def _avisos_curva_techo(calibrator) -> list[str]:
    """Lo que hay que saber de la curva del techo, con la nota de las 60 noches
    DENTRO del producto: el dia que se cumpla lo dira el propio JSON."""
    if getattr(calibrator, "truth", "fotometro") != "techo":
        return ["La probabilidad se calibró contra el fotómetro, no contra el "
                "techo real: sobre 31 meses de techo salía 26 puntos optimista."]
    avisos = []
    if calibrator.nights_missing:
        avisos.append(
            f"La curva del techo tiene el cruce ({calibrator.crossing:.0%} de nube) "
            f"de {calibrator.months} meses y la pendiente de solo "
            f"{calibrator.nights} noches (intervalo {calibrator.slope_low:.1f} a "
            f"{calibrator.slope_high:.1f}): faltan {calibrator.nights_missing} noches "
            f"para reajustarla entera por horas. Ese día hay que COMPROBAR que el "
            f"cruce horario siga cerca del mensual.")
    elif calibrator.method.startswith("horario"):
        # Desde el 26-10-2026 (M1) el cruce del 30 % mensual ya no es la
        # referencia: era el que ponia el techo de 0,72 a la curva. Los meses
        # quedan como comprobacion, y eso es lo que se publica.
        avisos.append(
            f"La curva del techo ya se ajusta por horas ({calibrator.nights} "
            f"noches de noche astronómica, con la nube disponible a las 15 UTC): "
            f"cruce al {calibrator.crossing:.0%} de nube. Comprobación con los "
            f"meses: MAE mensual {calibrator.monthly_mae:.3f} contra "
            f"{calibrator.monthly_mae_climatology:.3f} de la climatología.")
    else:
        avisos.append(
            f"Hay {calibrator.nights} noches de techo pero el ajuste por horas "
            f"salió sin sentido físico: manda el cruce mensual "
            f"({calibrator.crossing:.0%} de nube).")
    if not calibrator.beats_climatology:
        avisos.append("La curva del techo NO mejora a la climatología mensual: "
                      "trátala como un supuesto.")
    return avisos


def build(site: Site = NERPIO, *, nights: int = 2, root=None) -> dict:
    """`nights` son las noches ENTERAS, las de `noches`. Con la formula de capas van ademas,
    en `noches_siguientes`, las ligeras de los plazos con pericia medida (`LEAD_SKILL`).

    Van APARTE y no al final de `noches` a proposito: quien lee `noches` (la web, la nota
    diaria, el examen, la noche en curso) cuenta con que la primera es la de hoy, la
    siguiente la de maniana y todas llevan cielo, catalogo y consejos.
    """
    calibrator = load_calibrator()
    now = dt.datetime.now(dt.timezone.utc)

    salidas, plazos = [], []
    for offset in range(nights):
        noche = _night(now + dt.timedelta(days=offset), site, root,
                       with_catalogue=(offset == 0))
        if noche:
            salidas.append(noche)
            plazos.append(offset)

    avisos = []
    # Con la formula de capas, `confianza` describe esa. Si TODAS las noches han caido
    # a la vigente, lo que se ha publicado es la vigente, y es la que se describe.
    capas = any(n.get("formula") == rooflayers.FORMULA_LAYERS for n in salidas)
    # Una noche que cayo a la vigente lleva los avisos de la vigente, aunque otra no.
    vigente = not capas or any(n.get("formula") != rooflayers.FORMULA_LAYERS for n in salidas)
    ajuste = rooflayers.LayersFit.load(rooflayers.path_for(root)) if capas else None
    siguientes = None
    if rooflayers.published_formula() == rooflayers.FORMULA_LAYERS:
        avisos.extend(_avisos_formula_capas(ajuste, salidas))
        siguientes, sin_publicar = _nights_ahead(nights, now, site, root)
        avisos.extend(sin_publicar)
        for lead, noche in zip(plazos, salidas):
            # La pericia medida es la de la formula de capas: la noche que cayo a la
            # vigente no se la puede apuntar.
            if noche.get("formula") == rooflayers.FORMULA_LAYERS:
                noche["antelacion_dias"], noche["fiabilidad"] = lead, _reliability(lead)
    if calibrator is None and vigente:
        avisos.append("La probabilidad NO está calibrada: es la salida cruda "
                      "del modelo, que aquí es peor que la climatología.")
    elif vigente:
        avisos.extend(_avisos_curva_techo(calibrator))
        # El aviso del desajuste de modelo viaja tal cual: si la curva se esta
        # aplicando a otro proveedor, quien lea el JSON tiene que enterarse.
        for linea in report(now, site, root).calibration_note.splitlines():
            if "AVISO" in linea and "fórmula de capas" not in linea:
                avisos.append(linea.strip())
    avisos.append("El seeing es experimental y sin calibrar con FWHM local: se "
                  "publica en terciles, nunca en arcosegundos sueltos.")
    # La racha alimenta una puerta de SEGURIDAD y no tiene verdad terreno en
    # ninguna fuente. Lo que si se mide es el viento medio, y sale corto: eso
    # es exactamente el sentido en el que una puerta no puede fallar en
    # silencio, asi que se publica.
    viento = wind_correction()
    if vigente and not viento.get("applied") and viento.get("bias") is not None:
        avisos.append(
            f"La puerta de viento NO está calibrada y el modelo se queda CORTO: "
            f"sobre {viento['n']} horas medidas contra la estacion del sitio "
            f"prevé el {viento['ratio']*100:.0f} % del viento medio real "
            f"({viento['bias']:+.1f} m/s). La racha, que es la que decide, no "
            f"tiene verdad terreno en ninguna fuente. Trata el veredicto de "
            f"abrir como optimista en viento.")
    if salidas and salidas[0]["cielo"]["seeing"]["origen"] == "supuesto":
        avisos.append("No hay previsión de viento en altura para esta noche: "
                      "el seeing sale de un valor supuesto.")
    if salidas and salidas[0]["cielo"]["transparencia"]["origen"] == "supuesto":
        avisos.append("No hay previsión de aerosol para esta noche: la "
                      "transparencia sale de un valor supuesto.")

    # DE DONDE SALEN RACHA, CAPE Y LLUVIA, que desde el 01-09-2026 pueden venir
    # de una malla distinta de la de la nube. Es correcto -- esas tres pasan por
    # umbrales físicos y no por la curva calibrada, así que la malla no las
    # invalida -- pero no puede ser silencioso: quien lea "NO abrir" tiene
    # derecho a saber qué modelo lo dijo.
    try:
        from .tonight import safety_source
        from .ephem import night_for
        noche_actual = night_for(now, site)
        fuentes = safety_source(site, noche_actual.window_start,
                                noche_actual.window_end, root)
    except Exception:
        fuentes = []
    if not fuentes:
        avisos.append("No hay previsión de racha, CAPE ni precipitación para "
                      "esta noche: las puertas de seguridad no han podido "
                      "comprobar nada y el veredicto de abrir solo mira nubes.")
    elif capas:
        avisos.append("Las puertas de lluvia y de tormenta salen de %s."
                      % ", ".join(fuentes))
    elif calibrator and fuentes != [calibrator.trained_on_model]:
        avisos.append("La racha, el CAPE y la lluvia salen de %s, no de la "
                      "malla con la que se calibró la nube (%s): son umbrales "
                      "físicos y no la curva, así que la malla no los invalida."
                      % (", ".join(fuentes), calibrator.trained_on_model))

    return {
        "generado_utc": now.isoformat(timespec="seconds"),
        "sitio": {
            "nombre": site.name,
            "mpc": "I79",
            "lat": site.latitude,
            "lon": site.longitude,
            "altitud_m": site.site_elevation,
        },
        "noches": salidas,
        # Las de despues, ligeras y solo con la formula de capas (`_nights_ahead`).
        **({"noches_siguientes": siguientes} if siguientes is not None else {}),
        # Que es cada probabilidad de `noches[].horas[]`, dentro del JSON (M8).
        "campos_hora": _campos_hora_capas() if capas else CAMPOS_HORA,
        "atribucion": _atribucion_capas(salidas) if capas else _atribucion(),
        # Lo que los sensores del sitio dicen AHORA. No es prevision y no se
        # mezcla con ella: va con su antiguedad delante para que la pagina
        # pueda apagar un numero viejo en vez de ensenarlo como si fuera de
        # este minuto.
        "sensores": _sensores(site, root),
        # La cupula, con la Luna y las nubes proyectadas: lo que hace falta
        # para dibujar CUALQUIER objeto del catalogo sin recalcular nada.
        "cupula": _cupula(site),
        "confianza": {
            # Que formula se ha pedido publicar; cada noche dice en `formula` la que lleva.
            "formula": rooflayers.published_formula(),
            "formula_capas": _formula_capas_publicada(ajuste),
            "calibrado": calibrator is not None,
            # Contra QUE se calibro: "techo" es el estado real de los techos de
            # Nerpio; "fotometro" es el residuo contra el modelo de cielo (que
            # mide la Luna ademas de las nubes, y salia 26 puntos optimista).
            "verdad_terreno": getattr(calibrator, "truth", "fotometro") if calibrator else None,
            "curva_techo": _curva_techo_publicada(calibrator),
            "pares_de_entrenamiento": calibrator.trained_on if calibrator else 0,
            "bss_sobre_climatologia": (
                round(1 - calibrator.brier / calibrator.brier_climatology, 3)
                if calibrator else None),
            "modelo_calibrado": calibrator.trained_on_model if calibrator else None,
            "curva_ajustada_el": calibrator.fitted_at if calibrator else None,
            # El suelo natural que usa el recomendador. Ya no es la constante de
            # siete anios: se remide cada dia contra el fotometro, porque el
            # cielo de aqui se ha oscurecido 0,56 mag desde 2019.
            "suelo_cielo": _suelo_publicado(),
            "avisos": avisos,
            # Con la formula de capas, `curva_techo` sigue siendo la de respaldo (la
            # vigente) y estos campos pasan a describir la que da los numeros.
            **(_confianza_capas(ajuste, salidas) if capas and ajuste else {}),
        },
    }


def _confianza_capas(fitted, salidas: list[dict]) -> dict:
    skill = fitted.skill(0)
    return {
        "calibrado": True,
        "verdad_terreno": fitted.truth,
        "pares_de_entrenamiento": fitted.hours,
        "bss_sobre_climatologia": round(skill, 3) if skill is not None else None,
        "modelo_calibrado": next(n["modelo_nubes"] for n in salidas
                                 if n.get("formula") == rooflayers.FORMULA_LAYERS),
        "curva_ajustada_el": fitted.fitted_at,
    }


def write(path: Path | None = None, site: Site = NERPIO, *, nights: int = 2,
          root=None, payload: dict | None = None) -> Path:
    """Escribe la noche. Con `payload`, la ya construida en vez de rehacerla.

    Construir cuesta 26 segundos -- 983 objetos por 59 instantes -- y hasta hoy
    el trabajo que escribia el fichero y el que lo publicaba llamaban cada uno
    al suyo: 52 segundos para obtener DOS VECES el mismo JSON. En un disco
    propio eso no se nota; en un runner que se paga por minutos, es la mitad de
    la pasada.
    """
    path = path or DEFAULT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = payload if payload is not None else build(site, nights=nights, root=root)
    # Por `volcar`, como todo JSON publico (G4b): `noche.json` local es el que
    # `publish` lee despues, y un NaN aqui no lo arreglaba nadie.
    path.write_text(volcar(payload, indent=1)[1], encoding="utf-8")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nights", type=int, default=2)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    destino = write(args.out, nights=args.nights)
    print(f"[webexport] {destino} ({destino.stat().st_size} bytes)")
