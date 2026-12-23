"""The operational answer for one night (SPEC v8 sections 1.1 and 6.2).

This is the MVP the first three slices were building towards. It answers one
question end to end -- "will I be able to observe tonight, safely, and when?" --
and it answers it the way the specification insists: three separate outputs,
each with its reason and its state of calibration, and nothing published
without saying how much to trust it.

It deliberately does NOT answer "what should I photograph": that needs the sky
background, transparency and seeing slices, and promising it now would be the
recommender MVP dressed up as the operational one.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

from . import rooflayers
from .roofcalibration import load_calibrator
from .calibration import (WEATHERNEXT_LEAD_DAYS, WEATHERNEXT_MODEL, Calibrator,
                          model_path)
from .ephem import dark_slot_weights, moon_illumination, moon_positions, night_for
from .verification import wind_correction
from .gates import (SafetyVerdict, evaluate, opening_probability, opening_window,
                    probability_usable)
from .queries import connect
from .site import NERPIO, Site

logger = logging.getLogger("astroweather.tonight")

# Con este nombre archivamos lo NUESTRO entre las previsiones
# (`workers/archive_prediction.MODEL`). No es un proveedor: ver `_forecast_rows`.
OWN_MODEL = "astroweather"


@dataclass
class HourForecast:
    t_utc: dt.datetime
    cloud_total: float | None
    clear_probability: float | None
    usable_probability: float
    moon_altitude: float
    safety: SafetyVerdict
    calibrated: bool
    # Which model the cloud (and so the probability) REALLY came from, read from
    # its own row. The web needs it: WeatherNext's raw cloud cannot be republished
    # (its terms of use, section 3), only what is derived from it.
    cloud_model: str | None = None
    # Con la formula de capas, lo que mas resta a esta hora: 'nubes', 'lluvia' o
    # 'viento' (`rooflayers.culprit`). Con la vigente, None.
    culprit: str | None = None

    @property
    def limiting(self) -> str:
        """What is holding this hour back -- the 'why' behind the number."""
        if self.safety.blocking:
            return self.safety.blocking[0].name
        # El viento y la lluvia van dentro de la probabilidad: si es baja, manda
        # la causa que mas la baja, y no el primer riesgo en vigilancia.
        if (self.culprit is not None and self.clear_probability is not None
                and self.clear_probability < 0.5):
            return self.culprit
        watching = [r for r in self.safety.risks if r.level == "watch"]
        if watching:
            return watching[0].name
        if self.clear_probability is not None and self.clear_probability < 0.5:
            return "nubes"
        if self.moon_altitude > 20:
            return "luna"
        return "-"


@dataclass
class NightReport:
    night: dt.date
    site: str
    hours: list[HourForecast]
    moon_illumination: float
    dark_hours: float
    calibration_note: str
    cloud_model: str | None = None
    # What the probability was calibrated against: "techo" (the real roof) or
    # "fotometro" (a clear sky). WeatherNext's curve is the photometer one.
    cloud_truth: str | None = None
    # Los cruces de -18 grados de esta noche (`ephem.night_for`). Sin ellos
    # (un informe armado a mano) la noche no se acota y todo cuenta como antes.
    dusk_astronomical: dt.datetime | None = None
    dawn_astronomical: dt.datetime | None = None
    # La curva que produjo `clear_probability` (M7): el modelo con que se
    # ajusto y su `fitted_at`. Junto con `cloud_truth`, es lo que la fila
    # archivada (`workers/archive_prediction.py`) guarda de cada hora.
    curve_model: str | None = None
    curve_fitted_at: str | None = None
    # Que formula produjo los numeros (`rooflayers.FORMULAS`) y, si se pidio la
    # de capas y no se pudo usar o le falta un modelo, por que.
    formula: str = rooflayers.FORMULA_CURRENT
    formula_warning: str | None = None
    # La nube no es del modelo de la curva sino del plan B (`_forecast_rows` sin modelo),
    # que puede ser CUALQUIERA, WeatherNext incluido. Desde el 23-12-2026 `cloud_model` y
    # el de cada hora dicen cual (varios, unidos con "+"); la curva sigue en `curve_model`.
    cloud_from_plan_b: bool = False

    @property
    def dark_weights(self) -> list[float]:
        """Cuanto de cada casilla cae dentro de la noche astronomica (M6).

        La rejilla (lo que se pinta) va de ocaso-1 h a orto+1 h, pero la curva
        del techo se ajusta solo con horas de Sol < -18 grados
        (`roofcalibration.DARK_SUN_ALTITUDE`): fuera de ahi es extrapolar. Solo
        cuentan, para la ventana del veredicto, la probabilidad de abrir y las
        horas esperadas, las casillas cuyo punto medio es de noche astronomica,
        y la que cruza -18 grados cuenta en proporcion (ver
        `ephem.dark_slot_weights`): la suma nunca pasa de `dark_hours`.
        """
        return dark_slot_weights([h.t_utc for h in self.hours], self.step_hours,
                                 self.dusk_astronomical, self.dawn_astronomical)

    def _clip_to_darkness(self, start: dt.datetime, end: dt.datetime):
        """Una ventana nunca sale de [inicio, fin] de la noche astronomica: la
        casilla que cruza -18 grados cuenta, pero solo su parte oscura."""
        if self.dusk_astronomical and self.dawn_astronomical:
            return (max(start, self.dusk_astronomical),
                    min(end, self.dawn_astronomical))
        return start, end

    @property
    def usable_hours(self) -> float:
        """Horas utilizables esperadas DENTRO de la noche astronomica.

        Hasta M6 (26-10-2026) sumaba toda la rejilla, crepusculo incluido, y
        con la curva horaria de M1 la noche del 26-10 daba 11,9 h esperadas
        con 10,3 h de noche astronomica: imposible. La suma de las casillas
        oscuras, cada una por su fraccion oscura, no puede pasar de `dark_hours`.
        """
        return sum(h.usable_probability * w
                   for h, w in zip(self.hours, self.dark_weights))

    @property
    def usable_hours_grid(self) -> float:
        """La suma de antes de M6, sobre toda la rejilla (ocaso-1 h a orto+1 h),
        crepusculo incluido. Solo para poder comparar; no es una cantidad que
        el producto prometa."""
        return sum(h.usable_probability for h in self.hours)

    @property
    def best_window(self) -> tuple[dt.datetime, dt.datetime, float] | None:
        """Longest run of hours above even odds, with its mean probability."""
        best, current = None, []
        weights = self.dark_weights
        for hour, weight in zip(self.hours + [None], weights + [0.0]):
            if hour and weight > 0 and hour.usable_probability >= 0.5:
                current.append(hour)
                continue
            if len(current) >= 2:
                mean = sum(h.usable_probability for h in current) / len(current)
                if best is None or len(current) > best[2]:
                    best = (current[0].t_utc, current[-1].t_utc, len(current), mean)
            current = []
        if not best:
            return None
        start, end = self._clip_to_darkness(best[0], best[1])
        return (start, end, best[3])

    @property
    def step_hours(self) -> float:
        """Spacing of the hourly grid, so the window is measured in hours and
        not in slots whatever the forecast cadence."""
        if len(self.hours) < 2:
            return 1.0
        delta = (self.hours[1].t_utc - self.hours[0].t_utc).total_seconds() / 3600
        return delta if delta > 0 else 1.0

    @property
    def verdict_window(self) -> tuple[dt.datetime, dt.datetime, float] | None:
        """The two hours the verdict rests on, so "Abierto" names its window."""
        found = opening_window([h.usable_probability for h in self.hours],
                               step_hours=self.step_hours, weights=self.dark_weights)
        if found is None:
            return None
        first, last, floor = found
        # El final es el FINAL de la ultima casilla: "02:00-04:00" son dos horas.
        # Y se recorta a la noche astronomica: si la primera casilla de la
        # ventana es la que cruza -18 grados, la ventana empieza en el ocaso
        # astronomico y no a la hora en punto anterior.
        start, end = self._clip_to_darkness(
            self.hours[first].t_utc,
            self.hours[last].t_utc + dt.timedelta(hours=self.step_hours))
        return (start, end, floor)

    @property
    def opening_probability(self) -> float:
        return opening_probability([h.usable_probability for h in self.hours],
                                   step_hours=self.step_hours,
                                   weights=self.dark_weights)


def _safety_rows(connection, site: Site, start: dt.datetime, end: dt.datetime):
    """Racha, CAPE y lluvia por hora, de CUALQUIER modelo que las publique.

    POR QUE ESTO NO VA CON EL FILTRO DE MODELO DE LA NUBE. La nube se filtra al
    modelo con el que se entreno el calibrador, y con razon: la curva es de una
    malla concreta y aplicarla a otra es corregir numeros que no son suyos. Pero
    esa razon vale para lo que pasa por una CURVA AJUSTADA, no para lo que pasa
    por un umbral fisico. La puerta de viento pregunta si la racha supera 11,1
    m/s; ese umbral no se midio contra ninguna malla, asi que la racha de otro
    modelo responde a la pregunta igual de bien.

    Y NO ES ACADEMICO. El 28-08-2026 la consulta se filtro a `ecmwf_ifs025`
    porque el calibrador venia de ahi -- correcto -- pero `ecmwf_ifs025` NO
    publica racha, ni CAPE, ni probabilidad de precipitacion: las publica
    `ecmwf_ifs`. Desde ese dia las tres puertas de seguridad recibian None en
    todas las horas y devolvian "ok" sin mirar nada. Medido la noche del
    01-09-2026: 13 horas de 13 sin un solo dato de seguridad, mientras el
    archivo tenia rachas de hasta 8,0 m/s PARA ESAS MISMAS HORAS.

    `arg_max(col, run_utc)` ignora los NULL del argumento, asi que cada columna
    se queda con su valor mas reciente que existe, sin que una pasada de solo
    nubes -- que corre en cada recogida -- desplace a la de superficie completa,
    que corre una vez al dia.
    """
    # EL DESEMPATE. Varias pasadas comparten `run_utc` (ecmwf_ifs y WeatherNext
    # salen las dos a 00Z), y con `arg_max(col, run_utc)` a secas DuckDB elegia
    # una cualquiera en cada consulta -- incluida la lluvia de un PERCENTIL de
    # WeatherNext. La clave es (pasada, publica racha, modelo): gana la mas
    # reciente; a igualdad, la de superficie completa, que es la que el resto
    # de este docstring da por supuesta; y el nombre deja el resto repetible.
    # Los percentiles no entran: no son un pronostico, son su dispersion.
    filas = connection.execute("""
        WITH f AS (
            SELECT *, struct_pack(r := run_utc, g := gust10m IS NOT NULL, m := model) AS k
            FROM forecasts
            WHERE site_id = ? AND valid_utc BETWEEN ? AND ?
              AND member IS NULL AND model NOT LIKE '%prev%'
              AND NOT regexp_matches(model, '_p[0-9]{2}$')
        )
        SELECT valid_utc,
               arg_max(wind10m,       k),
               arg_max(gust10m,       k),
               arg_max(precipitation, k),
               arg_max(prob_precip,   k),
               arg_max(cape,          k),
               arg_max(model,         k) FILTER (WHERE gust10m IS NOT NULL),
               arg_max(model,         k) FILTER (WHERE precipitation IS NOT NULL)
        FROM f
        GROUP BY valid_utc
    """, [site.site_id, start, end]).fetchall()
    return {f[0]: f[1:] for f in filas}


def _forecast_rows(site: Site, start: dt.datetime, end: dt.datetime, root=None,
                   model: str | None = None, *, connection=None):
    """Las horas de la noche: la NUBE de un modelo, la SEGURIDAD de quien la dé.

    El filtro por modelo no es cosmetico para la nube. Sin el, la consulta se
    queda con la pasada mas reciente de CUALQUIER proveedor, hora por hora: ICON
    corre cada 3 h y GFS cada 6, asi que pueden desplazar al ECMWF en unas horas
    y no en otras y dejar una noche cosida con tres modelos distintos. Y encima
    la curva de calibracion es de uno solo, asi que aplicarla al resto es
    corregir numeros que no son suyos. El propio marcador avisa de que los
    proveedores no entienden lo mismo por "cobertura nubosa".

    Las variables de SEGURIDAD son otra cosa y van por su camino: ver
    `_safety_rows`.
    """
    connection = connection or connect(root)
    # El plan B (sin el modelo de la curva) no puede coger un PERCENTIL: la
    # media de WeatherNext y sus p10..p90 son la misma pasada, empatan en
    # `run_utc`, y hasta el 18-09-2026 DuckDB elegia una al azar en cada
    # consulta -- tres llamadas seguidas dieron 0,52, 0,61 y 0,66 la misma
    # noche en un PC sin ECMWF. Y el desempate por modelo hace el resultado
    # repetible cuando dos proveedores comparten hora de pasada.
    #
    # Ni puede cogerse A SI MISMO (23-12-2026): lo que publicamos se archiva aqui con
    # nombre propio y con la hora de la pasada en `run_utc`, asi que era SIEMPRE la fila
    # mas nueva. El plan B devolvia el eco de la publicacion anterior, y si aquella noche
    # habia salido de WeatherNext, su nube cruda bajo nuestro nombre.
    condicion = ("AND model = ?" if model else
                 f"AND model <> '{OWN_MODEL}' AND model NOT LIKE '%prev%' "
                 "AND NOT regexp_matches(model, '_p[0-9]{2}$')")
    parametros = [site.site_id, start, end] + ([model] if model else [])
    nubes = connection.execute(f"""
        SELECT valid_utc, cloud_total, lead_h, model
        FROM forecasts
        WHERE site_id = ? AND valid_utc BETWEEN ? AND ?
          AND member IS NULL AND cloud_total IS NOT NULL
          {condicion}
        QUALIFY row_number() OVER (PARTITION BY valid_utc
                                   ORDER BY run_utc DESC, model) = 1
        ORDER BY valid_utc
    """, parametros).fetchall()
    seguridad = _safety_rows(connection, site, start, end)
    salida = []
    for valid, cloud, lead, modelo_nube in nubes:
        viento, racha, precip, pprec, cape, _modelo, modelo_lluvia = seguridad.get(
            valid, (None,) * 7)
        salida.append((valid, cloud, viento, racha, precip, pprec, cape, lead,
                       modelo_lluvia, modelo_nube))
    return salida


def safety_source(site: Site, start: dt.datetime, end: dt.datetime, root=None):
    """De que modelos salieron la racha y la lluvia, para poder declararlo."""
    modelos = {m for f in _safety_rows(connect(root), site, start, end).values()
               for m in (f[5], f[6]) if m}
    return sorted(modelos)


class Sources:
    """Lo que varias noches seguidas comparten: los marcos de cada noche, las horas
    previstas en memoria, las variables de la formula de capas y el factor de viento.
    Leer el archivo y las efemerides es casi todo lo que cuesta un informe, y la sombra
    (`formulashadow.py`) pide diez en cada pasada. Solo la usa ella."""

    def __init__(self, days: list[dt.datetime], now: dt.datetime, site: Site = NERPIO, root=None):
        self.now = now
        self._frames = {day: night_for(day, site) for day in (*days, now)}
        first = min(n.window_start for n in self._frames.values() if n.window_start)
        last = max(n.window_end for n in self._frames.values() if n.window_end)
        try:
            hours = rooflayers.slots(first, last)
            self.inputs = dict(zip(hours, rooflayers.inputs_at([(h, now) for h in hours],
                                                              root, site)))
        except Exception:                   # noqa: BLE001 -- cada noche lo intentara y lo dira
            logger.exception("formula de capas: no se pudieron leer las variables")
            self.inputs = None
        self.connection = connect(root)
        self.connection.execute("""
            CREATE TEMP TABLE noches AS SELECT * FROM forecasts
            WHERE site_id = ? AND valid_utc BETWEEN ? AND ?
        """, [site.site_id, first, last])
        self.connection.execute("DROP VIEW forecasts")
        self.connection.execute("CREATE TEMP VIEW forecasts AS SELECT * FROM noches")
        self.wind = wind_correction(root)

    def frame(self, day: dt.datetime, site: Site):
        return self._frames.get(day) or night_for(day, site)


def report(day: dt.datetime | None = None, site: Site = NERPIO, root=None, *,
           formula: str | None = None, sources: Sources | None = None) -> NightReport:
    """Build the operational report for the night beginning on `day`.

    `formula`: `rooflayers.FORMULA_CURRENT` o `FORMULA_LAYERS`; sin decir nada, la que
    se publica (`rooflayers.PUBLISHED_FORMULA`). Si la de capas no se puede usar
    esta noche, sale ENTERA la vigente con un AVISO: nunca una mezcla.
    """
    day = day or dt.datetime.now(dt.timezone.utc)
    now = sources.now if sources else dt.datetime.now(dt.timezone.utc)
    night = sources.frame(day, site) if sources else night_for(day, site)
    warning = None
    if (formula or rooflayers.published_formula()) == rooflayers.FORMULA_LAYERS:
        try:
            return _layers_report(night, now, site, root, sources)
        except rooflayers.Unavailable as reason:
            warning = f"la fórmula de capas no se ha podido usar esta noche: {reason}"
        except Exception as error:          # noqa: BLE001 -- la vigente no depende de ella
            logger.exception("formula de capas: fallo inesperado, sale la vigente")
            warning = ("la fórmula de capas no se ha podido usar esta noche: fallo "
                       f"interno ({type(error).__name__})")
    calibrator = load_calibrator()

    # Primero el modelo con el que se calibro. Hasta el 2026-08-28 esto no se
    # comprobaba y el producto llevaba consumiendo `ecmwf_ifs` mientras la curva
    # venia del retroanalisis de `ecmwf_ifs025`: dos mallas distintas del mismo
    # proveedor, y una correccion medida sobre la otra.
    wanted = calibrator.trained_on_model if calibrator else None
    cloud_model = wanted
    cloud_truth = getattr(calibrator, "truth", "fotometro") if calibrator else None
    shared = {"connection": sources.connection} if sources else {}
    rows = []
    # WEATHERNEXT, PARA LAS NOCHES DE DESPUES. Decidido el 25-09-2026 con el
    # examen del 18-09-2026 delante: calibrado, bate al ECMWF calibrado a 1-5
    # dias (Brier -0,0069, AUC 0,789 frente a 0,730). Esta noche NO: a dia 0 no
    # hubo ECMWF del mismo alcance contra el que medirlo, y la pasada mas fresca
    # de WeatherNext (unas 7 h de retraso) casi siempre cae en dia 0. Su curva
    # es contra el FOTOMETRO, no contra el techo -- con el techo solo hay ~20
    # noches -- y la noche lo declara en `cloud_truth`.
    wn_calibrator = _weathernext_calibrator(night, now, site, root, sources)
    if wn_calibrator is not None:
        rows = [r for r in _forecast_rows(site, night.window_start, night.window_end,
                                          root, WEATHERNEXT_MODEL, **shared)
                if r[7] is not None and int(r[7]) // 24 in WEATHERNEXT_LEAD_DAYS]
        if rows:
            calibrator, cloud_model, cloud_truth = (
                wn_calibrator, WEATHERNEXT_MODEL, "fotometro")
    if not rows:
        rows = _forecast_rows(site, night.window_start, night.window_end, root, wanted,
                              **shared)
    plan_b = not wanted or not rows
    mismatch = None
    if wanted and not rows:
        rows = _forecast_rows(site, night.window_start, night.window_end, root, **shared)
        if rows:
            mismatch = wanted
    times = [r[0] for r in rows]
    moon = {p.t_utc: p for p in moon_positions(times, site)} if times else {}

    # LA CORRECCION DE VIENTO, APLICADA. Se medía desde el 29-08-2026 y se
    # publicaba como aviso al pie del panel, pero la puerta seguia comiendose la
    # racha CRUDA: el modelo prevé el 55 % del viento medio real en este sitio
    # -- terreno de montania contra una celda de 25 km -- asi que una puerta de
    # seguridad estaba decidiendo con un numero corto y el aviso solo servia
    # para que la culpa fuera del lector.
    #
    # Aplicar al racheado el factor medido sobre el viento MEDIO es un supuesto,
    # y se declara: no hay verdad terreno de racha en ninguna fuente (la pagina
    # del sitio publica media, no racha). Lo que lo sostiene es que las dos
    # salen de la MISMA celda y el mismo esquema de capa limite, asi que el
    # defecto de representatividad del terreno las afecta igual. Y falla del
    # lado seguro: sube la racha, o sea cierra antes.
    #
    # No se aplica hasta que hay pares suficientes (`wind_correction` decide), y
    # mientras tanto el factor es 1,0 y el aviso sigue en pie.
    correccion = sources.wind if sources else wind_correction(root)
    factor = float(correccion.get("factor", 1.0) or 1.0)

    hours: list[HourForecast] = []
    for (valid, cloud, wind, gust, precipitation, probability, cape, lead,
         precipitation_model, row_model) in rows:
        hours_ahead = max(0.0, (valid - now).total_seconds() / 3600)
        verdict = evaluate(
            t_utc=valid, hours_ahead=hours_ahead,
            gust=(gust * factor if gust is not None else None),
            precipitation=precipitation, precipitation_probability=probability,
            cape=cape, precipitation_model=precipitation_model,
        )
        # WeatherNext's curve was fitted on the run's own lead, not on the
        # distance from now: that is the covariate it has to be fed.
        curve_lead = (lead if cloud_model == WEATHERNEXT_MODEL and lead is not None
                      else hours_ahead)
        clear = (calibrator.probability(cloud, curve_lead) if calibrator else None)
        hours.append(HourForecast(
            t_utc=valid,
            cloud_total=cloud,
            clear_probability=clear,
            usable_probability=probability_usable(clear if clear is not None else 0.0,
                                                  verdict),
            moon_altitude=moon[valid].altitude if valid in moon else 0.0,
            safety=verdict,
            calibrated=calibrator is not None,
            cloud_model=row_model,
        ))
    # El que de verdad dio la nube, no el que se queria. Sin plan B son el mismo.
    real_model = "+".join(sorted({r[9] for r in rows})) or cloud_model

    if calibrator is None:
        note = "SIN CALIBRAR: probabilidad no disponible"
    elif getattr(calibrator, "truth", "fotometro") == "techo":
        # La verdad terreno es el TECHO REAL, y el BSS es mensual: la curva se
        # puntua por lo que el observatorio abrio cada mes, no por el fotometro.
        note = (f"probabilidad calibrada contra el techo real: {calibrator.months} "
                f"meses y {calibrator.nights} noches (BSS mensual sobre climatología: "
                f"{(1 - calibrator.brier / calibrator.brier_climatology) * 100:+.1f} %)")
    else:
        note = (f"probabilidad calibrada con {calibrator.trained_on} pares "
                f"(BSS sobre climatología: "
                f"{(1 - calibrator.brier / calibrator.brier_climatology) * 100:+.1f} %)")
    if cloud_model == WEATHERNEXT_MODEL:
        note += ("\n  nubes de WeatherNext 3 (Google DeepMind), calibradas contra el "
                 "fotómetro (cielo despejado), no contra el techo")
    if mismatch:
        # Se dice, no se esconde: una probabilidad calibrada sobre otro modelo
        # sigue siendo mejor que ninguna, pero deja de ser lo que promete.
        note += ("\n  AVISO: se calibró con " + mismatch + " y esta noche no hay "
                 "nubes de ese modelo, así que la curva se está aplicando a "
                 "otro (" + real_model + "). La probabilidad vale menos de lo que "
                 "dice el BSS.")
    if warning:
        note += "\n  AVISO: " + warning + ". Sale la fórmula vigente."

    return NightReport(
        night=night.night.date(),
        site=site.name,
        hours=hours,
        moon_illumination=moon_illumination(night.dusk_astronomical or night.night),
        dark_hours=night.dark_hours,
        calibration_note=note,
        cloud_model=real_model,
        cloud_truth=cloud_truth,
        dusk_astronomical=night.dusk_astronomical,
        dawn_astronomical=night.dawn_astronomical,
        curve_model=getattr(calibrator, "trained_on_model", None) if calibrator else None,
        curve_fitted_at=getattr(calibrator, "fitted_at", None) if calibrator else None,
        formula_warning=warning,
        cloud_from_plan_b=plan_b,
    )


def _layers_report(night, now: dt.datetime, site: Site, root=None,
                   sources: Sources | None = None) -> NightReport:
    """La noche con la formula de capas. `rooflayers.Unavailable` si no se puede.

    Esta noche y las siguientes usan la MISMA magnitud, P(techo abierto): aqui no
    hay curva del fotometro ni WeatherNext.
    """
    if night.window_start is None or night.window_end is None:
        raise rooflayers.Unavailable("no hay ocaso ni orto que la acoten")
    tonight = sources.frame(now, site) if sources else night_for(now, site)
    lead_days = (night.night.date() - tonight.night.date()).days
    found = rooflayers.night_layers(night.window_start, night.window_end, lead_days, now,
                                    root, site, sources.inputs if sources else None)
    safety = _safety_rows(sources.connection if sources else connect(root), site,
                          night.window_start, night.window_end)
    warning = None
    if found.missing:
        warning = (f"a la fórmula de capas le falta {', '.join(found.missing)}: sale el ajuste "
                   f"hecho con los otros tres modelos")
    skill = found.fit.skill(lead_days)
    note = (f"probabilidad calibrada contra el techo real con la fórmula de capas (nube baja, "
            f"media y alta de {len(found.models)} modelos, lluvia y viento): "
            f"{found.fit.nights} noches"
            + (f" (Brier hora a hora sobre climatología, fuera de muestra: {skill * 100:+.1f} %)"
               if skill is not None else ""))
    if warning:
        note += "\n  AVISO: " + warning + "."
    return NightReport(
        night=night.night.date(),
        site=site.name,
        hours=layer_hours(found, safety, now, site),
        moon_illumination=moon_illumination(night.dusk_astronomical or night.night),
        dark_hours=night.dark_hours,
        calibration_note=note,
        cloud_model=found.cloud_model,
        cloud_truth=found.fit.truth,
        dusk_astronomical=night.dusk_astronomical,
        dawn_astronomical=night.dawn_astronomical,
        curve_model=found.cloud_model,
        curve_fitted_at=found.fit.fitted_at,
        formula=rooflayers.FORMULA_LAYERS,
        formula_warning=warning,
    )


def layer_hours(found, safety: dict, now: dt.datetime, site: Site = NERPIO) -> list[HourForecast]:
    """Las horas de la noche con la formula de capas y sus puertas. `safety` son las
    filas de `_safety_rows`: de ahi salen la lluvia prevista y el CAPE; la racha es la
    MISMA que entro en la formula, sin el factor de viento."""
    moon = {p.t_utc: p for p in moon_positions([h.t_utc for h in found.hours], site)}
    hours = []
    for h in found.hours:
        _wind, _gust, precipitation, probability, cape, _model, rain_model = safety.get(
            h.t_utc, (None,) * 7)
        verdict = evaluate(
            t_utc=h.t_utc, hours_ahead=max(0.0, (h.t_utc - now).total_seconds() / 3600),
            gust=h.gust, precipitation=precipitation,
            precipitation_probability=probability if probability is not None else h.rain,
            cape=cape, precipitation_model=rain_model, weather_in_probability=True)
        hours.append(HourForecast(
            t_utc=h.t_utc, cloud_total=h.cloud_total, clear_probability=h.probability,
            usable_probability=probability_usable(h.probability, verdict),
            moon_altitude=moon[h.t_utc].altitude, safety=verdict, calibrated=True,
            cloud_model=found.cloud_model, culprit=h.culprit))
    return hours


def _weathernext_calibrator(night, now: dt.datetime, site: Site, root=None,
                            sources: Sources | None = None):
    """WeatherNext's own curve for a night after tonight, or None."""
    if night.night == (sources.frame(now, site) if sources else night_for(now, site)).night:
        return None
    curve = Calibrator.load(model_path(WEATHERNEXT_MODEL, root))
    if curve is None or curve.trained_on_model != WEATHERNEXT_MODEL:
        return None
    return curve


def render(night_report: NightReport) -> str:
    """The operational answer as text. The canvas comes later; the data is here."""
    lines = [
        f"NOCHE DEL {night_report.night} — {night_report.site}",
        "=" * 64,
        f"  oscuridad astronomica: {night_report.dark_hours:.1f} h"
        f"   ·   Luna al {night_report.moon_illumination * 100:.0f} %",
        f"  horas utilizables esperadas (solo noche astronomica): "
        f"{night_report.usable_hours:.1f}",
        f"  probabilidad de condiciones para abrir: "
        f"{night_report.opening_probability:.0%}",
    ]
    window = night_report.best_window
    if window:
        lines.append(f"  mejor ventana: {window[0]:%H:%M} a {window[1]:%H:%M} UTC "
                     f"(media {window[2]:.0%})")
    else:
        lines.append("  mejor ventana: ninguna por encima del 50 %")

    lines += ["", "  hora   nubes  P(despejado)  P(utilizable)  limita   seguridad"]
    for hour in night_report.hours:
        clear = f"{hour.clear_probability:.0%}" if hour.clear_probability is not None else "  -"
        lines.append(
            f"  {hour.t_utc:%H:%M}   {hour.cloud_total:3.0f}%      {clear:>5}"
            f"         {hour.usable_probability:5.0%}      {hour.limiting:8s} "
            f"{'OK' if hour.safety.safe_to_open else 'CERRADO'}"
        )

    blocked = [h for h in night_report.hours if not h.safety.safe_to_open]
    if blocked:
        lines += ["", "  motivos de cierre:"]
        for hour in blocked[:4]:
            lines.append(f"    {hour.t_utc:%H:%M}  {hour.safety.summary}")

    # Medido el 2026-08-28 sobre 33.799 pares, contra el modelo de cielo con la
    # ley de dispersion lunar del sitio. Antes de arreglarla estas dos cifras
    # eran 40 % y 75 %, y la de arriba estaba mal por la verdad, no por el
    # forecast: una noche despejada con Luna se archivaba como nublada.
    lines += ["", f"  {night_report.calibration_note}"]
    if "techo real" in night_report.calibration_note:
        window = night_report.verdict_window
        lines += ["  la probabilidad de la noche es la hora mas floja de la mejor",
                  "  ventana de dos horas seguidas"
                  + (f": {window[0]:%H:%M}-{window[1]:%H:%M} UTC" if window else "")
                  + "."]
    else:
        lines += ["  cubierto total previsto -> 42 % de horas despejadas; cielo limpio",
                  "  previsto -> 90 %, sobre una tasa base del 74 %. Sigue avisando",
                  "  mejor de las noches malas, pero ya promete las buenas."]
    lines += ["  seeing y calidad por dimension: pendientes de las rodajas 4-6."]
    return "\n".join(lines)


if __name__ == "__main__":
    print(render(report()))
