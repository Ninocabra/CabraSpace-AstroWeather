"""Retroanalisis de la formula de capas con el CODIGO DE PRODUCCION.

    python tools/formula_capas.py --root <raiz del archivo> [--desde 2026-10-27] [--hasta 2026-12-22]

Cada noche se predice con un ajuste hecho solo con las noches ya cerradas al emitirla
(`rooflayers.fit(pairs.before(...))`), con las previsiones que habia archivadas a las 15
UTC de 0 a 4 dias antes (`rooflayers.inputs_at`, por `retrieved_at`), con las puertas de
`gates.py` y la ventana de `tonight.py`. Se compara con lo que se PUBLICO de verdad
(`night_publications`, `night_scores`) contra el techo. Los intervalos son del 95 % y se
remuestrean por noches enteras.

El control barajado ajusta con el techo de OTRA noche (y sin la guarda `physical`, que
por si sola ya rechaza esos ajustes). Dos lecturas: puntuado contra el techo de verdad
tiene que perder contra lo publicado; puntuado contra el mismo techo barajado no puede
distinguir nada (AUC en torno a 0,5): si lo hiciera, el ajuste estaria viendo su propia
noche.

Solo lee. De aqui salen las cifras de docs/formula_capas_2026-12.md, salvo las cinco que
su seccion 7 dice que se midieron aparte.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from astroweather import nighttruth as NT  # noqa: E402
from astroweather import rooflayers as RL  # noqa: E402
from astroweather import tonight  # noqa: E402
from astroweather.asof import AVAILABLE_AT_SQL, issue_cutoff  # noqa: E402
from astroweather.ephem import night_for  # noqa: E402
from astroweather.gates import GUST_CLOSE, evaluate, probability_usable  # noqa: E402
from astroweather.nightscore import captured_publications, latest_scores  # noqa: E402
from astroweather.skill import NightBootstrap, auc, brier  # noqa: E402

UTC = dt.timezone.utc


def safety_at(probes, root: Path) -> list[tuple]:
    """`tonight._safety_rows` a un instante pasado: la misma clave de desempate, sobre lo
    que ya se habia recogido (`AVAILABLE_AT_SQL`)."""
    import duckdb
    import pyarrow as pa
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    stamp = pa.timestamp("us", tz="UTC")
    con.register("probe", pa.table({"k": pa.array(range(len(probes)), pa.int32()),
                                    "hour": pa.array([h for h, _ in probes], stamp),
                                    "cut": pa.array([c for _, c in probes], stamp)}))
    first = min(h for h, _ in probes)
    con.execute(f"""
        CREATE TABLE raw AS SELECT valid_utc, {AVAILABLE_AT_SQL} AS seen, model, precipitation,
            prob_precip, cape, run_utc, gust10m IS NOT NULL AS has_gust
        FROM read_parquet('{(root / "forecasts").as_posix()}/**/*.parquet', union_by_name=true)
        WHERE member IS NULL AND model NOT LIKE '%prev%'
          AND NOT regexp_matches(model, '_p[0-9]{{2}}$') AND valid_utc >= ?
          AND (precipitation IS NOT NULL OR prob_precip IS NOT NULL OR cape IS NOT NULL)
    """, [first])
    rows = con.execute("""
        WITH j AS (SELECT p.k, r.*, struct_pack(r := run_utc, g := has_gust, m := model, s := seen) AS key
                   FROM probe p JOIN raw r ON r.valid_utc = p.hour AND r.seen <= p.cut)
        SELECT k, arg_max(precipitation, key), arg_max(prob_precip, key), arg_max(cape, key),
               arg_max(model, key) FILTER (WHERE precipitation IS NOT NULL) FROM j GROUP BY k
    """).fetchall()
    found = {k: (None, None, a, b, c, None, m) for k, a, b, c, m in rows}
    return [found.get(k, (None,) * 7) for k in range(len(probes))]


class Hindcast:
    def __init__(self, root: Path, first: dt.date, last: dt.date):
        self.root = root
        self.pairs = RL.training_pairs(root)
        self.scores = latest_scores(root)
        self.pubs = captured_publications(root)
        self.nights = [first + dt.timedelta(days=i) for i in range((last - first).days + 1)]
        self.frames = {n: night_for(dt.datetime(n.year, n.month, n.day, 12, tzinfo=UTC))
                       for n in self.nights}
        keys = [(n, d, h) for n in self.nights for d in RL.LEAD_DAYS
                for h in RL.slots(self.frames[n].window_start, self.frames[n].window_end)]
        probes = [(h, issue_cutoff(n, d)) for n, d, h in keys]
        self.inputs = dict(zip(keys, RL.inputs_at(probes, root)))
        self.safety = dict(zip(keys, safety_at(probes, root)))
        # Una vez por hora: la fraccion abierta, a dia 0.
        zero = self.pairs.take(self.pairs.lead_days == 0)
        self.roof = dict(zip(zero.hours, zero.open_fraction))

    def fits(self, pairs) -> dict:
        """El ajuste vigente cada dia: con las noches anteriores a ese dia."""
        days = sorted({n - dt.timedelta(days=d) for n in self.nights for d in RL.LEAD_DAYS})
        out = {}
        for day in days:
            try:
                out[day] = RL.fit(pairs.before(day), score=False)
            except ValueError:
                out[day] = None
        return out

    def night(self, fits: dict, n: dt.date, lead: int):
        """El informe de la noche con la formula de capas, o None si no se pudo usar."""
        frame = self.frames[n]
        hours = RL.slots(frame.window_start, frame.window_end)
        try:
            found = RL.predict_night(hours, [self.inputs[n, lead, h] for h in hours], lead,
                                     fits[n - dt.timedelta(days=lead)])
        except RL.Unavailable:
            return None
        safety = {h: self.safety[n, lead, h] for h in hours}
        return tonight.NightReport(
            night=n, site="", hours=tonight.layer_hours(found, safety, issue_cutoff(n, lead)),
            moon_illumination=0.0, dark_hours=frame.dark_hours, calibration_note="",
            dusk_astronomical=frame.dusk_astronomical, dawn_astronomical=frame.dawn_astronomical)

    def published(self, n: dt.date, lead: int):
        """Lo publicado hora a hora a las 16 UTC de `lead` dias antes: {hora: (p, p con puertas, limita)}."""
        chosen = NT.pick_publication(self.pubs, n, n - dt.timedelta(days=lead))
        if chosen is None:
            return {}
        return {NT.aware(h["t"]): (h["p_clear"], h["p_usable"], h["limits"], h["safe"])
                for h in chosen[1]["hours"]}


def compare(label, new, old, o, groups):
    new, old, o = (np.asarray(x, float) for x in (new, old, o))
    if not len(o):
        print(f"  {label:34s} sin casos")
        return
    point, lo, hi = NightBootstrap(groups).ci(
        lambda i: brier(new[i], o[i]) - brier(old[i], o[i]))
    print(f"  {label:34s} n {len(o):4d} noches {len(set(groups)):3d} | capas {brier(new, o):.3f} "
          f"(AUC {auc(new, o):.2f}) | publicado {brier(old, o):.3f} (AUC {auc(old, o):.2f}) | "
          f"dif {point:+.3f} [{lo:+.3f}, {hi:+.3f}] | aciertos {int(((new >= .5) == (o > .5)).sum())} "
          f"contra {int(((old >= .5) == (o > .5)).sum())}")


def hourly(H: Hindcast, reports: dict, title: str, roof: dict | None = None):
    roof = roof or H.roof
    print(f"\n{title}")
    for lead in (0, 1):
        rows = []
        for n in H.nights:
            report, shown = reports.get((n, lead)), H.published(n, lead)
            for h in report.hours if report else []:
                if h.t_utc in roof and shown.get(h.t_utc, (None,))[0] is not None:
                    rows.append((h.usable_probability, h.clear_probability, *shown[h.t_utc][:2],
                                 float(roof[h.t_utc] >= 0.5), n.toordinal()))
        p, raw, shown_raw, shown_gated, o, g = (np.array(c) for c in zip(*rows)) if rows else [[]] * 6
        name = "mismo dia" if lead == 0 else "vispera"
        compare(f"{name}, los dos con sus puertas", p, shown_gated, o, g)
        compare(f"{name}, los dos sin puertas", raw, shown_raw, o, g)


def nightly(H: Hindcast, reports: dict, title: str, opened: dict | None = None):
    print(f"\n{title}")
    truth = opened or {n: r["roof_opened"] for n, r in H.scores.items() if r["roof_opened"] is not None}
    for lead, prefix in ((0, "d0"), (1, "dm1"), (2, None), (3, None), (4, None)):
        rows = []
        for n in H.nights:
            report = reports.get((n, lead))
            old = H.scores[n][f"{prefix}_p_open"] if prefix and n in H.scores else 0.5
            if report and n in truth and old is not None:
                rows.append((report.opening_probability, old, float(truth[n]), n.toordinal()))
        p, old, o, g = (np.array(c) for c in zip(*rows)) if rows else [[]] * 4
        if prefix:
            compare("mismo dia" if lead == 0 else "vispera", p, old, o, g)
        elif len(o):
            base = np.full(len(o), o.mean())
            point, lo, hi = NightBootstrap(g).ci(lambda i: brier(p[i], o[i]) - brier(base[i], o[i]))
            print(f"  a {lead} dias: noches {len(o)} | capas {brier(p, o):.3f} (AUC {auc(p, o):.2f}), "
                  f"aciertos {int(((p >= .5) == (o > .5)).sum())} | siempre la media "
                  f"{brier(base, o):.3f}, siempre Abierto {int(o.sum())} | "
                  f"dif {point:+.3f} [{lo:+.3f}, {hi:+.3f}]")


def shuffled(H: Hindcast, seed: int):
    """El techo de cada noche, cambiado por el de otra a la misma hora del reloj."""
    rng = np.random.default_rng(seed)
    nights = np.unique(H.pairs.nights)
    other = dict(zip(nights.tolist(), rng.permutation(nights).tolist()))
    by_clock = {}
    for h, o in H.roof.items():
        by_clock[(NT.night_of(h).toordinal(), h.hour)] = o
    pairs = H.pairs
    y = np.array([by_clock.get((other[int(n)], h.hour), np.nan)
                  for n, h in zip(pairs.nights, pairs.hours)])
    keep = np.isfinite(y)
    mixed = pairs.take(keep)
    mixed.open_fraction = y[keep]
    roof = {h: by_clock[(other[NT.night_of(h).toordinal()], h.hour)] for h in H.roof
            if (other[NT.night_of(h).toordinal()], h.hour) in by_clock}
    return mixed, roof


def gates_table(H: Hindcast):
    """Que hizo el techo en las horas que cerraban las puertas publicadas el mismo dia."""
    print("\n3. Horas oscuras que lo publicado el mismo dia cerraba, y que hizo el techo")
    blocked: dict = {}
    for n in H.nights:
        for t, (_, _, limits, safe) in H.published(n, 0).items():
            if t in H.roof and safe is False:
                blocked.setdefault(limits, []).append((H.roof[t] >= 0.5, n))
    for name, cases in sorted(blocked.items()):
        print(f"  {name:9s} {len(cases):4d} horas en {len({n for _, n in cases})} noches: "
              f"abierto el {100 * np.mean([o for o, _ in cases]):.0f} %")


def with_old_gates(H: Hindcast, reports: dict, factor: float):
    """La formula de capas con las puertas de la vigente encima: el viento, dos veces."""
    print(f"\n4. La formula de capas con las puertas de la vigente encima (racha x {factor:.2f}), hora a hora")
    for lead in (0, 1):
        new, old, o, g = [], [], [], []
        for n in H.nights:
            report = reports.get((n, lead))
            for h in report.hours if report else []:
                if h.t_utc not in H.roof:
                    continue
                gust = H.inputs[n, lead, h.t_utc].gust
                _, _, rain, prob, cape, _, model = H.safety[n, lead, h.t_utc]
                verdict = evaluate(t_utc=h.t_utc, gust=gust * factor, precipitation=rain,
                                   hours_ahead=max(0.0, (h.t_utc - issue_cutoff(n, lead)).total_seconds() / 3600),
                                   precipitation_probability=prob, cape=cape, precipitation_model=model)
                new.append(h.usable_probability), old.append(probability_usable(h.clear_probability, verdict))
                o.append(float(H.roof[h.t_utc] >= 0.5)), g.append(n.toordinal())
        a, b, o = np.array(new), np.array(old), np.array(o)
        point, lo, hi = NightBootstrap(g).ci(lambda i: brier(b[i], o[i]) - brier(a[i], o[i]))
        print(f"  a {lead} dias: n {len(o)} | sus puertas {brier(a, o):.3f} | las de la vigente "
              f"{brier(b, o):.3f} | dif {point:+.3f} [{lo:+.3f}, {hi:+.3f}]")


def missing_models(H: Hindcast, fits: dict):
    """Que cuesta perder un modelo, hora a hora: el ajuste de los otros tres contra el de
    los cuatro, sobre las mismas horas, y contra lo publicado."""
    print("\n5. Si falta un modelo (hora a hora, sin puertas)")
    for lead in (0, 1):
        rows = []
        for n in H.nights:
            fitted, shown = fits[n - dt.timedelta(days=lead)], H.published(n, lead)
            for h in RL.slots(H.frames[n].window_start, H.frames[n].window_end):
                old = shown.get(h, (None,))[0]
                full = H.inputs[n, lead, h].features(RL.MODELS)
                if h not in H.roof or old is None or full is None or fitted is None:
                    continue
                row = [float(H.roof[h] >= 0.5), n.toordinal(), old]
                for key in RL.SUBSETS:
                    w = fitted.weights(key.split("+"))
                    x = H.inputs[n, lead, h].features(key.split("+"))
                    row.append(np.nan if w is None else float(RL.sigmoid(w[0] + w[1:] @ x)))
                rows.append(row)
        table = np.array(rows)
        for j, key in enumerate(RL.SUBSETS):
            # Una combinacion sin sentido fisico esa noche no se usa: cae a la vigente.
            use = np.isfinite(table[:, 3 + j])
            o, g, old = table[use, 0], table[use, 1].astype(int), table[use, 2]
            p, full = table[use, 3 + j], table[use, 3]
            gone = [m for m in RL.MODELS if m not in key.split("+")]
            boot = NightBootstrap(g)
            a = boot.ci(lambda i: brier(p[i], o[i]) - brier(full[i], o[i]))
            b = boot.ci(lambda i: brier(p[i], o[i]) - brier(old[i], o[i]))
            print(f"  a {lead} dias, sin {gone[0] if gone else 'perder nada':22s}: n {len(o)} Brier {brier(p, o):.3f} | "
                  f"contra los cuatro {a[0]:+.3f} [{a[1]:+.3f}, {a[2]:+.3f}] | "
                  f"contra lo publicado {b[0]:+.3f} [{b[1]:+.3f}, {b[2]:+.3f}]")


def one_night(H: Hindcast, reports: dict, n: dt.date):
    """Una noche suelta: lo que decia cada una el mismo dia y la vispera, y el techo."""
    score = H.scores.get(n, {})
    print(f"\nNoche {n}: techo {score.get('roof_hours')} h, abrio {score.get('roof_opened')}")
    for lead, prefix in ((0, "d0"), (1, "dm1")):
        report = reports[n, lead]
        print(f"  a {lead} dias: publicado {score.get(prefix + '_p_open')}, capas "
              + (f"{report.opening_probability:.3f}, con {report.usable_hours:.1f} h esperadas"
                 if report else "no disponible"))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--desde", type=dt.date.fromisoformat, default=dt.date(2026, 10, 27))
    parser.add_argument("--hasta", type=dt.date.fromisoformat, default=dt.date(2026, 12, 22))
    parser.add_argument("--noche", type=dt.date.fromisoformat, default=dt.date(2026, 11, 21),
                        help="una noche que ver aparte")
    parser.add_argument("--barajados", type=int, default=5)
    parser.add_argument("--factor", type=float, default=1.80, help="el de wind_correction")
    args = parser.parse_args(argv)
    NT.astropy_offline()
    H = Hindcast(args.root, args.desde, args.hasta)
    fits = H.fits(H.pairs)
    reports = {(n, d): H.night(fits, n, d) for n in H.nights for d in RL.LEAD_DAYS}
    print(f"noches {args.desde} a {args.hasta}: {len(H.nights)}; con la formula de capas a 0..4 dias: "
          + ", ".join(str(sum(1 for n in H.nights if reports[n, d])) for d in RL.LEAD_DAYS))
    print("ajuste con todo:", RL.summary(RL.fit(H.pairs)))
    hourly(H, reports, "1. Hora a hora (techo abierto o no)")
    nightly(H, reports, "2. La noche (P de abrir contra 'abrio 2 h o mas')")
    one_night(H, reports, args.noche)
    gates_table(H)
    with_old_gates(H, reports, args.factor)
    missing_models(H, fits)
    print("\n6. Control: el techo de otra noche, en el ajuste y en la nota (tiene que salir mal)")
    refused = sum(f is None for f in H.fits(shuffled(H, 0)[0]).values())
    print(f"  la guarda `physical` rechaza {refused} de {len(fits)} ajustes barajados; sin ella:")
    RL.physical = lambda weights: True
    for seed in range(args.barajados):
        mixed, roof = shuffled(H, seed)
        wrong = H.fits(mixed)
        bad = {(n, d): H.night(wrong, n, d) for n in H.nights for d in (0, 1)}
        hourly(H, bad, f"  baraja {seed}, contra el techo de verdad")
        nightly(H, bad, f"  baraja {seed}, por noche, contra el techo de verdad")
        for lead in (0, 1):
            rows = [(h.clear_probability, float(roof[h.t_utc] >= 0.5)) for n in H.nights
                    if bad[n, lead] for h in bad[n, lead].hours if h.t_utc in roof]
            p, o = (np.array(c) for c in zip(*rows))
            print(f"  contra el techo barajado, a {lead} dias: Brier {brier(p, o):.3f}, "
                  f"decir la media {brier(np.full(len(o), o.mean()), o):.3f}, AUC {auc(p, o):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
