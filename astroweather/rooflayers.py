"""P(techo abierto) con la nube POR CAPAS, la lluvia y el viento: la formula `capas`.

LA FORMULA VIGENTE (`roofcalibration.py`) usa un solo numero: la nube TOTAL de un
modelo. Pero el observatorio no cierra igual por un velo de cirros que por un
estrato bajo, y el total los suma. Esta usa cinco variables, fijadas ANTES de
medirla aqui y sin buscar otras:

    nube baja, media y alta    media de cuatro modelos (`MODELS`), 0-1
    probabilidad de lluvia     de `ecmwf_ifs`, 0-1
    racha a 10 m               de `ecmwf_ifs`, en m/s dividida por 10, SIN corregir

y una logistica (`skill.fit_logistic`) contra el TECHO REAL, solo con horas de
noche astronomica: la misma verdad y las mismas horas que `roofcalibration`.

EL VIENTO VA DENTRO, asi que no puede volver a descontar fuera: ver
`gates.evaluate(weather_in_probability=True)`. Y va CRUDO: el factor de
`verification.wind_correction` (x1,8 en diciembre de 2026) sale del viento MEDIO
de todas las horas, casi todas de calma, y en las de racha fuerte el modelo ya
no se queda corto (docs/formula_capas_2026-12.md, seccion 3).

UN SOLO AJUSTE PARA TODAS LAS ANTELACIONES, de 0 a 4 dias (`LEAD_DAYS`), sin la
antelacion dentro. Se midio: uno por antelacion puntua peor a dia 0 (y no mejora a
ninguna), y anadirla como variable no cambia el Brier (seccion 2 del mismo
documento). Las cinco previsiones de una misma noche son cinco errores distintos
frente al mismo techo: ensenan a la pendiente cuanto fiarse, pero NO son cinco
noches, y todo lo que aqui se cuenta o se remuestrea va por noches.

QUE PASA SI FALTAN DATOS. Nunca un numero peor en silencio:

* Una fila de un modelo solo vale si se recogio menos de `MAX_AGE_HOURS` antes
  de usarla. Una recogida con pinta de rota (`_BAD_SQL`: una capa entera a cero,
  o todas por debajo del 10 %, mientras los demas modelos ven nubes) se descarta y
  se coge la anterior, si aun es fresca.
* Si falta UN modelo, se usa el ajuste hecho con esos tres (se guardan las cinco
  combinaciones) y se dice. A 4 dias falta siempre Meteo-France, que no llega.
  Medido: perder uno cuesta como mucho 0,015 de Brier hora a hora, y con
  cualquiera de los cuatro fuera sigue siendo mejor que lo publicado.
* Si faltan dos, o la racha, o la lluvia, o el fichero de ajuste, o la noche esta
  mas lejos: `Unavailable`, con el motivo escrito. Quien publica cae ENTERO a la
  formula vigente y lo dice (`tonight.report`); una noche nunca mezcla las dos.

EL INTERRUPTOR ES `PUBLISHED_FORMULA`, aqui y en ningun otro sitio. Sea cual sea,
`formulashadow.py` calcula y archiva las dos en cada pasada.

--- PARA EL EXAMEN AUTOMATICO (mejora 7) -----------------------------------------

Lo que hace falta para examinar y reajustar esta formula, igual que
`curvecontest.roof_duel` hace con la curva vigente:

    pairs      = training_pairs(root)                 # hora x antelacion, con su techo
    challenger = fit(pairs.before(first_exam_night))  # solo noches ANTERIORES
    champion   = LayersFit.load(path_for(root))       # None si no hay o esta roto
    night_probability(fit, pairs, night, lead_days)   # P(abrir) de una noche ya pasada
    challenger.save(path_for(root))                   # solo si gana

* `fit` lanza `ValueError` si no hay noches bastantes o si sale sin sentido fisico
  (mas nube, lluvia o viento, mas techo abierto). La aspirante no entra.
* `night_probability` da la regla de produccion (la hora mas floja de la mejor
  ventana de dos horas oscuras) SIN la puerta de lluvia, que no se puede rehacer
  con los pares; para compararla con lo que se publico, el almacen
  `formula_shadow` guarda las dos formulas con sus puertas.
* `refit(root)` = todo lo anterior sin examen: ajusta con todas las noches. No
  guarda nada; guardar lo decide quien llama.
* OJO si algun dia se publica `capas`: `roof_duel` rehace la curva vigente con la
  nube y las puertas de `night_publications`, y esas pasarian a ser las de esta
  formula. Las de la vigente estan en `formula_shadow` (`formula='vigente'`).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
from dataclasses import asdict, dataclass, field
from itertools import combinations
from pathlib import Path

import numpy as np

from .asof import AVAILABLE_AT_SQL, issue_cutoff, night_of
from .queries import DATA_ROOT, connect
from .site import NERPIO, Site
from .skill import brier, fit_logistic, sigmoid

logger = logging.getLogger("astroweather.rooflayers")
UTC = dt.timezone.utc

FORMULA_CURRENT = "vigente"
FORMULA_LAYERS = "capas"
FORMULAS = (FORMULA_CURRENT, FORMULA_LAYERS)

# EL INTERRUPTOR: que formula se publica. Un solo sitio. Para encender la nueva,
# FORMULA_LAYERS; para volver atras, FORMULA_CURRENT. No hace falta tocar nada mas.
PUBLISHED_FORMULA = FORMULA_CURRENT

SURFACE_MODEL = "ecmwf_ifs"
MODELS = ("ecmwf_ifs", "gfs_seamless", "icon_seamless", "meteofrance_seamless")
# Con menos, la media deja de ser la de la formula: se cae a la vigente.
MIN_MODELS = 3
VARIABLES = ("nube_baja", "nube_media", "nube_alta", "prob_lluvia", "racha_10ms")
# Quien "limita" la hora, por variable: las tres capas son una sola causa.
CAUSES = (("nubes", (0, 1, 2)), ("lluvia", (3,)), ("viento", (4,)))
GUST_SCALE = 10.0
LEAD_DAYS = (0, 1, 2, 3, 4)
# Una recogida vale un dia. El colector recoge cada 6 h (mediana medida 6,5 h; p99,
# 18 h): mas de 24 h son tres recogidas seguidas perdidas, y eso ya no es la
# prevision de esta noche.
MAX_AGE_HOURS = 24
# El mismo ridge que los ajustes prequenciales de `hindcast.py`: solo estabiliza.
RIDGE = 1.0
FILENAME = "roof_layers.json"
VERSION = 1


def published_formula() -> str:
    if PUBLISHED_FORMULA not in FORMULAS:
        raise ValueError(f"PUBLISHED_FORMULA desconocida: {PUBLISHED_FORMULA!r}")
    return PUBLISHED_FORMULA


class Unavailable(Exception):
    """La formula de capas no se puede usar esta noche. El texto se publica."""


def path_for(root: Path | None = None) -> Path:
    return Path(root or DATA_ROOT) / FILENAME


def subset_key(models) -> str:
    return "+".join(sorted(models))


SUBSETS = tuple(subset_key(c) for n in range(len(MODELS), MIN_MODELS - 1, -1)
                for c in combinations(MODELS, n))


# --- lo que se sabia en cada instante ----------------------------------------------

@dataclass(frozen=True)
class HourInputs:
    """Las previsiones de una hora tal como estaban en un instante."""

    clouds: dict = field(default_factory=dict)   # modelo -> (baja, media, alta, total) en %
    rain: float | None = None                    # probabilidad de lluvia, %
    gust: float | None = None                    # racha, m/s, sin corregir

    def features(self, models) -> np.ndarray | None:
        """Las cinco variables con ESOS modelos, o None si falta algo."""
        if self.rain is None or self.gust is None or any(m not in self.clouds for m in models):
            return None
        layers = np.mean([self.clouds[m][:3] for m in models], axis=0) / 100.0
        return np.array([*layers, self.rain / 100.0, self.gust / GUST_SCALE], float)

    def cloud_total(self, models) -> float:
        """La nube que se ensena: la media del total de esos modelos. Es para la
        vista, la formula no la usa. Sin total, la mayor de las tres capas."""
        totals = [self.clouds[m][3] for m in models if self.clouds[m][3] is not None]
        if totals:
            return float(round(float(np.mean(totals))))
        return float(round(max(np.mean([self.clouds[m][:3] for m in models], axis=0))))


# Una recogida rota se reconoce por los demas modelos de esa MISMA recogida, sobre
# sus primeros tres dias y medio (lo que alcanza Meteo-France). Medido en las 406
# del 27-08 al 23-12-2026, sanas: la regla del todo (cambio de escala: 0-1, octavos)
# salta en 2 de 1.581; la de una capa a cero, entre 0 y 12 por modelo y capa (casi
# todas de nube baja de GFS). Descartar una buena cuesta poco: hay otra 6 h antes.
_BAD_SQL = """
    SELECT a.model, a.seen FROM peaks a JOIN peaks b ON a.seen = b.seen AND a.model <> b.model
    GROUP BY a.model, a.seen, a.low, a.mid, a.high
    HAVING count(*) >= 2 AND (
        (a.low = 0 AND median(b.low) >= 50) OR (a.mid = 0 AND median(b.mid) >= 50)
        OR (a.high = 0 AND median(b.high) >= 50)
        OR (greatest(a.low, a.mid, a.high) <= 10
            AND median(greatest(b.low, b.mid, b.high)) >= 50))
"""


def _files(root: Path, first: dt.datetime, last: dt.datetime, site: Site) -> list[str]:
    """Los Parquet de los meses en que se recogio: la particion de `forecasts` es la
    del primer `valid_utc` de cada recogida, o sea las 00Z del dia en que se hizo."""
    out, year, month = [], first.year, first.month
    while (year, month) <= (last.year, last.month):
        folder = root / "forecasts" / f"site={site.site_id}" / f"year={year:04d}" / f"month={month:02d}"
        if folder.is_dir():
            out += [p.as_posix() for p in sorted(folder.glob("*.parquet"))]
        year, month = (year, month + 1) if month < 12 else (year + 1, 1)
    return out


def inputs_at(probes, root: Path | None = None, site: Site = NERPIO) -> list[HourInputs]:
    """Para cada (hora prevista, instante): lo que el archivo sabia ENTONCES de esa
    hora. Por `retrieved_at` (`asof.AVAILABLE_AT_SQL`), nunca por `run_utc`. Es la
    misma consulta para entrenar, para el retroanalisis y para publicar."""
    import duckdb
    import pyarrow as pa
    probes = [(_aware(h), _aware(w)) for h, w in probes]
    out = [HourInputs() for _ in probes]
    if not probes:
        return out
    reach = dt.timedelta(hours=MAX_AGE_HOURS + 1)
    first = min(min(h, w) for h, w in probes) - reach
    last = max(w for _, w in probes)
    files = _files(Path(root or DATA_ROOT), first - dt.timedelta(days=1), last, site)
    if not files:
        return out
    stamp = pa.timestamp("us", tz="UTC")
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    con.register("probe", pa.table({"k": pa.array(range(len(probes)), pa.int32()),
                                    "hour": pa.array([h for h, _ in probes], stamp),
                                    "cut": pa.array([w for _, w in probes], stamp)}))
    listing = "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in files) + "]"
    con.execute(f"""
        CREATE TABLE raw AS
        SELECT DISTINCT model, valid_utc, run_utc, {AVAILABLE_AT_SQL} AS seen, cloud_total AS total,
               cloud_low AS low, cloud_mid AS mid, cloud_high AS high,
               gust10m AS gust, prob_precip AS rain
        FROM read_parquet({listing}, union_by_name=true)
        WHERE model IN ({', '.join("'" + m + "'" for m in MODELS)}) AND member IS NULL
          AND {AVAILABLE_AT_SQL} BETWEEN ? AND ?
    """, [first, last])
    con.execute("""
        CREATE TABLE peaks AS
        SELECT model, seen, max(low) AS low, max(mid) AS mid, max(high) AS high FROM raw
        WHERE valid_utc BETWEEN seen - INTERVAL 12 HOUR AND seen + INTERVAL 84 HOUR
        GROUP BY 1, 2
    """)
    con.execute("CREATE TABLE bad AS " + _BAD_SQL)
    fresh = f"""FROM probe p JOIN raw r ON r.valid_utc = p.hour AND r.seen <= p.cut
                AND r.seen > least(p.cut, p.hour + INTERVAL 1 HOUR) - INTERVAL {MAX_AGE_HOURS} HOUR"""
    # Dos pasadas recogidas en el mismo segundo no han pasado nunca (0 de 241.545); si
    # pasa, la mas nueva, y no la que DuckDB elija ese dia.
    newest = "struct_pack(s := r.seen, u := r.run_utc)"
    clouds = con.execute(f"""
        SELECT p.k, r.model, arg_max([r.low, r.mid, r.high, r.total], {newest}) {fresh}
        ANTI JOIN bad ON bad.model = r.model AND bad.seen = r.seen
        WHERE isfinite(r.low) AND isfinite(r.mid) AND isfinite(r.high) GROUP BY 1, 2
    """).fetchall()
    surface = con.execute(f"""
        SELECT p.k, arg_max([r.rain, r.gust], {newest}) {fresh}
        WHERE r.model = ? AND isfinite(r.rain) AND isfinite(r.gust) GROUP BY 1
    """, [SURFACE_MODEL]).fetchall()
    con.close()
    by_probe: dict[int, dict] = {}
    for k, model, values in clouds:
        by_probe.setdefault(k, {})[model] = tuple(values)
    weather = {k: v for k, v in surface}
    return [HourInputs(by_probe.get(k, {}), *weather.get(k, (None, None)))
            for k in range(len(probes))]


def _aware(t: dt.datetime) -> dt.datetime:
    """En UTC siempre: de aqui salen tambien el mes y el anio de las particiones."""
    return t.astimezone(UTC) if t.tzinfo else t.replace(tzinfo=UTC)


# --- los pares de entrenamiento ------------------------------------------------------

@dataclass
class Pairs:
    """Una fila por hora oscura con techo y antelacion."""

    hours: list                 # datetime UTC
    nights: np.ndarray          # ordinal del dia en que empezo la noche
    lead_days: np.ndarray
    open_fraction: np.ndarray   # fraccion de lecturas con algun techo abierto
    inputs: list                # HourInputs a las 15 UTC de `lead_days` dias antes

    def __len__(self) -> int:
        return len(self.hours)

    def take(self, mask) -> "Pairs":
        index = np.flatnonzero(mask)
        return Pairs([self.hours[i] for i in index], self.nights[index], self.lead_days[index],
                     self.open_fraction[index], [self.inputs[i] for i in index])

    def before(self, night: dt.date) -> "Pairs":
        """Solo las noches anteriores a `night`: lo que se sabia al empezarla."""
        return self.take(self.nights < night.toordinal())

    def table(self, models):
        """(indices, X con intercepto, y) de las filas que tienen todos esos modelos."""
        index, rows = [], []
        for i, inputs in enumerate(self.inputs):
            x = inputs.features(models)
            if x is not None:
                index.append(i), rows.append([1.0, *x])
        index = np.array(index, int)
        return index, np.array(rows, float).reshape(len(index), len(VARIABLES) + 1), \
            self.open_fraction[index]


def training_pairs(root: Path | None = None, site: Site = NERPIO,
                   leads=LEAD_DAYS) -> Pairs:
    """Las horas de `roofcalibration.dark_roof_hours` (noche astronomica con lecturas
    del techo) con la prevision que habia a las `ISSUE_CUTOFF_HOUR_UTC`, 0-4 dias antes."""
    from .roofcalibration import dark_roof_hours
    roof = dark_roof_hours(connect(root), site)
    keys = [(h, d, o) for h, o in roof for d in leads]
    inputs = inputs_at([(h, issue_cutoff(night_of(h), d)) for h, d, _ in keys], root, site)
    return Pairs([h for h, _, _ in keys],
                 np.array([night_of(h).toordinal() for h, _, _ in keys], int),
                 np.array([d for _, d, _ in keys], int),
                 np.array([o for _, _, o in keys], float), inputs)


# --- el ajuste -----------------------------------------------------------------------

def physical(weights) -> bool:
    """Mas nube, mas lluvia o mas viento no abren el techo: las cinco pendientes son
    negativas. Con pocas noches un ajuste libre puede decir lo contrario."""
    w = np.asarray(weights, float)
    return bool(w.shape == (len(VARIABLES) + 1,) and np.all(np.isfinite(w)) and np.all(w[1:] < 0))


@dataclass
class LayersFit:
    """Los coeficientes de cada combinacion de modelos."""

    coefficients: dict          # {"a+b+c+d": [b0, b1, ..., b5]}
    fitted_at: str
    first_night: str
    last_night: str
    nights: int
    hours: int                  # horas de techo distintas (cada una, con hasta 5 antelaciones)
    # Brier hora a hora sobre noches que el ajuste NO habia visto (`prequential`) y el de
    # decir siempre la media: {"0": {"brier", "climatology", "hours", "nights", "models"}}.
    out_of_sample: dict = field(default_factory=dict)
    variables: tuple = VARIABLES
    ridge: float = RIDGE
    formula: str = FORMULA_LAYERS
    truth: str = "techo"
    version: int = VERSION

    def weights(self, models) -> np.ndarray | None:
        w = self.coefficients.get(subset_key(models))
        return None if w is None else np.asarray(w, float)

    def skill(self, lead_days: int = 0) -> float | None:
        """Mejora del Brier sobre la climatologia, fuera de muestra."""
        s = self.out_of_sample.get(str(int(lead_days)))
        return None if not s or not s["climatology"] else 1.0 - s["brier"] / s["climatology"]

    @property
    def covers_a_year(self) -> bool:
        return (dt.date.fromisoformat(self.last_night)
                - dt.date.fromisoformat(self.first_night)).days >= 365

    def save(self, path: Path | None = None) -> Path:
        path = path or path_for()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Primero al lado y luego en su sitio: un corte a medias no deja un fichero roto.
        draft = path.with_name(path.name + ".tmp")
        draft.write_text(json.dumps(asdict(self), indent=1), encoding="utf-8")
        draft.replace(path)
        return path

    @classmethod
    def load(cls, path: Path | None = None) -> "LayersFit | None":
        """El ajuste guardado, o None si no hay o no se puede usar (y al log, por que)."""
        path = path or path_for()
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            fitted = cls(**{**data, "variables": tuple(data["variables"])})
            if fitted.version != VERSION or fitted.variables != VARIABLES:
                raise ValueError(f"version {fitted.version} o variables distintas")
            if subset_key(MODELS) not in fitted.coefficients:
                raise ValueError("sin los coeficientes de los cuatro modelos")
            for key, w in fitted.coefficients.items():
                if key not in SUBSETS or not physical(w):
                    raise ValueError(f"coeficientes imposibles con {key}")
            return fitted
        except Exception as error:          # noqa: BLE001 -- roto es lo mismo que ausente
            logger.error("%s no se puede usar -- %s: %s", path.name, type(error).__name__, error)
            return None


def fit(pairs: Pairs, *, min_nights: int | None = None, score: bool = True) -> LayersFit:
    """Ajusta las cinco combinaciones de modelos. `ValueError` si no se puede.
    `score=False` se ahorra la nota fuera de muestra (un ajuste por noche)."""
    from .roofcalibration import NIGHTS_FOR_HOURLY_REFIT
    min_nights = NIGHTS_FOR_HOURLY_REFIT if min_nights is None else min_nights
    coefficients, tables = {}, {}
    for key in SUBSETS:
        tables[key] = index, X, y = pairs.table(key.split("+"))
        if len(np.unique(pairs.nights[index])) >= min_nights:
            w = fit_logistic(X, y, RIDGE)
            if physical(w):
                coefficients[key] = [float(v) for v in w]
    full = subset_key(MODELS)
    index = tables[full][0]
    nights = np.unique(pairs.nights[index])
    if full not in coefficients:
        raise ValueError(f"la formula de capas no se puede ajustar con los cuatro modelos: "
                         f"{len(nights)} noches (hacen falta {min_nights}) o pendientes sin "
                         f"sentido fisico")
    return LayersFit(
        coefficients=coefficients,
        fitted_at=dt.datetime.now(UTC).isoformat(timespec="seconds"),
        first_night=dt.date.fromordinal(int(nights[0])).isoformat(),
        last_night=dt.date.fromordinal(int(nights[-1])).isoformat(),
        nights=len(nights), hours=len({pairs.hours[i] for i in index}),
        out_of_sample=_out_of_sample(pairs, tables, min_nights) if score else {})


def prequential(pairs: Pairs, models, min_nights: int, table=None):
    """Cada fila con un ajuste hecho SOLO con lo que ya se sabia al emitirla: las noches
    anteriores a `noche - antelacion`. Devuelve (indices, p, climatologia), donde la
    climatologia es la fraccion abierta media de esas mismas noches."""
    index, X, y = table or pairs.table(models)
    nights, leads = pairs.nights[index], pairs.lead_days[index]
    issued = nights - leads
    p, base = np.full(len(index), np.nan), np.full(len(index), np.nan)
    for day in np.unique(issued):
        past, now = nights < day, issued == day
        if len(np.unique(nights[past])) < min_nights:
            continue
        w = fit_logistic(X[past], y[past], RIDGE)
        if physical(w):
            p[now] = sigmoid(X[now] @ w)
            # Una vez cada hora de techo, no una por antelacion.
            base[now] = y[past & (leads == leads[past].min())].mean()
    ok = np.isfinite(p)
    return index[ok], p[ok], base[ok]


def _out_of_sample(pairs: Pairs, tables: dict, min_nights: int) -> dict:
    """La nota de cada antelacion, con los cuatro modelos o, donde no los hay (a 4 dias
    Meteo-France no llega), con la combinacion de tres que mas horas tiene."""
    out: dict = {}
    for key in sorted(tables, key=lambda k: (-k.count("+"), -len(tables[k][0]))):
        index, p, base = prequential(pairs, key.split("+"), min_nights, tables[key])
        for lead in sorted(set(pairs.lead_days[index].tolist())):
            if str(lead) in out:
                continue
            mine = pairs.lead_days[index] == lead
            y = pairs.open_fraction[index[mine]]
            out[str(lead)] = {
                "brier": round(brier(p[mine], y), 4), "climatology": round(brier(base[mine], y), 4),
                "hours": int(mine.sum()), "nights": len(np.unique(pairs.nights[index[mine]])),
                "models": key}
        if len(out) == len(LEAD_DAYS):
            break
    return dict(sorted(out.items()))


def refit(root: Path | None = None, site: Site = NERPIO) -> LayersFit:
    """Ajusta con todas las noches del archivo. No guarda: eso lo decide quien llama."""
    return fit(training_pairs(root, site))


def ensure(root: Path | None = None) -> LayersFit | None:
    """El ajuste guardado; si no hay ninguno utilizable, lo crea. Solo lo llama la
    sombra, que corre DESPUES de publicar: el arranque en frio no retrasa a nadie."""
    path = path_for(root)
    fitted = LayersFit.load(path)
    if fitted is None:
        existed = path.exists()
        fitted = refit(root)
        fitted.save(path)
        # Rehacer el que habia no es lo mismo que estrenar: los coeficientes cambian.
        logger.log(logging.WARNING if existed else logging.INFO,
                   "formula de capas %s: %s", "REHECHA, el ajuste guardado no se podia usar"
                   if existed else "ajustada por primera vez", summary(fitted))
    return fitted


# --- predecir ------------------------------------------------------------------------

@dataclass(frozen=True)
class LayerHour:
    t_utc: dt.datetime
    probability: float
    culprit: str                # 'nubes' | 'lluvia' | 'viento': lo que mas resta
    cloud_total: float
    rain: float
    gust: float
    features: tuple


@dataclass(frozen=True)
class LayerNight:
    hours: list
    models: tuple
    lead_days: int
    fit: LayersFit

    @property
    def missing(self) -> tuple:
        return tuple(m for m in MODELS if m not in self.models)

    @property
    def cloud_model(self) -> str:
        """Lo que se publica como `modelo_nubes`."""
        return f"{FORMULA_LAYERS}:{subset_key(self.models)}"


def culprit(weights, features) -> str:
    """La causa que mas resta a esta hora: nube (las tres capas), lluvia o viento."""
    pull = {name: float(sum(weights[1 + i] * features[i] for i in which))
            for name, which in CAUSES}
    return min(pull, key=pull.get)


def predict_night(hours, inputs, lead_days: int, fitted: LayersFit | None) -> LayerNight:
    """La noche entera con UNA combinacion de modelos: los que tienen todas las horas."""
    if fitted is None:
        raise Unavailable("no hay fichero de ajuste utilizable")
    if lead_days not in LEAD_DAYS:
        raise Unavailable(f"solo está ajustada hasta {LEAD_DAYS[-1]} días de antelación "
                          f"y esta noche está a {lead_days}")
    if not hours:
        raise Unavailable("la noche no tiene horas")
    if any(x.rain is None or x.gust is None for x in inputs):
        raise Unavailable(f"falta la racha o la lluvia de {SURFACE_MODEL} en alguna hora "
                          f"(o tiene más de {MAX_AGE_HOURS} h)")
    models = tuple(m for m in MODELS if all(m in x.clouds for x in inputs))
    if len(models) < MIN_MODELS:
        gone = ", ".join(m for m in MODELS if m not in models)
        raise Unavailable(f"faltan capas de nube de {gone} (o tienen más de {MAX_AGE_HOURS} h, "
                          f"o no cuadran con los demás modelos)")
    weights = fitted.weights(models)
    if weights is None:
        raise Unavailable(f"no hay ajuste con {subset_key(models)}")
    out = []
    for t, x in zip(hours, inputs):
        values = x.features(models)
        out.append(LayerHour(t, float(sigmoid(weights[0] + weights[1:] @ values)),
                             culprit(weights, values), x.cloud_total(models), float(x.rain),
                             float(x.gust), tuple(round(float(v), 4) for v in values)))
    return LayerNight(out, models, lead_days, fitted)


def slots(start: dt.datetime, end: dt.datetime) -> list[dt.datetime]:
    """Las horas en punto de [start, end]: la rejilla de la noche de `tonight`."""
    t = start.replace(minute=0, second=0, microsecond=0)
    t = t if t >= start else t + dt.timedelta(hours=1)
    out = []
    while t <= end:
        out.append(t)
        t += dt.timedelta(hours=1)
    return out


def night_layers(start: dt.datetime, end: dt.datetime, lead_days: int, now: dt.datetime,
                 root: Path | None = None, site: Site = NERPIO,
                 inputs: dict | None = None) -> LayerNight:
    """Lo que dice la formula de una noche con lo que hay archivado `now`. `inputs`:
    las `HourInputs` por hora si ya se han leido (`tonight.Sources`)."""
    fitted = LayersFit.load(path_for(root))
    if fitted is None:
        raise Unavailable("no hay fichero de ajuste utilizable")
    hours = slots(start, end)
    found = ([inputs[h] for h in hours] if inputs is not None
             else inputs_at([(h, now) for h in hours], root, site))
    return predict_night(hours, found, lead_days, fitted)


def night_probability(fitted: LayersFit, pairs: Pairs, night: dt.date, lead_days: int,
                      site: Site = NERPIO) -> float | None:
    """P(abrir) de una noche de `pairs`: la hora mas floja de la mejor ventana de dos
    horas SEGUIDAS, sin puertas. None si a la noche le faltan datos o no tiene dos horas
    seguidas con lectura del techo."""
    index = np.flatnonzero((pairs.nights == night.toordinal()) & (pairs.lead_days == lead_days))
    index = sorted(index, key=lambda i: pairs.hours[i])
    if not index:
        return None
    try:
        found = predict_night([pairs.hours[i] for i in index], [pairs.inputs[i] for i in index],
                              lead_days, fitted)
    except Unavailable:
        return None
    pairs_of_hours = [min(a.probability, b.probability)
                      for a, b in zip(found.hours, found.hours[1:])
                      if b.t_utc - a.t_utc == dt.timedelta(hours=1)]
    return max(pairs_of_hours, default=None)


def summary(fitted: LayersFit) -> str:
    w = fitted.weights(MODELS)
    text = (f"{fitted.nights} noches ({fitted.first_night} a {fitted.last_night}), "
            f"{fitted.hours} h; "
            + ", ".join(f"{n} {v:+.2f}" for n, v in zip(("base",) + VARIABLES, w)))
    for lead, s in fitted.out_of_sample.items():
        text += (f"; {lead} d: Brier {s['brier']:.3f} contra {s['climatology']:.3f} de la media "
                 f"({s['nights']} noches)")
    return text


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Ajusta la formula de capas y la guarda")
    parser.add_argument("--root", type=Path, default=None,
                        help="raiz del archivo (por defecto DATA_ROOT); el JSON se escribe en ella")
    parser.add_argument("--dry-run", action="store_true", help="ajusta y no guarda")
    args = parser.parse_args(argv)
    fitted = refit(args.root)
    print(summary(fitted))
    if not args.dry_run:
        print(f"guardado en {fitted.save(path_for(args.root))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
