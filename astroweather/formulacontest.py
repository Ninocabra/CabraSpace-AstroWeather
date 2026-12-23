"""¿Conviene publicar OTRA formula del techo? El examen que lo dice, y no lo hace.

POR QUE (23-12-2026). `curvecontest.py` pregunta cada dia si la formula de siempre,
vuelta a ajustar, gana a la de ayer. En 53 examenes nunca entro ninguna, y no podia
descubrir nada mejor: la aspirante era siempre la misma formula. Aqui hay DOS examenes
con reglas distintas, y un registro (`CANDIDATES`) del que tiran los dos.

1. REAJUSTE (`refit_others`, trabajo `formulas_ajuste`). Cada formula contra ella misma,
   ajustada sin las ultimas 14 noches. La regla es la de siempre
   (`curvecontest.refit_duel`) y quien gana entra solo: no cambia lo que significa el
   numero que se publica. La vigente lo pasa en su trabajo de siempre, `techo_curva`.

2. CAMBIO DE FORMULA (`examine`, trabajo `formula_examen`). La publicada contra cada una
   de las otras, y SOLO con lo que la sombra dejo archivado a su hora
   (`night_scores.shadow_json`): nada se rehace despues, asi que ninguna puede lucirse con
   lo que ya paso. RECOMIENDA y no toca nada: el interruptor es
   `rooflayers.PUBLISHED_FORMULA` y lo mueve Nino. La vuelta atras es el mismo examen: con
   `capas` publicada, la aspirante es la vigente.

LA REGLA DEL CAMBIO. Cada noche da cuatro diferencias (aspirante menos publicada; negativo,
gana la aspirante): el Brier HORA A HORA medio de la noche y el del VEREDICTO de la noche,
el mismo dia y la vispera. Con las ultimas `WINDOW` noches desde que se publica la formula
actual, se recomienda cambiar cuando a la vez

    hay `MIN_NIGHTS` noches en las cuatro;
    hora a hora, el mismo dia O la vispera, la aspirante gana al menos `MARGIN` y su
        ventaja pasa de `Z` errores estandar;
    y en ninguna de las cuatro va peor por mas de `MARGIN` y de un error estandar.

Una vez recomendado, se mantiene mientras siga ganando por `MARGIN` y no estropee nada: si
no, el aviso se encenderia y se apagaria cada dia alrededor del umbral.

POR QUE DECIDE LA HORA Y NO EL VEREDICTO. Una noche es un solo acierto o fallo; hora a hora
son diez. Con lo medido del 27-10 al 21-12, el veredicto solo necesitaria mas de 400 noches
para demostrar la misma mejora; las horas, 72. Por eso no decide, pero puede vetar.

POR QUE Z = 3,25 Y NO 2. Se mira cada dia el mismo monton de noches, y quien mira 365 veces
encuentra casualidades: con Z = 2 y dos formulas iguales, recomendaria cambiar en falso uno
de cada tres anios; con 3,25, uno de cada cincuenta (uno de cada once en el peor caso). Z,
la ventana y el minimo de noches salen de
`python tools/examen_formulas.py --simular` (docs/aprendizaje_continuo.md, seccion 5).

ANADIR UNA FORMULA. Una clase con los nombres de `curvecontest.RoofCurve` y su linea en
`CANDIDATES`; los dos examenes no se tocan. Fuera de aqui, lo de cualquier formula que se
pueda publicar: su nombre en `rooflayers.FORMULAS`, su rama en `tonight.report` y un
`modelo_nubes` que empiece por `<nombre>:`. Z esta medido con UNA aspirante: con dos hay el
doble de ocasiones de equivocarse, y toca volver a simular.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from functools import cached_property
from pathlib import Path

import numpy as np

from . import curvecontest, rooflayers
from . import nighttruth as NT
from .curvecontest import ExamNight, RoofCurve
from .rooflayers import FORMULA_CURRENT, FORMULA_LAYERS
from .site import NERPIO

logger = logging.getLogger("astroweather.formulacontest")
UTC = dt.timezone.utc
CURVE = "formula_publicada"         # `curve_decisions.curve` del cambio de formula

# --- las constantes del cambio de formula -------------------------------------------------
# De donde sale cada una: docs/aprendizaje_continuo.md, seccion 5.
EXAM_LEADS = (0, 1)                 # el mismo dia y la vispera
WINDOW = 180
MIN_NIGHTS = 45
Z = 3.25
# Lo mismo que una hora fallada del todo de cada cien. Por debajo no compensa cambiar.
MARGIN = 0.01

# El margen del REAJUSTE de `capas`, con el criterio de las otras dos curvas: el p90 del
# ruido de reajuste (|dif de Brier| en las 14 noches entre dos ajustes hechos con un dia de
# diferencia). Es 0,0060, un tercio del de la vigente. Con el 0,02 de esta, la formula se
# queda con un ajuste viejo: 0,092 de Brier la noche siguiente contra 0,066.
LAYERS_REFIT_MARGIN = 0.006

# Dos dias sin examen y se avisa, como con la curva del techo.
STALE_DAYS = 2


# --- el registro ----------------------------------------------------------------------------

class Layers:
    """La formula de capas (`rooflayers.py`) como la ve el examen de reajuste."""

    name = FORMULA_LAYERS
    curve = "techo_capas"
    margin = LAYERS_REFIT_MARGIN

    def __init__(self, root: Path | None = None):
        self.root = Path(root or rooflayers.DATA_ROOT)
        self.path = rooflayers.path_for(self.root)

    @cached_property
    def pairs(self) -> rooflayers.Pairs:
        return rooflayers.training_pairs(self.root)

    def load(self):
        return rooflayers.LayersFit.load(self.path)

    def exam_nights(self, now: dt.datetime, k: int) -> list[ExamNight]:
        """Las ultimas `k` noches con verdad de techo y con sus variables completas."""
        from .nightscore import latest_scores
        # Un ajuste de ceros da 0,5 siempre que la noche tenga datos: solo sirve para eso.
        probe = rooflayers.LayersFit({key: [0.0] * 6 for key in rooflayers.SUBSETS},
                                     "", "", "", 0, 0)
        out = []
        for night, row in sorted(latest_scores(self.root).items(), reverse=True):
            if (night < now.date() and row.get("roof_opened") is not None
                    and rooflayers.night_probability(probe, self.pairs, night, 0) is not None):
                out.append(ExamNight(night, None, bool(row["roof_opened"])))
                if len(out) == k:
                    break
        return out[::-1]

    def fit(self, first: dt.date | None):
        return rooflayers.fit(self.pairs if first is None else self.pairs.before(first))

    def probability(self, fitted, item: ExamNight) -> float | None:
        return rooflayers.night_probability(fitted, self.pairs, item.night, 0)


CANDIDATES = {c.name: c for c in (RoofCurve, Layers)}
# Como se llama cada una al hablar con Nino.
SPOKEN = {FORMULA_CURRENT: "la de la nube total", FORMULA_LAYERS: "la de capas"}


def refit_others(root: Path | None = None, *, now: dt.datetime | None = None,
                 write: bool = True) -> dict[str, dict]:
    """El reajuste de todas menos la vigente, que tiene su trabajo. Una que falla no quita
    el examen a las demas, pero el trabajo sale fallido: que se vea."""
    out, failed = {}, []
    for name, candidate in CANDIDATES.items():
        if name == FORMULA_CURRENT:
            continue
        try:
            out[name] = curvecontest.refit_duel(candidate(root), now=now, write=write)
        except Exception as error:              # noqa: BLE001
            logger.exception("reajuste de %s", name)
            failed.append(f"{name} ({type(error).__name__})")
    if failed:
        raise RuntimeError("no se pudo examinar el reajuste de " + ", ".join(failed))
    return out


# --- la regla ---------------------------------------------------------------------------------

def running(d):
    """(media, error estandar, noches) de las ultimas `WINDOW` noches, en cada noche.
    `d` es (..., noches), la diferencia de cada una; NaN, que esa noche no hay dato."""
    d = np.asarray(d, float)
    known = np.isfinite(d)
    x = np.where(known, d, 0.0)

    def tail(values):
        total = np.cumsum(values, axis=-1, dtype=float)
        out = total.copy()
        out[..., WINDOW:] -= total[..., :-WINDOW]
        return out

    n = tail(known)
    with np.errstate(divide="ignore", invalid="ignore"):
        mean = tail(x) / n
        variance = np.maximum(tail(x * x) / n - mean ** 2, 0.0) * n / (n - 1)
        return mean, np.sqrt(variance / n), n


def verdicts(hourly: dict, nightly: dict):
    """La regla del modulo en cada noche: (gana, aguanta). `hourly` y `nightly` son
    {antelacion: diferencias}, aspirante menos publicada. `gana` enciende la
    recomendacion y `aguanta` la mantiene encendida. Es la misma cuenta para el examen
    de hoy y para miles de anios simulados."""
    hours = [running(hourly[lead]) for lead in EXAM_LEADS]
    everything = hours + [running(nightly[lead]) for lead in EXAM_LEADS]
    with np.errstate(invalid="ignore"):
        enough = np.all([n >= MIN_NIGHTS for _, _, n in everything], axis=0)
        ahead = np.any([m <= -MARGIN for m, _, _ in hours], axis=0)
        proven = np.any([(m <= -MARGIN) & (m <= -Z * se) for m, se, _ in hours], axis=0)
        harms = np.any([(m > MARGIN) & (m > se) for m, se, _ in everything], axis=0)
    return enough & proven & ~harms, enough & ahead & ~harms


def recommended_since(wins, holds) -> int | None:
    """La noche (su indice) desde la que la recomendacion esta encendida, o None."""
    since = None
    for i, (win, hold) in enumerate(zip(wins, holds)):
        if since is None and win:
            since = i
        elif since is not None and not hold:
            since = None
    return since


# --- el examen ----------------------------------------------------------------------------------

def evidence(scores: dict, published: str, rival: str) -> list[tuple[dt.date, float, dict]]:
    """[(noche, abrio, {antelacion: nota de la sombra})] desde que se publica `published`.

    Si alguna noche se publico OTRA, la cuenta empieza de nuevo detras de ella: lo que se
    pregunta es si la de AHORA pierde, y las noches que sirvieron para elegirla ya
    votaron."""
    out = []
    for night, row in sorted(scores.items()):
        stored = json.loads(row.get("shadow_json") or "{}")
        entries = {lead: stored[str(lead)] for lead in EXAM_LEADS if str(lead) in stored}
        # Sin `publicada`, es una nota de antes de que se apuntara: salia la vigente.
        if any(e.get("publicada", FORMULA_CURRENT) != published for e in entries.values()):
            out = []
            continue
        entries = {lead: e for lead, e in entries.items() if rival in e and published in e}
        if entries and row.get("roof_opened") is not None:
            out.append((night, 1.0 if row["roof_opened"] else 0.0, entries))
    return out


def differences(cases: list, published: str, rival: str) -> tuple[dict, dict]:
    """(hora a hora, veredicto): {antelacion: aspirante menos publicada en cada noche}."""
    hourly = {lead: np.full(len(cases), np.nan) for lead in EXAM_LEADS}
    nightly = {lead: np.full(len(cases), np.nan) for lead in EXAM_LEADS}
    for i, (_, opened, entries) in enumerate(cases):
        for lead, e in entries.items():
            nightly[lead][i] = (e[rival] - opened) ** 2 - (e[published] - opened) ** 2
            if "horas" in e:
                hourly[lead][i] = e["horas"][rival] - e["horas"][published]
    return hourly, nightly


def examine(scores: dict, published: str, rival: str) -> dict:
    """¿Hay que cambiar `published` por `rival`? `scores` es `nightscore.latest_scores`.
    Solo lee y contesta."""
    from .webexport import UMBRAL_ABRIR
    cases = evidence(scores, published, rival)
    nights = [night for night, _, _ in cases]
    hourly, nightly = differences(cases, published, rival)
    since = recommended_since(*verdicts(hourly, nightly)) if cases else None

    recent = cases[-WINDOW:]
    blocks = []
    for lead in EXAM_LEADS:
        block: dict = {"dias": lead}
        judged = [(opened, e[lead]) for _, opened, e in recent if lead in e]
        timed = [e["horas"] for _, e in judged if "horas" in e]
        block["noches"], block["noches_con_horas"] = len(judged), len(timed)
        if judged:
            block["aciertos"] = {f: sum((e[f] >= UMBRAL_ABRIR) == (opened > 0.5)
                                        for opened, e in judged) for f in (published, rival)}
            block["dif_veredicto"] = _r(running(nightly[lead])[0][-1])
            # Si contesto la publicada porque la otra no tenia datos, no hay comparacion.
            block["sin_datos"] = sum(1 for _, e in judged if e.get("caida"))
        if timed:
            mean, error, _ = (float(v[-1]) for v in running(hourly[lead]))
            block["brier_hora"] = {f: _r(np.mean([h[f] for h in timed]))
                                   for f in (published, rival)}
            block["dif_hora"] = _r(mean)
            block["errores_estandar"] = _r(mean / error, 2) if error > 0 else None
            # A `Z` errores estandar: ya descuenta que se mira todos los dias.
            block["dif_hora_intervalo"] = ([_r(mean - Z * error), _r(mean + Z * error)]
                                           if np.isfinite(error) else None)
        blocks.append(block)

    ready = min(min(b["noches"], b["noches_con_horas"]) for b in blocks)
    decision = ("cambiar" if since is not None else
                "faltan_noches" if ready < MIN_NIGHTS else "seguir")
    out = {"decision": decision, "publicada": published, "aspirante": rival,
           "noches": ready, "faltan": max(0, MIN_NIGHTS - ready),
           "desde": nights[max(0, len(nights) - WINDOW)].isoformat() if nights else None,
           "hasta": nights[-1].isoformat() if nights else None,
           "recomendado_desde": nights[since].isoformat() if since is not None else None,
           "por_antelacion": blocks, "lista_noches": [n.isoformat() for n, _, _ in recent]}
    out["frase"] = sentence(out)
    return out


def _r(x, digits: int = 4) -> float | None:
    x = float(x)
    return round(x, digits) if np.isfinite(x) else None


def leading(blocks: list[dict]) -> dict | None:
    """La antelacion que se cita: donde la ventaja de la aspirante es mas SEGURA, que es
    por donde decide `verdicts`. No donde es mas grande: puede ser puro ruido."""
    def key(b):
        sure = b["errores_estandar"]
        if sure is None:                            # sin ruido, o una sola noche
            sure = np.sign(b["dif_hora"]) * np.inf if b["dif_hora"] else 0.0
        return (b["dif_hora"] > -MARGIN, sure)
    return min((b for b in blocks if "dif_hora" in b), key=key, default=None)


def _plural(n: int) -> str:
    return "1 noche" if n == 1 else f"{n} noches"


def sentence(exam: dict) -> str:
    """El examen en espanol llano, para `marcador.json`."""
    published, rival = exam["publicada"], exam["aspirante"]
    mine, other = SPOKEN.get(published, published), SPOKEN.get(rival, rival)
    same_day, eve = exam["por_antelacion"]
    if not exam["noches"]:
        return (f"Comparación de fórmulas: todavía no hay ninguna noche puntuada el mismo día y "
                f"la víspera; hacen falta {MIN_NIGHTS} para poder recomendar algo.")
    hits = (f"el mismo día {other} ha acertado {same_day['aciertos'][rival]} de "
            f"{same_day['noches']} y la publicada ({mine}), {same_day['aciertos'][published]}; "
            f"la víspera, {eve['aciertos'][rival]} y {eve['aciertos'][published]} de "
            f"{eve['noches']}")
    if exam["decision"] == "faltan_noches":
        return (f"Comparación de fórmulas: {_plural(exam['noches'])} de {MIN_NIGHTS}, "
                f"{'falta' if exam['faltan'] == 1 else 'faltan'} {exam['faltan']} para poder "
                f"recomendar algo. De momento, {hits}.")
    text = f"En {_plural(same_day['noches'])}, {hits}. "
    best = leading(exam["por_antelacion"])
    less = 100.0 * -best["dif_hora"] / best["brier_hora"][published] if best["dif_hora"] < 0 else 0.0
    when = "el mismo día" if best["dias"] == 0 else "la víspera"
    if exam["decision"] == "cambiar":
        verb = "volver a" if rival == FORMULA_CURRENT else "cambiar a"
        since = dt.date.fromisoformat(exam["recomendado_desde"])
        return (text + f"Hora a hora, {when}, {other} se equivoca un {less:.0f} % menos; desde la "
                       f"noche del {since:%d-%m-%Y} es demasiado para ser casualidad: recomiendo "
                       f"{verb} {other}. Lo decides tú.")
    if less > 0:
        return (text + f"Hora a hora, {when}, {other} se equivoca un {less:.0f} % menos, pero "
                       f"todavía no basta para fiarse: seguimos con la publicada.")
    return text + f"Hora a hora {other} no va mejor: seguimos con la publicada."


def run(root: Path | None = None, *, now: dt.datetime | None = None, scores: dict | None = None,
        write: bool = True) -> list[dict]:
    """El examen de hoy: la publicada contra cada una de las demas. Deja una fila por
    aspirante en `curve_decisions` y NO cambia nada."""
    from .nightscore import latest_scores
    root = Path(root or rooflayers.DATA_ROOT)
    now = (now or dt.datetime.now(UTC)).replace(microsecond=0)
    scores = latest_scores(root) if scores is None else scores
    published = rooflayers.published_formula()
    out = []
    for rival in CANDIDATES:
        if rival == published:
            continue
        exam = examine(scores, published, rival)
        out.append(exam)
        if write:
            curvecontest.log_decision(_record(exam, now), root)
    return out


def _record(exam: dict, now: dt.datetime) -> dict:
    """La fila de `curve_decisions`. Los Brier son los de hora a hora de la antelacion que
    se cita en la frase (`leading`); el resto, entero en `challenger_json`."""
    best = leading(exam["por_antelacion"]) or {}
    low, high = best.get("dif_hora_intervalo") or (None, None)
    brier = best.get("brier_hora", {})
    detail = {k: v for k, v in exam.items() if k not in ("frase", "lista_noches")}
    return {"site_id": NERPIO.site_id, "date": now.date(), "decided_utc": now, "curve": CURVE,
            "decision": exam["decision"], "reason": exam["frase"], "k_nights": WINDOW,
            "margin": MARGIN, "n_nights": exam["noches"],
            "nights": json.dumps(exam["lista_noches"]),
            "champion_fitted_at": exam["publicada"], "challenger_fitted_at": exam["aspirante"],
            "champion_brier": brier.get(exam["publicada"]),
            "challenger_brier": brier.get(exam["aspirante"]), "d_brier": best.get("dif_hora"),
            "d_brier_lo": low, "d_brier_hi": high,
            "challenger_json": json.dumps({**detail, "z": Z})}


# --- para la salud --------------------------------------------------------------------------------

def health_block(decisions: list[dict], now: dt.datetime) -> dict:
    """Lo ultimo que dijo el examen, para `salud.formulas.examen`. `decisions` es
    `curvecontest.decisions(root)`, en orden.

    `aviso` cuando recomienda cambiar (la publicada pierde contra otra, y da igual en que
    sentido) o cuando el examen lleva dias sin hacerse."""
    published = rooflayers.published_formula()
    last: dict = {}
    for d in decisions:
        if d["curve"] != CURVE:
            continue
        if d["champion_fitted_at"] == published:
            last[d["challenger_fitted_at"]] = d
        else:                       # se publico otra: lo que se dijo antes ya se cumplio
            last = {}
    if not last:
        return {"nivel": "aviso", "publicada": published,
                "motivo": "Todavía no hay ningún examen de la fórmula publicada."}
    # Si hay varias aspirantes, delante la que se recomienda; si no, la que mejor va.
    first = min(last.values(), key=lambda d: (d["decision"] != "cambiar",
                                              np.inf if d["d_brier"] is None else d["d_brier"]))
    detail = json.loads(first["challenger_json"])
    when = NT.aware(first["decided_utc"])
    refits = {}
    for name, candidate in CANDIDATES.items():
        mine = [d for d in decisions if d["curve"] == candidate.curve]
        if name != FORMULA_CURRENT:         # la de la vigente esta en `curva_techo`
            refits[name] = ({"fecha": mine[-1]["date"].isoformat(), "decision": mine[-1]["decision"],
                             "razon": mine[-1]["reason"]} if mine else None)
    old = [f"el último examen de fórmulas es del {when:%d-%m-%Y}"] if (
        now - when > dt.timedelta(days=STALE_DAYS)) else []
    old += [f"el ajuste de {SPOKEN.get(name, name)} no se "
            + (f"examina desde el {dt.date.fromisoformat(r['fecha']):%d-%m-%Y}" if r
               else "ha examinado nunca")
            for name, r in refits.items()
            if r is None or (now.date() - dt.date.fromisoformat(r["fecha"])).days > STALE_DAYS]
    return {"nivel": "aviso" if old or first["decision"] == "cambiar" else "ok",
            "motivo": first["reason"] + (" OJO: " + "; ".join(old) + "." if old else ""),
            "fecha": when.date().isoformat(), **detail, "reajustes": refits}


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="El examen de las formulas del techo. "
                                                 "Recomienda; no cambia la que se publica")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--en-seco", action="store_true", help="lo dice y no lo registra")
    parser.add_argument("--reajustes", action="store_true",
                        help="examina tambien los parametros de las demas formulas")
    args = parser.parse_args(argv)
    NT.astropy_offline()
    if args.reajustes:
        for name, record in refit_others(args.root, write=not args.en_seco).items():
            print(name, "->", curvecontest.summary(record))
    for exam in run(args.root, write=not args.en_seco):
        print(exam["decision"], "->", exam["frase"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
