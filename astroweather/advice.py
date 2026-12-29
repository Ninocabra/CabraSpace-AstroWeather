# -*- coding: utf-8 -*-
"""Que hacer ESTA noche: semaforo por filtro y por familia de objeto.

El producto ya decia como esta la noche y que objetos rinden. Lo que faltaba es
lo que un astrofotografo con experiencia te diria al oido: "con esa Luna no
saques RGB", "hoy Halfa si, OIII no", "el seeing no da para la planetaria".

FORMA: dos filas de semaforos, no una lista de parrafos. Una lista solo ensena
lo que va mal; un semaforo con TODAS las filas ensena tambien lo que va bien, y
de un vistazo. Cada fila trae un veredicto corto y el detalle detras, que la
pagina saca al pasar el cursor.

* **Adquisicion**: RGB, luminancia, Halfa, OIII, SII, dual-band, planetaria.
* **Objetos**: galaxias, nebulosas de emision, de reflexion, planetarias,
  cumulos, e IFN y halos.
* **Fotometria** (26-09-2026): una fila de tecnica y dos de objeto --
  transitos de exoplanetas y estrellas variables --, porque quien mide
  brillos no pregunta por el fondo oscuro sino por un cielo ESTABLE.

Las dos filas se leen cruzadas a proposito: con Luna llena el Halfa esta verde
y el OIII rojo, asi que "nebulosas de emision" sale en ambar -- se pueden, pero
solo por un canal. Eso es una decision de plan, y es la que se venia a tomar.

DE DONDE SALEN LOS UMBRALES. Ninguno se inventa aqui:

* Los cortes de cielo por clase, de `targets.SKY_GATE`; el factor por filtro,
  de `targets.NARROWBAND_FILTERS` (SPEC 2.3). Si cambian alli, cambia el
  semaforo, y no hay dos verdades.
* Los terciles de seeing, de `seeing.py`.
* **Separacion a la Luna**: el fondo toca su minimo alrededor de 80-90 grados
  del disco (Krisciunas & Schaefer; medido tambien en SAAO y en Weihai), y la
  practica publicada pide **40 grados como minimo para banda ancha** cerca de
  la llena y **50-60 con la Luna llena**. De ahi MOON_SEP_MIN y MOON_SEP_GOOD.
* **Filtros estrechos**: 3 nm suprime la luz lunar bastante mejor que 7-12 nm,
  y Halfa y SII aguantan la Luna mucho mejor que el **OIII**, que cae en la
  parte azul del espectro donde la dispersion Rayleigh (~lambda^-4) es mucho
  mas fuerte. Por eso el OIII tiene fila propia y no hereda el indulto del
  Halfa: es el error tipico de la banda estrecha. Cuanto aguanta cada uno sale
  de `targets.NARROWBAND_FILTERS`, y se juzga contra su puerta, no por la fase.
* **Calima y humo NO son lo mismo** (`extinction.py`): el polvo sahariano es
  casi neutro (alfa 0,4) y el humo o la bruma fina castigan el azul (alfa 1,6).
  Hasta el 28-12-2026 este fichero aplicaba al polvo la fisica del humo, y del
  humo no decia nada.

LA NOCHE SE PARTE POR LA LUNA (28-12-2026). Lo que depende de ella se juzga dos
veces, con las horas sin Luna y con las demas (`_por_luna`), porque el consejo
util en media lunacion es CUANDO sacar cada cosa y no un color para toda la noche.
* **Altura**: a 30 grados se atraviesan ~2 masas de aire y queda ~el 81 % del
  flujo cenital; por debajo de 30-35 la dispersion atmosferica empieza a tenir
  los bordes de las estrellas, y la AAVSO recomienda no medir ahi. De ahi
  ALT_MIN_BUENA.
* **Rocio**: se condensa cuando la optica ALCANZA el punto de rocio, y la
  practica es mantener las superficies unos grados por encima. El margen que
  publicamos es aire menos punto de rocio, que es optimista: el frontal radia
  al cielo y esta mas frio que el aire.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from .extinction import total_k
from .site import NERPIO
from .site_now import DEW_MARGIN_CRITICAL, DEW_MARGIN_WATCH
from .targets import (NARROWBAND_FILTERS, OTRA_NOCHE_MAG, SKY_GATE,
                      planetary_another_night, planetary_time_factor)

LOCAL = ZoneInfo(NERPIO.timezone)

# Fraccion iluminada de la Luna por debajo de la cual no se la nombra.
MOON_LOW = 0.25
# "Luna fuerte" es la que ha subido el fondo un factor 2,5 (1 mag), y eso se mira en
# el CIELO. La fase solo decide si no hay dato de cielo: con ella mandando, pasar del
# 54,9 al 55,0 % cambiaba ocho filas de golpe (Gemini, 28-12-2026).
MOON_MID = 0.55
LUNA_FUERTE_MAG = OTRA_NOCHE_MAG
# Con Luna, lo que hay que pasar por encima de la puerta para ir comodo (mag).
MARGEN_CON_LUNA = 0.6
# Fondo sin Luna de referencia cuando la noche no trae el suyo.
CIELO_SIN_LUNA = 21.7
# Rato sin Luna a partir del cual merece la pena cambiar el plan (h), y fraccion de la
# noche a partir de la cual la Luna ya no es lo que la define. Son criterio, no medida.
VENTANA_MIN_H = 1.5
# Un claro mas corto que esto no es un claro: al partir la noche salian de dos minutos.
CLARO_MIN_H = 1.0
# Por debajo de esto no hay plan corto que valga: se dice que no se cuente con la noche.
NOCHE_PERDIDA = 0.15
VENTANA_CASI_TODA = 0.75
# Bloque seguido que pide un transito corto con su linea base (2 h + 1 h por lado).
TRANSITO_MIN_H = 4.0
# Extincion total (mag por masa de aire) desde la que el aire se da por turbio.
K_TURBIO = 0.25
K_AIRE_LIMPIO = total_k(0.0, NERPIO.site_elevation)
ALPHA_FINO = 1.0       # exponente de Angstrom: por encima manda el aerosol fino

# Separacion al disco, en grados.
MOON_SEP_MIN = 40.0
MOON_SEP_GOOD = 80.0

# Altura por debajo de la cual la masa de aire y la dispersion mandan.
ALT_MIN_BUENA = 30.0

# Margen aire-rocio, en grados: los mismos que pinta el panel de sensores.
DEW_CRITICO = DEW_MARGIN_CRITICAL
DEW_VIGILAR = DEW_MARGIN_WATCH

# Viento medio, m/s.
VIENTO_VIGILAR = 5.5
VIENTO_MALO = 8.3

# Humedad relativa a partir de la cual el aerosol CRECE con el agua y la
# extincion sube por encima de lo que dice un AOD seco (crecimiento
# higroscopico: el aerosol capta agua, aumenta de tamano y cambia su indice de
# refraccion). La literatura mide un factor 2,2 en la razon de lidar a RH 92 %,
# # Aqui se usa como aviso, no como correccion: no medimos el crecimiento.
RH_HIGROSCOPICA = 80.0
RH_CRITICA = 92.0

VERDE, AMBAR, ROJO = "verde", "ambar", "rojo"
LIGHTS = (VERDE, AMBAR, ROJO)
ORDEN = {VERDE: 0, AMBAR: 1, ROJO: 2}


@dataclass
class Conditions:
    """Lo que la noche tiene, ya resumido. Lo que no se sabe queda en None y
    entonces la fila lo dice, en vez de adivinar."""

    moon_illumination: float = 0.0
    moon_altitude_max: float | None = None
    moon_up: bool = True
    sky_mag: float | None = None
    seeing_tercile: str | None = None
    seeing_range: tuple[float, float] | None = None
    aod: float | None = None
    k_total: float | None = None
    dust_alert: bool = False
    open_probability: float | None = None
    dark_hours: float = 0.0
    humidity: float | None = None
    dew_margin: float | None = None
    wind: float | None = None
    # Planetas que pasan de ALT_MIN_BUENA con el Sol ya bajo, con su altura maxima
    # y, si se sabe, a que hora. La familia "Planetas y Luna" no se decide por el
    # fondo de cielo sino por si hay algo que apuntar y por el seeing.
    planets_up: tuple[tuple, ...] = ()
    # El color del aerosol: < 1 polvo, > 1 humo o bruma fina (`extinction.py`).
    angstrom: float | None = None
    # La noche partida por la Luna. Solo se rellena si la noche tiene de las dos
    # cosas; con Luna toda la noche o ninguna basta `sky_mag`.
    moonless: tuple[dt.datetime, dt.datetime] | None = None
    moonless_hours: float = 0.0
    moonless_usable: float | None = None
    sky_dark: float | None = None
    sky_moon: float | None = None
    # El bloque seguido mas largo con mas probabilidad de abrir que de no abrir.
    # `open_probability` es la mejor ventana de DOS horas y no sirve para saber si
    # cabe un transito: 2 h despejadas y 9 cubiertas daban "cielo estable".
    clear_run_hours: float | None = None
    clear_run: tuple[dt.datetime, dt.datetime] | None = None

    @property
    def luna_pct(self) -> int:
        return int(round(self.moon_illumination * 100))

    @property
    def luna_manda(self) -> bool:
        """La Luna molesta de verdad solo si esta ARRIBA y da luz."""
        return self.moon_up and self.moon_illumination >= MOON_LOW

    @property
    def luna_fuerte(self) -> bool:
        """La que obliga a cambiar de plan, medida en el fondo de cielo."""
        if not self.luna_manda:
            return False
        if self.sky_mag is None:
            return self.moon_illumination >= MOON_MID
        return self.sky_mag <= self.cielo_ref - LUNA_FUERTE_MAG

    @property
    def cielo_ref(self) -> float:
        return self.sky_dark if self.sky_dark is not None else CIELO_SIN_LUNA

    @property
    def polvo(self) -> bool:
        """Turbio por polvo, salte o no la alerta de calima: con 0,14 de AOD, casi todo
        sahariano, la alerta calla (umbral 0,15) y se culpaba a un humo que no habia."""
        return self.dust_alert or (self.k_total is not None and self.k_total > K_TURBIO
                                   and self.angstrom is not None
                                   and self.angstrom < ALPHA_FINO)

    @property
    def humo(self) -> bool:
        """Aire turbio sin polvo: el aerosol fino, que si castiga el azul."""
        return (not self.polvo and self.k_total is not None
                and self.k_total > K_TURBIO)

    @property
    def turbio(self) -> bool:
        return self.polvo or self.humo

    @property
    def lechoso(self) -> bool:
        """Humedad casi saturada: el aerosol capta agua, crece y dispersa mas. Al 80 % ya
        crece, pero con el poco aerosol de Nerpio no cambia el plan de nadie."""
        return self.humidity is not None and self.humidity >= RH_CRITICA

    @property
    def horas_claras(self) -> float:
        """Horas seguidas probablemente despejadas DENTRO del tramo del que se habla."""
        if self.clear_run is not None:
            return (self.clear_run[1] - self.clear_run[0]).total_seconds() / 3600
        # Sin tramo: o no se sabe, o el claro de la noche cae entero fuera de este.
        return self.dark_hours if self.clear_run_hours is None or self.moon_up else 0.0

    @property
    def sin_claro(self) -> bool:
        return bool(self.dark_hours) and self.horas_claras < CLARO_MIN_H

    def con_luna(self) -> "Conditions":
        return replace(self, moonless=None, sky_mag=self.sky_moon)

    def sin_luna(self) -> "Conditions":
        # `clear_run_hours` se queda como esta: dice si la noche tiene huecos de NUBES, y
        # recortado hacia pasar por nublada una noche de verano limpia (2,8 h sin Luna).
        claro = self.clear_run
        if claro is not None and self.moonless is not None:
            desde, hasta = max(claro[0], self.moonless[0]), min(claro[1], self.moonless[1])
            claro = (desde, hasta) if hasta > desde else None
        return replace(self, moonless=None, moon_up=False, sky_mag=self.sky_dark,
                       dark_hours=self.moonless_hours, clear_run=claro)

    def cielo(self, decimales: int = 1) -> str:
        return f"{self.sky_mag:.{decimales}f}" if self.sky_mag is not None else "?"

    def cielo_contra(self, gate: float) -> str:
        """El fondo, con el decimal que haga falta para que se vea que no llega: con uno,
        20,85 contra 20,9 salia "pide 20.9 y hay 20.9"."""
        if self.sky_mag is None or self.cielo() != f"{gate:.1f}":
            return self.cielo()
        # Hacia abajo: 20,896 redondeado volvia a dar 20.90.
        return f"{math.floor(self.sky_mag * 100 + 1e-6) / 100:.2f}"

    def aod_txt(self) -> str:
        return f"{self.aod:.3f}" if self.aod is not None else "?"

    def k_txt(self) -> str:
        return f"{self.k_total:.2f}" if self.k_total is not None else "?"


def _peor(*luces: str) -> str:
    for luz in (ROJO, AMBAR, VERDE):
        if luz in luces:
            return luz
    return VERDE


def _aerosol_denso(c: Conditions) -> bool:
    """El aire turbio que deja las planetarias grandes para otra noche: la regla de la
    lista. Con alerta de calima y sin extincion no se sabe, y no se promete."""
    return c.turbio and (c.k_total is None or planetary_another_night(
        planetary_time_factor(c.k_total, c.angstrom)))


def _con_filtro(sky_mag: float, filtro: str) -> float:
    """El fondo que ve un filtro de banda estrecha, igual que lo cuenta
    `targets.evaluate_night`: el filtro recorta TODO lo que cae fuera de su banda."""
    return sky_mag - 2.5 * math.log10(NARROWBAND_FILTERS[filtro])


def _veces_mas_tiempo(c: Conditions, sky_mag: float) -> str:
    """Cuantas veces mas exposicion pide este fondo que un cielo sin Luna para la misma
    senal/ruido. Con el fondo mandando, el tiempo va como el fondo: 10^(0,4 dm)."""
    veces = 10 ** (0.4 * max(0.0, c.cielo_ref - sky_mag))
    return f"{veces:.1f}" if veces < 3 else f"{veces:.0f}"


def _perdida(c: Conditions, masas: float) -> str:
    """% de luz que se queda EL AEROSOL a esa masa de aire. La extincion total incluye el
    aire limpio (k = 0,13 a 1650 m), que esta todas las noches: contarlo como polvo daba
    un 21 % donde el polvo quita un 11."""
    if c.k_total is None:
        return "?"
    aerosol = max(0.0, c.k_total - K_AIRE_LIMPIO)
    return f"{100 * (1 - 10 ** (-0.4 * aerosol * masas)):.0f}"


def _hora(momento: dt.datetime) -> str:
    return momento.astimezone(LOCAL).strftime("%H:%M")


def _tramo(c: Conditions, en: bool = False) -> str:
    desde, hasta = c.moonless
    return (f"{_hora(desde)} to {_hora(hasta)}" if en else
            f"{_hora(desde)} a {_hora(hasta)}")


def _por_luna(c: Conditions, regla, *, mejor_con_luna: bool = False,
              mira_el_claro: bool = False, separa_turbio: bool = False) -> dict:
    """La misma regla, aplicada por separado a las horas con Luna y sin ella.

    Hasta el 28-12-2026 toda la noche se juzgaba con UN fondo (la mediana) y la fase.
    Esa noche la Luna (69 %) salia a las 23:21: habia 3,8 h a 21,75 mag/arcsec² y el
    semaforo ponia en rojo la luminancia y el OIII y decia "o Luna nueva, o nada". Y a
    la siguiente, con casi la misma Luna, la mediana caia del otro lado y las galaxias
    pasaban a "condiciones de sobra" con la mitad de la noche perdida.
    """
    if c.moonless is None:
        return regla(c)
    con, sin = regla(c.con_luna()), regla(c.sin_luna())
    casi_toda = c.dark_hours and c.moonless_hours >= VENTANA_CASI_TODA * c.dark_hours
    if c.moonless_hours < VENTANA_MIN_H:
        return con
    if (mejor_con_luna and con["luz"] == VERDE and not casi_toda and not c.turbio
            and c.con_luna().luna_fuerte):
        tramo, tramo_en = _tramo(c), _tramo(c, True)
        return {**con, "resumen": "para las horas con Luna",
                "detalle": f"Sin Luna de {tramo}: esas horas valen más en banda ancha "
                           f"y en OIII. El resto de la noche, esto. {con['detalle']}",
                "resumen_en": "for the moonlit hours",
                "detalle_en": f"No Moon from {tramo_en}: those hours are worth more on "
                              f"broadband and OIII. The rest of the night, this. "
                              f"{con['detalle_en']}"}
    if (mira_el_claro and ORDEN[sin["luz"]] >= ORDEN[con["luz"]]
            and c.sin_luna().clear_run != c.clear_run):
        # El claro se ha recortado y no se gana nada: que hable el de la noche entera.
        return con
    turbia = separa_turbio and c.turbio
    if turbia and sin["resumen"] == con["resumen"]:
        # Lo que manda es el aerosol, y vale para toda la noche. `con` culparia a la Luna.
        return sin
    if sin["luz"] == con["luz"] and not turbia:
        # Misma luz: que hable la parte larga de la noche.
        return sin if c.dark_hours and c.moonless_hours > c.dark_hours / 2 else con
    if ORDEN[sin["luz"]] > ORDEN[con["luz"]]:
        return sin if casi_toda else con
    nubes = c.moonless_usable is not None and c.moonless_usable < 0.5
    luz = sin["luz"] if casi_toda and not nubes else AMBAR
    tramo, tramo_en = _tramo(c), _tramo(c, True)
    aviso = aviso_en = ""
    if nubes:
        pct = f"{c.moonless_usable * 100:.0f}"
        aviso = (f" Ojo: en ese rato la probabilidad de cielo utilizable es solo del "
                 f"{pct} %.")
        aviso_en = f" Careful: the chance of usable sky in that spell is only {pct} %."
    # Con aire turbio las dos mitades repiten las veces: de la de Luna basta el resumen.
    luego, luego_en = ((con["resumen"] + ".", con["resumen_en"] + ".")
                       if con["luz"] == ROJO or (turbia and "otra noche" not in con["detalle"])
                       else (con["detalle"], con["detalle_en"]))
    return {**con, "luz": luz,
            "ventana_sin_luna": ("solo" if con["luz"] == ROJO or con["clave"] == "oiii"
                                 else "mejor"),
            "resumen": f"sin Luna, de {tramo}",
            "detalle": f"SIN LUNA, de {tramo} ({c.moonless_hours:.1f} h, hora de "
                       f"Nerpio): {sin['detalle']}{aviso} CON LUNA: {luego}",
            "resumen_en": f"Moon-free, {tramo_en}",
            "detalle_en": f"WITHOUT THE MOON, {tramo_en} ({c.moonless_hours:.1f} h, "
                          f"Nerpio time): {sin['detalle_en']}{aviso_en} WITH THE MOON: "
                          f"{luego_en}"}


# La etiqueta depende SOLO de la clave, asi que vive en una tabla y no repetida
# en las 48 llamadas. El resumen y el detalle no pueden: llevan los numeros de
# la noche dentro, asi que se redactan donde se redacta el castellano.
ETIQUETAS_EN = {
    "rgb": "RGB / colour", "luminancia": "Luminance", "ha": "Hα",
    "oiii": "OIII", "sii": "SII", "dual": "Dual-band", "ir": "Infrared",
    # Con "and" dentro de la etiqueta el titular encadena dos: "Infrared and
    # Planetary and lunar and aim at...". Es el mismo problema que el castellano
    # ya resolvio con el punto y coma, pero dentro del propio nombre.
    "planetaria": "Planetary & lunar",
    "galaxias": "Galaxies", "emision": "Emission nebulae",
    "reflexion": "Reflection nebulae", "planetarias": "Planetary nebulae",
    "cumulos": "Clusters", "planetas": "Planets & Moon",
    "ifn": "IFN, haloes & tidal tails",
    "fotometria": "Photometry", "transitos": "Exoplanet transits",
    "variables": "Variable stars",
    "rocio": "Dew", "viento": "Wind", "nubes": "Cloud",
    "noche_corta": "Short night",
}

PLANETAS_EN = {"Júpiter": "Jupiter", "Marte": "Mars", "Saturno": "Saturn",
               "Mercurio": "Mercury"}

# El tercil del seeing es un valor INTERNO y esta en castellano. Se colaba tal
# cual en la prosa inglesa -- "seeing desfavorable" -- porque "favorable" se
# escribe casi igual en los dos idiomas y disimulaba a los otros dos.
TERCILES_EN = {"favorable": "favourable", "normal": "average",
               "desfavorable": "poor"}


def _tercil_en(tercil) -> str:
    return TERCILES_EN.get(tercil, "unknown")


def _fila(clave, etiqueta, luz, resumen, detalle, *,
          en_resumen: str = "", en_detalle: str = "") -> dict:
    """Una fila del semaforo, en los dos idiomas.

    EL INGLES VA AQUI Y NO EN LA PAGINA, y no por comodidad: este texto se
    REDACTA con los numeros de la noche dentro -- "el fondo se queda en 18.1
    mag/arcsec² por debajo de los 20.0 que esta tecnica necesita" -- asi que
    traducirlo aguas abajo obligaria a publicar los numeros sueltos y a
    recomponer la frase en el navegador, que es la misma frase calculada en dos
    sitios con dos reglas. Ya sabemos como acaba eso.

    Las claves nuevas son ADITIVAS: `resumen` y `detalle` siguen donde estaban y
    con el mismo contenido, asi que nada de lo que ya consume el JSON se entera.
    """
    return {"clave": clave, "etiqueta": etiqueta, "luz": luz,
            "resumen": resumen, "detalle": " ".join(detalle.split()),
            "etiqueta_en": ETIQUETAS_EN.get(clave, etiqueta),
            "resumen_en": en_resumen,
            "detalle_en": " ".join(en_detalle.split())}


# ============================================================ ADQUISICION ==
def _banda_ancha(c: Conditions, clave: str, etiqueta: str, gate: float) -> dict:
    """RGB y luminancia comparten fisica: el fondo se los come."""
    fondo = c.sky_mag
    if c.luna_manda and fondo is not None and fondo < gate:
        veces = _veces_mas_tiempo(c, fondo)
        return _fila(clave, etiqueta, ROJO,
                     f"la Luna al {c.luna_pct} % lo tapa",
                     f"""El fondo de cielo se queda en {c.cielo_contra(gate)} mag/arcsec², por
                     debajo de los {gate:.1f} que esta técnica necesita. Para igualar
                     una hora sin Luna harían falta unas {veces}, y el gradiente que
                     deja la Luna no se va apilando. Si aun así sales, objetos
                     brillantes y a más de {MOON_SEP_MIN:.0f}° del disco.""",
                     en_resumen=f"the Moon at {c.luna_pct} % swamps it",
                     en_detalle=f"""Sky background sits at {c.cielo_contra(gate)} mag/arcsec²,
                     below the {gate:.1f} this technique needs. Matching one Moon-free
                     hour would take about {veces}, and the gradient the Moon leaves
                     does not stack away. If you go out anyway, bright targets more than
                     {MOON_SEP_MIN:.0f}° from the disc.""")
    if c.polvo:
        return _fila(clave, etiqueta, AMBAR, "calima: solo lo brillante",
                     f"""Con k={c.k_txt()} el polvo te quita un {_perdida(c, 1)} % de la luz
                     en el cenit y un {_perdida(c, 2)} % a 30°. El sahariano es casi neutro
                     (quita parecido en azul y en rojo): el daño está en el contraste, no en
                     el color. Objetos brillantes y
                     altos{', y lejos de la Luna' if c.luna_manda else ''}.""",
                     en_resumen="dust: bright targets only",
                     en_detalle=f"""At k={c.k_txt()} dust takes {_perdida(c, 1)} % of the
                     light at the zenith and {_perdida(c, 2)} % at 30°. Saharan dust is
                     nearly neutral (it takes about as much blue as red): the damage is
                     in contrast, not colour. Bright targets, high
                     up{', and far from the Moon' if c.luna_manda else ''}.""")
    if c.humo and clave == "luminancia":
        return _fila(clave, etiqueta, AMBAR, "menos contraste",
                     f"""Con k={c.k_txt()} y aerosol fino (humo o bruma) se va un
                     {_perdida(c, 1)} % de la luz en el cenit y un {_perdida(c, 2)} % a 30°, y
                     más en la parte azul de la banda. Objetos brillantes y altos; lo débil
                     necesita una noche limpia.""",
                     en_resumen="less contrast",
                     en_detalle=f"""At k={c.k_txt()} with fine aerosol (smoke or haze) you lose
                     {_perdida(c, 1)} % of the light at the zenith and {_perdida(c, 2)} % at
                     30°, more in the blue part of the band. Bright targets, high up; faint
                     ones need a clean night.""")
    if c.humo:
        return _fila(clave, etiqueta, AMBAR, "el azul pierde más",
                     f"""Con k={c.k_txt()} y aerosol fino (humo o bruma, no polvo), el azul
                     pierde más que el rojo. Tira el canal azul con el objeto en lo más
                     alto y calibra el color de esta noche por separado antes de
                     mezclarla con otras.""",
                     en_resumen="blue loses more",
                     en_detalle=f"""At k={c.k_txt()} with fine aerosol (smoke or haze, not
                     dust), blue loses more than red. Shoot the blue channel with the
                     target at its highest, and colour-calibrate this night on its own
                     before mixing it with others.""")
    if c.luna_fuerte:
        veces = _veces_mas_tiempo(c, fondo) if fondo is not None else "?"
        return _fila(clave, etiqueta, AMBAR, "solo objetos brillantes",
                     f"""Con la Luna al {c.luna_pct} % y el cielo en {c.cielo()}, cada
                     hora sin Luna cuesta unas {veces} de las de ahora. Vale para cúmulos y
                     galaxias brillantes; lo débil, otro día. El cielo está más oscuro a
                     unos {MOON_SEP_GOOD:.0f}° de la Luna: no bajes de
                     {MOON_SEP_MIN:.0f}°.""",
                     en_resumen="bright targets only",
                     en_detalle=f"""With the Moon at {c.luna_pct} % and the sky at
                     {c.cielo()}, each Moon-free hour costs about {veces} of these. Fine
                     for clusters and bright galaxies; leave the faint stuff for another
                     day. The sky is darkest about {MOON_SEP_GOOD:.0f}° from the Moon:
                     never go below {MOON_SEP_MIN:.0f}°.""")
    if c.luna_manda and fondo is not None and fondo < gate + MARGEN_CON_LUNA:
        veces = _veces_mas_tiempo(c, fondo)
        return _fila(clave, etiqueta, AMBAR, "sale, pero sin margen",
                     f"""El fondo está en {c.cielo()} mag/arcsec² contra los {gate:.1f} que
                     pide la técnica, con la Luna al {c.luna_pct} %. Cada hora sin Luna cuesta
                     unas {veces} de estas. Elige objetos brillantes a más de
                     {MOON_SEP_MIN:.0f}° de la Luna.""",
                     en_resumen="it works, with no margin",
                     en_detalle=f"""Background at {c.cielo()} mag/arcsec² against the
                     {gate:.1f} the technique asks for, with the Moon at {c.luna_pct} %. Each
                     Moon-free hour costs about {veces} of these. Pick bright targets more
                     than {MOON_SEP_MIN:.0f}° from the Moon.""")
    if c.lechoso:
        return _fila(clave, etiqueta, AMBAR, "despejado, pero lechoso",
                     f"""Con {c.humidity:.0f} % de humedad el aerosol capta agua y crece:
                     la transparencia real será algo peor que el k={c.k_txt()} previsto,
                     sobre todo en azul. Empieza por lo que esté más alto y revisa el
                     fondo de las primeras tomas antes de comprometer la noche.""",
                     en_resumen="clear, but milky",
                     en_detalle=f"""At {c.humidity:.0f} % humidity the aerosol takes up
                     water and swells: real transparency will be somewhat worse than the
                     forecast k={c.k_txt()}, mostly in blue. Start with whatever is
                     highest and check the background of the first subs before committing
                     the night.""")
    return _fila(clave, etiqueta, VERDE, "adelante",
                 f"""Fondo en {c.cielo()} mag/arcsec² contra los {gate:.1f} que pide la
                 técnica{', y la Luna apenas lo toca' if c.luna_manda else ', sin Luna que lo estropee'}. Son las horas de lo débil: galaxias,
                 reflexión, polvo.""",
                 en_resumen="go ahead",
                 en_detalle=f"""Background at {c.cielo()} mag/arcsec² against the
                 {gate:.1f} the technique asks for{', and the Moon barely touches it' if c.luna_manda else ', with no Moon to spoil it'}. These are
                 the hours for faint things: galaxies, reflection, dust.""")


def _halfa(c: Conditions) -> dict:
    if c.polvo:
        return _fila("ha", "Hα", AMBAR, "la calima resta, pero pasa",
                     f"""El polvo quita casi lo mismo en rojo que en azul, así que el filtro
                     no lo esquiva: te quita un {_perdida(c, 1)} % de la luz en el cenit y
                     un {_perdida(c, 2)} % a 30°. Lo que sí hace es ignorar el cielo
                     lechoso. Nebulosas brillantes y altas.""",
                     en_resumen="dust costs you, but it gets through",
                     en_detalle=f"""Dust takes about as much red as blue, so the filter does
                     not dodge it: it takes {_perdida(c, 1)} % of the light at the zenith
                     and {_perdida(c, 2)} % at 30°. What it does do is ignore the milky
                     sky. Bright nebulae, high up.""")
    if c.humo:
        return _fila("ha", "Hα", VERDE, "lo que menos pierde con humo",
                     f"""Con k={c.k_txt()} y aerosol fino, el rojo atraviesa mejor que el
                     azul: es el filtro de esta noche, haya Luna o no. Aun así cuenta con
                     algo menos de señal que en una noche limpia, sobre todo por debajo de
                     {ALT_MIN_BUENA:.0f}°.""",
                     en_resumen="what haze costs least",
                     en_detalle=f"""At k={c.k_txt()} with fine aerosol, red gets through
                     better than blue: this is tonight's filter, Moon or no Moon. Still
                     expect somewhat less signal than on a clean night, above all below
                     {ALT_MIN_BUENA:.0f}°.""")
    if c.luna_fuerte:
        return _fila("ha", "Hα", VERDE, "la noche es suya",
                     f"""Con la Luna al {c.luna_pct} % es lo que mejor aguanta: un filtro de
                     3 nm deja pasar en torno al {100 * NARROWBAND_FILTERS['Ha 3nm']:.0f} %
                     del fondo. Con uno de 7 nm o más entra más del doble: aléjate más de
                     la Luna, a {MOON_SEP_GOOD:.0f}° si puedes.""",
                     en_resumen="the night belongs to it",
                     en_detalle=f"""With the Moon at {c.luna_pct} % nothing holds up better:
                     a 3 nm filter passes about
                     {100 * NARROWBAND_FILTERS['Ha 3nm']:.0f} % of the background. At
                     7 nm or wider more than twice as much gets in: stay further from the
                     Moon, {MOON_SEP_GOOD:.0f}° if you can.""")
    return _fila("ha", "Hα", VERDE, "bien, pero no lo desperdicies",
                 f"""Funciona, pero el Hα también sale con Luna, y la banda ancha profunda
                 y el OIII débil no. Con la Luna al {c.luna_pct} %, dale el cielo oscuro a
                 ellos salvo que solo tengas nebulosas de Hα en el plan.""",
                 en_resumen="fine, but do not waste it",
                 en_detalle=f"""It works, but Hα also works under the Moon, and deep
                 broadband and faint OIII do not. With the Moon at {c.luna_pct} %, give
                 them the dark sky unless Hα nebulae are all you have planned.""")


def _oiii(c: Conditions) -> dict:
    gate = SKY_GATE["narrowband"]
    filtrado = _con_filtro(c.sky_mag, "OIII") if c.sky_mag is not None else None
    if c.luna_manda and filtrado is not None and filtrado < gate:
        return _fila("oiii", "OIII", ROJO, "la Luna le pega más que al Hα",
                     f"""La luz de la Luna se dispersa más hacia el azul, que es donde está
                     el OIII. Con el cielo en {c.cielo()}, ni con filtro estrecho baja el
                     fondo lo bastante para lo débil. Hoy, Hα y SII.""",
                     en_resumen="the Moon hits it harder than Hα",
                     en_detalle=f"""Moonlight scatters more towards the blue, where OIII
                     sits. With the sky at {c.cielo()}, not even a narrow filter brings the
                     background down enough for faint targets. Today, Hα and SII.""")
    if c.polvo:
        cuales, cuales_en = (
            ("Planetarias brillantes, sí", "Bright planetaries, yes") if _aerosol_denso(c)
            else ("Planetarias, sí, y a las grandes dales más tiempo",
                  "Planetaries, yes, with more time for the large ones"))
        return _fila("oiii", "OIII", AMBAR, "solo lo brillante",
                     f"""El polvo le quita un {_perdida(c, 1)} % de la luz en el cenit y un
                     {_perdida(c, 2)} % a 30°, y es la línea en la que menos señal sobra.
                     {cuales}; envolturas y restos débiles, otra noche.""",
                     en_resumen="bright targets only",
                     en_detalle=f"""Dust takes {_perdida(c, 1)} % of its light at the zenith
                     and {_perdida(c, 2)} % at 30°, and this is the line with least signal
                     to spare. {cuales_en}; shells and faint remnants, another
                     night.""")
    if c.humo:
        return _fila("oiii", "OIII", AMBAR, "el humo le quita más que al Hα",
                     f"""Con k={c.k_txt()} y aerosol fino, el azul-verde pierde más que el
                     rojo. Tíralo con el objeto en lo más alto y deja el Hα para cuando
                     baje.""",
                     en_resumen="haze costs it more than Hα",
                     en_detalle=f"""At k={c.k_txt()} with fine aerosol, blue-green loses more
                     than red. Shoot it with the target at its highest and keep Hα for when
                     it sinks.""")
    if c.luna_manda:
        return _fila("oiii", "OIII", AMBAR, "lejos de la Luna y brillante",
                     f"""Con la Luna al {c.luna_pct} % sale con filtro de 3-5 nm y el objeto a
                     más de 60° de ella (lo mejor, {MOON_SEP_GOOD:.0f}-90°). Con filtros de
                     7 nm o más, o en señal muy débil, espera a que se ponga.""",
                     en_resumen="far from the Moon, and bright",
                     en_detalle=f"""With the Moon at {c.luna_pct} % it works with a 3-5 nm
                     filter and the target more than 60° from it (best,
                     {MOON_SEP_GOOD:.0f}-90°). With 7 nm or wider, or on very faint signal,
                     wait for it to set.""")
    if c.lechoso:
        return _fila("oiii", "OIII", AMBAR, "mira antes la transparencia",
                     f"""Con {c.humidity:.0f} % de humedad el aerosol crece y el azul-verde es
                     lo que más pierde. Compara el flujo de las estrellas de las primeras
                     tomas con el de una noche seca antes de seguir.""",
                     en_resumen="check transparency first",
                     en_detalle=f"""At {c.humidity:.0f} % humidity the aerosol swells and
                     blue-green loses most. Compare the star flux of the first subs with
                     that of a dry night before carrying on.""")
    return _fila("oiii", "OIII", VERDE, "son sus horas",
                 f"""Sin Luna que lo estropee{' y con k=' + c.k_txt() if c.k_total is not None else ''}: aquí es donde se gana el
                 OIII débil. Restos de supernova, envolturas de planetarias, burbujas de
                 Wolf-Rayet.""",
                 en_resumen="these are its hours",
                 en_detalle=f"""No Moon to spoil it{' and k=' + c.k_txt() if c.k_total is not None else ''}: this is where faint
                 OIII is won. Supernova remnants, planetary shells, Wolf-Rayet
                 bubbles.""")


def _sii(c: Conditions) -> dict:
    if c.polvo:
        return _fila("sii", "SII", AMBAR, "poca señal y menos luz",
                     f"""Es la línea más débil de las tres y el polvo le quita lo mismo que a
                     las otras: un {_perdida(c, 1)} % en el cenit. Si hay que elegir, saca
                     Hα.""",
                     en_resumen="little signal, less light",
                     en_detalle=f"""It is the faintest of the three lines and dust takes as
                     much from it as from the others: {_perdida(c, 1)} % at the zenith. If
                     you must choose, shoot Hα.""")
    if c.humo:
        return _fila("sii", "SII", VERDE, "el rojo esquiva parte del humo",
                     f"""Con k={c.k_txt()} y aerosol fino, el rojo pierde menos que el azul.
                     La línea suele ser bastante más débil que el Hα: cuenta con el doble de
                     tiempo o más.""",
                     en_resumen="red dodges part of the haze",
                     en_detalle=f"""At k={c.k_txt()} with fine aerosol, red loses less than
                     blue. The line is usually much fainter than Hα: plan on twice the time
                     or more.""")
    if c.luna_fuerte:
        return _fila("sii", "SII", VERDE, "aguanta casi como el Hα",
                     f"""Está en el rojo, así que la Luna al {c.luna_pct} % le molesta poco.
                     La línea suele ser bastante más débil que el Hα: cuenta con el doble de
                     tiempo o más.""",
                     en_resumen="nearly as Moon-proof as Hα",
                     en_detalle=f"""It is in the red, so the Moon at {c.luna_pct} % bothers it
                     little. The line is usually much fainter than Hα: plan on twice the
                     time or more.""")
    return _fila("sii", "SII", VERDE, "bien, pero puede esperar",
                 f"""Sale sin problema, pero también sale con Luna. Con el cielo en
                 {c.cielo()}, la banda ancha y el OIII aprovechan más estas horas.""",
                 en_resumen="fine, but it can wait",
                 en_detalle=f"""It works without trouble, but it also works under the Moon.
                 With the sky at {c.cielo()}, broadband and OIII make better use of these
                 hours.""")


def _dual(c: Conditions) -> dict:
    """Vale lo que valga su canal mas flojo, que es el OIII."""
    if c.luna_fuerte:
        return _fila("dual", "Dual-band", AMBAR, "el Hα sí, el OIII a medias",
                     f"""Con la Luna al {c.luna_pct} % el canal Hα aguanta y el OIII sale
                     ruidoso. Para nebulosas de Hα sirve igual. Si el objeto vive del OIII,
                     como un resto de supernova, guárdalo para horas sin Luna.""",
                     en_resumen="Hα yes, OIII half-way",
                     en_detalle=f"""With the Moon at {c.luna_pct} % the Hα channel holds up and
                     OIII comes out noisy. For Hα nebulae it works just as well. If the
                     target lives on OIII, like a supernova remnant, keep it for Moon-free
                     hours.""")
    if c.polvo:
        return _fila("dual", "Dual-band", AMBAR, "los dos canales pierden",
                     f"""El polvo les quita parecido: un {_perdida(c, 1)} % en el cenit. El OIII
                     lo nota más porque parte de menos señal. Nebulosas brillantes y
                     altas.""",
                     en_resumen="both channels lose",
                     en_detalle=f"""Dust takes about the same from both: {_perdida(c, 1)} % at
                     the zenith. OIII feels it more because it starts with less signal.
                     Bright nebulae, high up.""")
    if c.humo:
        resto, resto_en = (
            ("restos de supernova y planetarias grandes, otra noche",
             "supernova remnants and large planetaries, another night") if _aerosol_denso(c)
            else ("restos de supernova y planetarias, solo en lo más alto",
                  "supernova remnants and planetaries, only at their highest"))
        return _fila("dual", "Dual-band", AMBAR, "el Hα sí, el OIII pierde",
                     f"""Con k={c.k_txt()} y aerosol fino, el canal OIII pierde más que el Hα.
                     Nebulosas de Hα, sí; {resto}.""",
                     en_resumen="Hα yes, OIII loses",
                     en_detalle=f"""At k={c.k_txt()} with fine aerosol, the OIII channel loses
                     more than Hα. Hα nebulae, yes; {resto_en}.""")
    oiii = _oiii(c)
    if oiii["luz"] != VERDE:
        return _fila("dual", "Dual-band", AMBAR, "el Hα sí, el OIII a medias",
                     f"""El canal Hα va bien. El OIII, {oiii['resumen']}: para restos de
                     supernova y planetarias grandes espera a una noche limpia y sin
                     Luna.""",
                     en_resumen="Hα yes, OIII half-way",
                     en_detalle=f"""The Hα channel is fine. OIII, {oiii['resumen_en']}: for
                     supernova remnants and large planetaries wait for a clean, Moon-free
                     night.""")
    return _fila("dual", "Dual-band", VERDE, "los dos canales trabajan",
                 f"""Con el cielo en {c.cielo()} rinden a la vez el Hα y el OIII. Con cámara
                 color es el mejor momento para restos de supernova y planetarias
                 grandes.""",
                 en_resumen="both channels are working",
                 en_detalle=f"""With the sky at {c.cielo()} Hα and OIII both deliver. With a
                 colour camera this is the best time for supernova remnants and large
                 planetaries.""")


def _infrarrojo(c: Conditions) -> dict:
    """Filtro paso-IR (desde ~700 nm) con una camara CMOS normal, que es lo que hay en
    AstroCamp. Hasta el 28-12-2026 hablaba de las bandas J, H y K, que un sensor de
    silicio no ve (corta en ~1000 nm), y recomendaba nebulosas de reflexion, que son
    AZULES. Y con calima salia en verde: el polvo es casi neutro y no lo atraviesa.
    """
    if c.polvo:
        return _fila("ir", "Infrarrojo", AMBAR, "tampoco esquiva el polvo",
                     f"""El humo deja pasar el IR; el polvo sahariano, no mucho mejor que el
                     visible, porque su grano es grande. Con k={c.k_txt()} no compensa la
                     sensibilidad que pierde la cámara por encima de 700 nm.""",
                     en_resumen="it does not dodge dust either",
                     en_detalle=f"""Smoke lets IR through; Saharan dust, not much better than
                     visible light, because its grains are large. At k={c.k_txt()} it does
                     not make up for the sensitivity the camera loses beyond 700 nm.""")
    if c.luna_fuerte:
        return _fila("ir", "Infrarrojo", VERDE, "luminancia para galaxias con Luna",
                     f"""Con la Luna al {c.luna_pct} %, un filtro paso-IR (desde unos 700 nm)
                     deja fuera la mayor parte de la luz lunar dispersada, y las estrellas
                     salen algo más finas. Úsalo como luminancia en galaxias y cúmulos. No
                     en nebulosas de reflexión, que son azules. Necesita cámara mono o sin
                     filtro de bloqueo IR, y reenfocar.""",
                     en_resumen="luminance for galaxies under the Moon",
                     en_detalle=f"""With the Moon at {c.luna_pct} %, an IR-pass filter (from
                     about 700 nm) keeps out most of the scattered moonlight, and stars come
                     out slightly tighter. Use it as luminance on galaxies and clusters. Not
                     on reflection nebulae, which are blue. It needs a mono camera or one
                     with no IR blocking filter, and refocusing.""")
    if c.seeing_tercile == "desfavorable":
        alto = f'{c.seeing_range[1]:.1f}"' if c.seeing_range else "?"
        return _fila("ir", "Infrarrojo", AMBAR, "salva algo del seeing",
                     f"""Con seeing de hasta {alto}, a 800 nm las estrellas salen en torno a
                     un 10 % más finas que en verde. Ayuda en planetas y en núcleos de
                     galaxia; no convierte una noche mala en buena.""",
                     en_resumen="it salvages some of the seeing",
                     en_detalle=f"""With seeing up to {alto}, stars at 800 nm come out about
                     10 % tighter than in green. It helps on planets and galaxy cores; it
                     does not turn a bad night into a good one.""")
    return _fila("ir", "Infrarrojo", AMBAR, "sin ventaja",
                 f"""El IR gana con Luna o con mal seeing. Con el cielo en {c.cielo()} y seeing
                 {c.seeing_tercile or 'sin dato'}, la luminancia normal recoge bastante más
                 señal por hora.""",
                 en_resumen="no advantage",
                 en_detalle=f"""IR wins under the Moon or in bad seeing. With the sky at
                 {c.cielo()} and seeing {_tercil_en(c.seeing_tercile)}, ordinary luminance
                 collects considerably more signal per hour.""")


def _luna_de_objetivo(c: Conditions) -> bool:
    """La Luna como objetivo: arriba de noche y con algo de terminador que mirar."""
    return bool(c.moon_up and c.moon_altitude_max is not None
                and c.moon_altitude_max > ALT_MIN_BUENA
                and c.moon_illumination >= 0.05)


def _planetaria(c: Conditions) -> dict:
    alto = f"{c.seeing_range[1]:.1f}" if c.seeing_range else "?"
    if (c.moon_altitude_max is not None and not c.planets_up
            and not _luna_de_objetivo(c)):
        return _fila("planetaria", "Planetaria y lunar", ROJO, "no hay a qué apuntar",
                     f"""Ni un planeta ni la Luna pasan de {ALT_MIN_BUENA:.0f}° esta noche.
                     Si el seeing acompaña, gástalo en planetarias pequeñas y globulares.""",
                     en_resumen="nothing to point at",
                     en_detalle=f"""No planet clears {ALT_MIN_BUENA:.0f}° tonight and neither
                     does the Moon. If the seeing cooperates, spend it on small planetary
                     nebulae and globulars.""")
    if c.seeing_tercile == "desfavorable":
        return _fila("planetaria", "Planetaria y lunar", ROJO, "el seeing no da",
                     f"""Seeing {c.seeing_tercile} (hasta {alto}" en el borde
                     pesimista de la banda). La alta resolución vive del seeing y
                     esta noche no lo hay: baja la focal o cambia de plan. El fondo
                     de cielo, en cambio, le da igual — la Luna no es el problema
                     aquí. De dónde sale este número: del viento en el chorro, a
                     200 hPa, que es el predictor de altura que usa la literatura.
                     Lo que NO ve es la capa de suelo, que es la que más manda y
                     que aquí nadie mide — por eso esto va en terciles y sin
                     calibrar.""",
                     en_resumen="the seeing is not there",
                     en_detalle=f"""Poor seeing (up to {alto}" at the pessimistic edge
                     of the band). High resolution lives on seeing and tonight there
                     is none: drop the focal length or change plan. The sky
                     background, on the other hand, is irrelevant — the Moon is not
                     the problem here. Where this number comes from: the jet-stream
                     wind at 200 hPa, the upper-level predictor the literature uses.
                     What it does NOT see is the ground layer, which matters most and
                     which nobody measures here — hence terciles, and uncalibrated.""")
    if c.wind is not None and c.wind >= VIENTO_MALO:
        return _fila("planetaria", "Planetaria y lunar", AMBAR,
                     "el viento vibra el tubo",
                     f"""Con {c.wind * 3.6:.0f} km/h la vibración se ve a focal larga
                     aunque el seeing acompañe. Vídeos cortos y mucho descarte.""",
                     en_resumen="the wind shakes the tube",
                     en_detalle=f"""At {c.wind * 3.6:.0f} km/h the vibration shows at
                     long focal lengths even when the seeing cooperates. Short videos
                     and heavy discarding.""")
    if c.seeing_tercile == "favorable":
        return _fila("planetaria", "Planetaria y lunar", VERDE,
                     "gástalo en resolución",
                     f"""Seeing {c.seeing_tercile} (banda hasta {alto}"): buena
                     noche para planetas, planetarias pequeñas y pares cerrados, y la
                     Luna al {c.luna_pct} % no estorba. Es una estimación por el viento en
                     altura, que no ve la turbulencia pegada al suelo: confírmalo con un
                     vídeo de prueba antes de cambiar el plan.""",
                     en_resumen="spend it on resolution",
                     en_detalle=f"""Favourable seeing (band up to {alto}"): a good
                     night for planets, small planetary nebulae and close pairs, and the
                     Moon at {c.luna_pct} % is no obstacle. It is an estimate from the
                     upper-level wind, blind to turbulence near the ground: confirm it with
                     a test video before changing your plan.""")
    return _fila("planetaria", "Planetaria y lunar", AMBAR, "seeing del montón",
                 f"""Seeing {c.seeing_tercile or 'sin dato'} (banda hasta {alto}"): se
                 puede intentar, pero no es la noche de batir tu mejor imagen. La
                 Luna al {c.luna_pct} % no estorba a esta técnica.""",
                 en_resumen="run-of-the-mill seeing",
                 en_detalle=f"""Seeing {_tercil_en(c.seeing_tercile)} (band up to
                 {alto}"): worth a try, but not the night to beat your best image.
                 The Moon at {c.luna_pct} % does not get in the way of this
                 technique.""")


def _fotometria(c: Conditions) -> dict:
    """Fotometria diferencial: medir brillos, no hacer una imagen bonita.

    Lo que la decide no es lo que decide la astrofotografia. El fondo de cielo
    importa poco -- se mide contra estrellas del MISMO campo, asi que la
    extincion comun se cancela --; lo que la rompe es lo que NO es comun a la
    estrella y a sus comparativas: nubes que pasan, una extincion que cambia
    con el color, y en estrellas brillantes el centelleo, que sale de la
    turbulencia en ALTURA (Young 1967; Osborn et al. 2015) -- la misma que mira
    nuestro predictor de seeing a 200 hPa. El seeing de suelo, en cambio, se
    esquiva desenfocando.
    """
    if c.open_probability is not None and c.open_probability < 0.5:
        pct = f"{c.open_probability * 100:.0f}"
        return _fila("fotometria", "Fotometría", ROJO, "nubes a ratos",
                     f"""Solo un {pct} % de que la noche sea utilizable. Una nube
                     que pasa no atenúa igual la estrella y sus comparativas, y eso
                     no lo cancela la fotometría diferencial: mete escalones y
                     huecos en la curva. Para una serie continua no es la noche.""",
                     en_resumen="intermittent cloud",
                     en_detalle=f"""Only a {pct} % chance the night is usable. A
                     passing cloud does not dim the target and its comparison stars
                     equally, and differential photometry cannot cancel that: it puts
                     steps and gaps in the light curve. For a continuous series this
                     is not the one.""")
    if c.clear_run_hours is not None and c.clear_run_hours < 3.0:
        return _fila("fotometria", "Fotometría", AMBAR, "series cortas",
                     f"""El claro seguido más largo es de {c.clear_run_hours:.1f} h. Da para
                     puntos sueltos y series cortas; una nube al borde mete escalones que la
                     diferencial no cancela, así que tira lo tomado junto a los cierres.""",
                     en_resumen="short series",
                     en_detalle=f"""The longest unbroken clear spell is
                     {c.clear_run_hours:.1f} h. Enough for single points and short series;
                     cloud at the edges puts in steps that differential photometry cannot
                     cancel, so drop whatever was taken next to the closures.""")
    if c.turbio:
        return _fila("fotometria", "Fotometría", AMBAR, "diferencial sí, absoluta no",
                     f"""Con k={c.k_txt()} la extinción es alta y cambia con el color:
                     una comparativa más azul que tu estrella se apaga más al bajar,
                     y eso dibuja una tendencia con la masa de aire que no es de la
                     estrella. Elige comparativas de color parecido y cerca en el
                     campo, corrige la tendencia contra la masa de aire y no saques
                     coeficientes de transformación ni fotometría absoluta esta
                     noche. Por debajo de {ALT_MIN_BUENA:.0f}° el efecto se
                     dispara.""",
                     en_resumen="differential yes, absolute no",
                     en_detalle=f"""At k={c.k_txt()} extinction is high and colour
                     dependent: a comparison star bluer than your target fades more as
                     it sinks, and that draws a trend with air mass that does not
                     belong to the star. Pick comparison stars of similar colour close
                     in the field, detrend against air mass, and do not derive
                     transformation coefficients or absolute photometry on this sky.
                     Below {ALT_MIN_BUENA:.0f}° the effect runs away.""")
    if c.humidity is not None and c.humidity >= RH_HIGROSCOPICA:
        return _fila("fotometria", "Fotometría", AMBAR, "la extinción no se estará quieta",
                     f"""Con {c.humidity:.0f} % de humedad el aerosol crece con el
                     agua y la extinción cambia a lo largo de la noche. La diferencial
                     lo aguanta si las comparativas son de color parecido; lo que no
                     vale es una noche con extinción constante, que es lo que
                     suponen la fotometría absoluta y las transformaciones.""",
                     en_resumen="extinction will not keep still",
                     en_detalle=f"""At {c.humidity:.0f} % humidity the aerosol grows
                     with water and extinction drifts through the night. Differential
                     photometry copes if the comparison stars are of similar colour;
                     what does not hold is constant extinction, which is what absolute
                     photometry and transformations assume.""")
    if c.luna_fuerte:
        return _fila("fotometria", "Fotometría", AMBAR, "las brillantes sí, las débiles no",
                     f"""La Luna al {c.luna_pct} % no cambia el brillo de la
                     estrella, pero sube el fondo y su ruido: en estrellas brillantes
                     da igual, en las débiles el error crece. Además deja un gradiente
                     en el campo: mantén el campo a más de
                     {MOON_SEP_MIN:.0f}° del disco y usa un anillo de cielo
                     ajustado alrededor de cada estrella.""",
                     en_resumen="bright stars yes, faint ones no",
                     en_detalle=f"""The Moon at {c.luna_pct} % does not change the
                     star's brightness, but it raises the background and its noise:
                     irrelevant on bright stars, the error grows on faint ones. It
                     also lays a gradient over the field: keep it more than
                     {MOON_SEP_MIN:.0f}° from the disc and use a tight sky annulus
                     around each star.""")
    if c.seeing_tercile == "desfavorable":
        return _fila("fotometria", "Fotometría", AMBAR, "centelleo alto en las brillantes",
                     """El viento en altura que empeora el seeing es también el que
                     agita el centelleo, y en estrellas brillantes el centelleo suele
                     ser el ruido que manda. Baja como D^-2/3 con la apertura y como
                     t^-1/2 con la exposición, y sube como la masa de aire elevada a
                     1,75: desenfoca para alargar las tomas sin saturar y no midas
                     bajo. Es un indicio, no una medida: nadie prevé aquí el
                     centelleo directamente.""",
                     en_resumen="high scintillation on bright stars",
                     en_detalle="""The upper-level wind that spoils the seeing is also
                     what stirs scintillation, and on bright stars scintillation is
                     often the dominant noise. It falls as D^-2/3 with aperture and as
                     t^-1/2 with exposure, and rises as air mass to the power 1.75:
                     defocus to lengthen the exposures without saturating, and do not
                     measure low. It is a hint, not a measurement: nothing here
                     forecasts scintillation directly.""")
    if c.sin_claro:
        return _fila("fotometria", "Fotometría", AMBAR, "entre nubes",
                     f"""{_claro(c)} Las nubes finas cambian la extinción de una toma a otra:
                     mide solo lo que se resuelve con pocas tomas y comparativas en el mismo
                     campo, y tira las que pierdan luz.""",
                     en_resumen="between clouds",
                     en_detalle=f"""{_claro(c, True)} Thin cloud changes the extinction from
                     one frame to the next: measure only what a few frames can settle, with
                     comparison stars in the same field, and drop the ones that lose
                     light.""")
    return _fila("fotometria", "Fotometría", VERDE, "adelante",
                 f"""{_claro(c) + ' Sin' if c.horas_claras < 0.75 * c.dark_hours
                 else 'Sin nubes a ratos, sin'} calima ({'k=' + c.k_txt() if c.k_total
                 is not None else 'k sin dato'}) y {'con poca Luna ('
                 + str(c.luna_pct) + ' %)' if c.moon_up else 'sin Luna'}. La fotometría no necesita cielo oscuro sino
                 estable, y esta noche lo parece. Lo de siempre: comparativas de
                 color parecido, la estrella en los mismos píxeles toda la noche y
                 nada por debajo de {ALT_MIN_BUENA:.0f}°.""",
                 en_resumen="go ahead",
                 en_detalle=f"""{_claro(c, True) + ' No' if c.horas_claras < 0.75 * c.dark_hours
                 else 'No intermittent cloud, no'} dust ({'k=' + c.k_txt() if
                 c.k_total is not None else 'k unknown'}) and {'little Moon ('
                 + str(c.luna_pct) + ' %)' if c.moon_up else 'no Moon'}. Photometry does not need a dark sky but a stable
                 one, and this looks like it. The usual: comparison stars of similar
                 colour, the star on the same pixels all session long, and nothing
                 below {ALT_MIN_BUENA:.0f}°.""")


# ================================================================ OBJETOS ==
def _familia(c: Conditions, clave, etiqueta, gate_clave, *,
             extra="", extra_en="") -> dict:
    """Una familia de objetos contra la puerta de cielo de su clase."""
    gate = SKY_GATE[gate_clave]
    fondo = c.sky_mag
    if fondo is not None and c.luna_manda and fondo < gate:
        veces = _veces_mas_tiempo(c, fondo)
        return _fila(clave, etiqueta, ROJO, f"pide {gate:.1f} y hay {c.cielo_contra(gate)}",
                     f"""El cielo se queda en {c.cielo_contra(gate)} mag/arcsec² y lo débil de esta
                     familia necesita {gate:.1f}. Con la Luna al {c.luna_pct} %, igualar
                     una hora sin Luna costaría unas {veces}. {extra}""",
                     en_resumen=f"needs {gate:.1f} and there is {c.cielo_contra(gate)}",
                     en_detalle=f"""The sky sits at {c.cielo_contra(gate)} mag/arcsec² and the faint
                     part of this family needs {gate:.1f}. With the Moon at {c.luna_pct} %,
                     matching one Moon-free hour would cost about {veces}. {extra_en}""")
    if c.turbio:
        extremo = gate_clave == "extremo_contraste"
        luz = ROJO if extremo else AMBAR
        salida = "Déjalo para otra noche." if extremo else "Lo brillante y alto, sí."
        salida_en = "Leave it for another night." if extremo else "Bright and high, yes."
        return _fila(clave, etiqueta, luz, "el aerosol se come lo débil",
                     f"""El cielo da la talla ({c.cielo()}), pero con k={c.k_txt()} el aerosol
                     quita un {_perdida(c, 1)} % de la luz en el cenit y aplana el contraste
                     de lo extenso y débil. {salida} {extra}""",
                     en_resumen="the aerosol eats the faint part",
                     en_detalle=f"""The sky is dark enough ({c.cielo()}), but at
                     k={c.k_txt()} the aerosol takes {_perdida(c, 1)} % of the light at the
                     zenith and flattens the contrast of anything extended and faint.
                     {salida_en} {extra_en}""")
    if c.lechoso:
        return _fila(clave, etiqueta, AMBAR, "transparencia dudosa",
                     f"""El cielo da la talla ({c.cielo()}), pero con {c.humidity:.0f} % de
                     humedad lo débil pierde contraste. Empieza por lo brillante y mira el
                     fondo de las primeras tomas antes de ir a por lo demás. {extra}""",
                     en_resumen="doubtful transparency",
                     en_detalle=f"""The sky is dark enough ({c.cielo()}), but at
                     {c.humidity:.0f} % humidity faint things lose contrast. Start with
                     something bright and check the background of the first subs before going
                     for the rest. {extra_en}""")
    # El margen de 0,6 mag solo tiene sentido con Luna: el cielo natural de Nerpio (21,75)
    # no llega a la puerta de la IFN (21,3) mas 0,6, y la mejor noche del ano salia "justo
    # en el limite".
    if c.luna_fuerte or (fondo is not None and c.luna_manda
                         and fondo < gate + MARGEN_CON_LUNA):
        return _fila(clave, etiqueta, AMBAR, "justo en el límite",
                     f"""El cielo está en {c.cielo()} contra los {gate:.1f} de la clase: sale,
                     pero sin margen. Elige los más brillantes, lejos de la Luna y por encima
                     de {ALT_MIN_BUENA:.0f}° (a esa altura ya cruzas dos masas de aire).
                     {extra}""",
                     en_resumen="right on the edge",
                     en_detalle=f"""The sky is at {c.cielo()} against the {gate:.1f} this class
                     asks for: it works, but with no margin. Pick the brightest ones, far
                     from the Moon and above {ALT_MIN_BUENA:.0f}° (at that altitude you
                     already cross two air masses). {extra_en}""")
    return _fila(clave, etiqueta, VERDE, "adelante",
                 f"""Cielo en {c.cielo()} contra los {gate:.1f} que pide la clase. Tira cada
                 objeto alrededor de su paso por el meridiano. {extra}""",
                 en_resumen="go ahead",
                 en_detalle=f"""Sky at {c.cielo()} against the {gate:.1f} the class asks for.
                 Shoot each target around its meridian passage. {extra_en}""")


def _emision(c: Conditions) -> dict:
    """La unica familia que cruza las dos filas: depende del FILTRO."""
    ha, oiii = _halfa(c), _oiii(c)
    if ha["luz"] == VERDE and oiii["luz"] != VERDE and c.luna_manda and not c.humo:
        solo = oiii["luz"] == ROJO
        return _fila("emision", "Nebulosas de emisión", AMBAR,
                     "sí, en Hα y SII",
                     f"""Es la familia que salva las horas con Luna ({c.luna_pct} %): las
                     regiones HII, que emiten sobre todo en Hα, salen bien.
                     {'El OIII, no' if solo else 'El OIII, solo lejos de la Luna'}: deja
                     los restos de supernova y las planetarias grandes para cuando no
                     esté.""",
                     en_resumen="yes, in Hα and SII",
                     en_detalle=f"""This is the family that rescues the moonlit hours
                     ({c.luna_pct} %): HII regions, which emit mostly in Hα, come out well.
                     {'OIII does not' if solo else 'OIII, only far from the Moon'}: leave
                     supernova remnants and large planetaries for when it is gone.""")
    if c.turbio:
        return _fila("emision", "Nebulosas de emisión", AMBAR,
                     "regiones HII brillantes",
                     f"""Hα: {ha['resumen']}. OIII: {oiii['resumen']}. Con k={c.k_txt()}, ve a
                     por regiones HII brillantes y altas en Hα; los restos de supernova y lo
                     débil, para una noche limpia.""",
                     en_resumen="bright HII regions",
                     en_detalle=f"""Hα: {ha['resumen_en']}. OIII: {oiii['resumen_en']}. At
                     k={c.k_txt()}, go for bright HII regions high up in Hα; supernova
                     remnants and faint targets, on a clean night.""")
    return _fila("emision", "Nebulosas de emisión", _peor(ha["luz"], oiii["luz"]),
                 "todos los filtros" if oiii["luz"] == VERDE else "según el filtro",
                 f"""Hα: {ha['resumen']}. OIII: {oiii['resumen']}. Con el cielo en
                 {c.cielo()}, da prioridad al canal que no podrías sacar con Luna.""",
                 en_resumen="every filter" if oiii["luz"] == VERDE else "depends on the filter",
                 en_detalle=f"""Hα: {ha['resumen_en']}. OIII: {oiii['resumen_en']}. With the
                 sky at {c.cielo()}, give priority to the channel you could not shoot under
                 the Moon.""")


def _ifn(c: Conditions) -> dict:
    fila = _familia(c, "ifn", "IFN, halos y colas de marea", "extremo_contraste",
                    extra="Es lo más exigente en contraste que hay: solo en "
                          "horas sin Luna, y muchas.",
                    extra_en="It is the most contrast-hungry target there is: "
                             "Moon-free hours only, and many of them.")
    if fila["luz"] == VERDE and c.dark_hours and c.dark_hours < 5:
        return _fila("ifn", "IFN, halos y colas de marea", AMBAR,
                     "cielo sí, tiempo no",
                     f"""El fondo da, pero solo hay {c.dark_hours:.1f} h buenas. Esta señal
                     se construye con muchas horas: elige un solo campo y cuenta con
                     volver otras noches.""",
                     en_resumen="sky yes, time no",
                     en_detalle=f"""The background is good enough, but there are only
                     {c.dark_hours:.1f} good hours. This signal is built out of many
                     hours: pick a single field and plan to come back on other
                     nights.""")
    return fila


def _planetas(c: Conditions) -> dict:
    """Planetas y Luna COMO OBJETIVO, que es otra cosa que la tecnica.

    No se decide por el fondo de cielo -- son objetos brillantes y el fondo les
    da igual -- sino por dos cosas: que haya algo apuntable arriba, y el
    seeing. Por eso esta fila puede estar verde la misma noche en que todo lo
    demas esta rojo, y esa es justo la informacion que hace falta cuando la
    Luna arruina el cielo profundo.
    """
    nombres = [p[0] for p in c.planets_up]
    hay_luna = _luna_de_objetivo(c)
    if not nombres and not hay_luna:
        return _fila("planetas", "Planetas y Luna", ROJO, "no hay nada arriba",
                     f"""Ningún planeta pasa de {ALT_MIN_BUENA:.0f}° esta noche, y la Luna
                     tampoco da para objetivo.""",
                     en_resumen="there is nothing up",
                     en_detalle=f"""No planet clears {ALT_MIN_BUENA:.0f}° tonight, and the
                     Moon is no target either.""")
    def _uno(p, en):
        hora = (f" {'at' if en else 'a las'} {_hora(p[2])}"
                if len(p) > 2 and p[2] is not None else "")
        return f"{PLANETAS_EN.get(p[0], p[0]) if en else p[0]} ({p[1]:.0f}°{hora})"

    lista = ", ".join(_uno(p, False) for p in c.planets_up)
    lista_en = ", ".join(_uno(p, True) for p in c.planets_up)
    if hay_luna:
        lista = (lista + " y la Luna" if lista else "la Luna") + f" ({c.moon_altitude_max:.0f}°)"
        lista_en = (lista_en + " and the Moon" if lista_en else "the Moon") + f" ({c.moon_altitude_max:.0f}°)"
    alto = f'{c.seeing_range[1]:.1f}"' if c.seeing_range else "sin banda"
    alto_en = f'{c.seeing_range[1]:.1f}"' if c.seeing_range else "no band"
    if c.seeing_tercile == "desfavorable":
        return _fila("planetas", "Planetas y Luna", AMBAR, "hay objetivo, falta seeing",
                     f"""Arriba tienes {lista}. Lo que decide aquí es la
                     turbulencia, y esta noche llega hasta {alto}. Baja la focal, graba
                     vídeos cortos y descarta mucho.""",
                     en_resumen="target yes, seeing no",
                     en_detalle=f"""Up there you have {lista_en}. What decides here is
                     not the sky background — these are bright objects and it does not
                     matter to them — but turbulence, and tonight it reaches
                     {alto_en}. Drop the focal length, record short videos and discard
                     heavily.""")
    if c.wind is not None and c.wind >= VIENTO_MALO:
        return _fila("planetas", "Planetas y Luna", AMBAR, "hay objetivo, y viento",
                     f"""Arriba tienes {lista}, pero con {c.wind * 3.6:.0f} km/h el tubo
                     vibra a focal larga. Vídeos cortos y mucho descarte.""",
                     en_resumen="target yes, and wind",
                     en_detalle=f"""Up there you have {lista_en}, but at
                     {c.wind * 3.6:.0f} km/h the tube shakes at long focal lengths. Short
                     videos and heavy discarding.""")
    if c.seeing_tercile == "favorable":
        return _fila("planetas", "Planetas y Luna", VERDE, "objetivo y seeing",
                     f"""Arriba tienes {lista}, y el seeing es
                     {c.seeing_tercile} (hasta {alto}). Aquí manda la
                     turbulencia y no el fondo: tira cada uno alrededor de su hora más
                     alta.""",
                     en_resumen="target and seeing",
                     en_detalle=f"""Up there you have {lista_en}, and the seeing is
                     favourable (up to {alto_en}). Here turbulence rules, not the
                     background: shoot each one around its highest point.""")
    return _fila("planetas", "Planetas y Luna", AMBAR, "hay objetivo",
                 f"""Arriba tienes {lista}. El seeing es
                 {c.seeing_tercile or 'sin dato'} (hasta {alto}): se puede
                 intentar, pero no es la noche de batir tu mejor imagen. El fondo
                 de cielo no interviene.""",
                 en_resumen="there is a target",
                 en_detalle=f"""Up there you have {lista_en}. The seeing is
                 {_tercil_en(c.seeing_tercile)} (up to {alto_en}): worth a try, but
                 not the night to beat your best image. The sky background plays no
                 part.""")


def _cumulos(c: Conditions) -> dict:
    """Los cumulos no se miden con la puerta de brillo superficial.

    `SKY_GATE` describe cuanto fondo aguanta una SUPERFICIE extendida, y un
    cumulo son estrellas: fuentes puntuales cuya senal no se diluye con el
    fondo del mismo modo. Pasarlos por la puerta "normal" los pintaba en rojo
    con Luna llena, y eso es falso -- un globular brillante se saca con Luna
    llena y sale bien. Lo que se pierde son las estrellas debiles del halo y
    cualquier nebulosidad de fondo, no el cumulo.
    """
    if c.luna_fuerte:
        return _fila("cumulos", "Cúmulos", AMBAR, "el cúmulo sí, el fondo no",
                     f"""Son estrellas, no superficie: con la Luna al {c.luna_pct} %
                     un globular brillante sale igual, y por eso son el mejor plan B
                     de una noche mala. Lo que pierdes son las estrellas débiles del
                     halo y cualquier nebulosidad alrededor. Ojo al enfoque, que aquí
                     lo notas todo, y a no saturar el núcleo.""",
                     en_resumen="the cluster yes, the background no",
                     en_detalle=f"""These are stars, not surface: with the Moon at
                     {c.luna_pct} % a bright globular comes out just the same, and
                     that is why they are the best plan B on a bad night. What you
                     lose are the faint halo stars and any nebulosity around them.
                     Watch the focus, because here everything shows, and do not
                     saturate the core.""")
    return _fila("cumulos", "Cúmulos", VERDE, "siempre disponibles",
                 f"""Es lo último que pierde una noche mediocre. Con el cielo en
                 {c.cielo()} salen hasta las estrellas débiles del halo. Lo que los
                 decide de verdad es el seeing, que esta noche es
                 {c.seeing_tercile or 'desconocido'}.""",
                 en_resumen="always available",
                 en_detalle=f"""They are the last thing a mediocre night takes away.
                 With the sky at {c.cielo()} even the faint halo stars come through.
                 What really decides them is the seeing, which tonight is
                 {_tercil_en(c.seeing_tercile)}.""")


def _planetarias_obj(c: Conditions) -> dict:
    por_luna = _oiii(c)["luz"] == ROJO
    # Hasta el 29-12-2026 cualquier noche turbia (k > 0,25) mandaba las grandes a otra
    # noche, y la lista las recomendaba. En 17 de 18 el aerosol pedia de 1,4 a 2,4 veces
    # mas tiempo; con la Luna este consejo no salta hasta mas de 10. Ahora la regla es la
    # misma que la de la lista (`targets.OTRA_NOCHE_MAG`).
    blandas = c.turbio and c.seeing_tercile == "desfavorable"
    quien, quien_en = ("el polvo", "dust") if c.polvo else ("el aerosol", "aerosol")
    veces = (f"{planetary_time_factor(c.k_total, c.angstrom):.1f}"
             if c.k_total is not None else None)
    if por_luna or _aerosol_denso(c):
        if por_luna:
            causa = f"con la Luna al {c.luna_pct} % es lo primero que se pierde"
            causa_en = f"with the Moon at {c.luna_pct} % that is the first thing to go"
        elif veces is None:
            causa = "hay calima y no se sabe cuánta"
            causa_en = "there is dust and we do not know how much"
        else:
            causa = (f"con k={c.k_txt()} {quien} pide {veces} veces el tiempo de una noche "
                     f"sin él, y eso con el objeto a 50° de altura")
            causa_en = (f"at k={c.k_txt()} the {quien_en} asks for {veces} times the "
                        f"exposure of a night without it, even with the target 50° up")
        pequenas = ("Las pequeñas y brillantes salen, pero blandas con este seeing"
                    if blandas else "Las pequeñas y brillantes aguantan")
        pequenas_en = ("The small bright ones come out, but soft in this seeing"
                       if blandas else "The small bright ones hold up")
        return _fila("planetarias", "Nebulosas planetarias", AMBAR,
                     "las brillantes; las envolturas, no",
                     f"""Casi toda su luz es OIII, y {causa}. {pequenas}; las grandes y las
                     envolturas débiles, para otra noche.""",
                     en_resumen="the bright ones; not the shells",
                     en_detalle=f"""Most of their light is OIII, and {causa_en}.
                     {pequenas_en}; large ones and faint shells, another night.""")
    if c.turbio:
        bajo = f"{planetary_time_factor(c.k_total, c.angstrom, airmass=2.0):.1f}"
        pequenas = ("Las pequeñas, además, salen blandas con este seeing." if blandas else
                    "Las pequeñas y brillantes tienen luz de sobra.")
        pequenas_en = ("The small ones also come out soft in this seeing." if blandas else
                       "The small bright ones have light to spare.")
        # Las `veces` son solo las del aerosol: con Luna hay que decir que falta la suya.
        grandes = (f"""Eso es solo por el aerosol: la Luna al {c.luna_pct} % pide más. De
                   las grandes, solo las que pasen altas y lejos de ella."""
                   if c.luna_manda else
                   "Las grandes salen si las tiras altas y les das ese tiempo.")
        grandes_en = (f"""That is the aerosol alone: the Moon at {c.luna_pct} % asks for
                      more. Of the large ones, only those that pass high and far from it."""
                      if c.luna_manda else
                      "Large ones work if you shoot them high and give them that time.")
        return _fila("planetarias", "Nebulosas planetarias", AMBAR,
                     "las grandes, lejos de la Luna" if c.luna_manda else
                     "las grandes, con más tiempo",
                     f"""Casi toda su luz es OIII, y con k={c.k_txt()} {quien} pide {veces}
                     veces el tiempo de una noche sin él con el objeto a 50° de altura, y
                     {bajo} a 30°. {grandes} {pequenas} Las envolturas débiles, mejor en una
                     noche limpia.""",
                     en_resumen="large ones, far from the Moon" if c.luna_manda else
                     "large ones, with more time",
                     en_detalle=f"""Most of their light is OIII, and at k={c.k_txt()} the
                     {quien_en} asks for {veces} times the exposure of a night without it
                     with the target 50° up, and {bajo} at 30°. {grandes_en} {pequenas_en}
                     Faint shells are better left for a clean night.""")
    if c.seeing_tercile == "desfavorable":
        alto = f'{c.seeing_range[1]:.1f}"' if c.seeing_range else "sin banda"
        alto_en = f'{c.seeing_range[1]:.1f}"' if c.seeing_range else "no band"
        return _fila("planetarias", "Nebulosas planetarias", AMBAR,
                     "las pequeñas, no",
                     f"""Son compactas y de alto brillo superficial: el fondo les
                     molesta poco y el seeing mucho. Con la turbulencia de esta noche
                     (hasta {alto}), las grandes sí y las pequeñas salen blandas.""",
                     en_resumen="not the small ones",
                     en_detalle=f"""They are compact and of high surface brightness:
                     the background bothers them little and the seeing a lot. With
                     tonight's turbulence (up to {alto_en}), the large ones yes and the
                     small ones come out soft.""")
    alto = f'{c.seeing_range[1]:.1f}"' if c.seeing_range else "sin banda"
    alto_en = f'{c.seeing_range[1]:.1f}"' if c.seeing_range else "no band"
    return _fila("planetarias", "Nebulosas planetarias", VERDE,
                 "toleran el fondo",
                 f"""Alto brillo superficial: con el cielo en {c.cielo()} salen bien
                 las pequeñas. Lo que las decide es el seeing, y esta noche es
                 {c.seeing_tercile or 'desconocido'} (hasta {alto}). Las envolturas
                 débiles son OIII: mira qué dice su fila.""",
                 en_resumen="they tolerate the background",
                 en_detalle=f"""High surface brightness: with the sky at {c.cielo()}
                 the small ones come out well. What decides them is the seeing, and
                 tonight it is {_tercil_en(c.seeing_tercile)} (up to {alto_en}). Faint
                 shells are OIII: check what its row says.""")


def _claro(c: Conditions, en: bool = False) -> str:
    """El bloque seguido con el que se puede contar, con sus horas si se saben."""
    if c.sin_claro:
        return ("No long clear spell is expected in these hours." if en else
                "En estas horas no se espera ningún claro largo.")
    if c.clear_run is None:
        return (f"{c.dark_hours:.1f} h of darkness." if en else
                f"{c.dark_hours:.1f} h de oscuridad.")
    horas = (c.clear_run[1] - c.clear_run[0]).total_seconds() / 3600
    desde, hasta = (_hora(m) for m in c.clear_run)
    return (f"Longest probably clear spell: {desde} to {hasta} "
            f"({horas:.1f} h, Nerpio time)." if en else
            f"El claro probable más largo va de {desde} a {hasta} "
            f"({horas:.1f} h, hora de Nerpio).")


def _transitos(c: Conditions) -> dict:
    """Transitos de exoplanetas: una caida de pocas milesimas que hay que ver
    ENTERA, con linea base antes y despues. Lo que la mata es un hueco, no el
    fondo: las estrellas anfitrionas que se miden desde aficionado son
    brillantes y la Luna les cambia poco."""
    if c.open_probability is not None and c.open_probability < 0.6:
        pct = f"{c.open_probability * 100:.0f}"
        luz = ROJO if c.open_probability < 0.5 else AMBAR
        return _fila("transitos", "Tránsitos de exoplanetas", luz,
                     "un hueco y no hay ajuste",
                     f"""Solo un {pct} % de que la noche sea utilizable. Un tránsito
                     se ajusta por la entrada y la salida: si una nube se come una de
                     las dos, la profundidad y la hora central quedan sin atar, y
                     sin línea base a los dos lados no hay referencia. Si aun así
                     sales, que sea con un tránsito corto y bien centrado en la
                     noche.""",
                     en_resumen="one gap and there is no fit",
                     en_detalle=f"""Only a {pct} % chance the night is usable. A
                     transit is fitted on its ingress and egress: if a cloud eats one
                     of them, depth and mid-time are left unconstrained, and without
                     baseline on both sides there is no reference. If you go out
                     anyway, pick a short transit well centred in the dark hours.""")
    if c.clear_run_hours is not None and c.clear_run_hours < TRANSITO_MIN_H:
        return _fila("transitos", "Tránsitos de exoplanetas", ROJO,
                     "el claro es corto",
                     f"""El rato seguido con el cielo probablemente abierto es de
                     {c.clear_run_hours:.1f} h, y un tránsito corto con línea base a los dos
                     lados pide unas {TRANSITO_MIN_H:.0f}. Medio tránsito sirve de poco.""",
                     en_resumen="the clear spell is short",
                     en_detalle=f"""The longest unbroken spell with probably open sky is
                     {c.clear_run_hours:.1f} h, and a short transit with baseline on both
                     sides asks for about {TRANSITO_MIN_H:.0f}. Half a transit is of little
                     use.""")
    if c.dark_hours and c.dark_hours < 5:
        return _fila("transitos", "Tránsitos de exoplanetas", AMBAR,
                     "comprueba que cabe entero",
                     f"""Solo {c.dark_hours:.1f} h de oscuridad astronómica. Antes de
                     montar, comprueba que el tránsito ENTERO, con línea base antes y
                     después, cae dentro y con la estrella por encima de
                     {ALT_MIN_BUENA:.0f}°. Medio tránsito sirve de poco.""",
                     en_resumen="check it fits whole",
                     en_detalle=f"""Only {c.dark_hours:.1f} h of astronomical darkness.
                     Before setting up, check that the WHOLE transit, with baseline
                     before and after, falls inside it with the star above
                     {ALT_MIN_BUENA:.0f}°. Half a transit is of little use.""")
    if c.turbio:
        return _fila("transitos", "Tránsitos de exoplanetas", AMBAR,
                     "la extinción se mete en la curva",
                     f"""Con k={c.k_txt()} la diferencia de color entre la estrella y
                     sus comparativas se convierte en una pendiente con la masa de
                     aire, y una pendiente mal quitada cambia la profundidad. Mejor un
                     tránsito que pase cerca del meridiano, comparativas de color
                     parecido y la masa de aire como regresor en el ajuste.""",
                     en_resumen="extinction leaks into the curve",
                     en_detalle=f"""At k={c.k_txt()} the colour difference between the
                     star and its comparison stars turns into a slope with air mass,
                     and a badly removed slope changes the depth. Prefer a transit
                     that crosses near the meridian, comparison stars of similar
                     colour, and air mass as a regressor in the fit.""")
    if c.seeing_tercile == "desfavorable":
        return _fila("transitos", "Tránsitos de exoplanetas", AMBAR,
                     "desenfoca y alarga",
                     f"""Las anfitrionas son brillantes, y con el viento en altura de
                     esta noche el centelleo puede ser el ruido que manda. Desenfoca
                     para alargar las tomas sin saturar y evita la parte baja del
                     tránsito: el centelleo crece como la masa de aire elevada a
                     1,75. Por debajo de {ALT_MIN_BUENA:.0f}°, mejor no.""",
                     en_resumen="defocus and lengthen",
                     en_detalle=f"""Host stars are bright, and with tonight's
                     upper-level wind scintillation may be the dominant noise. Defocus
                     to lengthen the exposures without saturating and avoid the low
                     part of the transit: scintillation grows as air mass to the power
                     1.75. Below {ALT_MIN_BUENA:.0f}°, better not.""")
    luna = (f"La Luna al {c.luna_pct} % apenas cambia nada en estrellas tan "
            f"brillantes; solo aléjate {MOON_SEP_MIN:.0f}° del disco por el "
            f"gradiente." if c.luna_manda else
            f"La Luna no molesta ({c.luna_pct} %).")
    luna_en = (f"The Moon at {c.luna_pct} % changes almost nothing on stars this "
               f"bright; just stay {MOON_SEP_MIN:.0f}° from the disc because of "
               f"the gradient." if c.luna_manda else
               f"The Moon is not a problem ({c.luna_pct} %).")
    return _fila("transitos", "Tránsitos de exoplanetas", VERDE, "noche para una curva",
                 f"""{_claro(c)} {luna}
                 Encuadra con la estrella siempre en los mismos píxeles (el flat
                 nunca es perfecto), línea base antes y después, y la estrella por
                 encima de {ALT_MIN_BUENA:.0f}° durante todo el evento.""",
                 en_resumen="a night for a light curve",
                 en_detalle=f"""{_claro(c, True)}
                 {luna_en} Frame it with the star on the same pixels throughout (the
                 flat is never perfect), baseline before and after, and the star
                 above {ALT_MIN_BUENA:.0f}° for the whole event.""")


def _variables(c: Conditions) -> dict:
    """Estrellas variables: dos oficios con la misma camara.

    Las LENTAS (Miras, semirregulares) piden un punto por noche, asi que una
    noche mala a ratos les basta. Las RAPIDAS (eclipsantes, RR Lyrae, delta
    Scuti, cataclismicas) piden series continuas y sufren lo mismo que un
    transito. Y las debiles -- una Mira cerca del minimo, una cataclismica en
    quietud -- son las unicas a las que la Luna les hace dano de verdad.
    """
    if c.clear_run_hours is not None and c.clear_run_hours < 3.0 and (
            c.open_probability is None or c.open_probability >= 0.6):
        return _fila("variables", "Estrellas variables", AMBAR, "solo las lentas",
                     f"""El claro seguido es de {c.clear_run_hours:.1f} h: da para medir Miras
                     y semirregulares, que piden un punto por noche, pero no para el ciclo
                     de una eclipsante o una RR Lyrae.""",
                     en_resumen="slow ones only",
                     en_detalle=f"""The unbroken clear spell is {c.clear_run_hours:.1f} h:
                     enough for Miras and semiregulars, which need one point per night, but
                     not for the cycle of an eclipsing binary or an RR Lyrae.""")
    if c.open_probability is not None and c.open_probability < 0.6:
        pct = f"{c.open_probability * 100:.0f}"
        return _fila("variables", "Estrellas variables", AMBAR, "solo las lentas",
                     f"""Con un {pct} % de que la noche sea utilizable, una serie
                     de una eclipsante o una RR Lyrae saldrá a trozos. Pero a una
                     Mira o una semirregular le basta un punto por noche: aprovecha
                     un claro para medir las lentas.""",
                     en_resumen="slow ones only",
                     en_detalle=f"""With a {pct} % chance the night is usable, a
                     series on an eclipsing binary or an RR Lyrae will come out in
                     pieces. But a Mira or a semiregular needs one point per night:
                     use a clear spell to measure the slow ones.""")
    if c.luna_fuerte:
        return _fila("variables", "Estrellas variables", AMBAR, "las débiles no",
                     f"""Con la Luna al {c.luna_pct} % el fondo en {c.cielo()}
                     mag/arcsec² sube el error de las estrellas débiles: una Mira
                     cerca de su mínimo o una cataclísmica en quietud salen con
                     barras enormes. Las brillantes y las series de eclipsantes
                     van bien; mantente a más de {MOON_SEP_MIN:.0f}° del disco.""",
                     en_resumen="not the faint ones",
                     en_detalle=f"""With the Moon at {c.luna_pct} % the background at
                     {c.cielo()} mag/arcsec² inflates the error on faint stars: a Mira
                     near minimum or a cataclysmic variable in quiescence comes out
                     with huge error bars. Bright stars and eclipsing-binary series are
                     fine; stay more than {MOON_SEP_MIN:.0f}° from the disc.""")
    if c.turbio:
        return _fila("variables", "Estrellas variables", AMBAR, "cuidado con el color",
                     f"""Con k={c.k_txt()} cada filtro pierde distinto. Para una
                     serie diferencial da igual si las comparativas son de color
                     parecido; para reportar en sistema estándar (lo que pide la
                     AAVSO) no uses coeficientes de transformación sacados esta
                     noche, ni esta noche para sacarlos.""",
                     en_resumen="mind the colour",
                     en_detalle=f"""At k={c.k_txt()} each filter loses a different
                     amount. For a differential series it does not matter if the
                     comparison stars are of similar colour; to report in a standard
                     system (as the AAVSO asks) do not use transformation coefficients
                     derived on this sky, nor use this sky to derive them.""")
    if c.sin_claro:
        return _fila("variables", "Estrellas variables", AMBAR, "solo las lentas",
                     f"""{_claro(c)} A una Mira o una semirregular le basta un punto por
                     noche: aprovecha un hueco para las lentas y deja las series.""",
                     en_resumen="slow ones only",
                     en_detalle=f"""{_claro(c, True)} A Mira or a semiregular needs one point
                     per night: use a gap for the slow ones and leave the series.""")
    if c.dark_hours and c.horas_claras < 3.0:
        return _fila("variables", "Estrellas variables", VERDE, "las débiles",
                     f"""{_claro(c)} No da para una serie larga, pero sí para las débiles: una
                     Mira cerca del mínimo, una cataclísmica en quietud. Las series, con
                     estrellas brillantes, que aguantan la Luna.""",
                     en_resumen="the faint ones",
                     en_detalle=f"""{_claro(c, True)} Not enough for a long series, but enough
                     for the faint ones: a Mira near minimum, a cataclysmic variable in
                     quiescence. Run the series on bright stars, which put up with the
                     Moon.""")
    return _fila("variables", "Estrellas variables", VERDE, "series largas",
                 f"""{_claro(c)} Es la noche de las series continuas — mínimos de eclipsantes, máximos de RR
                 Lyrae, delta Scuti — y de las débiles. Por encima de
                 {ALT_MIN_BUENA:.0f}° y con comparativas de la carta AAVSO.""",
                 en_resumen="long series",
                 en_detalle=f"""{_claro(c, True)} This is the one for continuous series — eclipsing-binary minima, RR Lyrae
                 maxima, delta Scuti — and for the faint ones. Above
                 {ALT_MIN_BUENA:.0f}° and with comparison stars from the AAVSO
                 chart.""")


# ============================================================== EVALUACION ==
def evaluate(conditions: Conditions) -> dict:
    """Las dos filas de semaforos. Siempre TODAS, verdes incluidas.

    Devolver solo lo que va mal seria mas corto y menos util: quien mira esto
    esta decidiendo un plan, y para decidir necesita ver tambien lo que SI
    puede hacer.
    """
    c = conditions
    adquisicion = [
        _por_luna(c, lambda x: _banda_ancha(x, "rgb", "RGB / color",
                                            SKY_GATE["normal"])),
        _por_luna(c, lambda x: _banda_ancha(x, "luminancia", "Luminancia",
                                            SKY_GATE["bajo_contraste"])),
        _por_luna(c, _halfa, mejor_con_luna=True), _por_luna(c, _oiii),
        _por_luna(c, _sii, mejor_con_luna=True), _por_luna(c, _dual),
        _por_luna(c, _infrarrojo, mejor_con_luna=True), _planetaria(c), _por_luna(
            c, _fotometria, mira_el_claro=True),
    ]
    objetos = [
        _por_luna(c, lambda x: _familia(x, "galaxias", "Galaxias", "normal")),
        _por_luna(c, _emision),
        _por_luna(c, lambda x: _familia(
            x, "reflexion", "Nebulosas de reflexión", "bajo_contraste",
            extra="Son luz de estrellas reflejada en polvo: solo banda ancha.",
            extra_en="They are starlight reflected off dust: broadband only.")),
        # Con aire turbio las dos mitades salen en ambar, pero no dicen lo mismo.
        _por_luna(c, _planetarias_obj, separa_turbio=True),
        _por_luna(c, _cumulos),
        _planetas(c),
        _por_luna(c, _ifn),
        _transitos(c),
        _por_luna(c, _variables, mira_el_claro=True),
    ]
    return {"adquisicion": adquisicion, "objetos": objetos,
            "avisos": _avisos(c), "limitante": limitante(c),
            "resumen": _titular(c, adquisicion, objetos),
            "resumen_en": _titular(c, adquisicion, objetos, "en"),
            "referencias": REFERENCIAS}


# De donde sale cada correlacion que se usa arriba. Va DENTRO del JSON por la
# misma razon que la procedencia de cada numero: un consejo que no se puede
# rastrear no se puede discutir, y aqui se esta diciendo a alguien que cambie
# lo que iba a hacer esta noche.
REFERENCIAS = [
    {"tema": "Separación a la Luna",
     "dice": "El fondo toca su mínimo alrededor de 80-90° del disco; la práctica "
             "publicada pide 40° como mínimo en banda ancha cerca de la llena.",
     "tema_en": "Separation from the Moon",
     "dice_en": "The background reaches its minimum around 80-90° from the disc; "
                "published practice asks for 40° as a minimum in broadband near "
                "full Moon.",
     "usado_en": ["rgb", "luminancia", "oiii"]},
    {"tema": "Filtros estrechos y luz lunar",
     "dice": "3 nm suprime la Luna bastante mejor que 7-12 nm. Hα y SII aguantan; "
             "el OIII no, porque cae en el azul donde Rayleigh va como λ⁻⁴.",
     "tema_en": "Narrowband filters and moonlight",
     "dice_en": "3 nm suppresses the Moon appreciably better than 7-12 nm. Hα and "
                "SII hold up; OIII does not, because it falls in the blue where "
                "Rayleigh goes as λ⁻⁴.",
     "usado_en": ["ha", "oiii", "sii", "dual"]},
    {"tema": "Humedad y aerosol (crecimiento higroscópico)",
     "dice": "Con humedad alta el aerosol capta agua y crece: sube la extinción "
             "por encima de la que predice un AOD seco. También hace que la misma "
             "Luna disperse más (Mie).",
     "tema_en": "Humidity and aerosol (hygroscopic growth)",
     "dice_en": "At high humidity the aerosol takes up water and grows: extinction "
                "climbs above what a dry AOD predicts. It also makes the same Moon "
                "scatter more (Mie).",
     "usado_en": ["rgb", "luminancia", "oiii"]},
    {"tema": "Calima y humo",
     "dice": "El polvo sahariano es de grano grueso y atenúa casi igual en azul y en "
             "rojo (exponente de Ångström ~0,4); el humo y la bruma fina, mucho más en "
             "azul (~1,6). Por eso ningún filtro esquiva la calima.",
     "tema_en": "Dust and smoke",
     "dice_en": "Saharan dust is coarse and dims blue and red almost equally (Ångström "
                "exponent ~0.4); smoke and fine haze, far more in blue (~1.6). That is "
                "why no filter dodges the dust.",
     "usado_en": ["rgb", "luminancia", "ha", "oiii", "sii", "dual", "ir"]},
    {"tema": "Fondo de cielo y tiempo de exposición",
     "dice": "Con el fondo mandando, el tiempo para la misma señal/ruido crece como el "
             "brillo del cielo: 10^(0,4·Δm). Una magnitud más de fondo son 2,5 veces "
             "más horas.",
     "tema_en": "Sky background and exposure time",
     "dice_en": "When the background dominates, the time for the same signal-to-noise "
                "grows with sky brightness: 10^(0.4·Δm). One magnitude more of "
                "background is 2.5 times the hours.",
     "usado_en": ["rgb", "luminancia", "galaxias", "reflexion", "ifn"]},
    {"tema": "Seeing y viento en altura",
     "dice": "El viento a 200 hPa (el chorro, ~12 km) es el predictor de altura "
             "habitual y correla con el empeoramiento del seeing; pero la capa de "
             "suelo domina y no se mide aquí.",
     "tema_en": "Seeing and upper-level wind",
     "dice_en": "The wind at 200 hPa (the jet, ~12 km) is the usual upper-level "
                "predictor and correlates with worsening seeing; but the ground "
                "layer dominates and is not measured here.",
     "usado_en": ["planetaria", "planetarias", "ir"]},
    {"tema": "Centelleo",
     "dice": "En estrellas brillantes el centelleo suele ser el ruido que manda. "
             "Sale de la turbulencia en altura y escala como D^-2/3 · X^1,75 · "
             "t^-1/2 (Young 1967; Osborn et al. 2015, que miden que esa fórmula "
             "se queda corta a menudo). Desenfocar permite alargar t sin saturar.",
     "tema_en": "Scintillation",
     "dice_en": "On bright stars scintillation is often the dominant noise. It "
                "comes from high-altitude turbulence and scales as D^-2/3 · X^1.75 "
                "· t^-1/2 (Young 1967; Osborn et al. 2015, who find that formula "
                "often underestimates it). Defocusing lets t grow without "
                "saturating.",
     "usado_en": ["fotometria", "transitos"]},
    {"tema": "Fotometría diferencial y color",
     "dice": "La extinción común se cancela contra comparativas del mismo campo, "
             "pero no la que depende del color: por eso la AAVSO pide "
             "comparativas de color parecido y cercanas, y transformar al "
             "sistema estándar con coeficientes de una noche estable.",
     "tema_en": "Differential photometry and colour",
     "dice_en": "Common extinction cancels against comparison stars in the same "
                "field, but colour-dependent extinction does not: hence the AAVSO "
                "asks for nearby comparison stars of similar colour, and for "
                "transformation to the standard system with coefficients from a "
                "stable night.",
     "usado_en": ["fotometria", "transitos", "variables"]},
    {"tema": "Altura y masa de aire",
     "dice": "A 30° se cruzan ~2 masas de aire y queda cerca del 81 % del flujo "
             "cenital; por debajo de 30-35° la dispersión atmosférica empieza a "
             "teñir los bordes de las estrellas.",
     "tema_en": "Altitude and air mass",
     "dice_en": "At 30° you cross ~2 air masses and keep about 81 % of the zenith "
                "flux; below 30-35° atmospheric dispersion starts to colour the "
                "edges of stars.",
     "usado_en": ["galaxias", "emision", "reflexion", "cumulos", "ifn",
                  "fotometria", "transitos", "variables"]},
    {"tema": "Rocío",
     "dice": "Condensa cuando la óptica ALCANZA el punto de rocío; la práctica es "
             "mantener las superficies unos grados por encima. El margen que "
             "publicamos (aire − rocío) es optimista: el frontal radia al cielo.",
     "tema_en": "Dew",
     "dice_en": "It condenses when the optics REACH the dew point; the practice is "
                "to keep the surfaces a few degrees above it. The margin we publish "
                "(air − dew) is optimistic: the front element radiates to the sky.",
     "usado_en": ["rocio"]},
]


def _avisos(c: Conditions) -> list[dict]:
    """Lo que no es tecnica ni objeto: el equipo y la noche."""
    salida = []
    if c.dew_margin is not None and c.dew_margin < DEW_VIGILAR:
        luz = ROJO if c.dew_margin < DEW_CRITICO else AMBAR
        salida.append(_fila(
            "rocio", "Rocío", luz, f"{c.dew_margin:.1f}° de margen",
            f"""En la peor hora de la noche el aire se queda a {c.dew_margin:.1f}° del
            punto de rocío, y la óptica se enfría más que el aire. Enciende la
            resistencia desde el principio y vigila si el tamaño de estrella crece
            poco a poco: es la primera señal de que empaña.""",
            en_resumen=f"{c.dew_margin:.1f}° of margin",
            en_detalle=f"""At the worst hour of the night the air sits {c.dew_margin:.1f}°
            from the dew point, and the optics get colder than the air. Turn the heater
            on from the start and watch for star size creeping up: it is the first sign
            of fogging."""))
    if c.wind is not None and c.wind >= VIENTO_VIGILAR:
        luz = ROJO if c.wind >= VIENTO_MALO else AMBAR
        salida.append(_fila(
            "viento", "Viento", luz, f"{c.wind * 3.6:.0f} km/h",
            f"""Viento medio de la noche; las rachas son mayores. A focal larga el
            guiado sufre: acorta la exposición individual y cuenta con descartar más
            tomas.""",
            en_resumen=f"{c.wind * 3.6:.0f} km/h",
            en_detalle="""Mean wind for the night; gusts run higher. At long focal
            lengths guiding suffers: shorten the individual exposure and expect to discard
            more subs."""))
    if c.open_probability is not None and c.open_probability < 0.6:
        salida.append(_fila(
            "nubes", "Nubes", ROJO if c.open_probability < 0.5 else AMBAR,
            f"{c.open_probability*100:.0f} % utilizable",
            """Los semáforos dicen qué rendiría SI despeja. Un solo objeto, brillante y
            alto, con tomas cortas: una sesión a trozos se salva; un mosaico o una serie
            de tránsito, no.""",
            en_resumen=f"{c.open_probability*100:.0f} % usable",
            en_detalle="""The lights say what would work IF it clears. One target, bright
            and high, with short subs: a session in pieces can be salvaged; a mosaic or a
            transit series cannot."""))
    if c.dark_hours and c.dark_hours < 5:
        salida.append(_fila(
            "noche_corta", "Noche corta", AMBAR, f"{c.dark_hours:.1f} h de oscuridad",
            """Con tan poco tiempo, repartirlo entre dos objetos deja los dos a
            medias. Elige uno.""",
            en_resumen=f"{c.dark_hours:.1f} h of darkness",
            en_detalle="""With so little time, splitting it between two targets leaves
            both half done. Pick one."""))
    return salida


def limitante(c: Conditions) -> str | None:
    """Cual de las casillas del resumen es la que hoy manda, o None.

    Devuelve la clave de la casilla -- `luna`, `cielo`, `seeing`,
    `transparencia` u `oscuridad` -- para que la pagina pueda pintarla en rojo.
    El orden es el de cuanto estropea la noche, no el de la pantalla.
    """
    # Una Luna que deja libre casi toda la noche no es lo que la limita.
    casi_libre = (c.moonless is not None and c.dark_hours
                  and c.moonless_hours >= VENTANA_CASI_TODA * c.dark_hours)
    manda = c.luna_manda and not casi_libre
    if manda and (c.con_luna() if c.moonless is not None else c).luna_fuerte:
        return "luna"
    if c.dust_alert:
        return "transparencia"
    if c.seeing_tercile == "desfavorable":
        return "seeing"
    if c.k_total is not None and c.k_total > K_TURBIO:
        return "transparencia"
    if c.dark_hours and c.dark_hours < 5:
        return "oscuridad"
    con = c.con_luna() if c.moonless is not None else c
    if manda and (con.sky_mag is None
                  or con.sky_mag < SKY_GATE["bajo_contraste"] + MARGEN_CON_LUNA):
        return "luna"
    return None


def _minuscula(etiqueta: str) -> str:
    """Inicial en minuscula, salvo siglas ("IFN") y la Luna, que es nombre propio."""
    if etiqueta[:2].isupper():
        return etiqueta
    return etiqueta[:1].lower() + etiqueta[1:]


def _lista(nombres: list[str], en: bool = False) -> str:
    if len(nombres) == 1:
        return nombres[0]
    nexo = " and " if en else " e " if nombres[-1][:1] in "Ii" else " y "
    if not en and " y " in nombres[-2]:
        nexo = "," + nexo
    return ", ".join(nombres[:-1]) + nexo + nombres[-1]


def _titular(c: Conditions, adquisicion: list, objetos: list,
             lang: str = "es") -> str:
    """Primero CUANDO, luego que: el plan de la noche en dos o tres frases.

    Nombra todo lo verde, dicho entero: si el resumen no es exhaustivo, no es un
    resumen, es una muestra. Y desde el 28-12-2026 separa las horas sin Luna de las
    demas, que es la decision que se viene a tomar.

    Se compone en los dos idiomas desde la MISMA lista de filas, asi que el
    titular ingles no puede nombrar cosas distintas del castellano.
    """
    en = lang == "en"
    campo = "etiqueta_en" if en else "etiqueta"
    def nombres(filas):
        return [f[campo] if f in adquisicion else _minuscula(f[campo]) for f in filas]

    if c.open_probability is not None and c.open_probability < 0.5:
        pct = f"{c.open_probability*100:.0f}"
        perdida = c.open_probability < NOCHE_PERDIDA
        verdes = [f for f in adquisicion if f["luz"] == VERDE]
        si_abre = ""
        if verdes:
            si_abre = (f" If it opens for a while: {_lista(nombres(verdes), en)}." if en else
                       f" Si abre un rato: {_lista(nombres(verdes))}.")
        if en:
            return ((f"Do not count on tonight ({pct} % chance it is usable)." if perdida else
                     f"Unreliable night ({pct} % chance it is usable): "
                     f"short plan and short exposures.") + si_abre)
        return ((f"No cuentes con esta noche ({pct} % de que sea utilizable)." if perdida else
                 f"Noche poco fiable ({pct} % de que sea "
                 f"utilizable): plan corto y tomas cortas.") + si_abre)

    todas = adquisicion + objetos
    ventana = [f for f in todas
               if f.get("ventana_sin_luna") == "solo" and f["luz"] != VERDE]
    resto = [f for f in todas if f not in ventana]
    tecnicas = nombres([f for f in resto if f["luz"] == VERDE and f in adquisicion])
    familias = nombres([f for f in resto if f["luz"] == VERDE and f in objetos])
    frases = []
    if ventana and c.moonless_usable is not None and c.moonless_usable < 0.5:
        pct = f"{c.moonless_usable * 100:.0f}"
        frases.append(f"Moon-free from {_tramo(c, True)}, but probably cloudy ({pct} % "
                      f"usable): broadband and OIII only if it clears." if en else
                      f"Sin Luna de {_tramo(c)}, pero probablemente nublado ({pct} % "
                      f"utilizable): banda ancha y OIII, solo si despeja.")
    elif ventana:
        frases.append(f"Moon-free from {_tramo(c, True)}: save it for "
                      f"{_lista(nombres(ventana), en)}." if en else
                      f"Sin Luna de {_tramo(c)}: resérvalo para "
                      f"{_lista(nombres(ventana), en)}.")
    partes = []
    if tecnicas:
        partes.append((f"Go ahead with {_lista(tecnicas, en)}" if en else
                       f"Adelante con {_lista(tecnicas, en)}"))
    if familias:
        if en:
            partes.append(("aim at " if tecnicas else "Aim at ") + _lista(familias, en))
        else:
            partes.append(("apunta a " if tecnicas else "Apunta a ") + _lista(familias, en))
    # Punto y coma entre las dos mitades: con "y" la frase encadena dos "y"
    # seguidas -- "...y Planetaria y lunar y apunta a..." -- y se lee fatal.
    if partes:
        frases.append("; ".join(partes) + ".")
    if not frases:
        return ("No technique or family is comfortable tonight." if en else
                "Ninguna técnica ni familia está cómoda esta noche.")
    rojos = nombres([f for f in todas if f["luz"] == ROJO])
    if rojos:
        frases.append(f"Not today: {_lista(rojos, en)}." if en else
                      f"Hoy no: {_lista(rojos, en)}.")
    return " ".join(frases)
