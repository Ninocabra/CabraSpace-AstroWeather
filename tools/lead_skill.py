"""Hasta cuantos dias vista merece la pena publicar la formula de capas.

    python tools/lead_skill.py --root <raiz del archivo> [--desde 2026-09-15] [--hasta 2026-12-22]

Mismo retroanalisis que `tools/formula_capas.py` (su clase `Hindcast`): cada noche se
predice con el codigo de produccion, con un ajuste hecho solo con las noches ya cerradas
al emitirla y con las previsiones archivadas a las 15 UTC de 2, 3 o 4 dias antes (por
`retrieved_at`). Aqui no se compara con lo publicado, que a esos plazos no existe, asi que
entran todas las noches que tienen ajuste: las primeras 20 de techo solo ensenan.

LOS DOS RIVALES, sin mirar ninguna prevision:

* "siempre abre": el veredicto Abierto todas las noches. Se compara en ACIERTOS.
* "la frecuencia del mes": la fraccion de noches que abrio ese mes. Se compara en Brier.
  Juega con ventaja: conoce el mes ENTERO, la noche que se juzga incluida. Al lado va la
  que de verdad se podia saber: la fraccion de todas las noches cerradas al emitirla.

LA REGLA, escrita antes de mirar el resultado: un plazo se publica si el intervalo del 95 %
(diferencias pareadas) deja fuera el cero contra LOS DOS. Si no, no se publica, aunque la
media salga mejor.

EL INTERVALO VA POR BLOQUES de noches seguidas (3, 5 y 7), y tiene que pasar con todos: el
tiempo dura varios dias, asi que diez noches seguidas de anticiclon no son diez pruebas. La
primera version remuestreaba noches sueltas y daba por claros los 2 dias; lo cazo la
revision del 23-12-2026.

OTRAS HORAS (seccion 4): `noche.json` se rehace cada 6 h, no solo a las 15 UTC. A las 00 y a
las 06 la noche de la vispera aun no esta cerrada, y el ajuste tiene una menos.

Control: la misma cuenta con cada noche juzgada por la prevision de otra. Tiene que perder.

Solo lee. Las cifras de `webexport.LEAD_SKILL` salen de aqui.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import formula_capas  # noqa: E402
from formula_capas import Hindcast  # noqa: E402

from astroweather import nighttruth as NT  # noqa: E402
from astroweather import rooflayers as RL  # noqa: E402
from astroweather.asof import issue_cutoff  # noqa: E402
from astroweather.skill import NightBootstrap, auc, brier  # noqa: E402

BLOCKS = (3, 5, 7)


class BlockBootstrap(NightBootstrap):
    """Como `NightBootstrap`, con bloques circulares de `size` noches seguidas."""

    def __init__(self, n: int, size: int, resamples: int = 10000, seed: int = 0):
        starts = np.random.default_rng(seed).integers(0, n, (resamples, -(-n // size)))
        self.everything = np.arange(n)
        self.draws = ((starts[:, :, None] + np.arange(size)) % n).reshape(resamples, -1)[:, :n]


class HindcastAt(Hindcast):
    """El mismo retroanalisis con lo que habia a otra hora de emision."""

    def __init__(self, root, first, last, hour: int):
        self.hour = hour
        formula_capas.issue_cutoff = lambda n, d: issue_cutoff(n, d, hour)
        try:
            super().__init__(root, first, last)
        finally:
            formula_capas.issue_cutoff = issue_cutoff

    def fits(self, pairs) -> dict:
        found = super().fits(pairs)
        if self.hour >= 12:
            return found
        return {day: found.get(day - dt.timedelta(days=1)) for day in found}


def month_rate(nights: list[dt.date], opened: np.ndarray) -> np.ndarray:
    """La fraccion de noches abiertas del mes de cada una, ella incluida."""
    months = np.array([n.year * 12 + n.month for n in nights])
    return np.array([opened[months == m].mean() for m in months])


def known_rate(nights: list[dt.date], lead: int, truth: dict) -> np.ndarray:
    """La fraccion de todas las noches ya cerradas al emitir la prevision."""
    return np.array([np.mean([o for m, o in truth.items() if m < n - dt.timedelta(days=lead)])
                     for n in nights])


def last_closed(nights: list[dt.date], lead: int, truth: dict) -> np.ndarray:
    """Lo que hizo el techo la ultima noche ya cerrada: decir que seguira igual."""
    return np.array([truth[max(m for m in truth if m < n - dt.timedelta(days=lead))]
                     for n in nights])


def line(label: str, boots: list, fn, unit: str = "") -> bool:
    """La diferencia, su intervalo mas ANCHO de los tres bloques, y si es claro en todos."""
    found = [b.ci(fn) for b in boots]
    low, high = min(f[1] for f in found), max(f[2] for f in found)
    clear = high < 0 if unit == "Brier" else low > 0
    print(f"    contra {label:42s} {found[0][0]:+.3f} [{low:+.3f}, {high:+.3f}] {unit}"
          f"{'  CLARO' if clear else '  no se separa del cero'}")
    return clear


def by_night(lead: int, nights, p, o, truth: dict) -> bool:
    boots = [BlockBootstrap(len(nights), size) for size in BLOCKS]
    month, known = month_rate(nights, o), known_rate(nights, lead, truth)
    hit = (p >= 0.5) == (o > 0.5)
    print(f"  a {lead} dias: {len(o)} noches ({nights[0]} a {nights[-1]}) | aciertos {hit.sum()}, "
          f"siempre abre {int(o.sum())} | Brier {brier(p, o):.3f} (AUC {auc(p, o):.2f}), "
          f"frecuencia del mes {brier(month, o):.3f}, la conocida {brier(known, o):.3f}")
    said_open, said_closed = p >= 0.5, p < 0.5
    print(f"    dijo Abierto {said_open.sum()} y abrio {int(o[said_open].sum())}; "
          f"dijo Cerrado {said_closed.sum()} y no abrio {int((1 - o[said_closed]).sum())}")
    a = line("siempre abre, en aciertos por noche", boots, lambda i: hit[i].mean() - o[i].mean())
    b = line("la frecuencia del mes", boots,
             lambda i: brier(p[i], o[i]) - brier(month[i], o[i]), "Brier")
    line("la frecuencia conocida (informativo)", boots,
         lambda i: brier(p[i], o[i]) - brier(known[i], o[i]), "Brier")
    same = last_closed(nights, lead, truth) == o
    line(f"'como la ultima noche', {same.sum()} (informativo)", boots,
         lambda i: hit[i].mean() - same[i].mean())
    return a and b


FROZEN = dt.date(2026, 10, 27)


def tally(label: str, H: Hindcast, fits: dict, lead: int, truth: dict, since: dt.date | None = None):
    rows = [(r.opening_probability, truth[n]) for n in H.nights if n in truth
            and (since is None or n - dt.timedelta(days=lead) >= since) and (r := H.night(fits, n, lead))]
    p, o = (np.array(c) for c in zip(*rows))
    print(f"  {label:36s} {len(o)} noches | aciertos {((p >= .5) == (o > .5)).sum()}, "
          f"siempre abre {int(o.sum())} | Brier {brier(p, o):.3f}")


def by_hour(H: Hindcast, reports: dict, lead: int) -> None:
    """Lo mismo hora a hora, contra la fraccion de horas abiertas del mes."""
    rows = [(h.usable_probability, float(H.roof[h.t_utc] >= 0.5), n.toordinal(), n.year * 12 + n.month)
            for n in H.nights if reports[n, lead] for h in reports[n, lead].hours if h.t_utc in H.roof]
    p, o, g, m = (np.array(c) for c in zip(*rows))
    base = np.array([o[m == month].mean() for month in m])
    found = NightBootstrap(g).ci(lambda i: brier(p[i], o[i]) - brier(base[i], o[i]))
    print(f"  a {lead} dias: {len(o)} horas de {len(set(g))} noches | Brier {brier(p, o):.3f} "
          f"(AUC {auc(p, o):.2f}), frecuencia del mes {brier(base, o):.3f}, dif "
          f"{found[0]:+.3f} [{found[1]:+.3f}, {found[2]:+.3f}]")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--desde", type=dt.date.fromisoformat, default=dt.date(2026, 9, 15))
    parser.add_argument("--hasta", type=dt.date.fromisoformat, default=dt.date(2026, 12, 22))
    args = parser.parse_args(argv)
    NT.astropy_offline()
    H = Hindcast(args.root, args.desde, args.hasta)
    fits = H.fits(H.pairs)
    reports = {(n, d): H.night(fits, n, d) for n in H.nights for d in RL.LEAD_DAYS}
    truth = {n: float(r["roof_opened"]) for n, r in H.scores.items() if r["roof_opened"] is not None}

    print("1. La noche: P(abrir) contra 'abrio 2 h o mas'")
    verdicts, kept = {}, {}
    for lead in RL.LEAD_DAYS:
        nights = [n for n in H.nights if reports[n, lead] and n in truth]
        p = np.array([reports[n, lead].opening_probability for n in nights])
        o = np.array([truth[n] for n in nights])
        kept[lead] = (nights, p, o)
        verdicts[lead] = by_night(lead, nights, p, o, truth)
    print("\n2. Hora a hora, con sus puertas")
    for lead in RL.LEAD_DAYS:
        by_hour(H, reports, lead)
    print("\n3. Control: cada noche con la prevision de otra (tiene que perder)")
    rng = np.random.default_rng(0)
    for lead in RL.LEAD_DAYS:
        nights, p, o = kept[lead]
        month = month_rate(nights, o)
        worst = [brier(rng.permutation(p), o) - brier(month, o) for _ in range(200)]
        hits = [((rng.permutation(p) >= 0.5) == (o > 0.5)).sum() for _ in range(200)]
        print(f"  a {lead} dias: Brier contra la frecuencia del mes {np.mean(worst):+.3f} (la mejor de 200 "
              f"{min(worst):+.3f}); aciertos {np.mean(hits):.0f} (la mejor {max(hits)}), siempre abre {int(o.sum())}")
    print("\n4. Las mismas noches con lo que habia a otras horas")
    for hour in (0, 6):
        other = HindcastAt(args.root, args.desde, args.hasta, hour)
        found = other.fits(other.pairs)
        for lead in (0, 1, 2):
            tally(f"a las {hour:02d} UTC, a {lead} dias", other, found, lead, truth)
    print(f"\n5. Con el ajuste congelado el {FROZEN}, como esta produccion hasta la mejora 7")
    for lead in (0, 1, 2):
        tally(f"reajustado cada dia, a {lead} dias", H, fits, lead, truth, FROZEN)
        tally(f"congelado, a {lead} dias", H, dict.fromkeys(fits, fits[FROZEN]), lead, truth, FROZEN)
    print("\nSe publica (bate a los dos rivales con claridad): "
          + ", ".join(f"{d} d {'SI' if v else 'NO'}" for d, v in verdicts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
