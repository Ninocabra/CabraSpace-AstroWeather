"""De donde salen los umbrales del cambio de formula, y que habria dicho el examen.

    python tools/examen_formulas.py --root <raiz del archivo> --repaso
    python tools/examen_formulas.py --root <raiz del archivo> --simular
    python tools/examen_formulas.py --root <raiz del archivo> --margen
    python tools/examen_formulas.py --root <raiz del archivo> --decisiones --data-repo <clon de datos>

`--repaso`      la sombra RECONSTRUIDA (`formula_capas.Hindcast`: ajustada solo con noches
                anteriores y con las previsiones que habia a las 15 UTC, por `retrieved_at`)
                pasa por el codigo de produccion dia a dia. Ninguna de estas noches cuenta en
                el examen de verdad, que solo mira lo archivado en `formula_shadow`.
`--simular`     anios inventados remuestreando esas noches (enteras, en rachas de 4 de media):
                cuantas veces se recomendaria cambiar si las dos formulas fueran iguales, y
                cuantas noches se tarda en ver una mejora como la medida.
`--margen`      el margen del reajuste de `capas`: cuanto cambia el examen entre dos ajustes hechos
                con un dia de diferencia, y que habria predicho cada margen la noche siguiente.
`--decisiones`  repite los reajustes de la curva del techo ya registrados en `curve_decisions`
                con las notas que habia entonces, y los compara con lo que quedo escrito.

Solo lee. De aqui salen las cifras de docs/aprendizaje_continuo.md, seccion 5.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from contextlib import contextmanager
from functools import cache
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]

from astroweather import formulacontest as FC  # noqa: E402
from astroweather import formulashadow, nightscore  # noqa: E402
from astroweather import nighttruth as NT  # noqa: E402
from astroweather.rooflayers import FORMULA_CURRENT, FORMULA_LAYERS  # noqa: E402

UTC = dt.timezone.utc
YEAR = 365


@contextmanager
def constants(**values):
    """Las constantes del examen, cambiadas un momento."""
    before = {k: getattr(FC, k) for k in values}
    try:
        for k, v in values.items():
            setattr(FC, k, v)
        yield
    finally:
        for k, v in before.items():
            setattr(FC, k, v)


# --- la sombra reconstruida ---------------------------------------------------------------

def shadow_rows(H, reports: dict) -> list[dict]:
    """Lo reconstruido con la forma de `formula_shadow`: `vigente` es lo que se PUBLICO a
    las 16 UTC, y `capas` lo que habria dicho la de capas esa tarde."""
    out = []
    for (night, lead), report in reports.items():
        shown = H.published(night, lead)
        said = H.scores.get(night, {}).get("d0_p_open" if lead == 0 else "dm1_p_open")
        if report is None or not shown or said is None:
            continue
        day = night - dt.timedelta(days=lead)
        common = {"date": night, "lead_days": lead,
                  "computed_utc": dt.datetime(day.year, day.month, day.day, 15, 59, tzinfo=UTC)}
        hours = {FORMULA_CURRENT: [(t, h[1]) for t, h in shown.items()],
                 FORMULA_LAYERS: [(h.t_utc, h.usable_probability) for h in report.hours]}
        p_open = {FORMULA_CURRENT: said, FORMULA_LAYERS: report.opening_probability}
        out += [{**common, "formula": f, "formula_used": f, "published": f == FORMULA_CURRENT,
                 "p_open": p_open[f],
                 "hours_json": json.dumps([{"t": t.isoformat(), "pu": pu} for t, pu in hours[f]])}
                for f in hours]
    return out


def rebuilt_scores(root: Path, first: dt.date, last: dt.date) -> dict:
    from formula_capas import Hindcast
    H = Hindcast(root, first, last)
    fits = H.fits(H.pairs)
    rows = shadow_rows(H, {(n, lead): H.night(fits, n, lead)
                           for n in H.nights for lead in FC.EXAM_LEADS})
    out = {}
    for n in H.nights:
        if n in H.scores:
            frame = H.frames[n]
            roof = {h: f for h, f in H.roof.items() if frame.window_start <= h <= frame.window_end}
            out[n] = {"roof_opened": H.scores[n]["roof_opened"],
                      "shadow_json": formulashadow.issued(rows, n, roof)}
    return out


def replay(scores: dict, published: str = FORMULA_CURRENT, rival: str = FORMULA_LAYERS):
    print(f"\nREPASO CON SOMBRA RECONSTRUIDA: se publica `{published}`, aspira `{rival}`.")
    print("dia (examen)  noches  hora a hora el mismo dia  hora a hora la vispera  decision")
    nights = sorted(scores)
    for i, night in enumerate(nights):
        exam = FC.examine({n: scores[n] for n in nights[:i + 1]}, published, rival)
        cells = []
        for b in exam["por_antelacion"]:
            low, high = b.get("dif_hora_intervalo") or (None, None)
            cells.append(f"{b['dif_hora']:+.3f} [{low:+.3f}, {high:+.3f}]" if low is not None
                         else "-")
        print(f"{night + dt.timedelta(days=1)}  {exam['noches']:6d}  {cells[0]:24s}  "
              f"{cells[1]:24s}  {exam['decision']}")
    print(exam["frase"])
    print(json.dumps(exam["por_antelacion"], ensure_ascii=False))


# --- la simulacion --------------------------------------------------------------------------

def measured(scores: dict) -> np.ndarray:
    """(4, noches): hora a hora y veredicto, el mismo dia y la vispera; solo las noches con
    las cuatro diferencias."""
    cases = FC.evidence(scores, FORMULA_CURRENT, FORMULA_LAYERS)
    hourly, nightly = FC.differences(cases, FORMULA_CURRENT, FORMULA_LAYERS)
    d = np.array([hourly[0], hourly[1], nightly[0], nightly[1]])
    return d[:, np.isfinite(d).all(axis=0)]


def draws(rng, k: int, years: int, nights: int, block: float) -> np.ndarray:
    """Indices de noches por remuestreo en rachas de longitud media `block`."""
    index = np.empty((years, nights), int)
    fresh, jump = rng.integers(0, k, (years, nights)), rng.random((years, nights)) < 1.0 / block
    index[:, 0] = fresh[:, 0]
    for j in range(1, nights):
        index[:, j] = np.where(jump[:, j], fresh[:, j], (index[:, j - 1] + 1) % k)
    return index


def first_win(x: np.ndarray) -> np.ndarray:
    """La noche (contando desde 1) en que se recomienda por primera vez; inf, nunca."""
    wins, _ = FC.verdicts({0: x[0], 1: x[1]}, {0: x[2], 1: x[3]})
    return np.where(wins.any(axis=-1), wins.argmax(axis=-1) + 1.0, np.inf)


def nights_text(when: np.ndarray) -> str:
    def number(q):
        value = np.percentile(when, q, method="lower")
        return f"{value:.0f}" if np.isfinite(value) else f"mas de {LONG}"
    return (f"mediana {number(50)}, percentil 80 {number(80)}, "
            f"en un anio {100 * np.mean(when <= YEAR):.0f} %")


LONG = 1000


def simulate(scores: dict, years: int):
    d = measured(scores)
    center = d.mean(axis=1)[:, None, None]
    print(f"\nSIMULACION con {d.shape[1]} noches reconstruidas, {years} anios por caso, semilla 1")
    names = ("hora a hora, mismo dia", "hora a hora, vispera", "veredicto, mismo dia",
             "veredicto, vispera")
    for name, row in zip(names, d):
        se = row.std(ddof=1) / np.sqrt(len(row))
        print(f"  {name:24s} media {row.mean():+.4f}, desviacion {row.std(ddof=1):.3f}, "
              f"{row.mean() / se:+.2f} errores estandar")

    rng = np.random.default_rng(1)
    raw = d[:, draws(rng, d.shape[1], years, YEAR, 4.0)]
    sign = np.where(rng.random((years, YEAR)) < 0.5, -1.0, 1.0)
    # Tres maneras de ser IGUALES: la diferencia medida sin su media (la aspirante es la de
    # capas), la misma al reves (la aspirante es la vigente), y con los nombres al azar.
    equal = (raw - center, center - raw, raw * sign)

    def false_alarms(**values):
        with constants(**values):
            return " / ".join(f"{100 * np.isfinite(first_win(x)).mean():4.1f}" for x in equal)

    print("\n1. Falsas recomendaciones en un anio con dos formulas iguales, en % de anios")
    print("   (aspira capas / aspira la vigente / nombres al azar)")
    print(f"   LA ELEGIDA: Z {FC.Z}, ventana {FC.WINDOW}, minimo {FC.MIN_NIGHTS}, margen "
          f"{FC.MARGIN}:  {false_alarms()}")
    for z in (1.96, 2.5, 3.0, 3.25, 3.5, 4.0):
        print(f"   Z {z:4.2f}        {false_alarms(Z=z)}")
    for window in (90, 120, 180, 10 ** 6):
        print(f"   ventana {window if window < 10 ** 6 else 'todo':>4}  {false_alarms(WINDOW=window)}")
    for least in (14, 20, 30, 45, 60):
        print(f"   minimo {least:3d}    {false_alarms(MIN_NIGHTS=least)}")

    long = d[:, draws(rng, d.shape[1], years, LONG, 4.0)]
    print("\n2. Noches hasta recomendarlo")
    for z in (2.5, 3.0, 3.25, 3.5):
        for effect in (1.0, 0.5):
            with constants(Z=z):
                print(f"   Z {z:4.2f}, mejora x{effect}: "
                      f"{nights_text(first_win(long - (1 - effect) * center))}")
    print("   Si decidiera SOLO el veredicto de la noche (el mismo dia), sin mirar horas y "
          "guardando todas las noches:")
    for effect in (1.0, 0.5):
        x = (long - (1 - effect) * center)[2]
        with constants(WINDOW=10 ** 6):
            print(f"   Z {FC.Z:4.2f}, mejora x{effect}: {nights_text(first_win([x, x, x, x]))}")

    print("\n3. Vuelta atras: se publica capas, un anio ganando, y desde ahi pierde lo mismo que ganaba")
    turned = np.concatenate([-long[..., :YEAR], long[..., YEAR:]], axis=-1)
    for window in (90, 120, 180, 10 ** 6):
        with constants(WINDOW=window):
            when = first_win(turned) - YEAR
        print(f"   ventana {window if window < 10 ** 6 else 'todo':>4}: {nights_text(when)}")


# --- el margen del reajuste de capas ---------------------------------------------------------

def refit_margins(root: Path, last: dt.date, first: dt.date = dt.date(2026, 9, 10)):
    """El reajuste dia a dia de la formula de capas, como `curvecontest.refit_duel`."""
    from astroweather.curvecontest import K_NIGHTS, MARGIN
    from astroweather.skill import NightBootstrap
    layers = FC.Layers(root)
    exam = layers.exam_nights(dt.datetime.combine(last + dt.timedelta(days=1), dt.time(), UTC), 10 ** 6)
    opened = {e.night: float(e.opened) for e in exam}

    @cache
    def fitted(day):
        try:
            return layers.fit(day)
        except ValueError:
            return None

    @cache
    def error(day_fitted, night):
        item = FC.ExamNight(night, None, None)
        return (layers.probability(fitted(day_fitted), item) - opened[night]) ** 2

    margins = (MARGIN, FC.LAYERS_REFIT_MARGIN, 0.0)
    champion, changes = dict.fromkeys(margins), dict.fromkeys(margins, -1)
    noise, after = [], {}
    for offset in range((last - first).days + 1):
        day = first + dt.timedelta(days=offset)
        window = [n for n in opened if n < day][-K_NIGHTS:]
        if len(window) < K_NIGHTS or fitted(window[0]) is None:
            continue

        def score(when, window=window):
            return float(np.mean([error(when, n) for n in window]))
        eve = window[0] - dt.timedelta(days=1)
        if fitted(eve) is not None:
            noise.append(abs(score(window[0]) - score(eve)))
        for m in margins:
            if champion[m] is None or score(window[0]) - score(champion[m]) <= -m:
                champion[m], changes[m] = window[0], changes[m] + 1
        if day in opened:
            after[day] = [error(day, day)] + [error(champion[m], day) for m in margins]
    print(f"\nEL REAJUSTE DE CAPAS, dia a dia hasta el {last}")
    print("ruido entre dos ajustes seguidos, |dif de Brier|: p50 / p90 / p95 = "
          + " / ".join(f"{v:.4f}" for v in np.percentile(noise, [50, 90, 95])) + f" ({len(noise)} dias)")
    table = np.array(list(after.values()))
    boot = NightBootstrap(np.arange(len(table)))
    print(f"la noche siguiente ({len(table)} noches, {min(after)} a {max(after)}): "
          f"ajustar cada dia con todo, Brier {table[:, 0].mean():.4f}")
    for j, m in enumerate(margins, 1):
        gap = table[:, j] - table[:, 0]
        point, low, high = boot.ci(lambda i, gap=gap: float(gap[i].mean()))
        print(f"   margen {m:.3f}: Brier {table[:, j].mean():.4f}, dif {point:+.4f} [{low:+.4f}, "
              f"{high:+.4f}], {changes[m]} cambios")


# --- las decisiones ya registradas -------------------------------------------------------------

def recorded(root: Path, data_repo: Path | None) -> int:
    """Devuelve cuantas decisiones salen distintas."""
    from astroweather import curvecontest as CC
    from astroweather import roofcalibration as RC
    rows = nightscore.read_rows(root, nightscore.DATASET)
    pairs, months = RC.hourly_pairs(root), RC.monthly_pairs(root)
    history = CC.decisions(root, "techo")
    original = nightscore.latest_scores, nightscore.all_publications
    # El historial de `noche.json` se lee UNA vez (~30 s con git): cada examen elige lo suyo.
    pubs = nightscore.all_publications(
        root, data_repo, min(NT.aware(d["decided_utc"]) for d in history) - dt.timedelta(days=70))
    wrong, drift = 0, []
    print(f"\nLAS {len(history)} DECISIONES REGISTRADAS DE LA CURVA DEL TECHO, repetidas")
    for past in history:
        when = NT.aware(past["decided_utc"])

        def as_of(_root, when=when):
            best = {}
            for r in rows:
                if NT.aware(r["scored_utc"]) <= when and (
                        r["date"] not in best or r["scored_utc"] > best[r["date"]]["scored_utc"]):
                    best[r["date"]] = r
            return best

        nightscore.latest_scores = as_of
        nightscore.all_publications = lambda *a: pubs
        try:
            again = CC.roof_duel(root, now=when, data_repo=data_repo, pairs=pairs, months=months,
                                 write=False)
        finally:
            nightscore.latest_scores, nightscore.all_publications = original
        gap = max(abs(again[k] - past[k]) for k in ("champion_brier", "challenger_brier", "d_brier"))
        same = (again["decision"] == past["decision"]
                and json.loads(again["nights"]) == json.loads(past["nights"])
                and str(again["champion_fitted_at"]) == str(past["champion_fitted_at"])
                and gap < 1e-5)                         # el registro guarda el Brier en float32
        drift.append(gap)
        wrong += not same
        if not same:
            print(f"  {past['date']}: registrada {past['decision']} (dif {past['d_brier']:+.4f}), "
                  f"repetida {again['decision']} (dif {again['d_brier']:+.4f})")
    print(f"  {len(history) - wrong} de {len(history)} iguales (decision, noches, curva examinada y "
          f"los tres Brier); la mayor diferencia de Brier, {max(drift):.1e}")
    return wrong


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--desde", type=dt.date.fromisoformat, default=dt.date(2026, 10, 27))
    parser.add_argument("--hasta", type=dt.date.fromisoformat, default=dt.date(2026, 12, 21))
    parser.add_argument("--repaso", action="store_true")
    parser.add_argument("--simular", action="store_true")
    parser.add_argument("--anios", type=int, default=4000, help="anios simulados por caso")
    parser.add_argument("--margen", action="store_true")
    parser.add_argument("--decisiones", action="store_true")
    parser.add_argument("--data-repo", type=Path, default=None)
    args = parser.parse_args(argv)
    NT.astropy_offline()
    if args.repaso or args.simular:
        scores = rebuilt_scores(args.root, args.desde, args.hasta)
        if args.repaso:
            replay(scores)
        if args.simular:
            simulate(scores, args.anios)
    if args.margen:
        refit_margins(args.root, args.hasta)
    return recorded(args.root, args.data_repo) if args.decisiones else 0


if __name__ == "__main__":
    raise SystemExit(main())
