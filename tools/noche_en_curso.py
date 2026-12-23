# -*- coding: utf-8 -*-
"""Examen de la noche en curso (`astroweather/nowcast.py`) contra el archivo.

    python tools/noche_en_curso.py --root <archivo>              el examen (~1 min)
    python tools/noche_en_curso.py --root <archivo> --noche 2026-12-05   una noche, pasada a pasada
    python tools/noche_en_curso.py --root <archivo> --aperturas  cuando abren y que vale cada lectura
    python tools/noche_en_curso.py --root <archivo> --previsiones otra.csv   el examen sobre OTRA formula

Solo lee. Corre el codigo de PRODUCCION (`nowcast.correct_hours`) en cada pasada
real del colector, con la lectura del techo por su `retrieved_at`, el
"Safe/Unsafe" de la pagina que se bajo en esa misma pasada y la ultima prevision
ya publicada en ese instante. La verdad de cada hora es lo que leyeron las
pasadas SIGUIENTES de esa noche. "A h horas" = lecturas futuras a h +- 15 min.

FUERA DE MUESTRA de dos formas, y se ensenan las dos:
  * `corregida`: cada noche con los numeros ajustados SOLO con las anteriores;
  * `congelada`: los numeros ajustados hasta el 26-10-2026, sin tocar despues.
La forma de la correccion se eligio mirando solo noches anteriores al 27-10-2026.

RIVALES: la publicada tal cual, `sigue_igual` (0 o 1, lo que diga el techo ahora)
y `sigue_suave` (la frecuencia con que seguia igual a esa distancia en las noches
anteriores: la persistencia sin el castigo de decir 0 o 1).

CONTROL: `barajada` corrige cada noche con las lecturas de OTRA noche del examen, a
las mismas horas desde el ocaso. Si eso "mejorara", la mejora no vendria del techo.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from bisect import bisect_right
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from astroweather import nighttruth as NT, nowcast as N  # noqa: E402

EXAM_FROM = dt.date(2026, 10, 27)
HORIZONS = (0.5, 1, 2, 3, 4, 6)
MODELS = ("publicada", "corregida", "congelada", "sigue_igual", "sigue_suave", "barajada")


def predict(one, frame, params, obs=None):
    """{hora: (publicada, corregida, sin puerta)} de una pasada, con el codigo de
    produccion."""
    left, is_open, _ = N.correct_hours(
        one.hours, obs or one.obs, one.now, sunset=frame.sunset,
        dusk=frame.dusk_astronomical, dawn=frame.dawn_astronomical, params=params)
    return {h["t"]: (h["p"], h["q"], h["safe"] is not False) for h in left}, is_open


def soft_persistence(pairs):
    """P(abierto) segun el estado de ahora y la distancia, en tramos de media hora."""
    count: dict = {}
    for _, _, lead, is_open, opened in pairs:
        c = count.setdefault((is_open, round(lead * 2)), [1.0, 2.0])    # suavizado de Laplace
        c[0] += opened
        c[1] += 1
    return {k: a / b for k, (a, b) in count.items()}


def shuffled_observations(passes, frames, seed):
    """La lectura que hubo a la misma distancia del ocaso en otra noche al azar."""
    rng = np.random.default_rng(seed)
    nights = sorted({p.night for p in passes})
    if len(nights) < 2:
        raise ValueError("para barajar hacen falta al menos dos noches")
    order = list(nights)
    while any(a == b for a, b in zip(nights, order)):
        order = list(rng.permutation(nights))
    other = dict(zip(nights, order))
    table = {}
    for p in passes:
        table.setdefault(p.night, []).append(
            ((p.now - frames[p.night].sunset).total_seconds(), p.obs))
    out = []
    for p in passes:
        offsets = table[other[p.night]]
        x = (p.now - frames[p.night].sunset).total_seconds()
        donor = min(offsets, key=lambda o: abs(o[0] - x))[1]
        out.append(replace(donor, read_utc=p.obs.read_utc))
    return out


def exam(passes, frames, *, first=EXAM_FROM, seed=7, fitted_on=None):
    """Una fila por (pasada, lectura futura) de las noches del examen. `fitted_on`:
    las pasadas con las que se ajusta, si no son las mismas que se examinan."""
    pairs = N.training_pairs(fitted_on or passes, frames)
    frozen = N.fit([p for p in pairs if p[0] < first])
    examined = [p for p in passes if p.night >= first]
    rows, track, params, soft, current = [], [], None, None, None
    for one, fake in zip(examined, shuffled_observations(examined, frames, seed)):
        if one.night != current:
            current = one.night
            before = [p for p in pairs if p[0] < one.night]
            params, soft = N.fit(before), soft_persistence(before)
            track.append((one.night, params))
        frame = frames[one.night]
        mine, is_open = predict(one, frame, params)
        ice, _ = predict(one, frame, frozen)
        ctrl, _ = predict(one, frame, params, obs=fake)
        roof_now = one.obs.state != "cerrado"
        for t, opened in one.later:
            hour = t.replace(minute=0, second=0, microsecond=0)
            if hour not in mine:
                continue
            lead = (t - one.now).total_seconds() / 3600
            # 0: la lectura no contaba; 1: contaba y una puerta cierra la hora; 2: libre.
            kind = 0 if is_open is None else 1 + mine[hour][2]
            rows.append((one.night, lead, kind,
                         (t - frame.dusk_astronomical).total_seconds() / 3600, float(opened),
                         mine[hour][0], mine[hour][1], ice[hour][1], float(roof_now),
                         soft.get((roof_now, round(lead * 2)), 0.5), ctrl[hour][1]))
    return rows, track, frozen


def table(rows, *, keep=lambda r: True, resamples=2000, seed=11, models=MODELS):
    """Brier por horizonte y la diferencia pareada contra la publicada, IC95
    remuestreando noches enteras (las lecturas de una noche no son independientes)."""
    out = []
    for h in HORIZONS:
        sub = [r for r in rows if abs(r[1] - h) <= 0.25 and keep(r)]
        if not sub:
            continue
        nights = np.array([r[0].toordinal() for r in sub])
        y = np.array([r[4] for r in sub])
        err = {m: (np.array([r[5 + i] for r in sub]) - y) ** 2 for i, m in enumerate(MODELS)}
        unique, index = np.unique(nights, return_inverse=True)
        n = np.bincount(index).astype(float)
        rng = np.random.default_rng(seed)
        draw = rng.integers(0, len(unique), (resamples, len(unique)))
        line = {"h": h, "n": len(sub), "noches": len(unique), "abierto": y.mean()}
        for m in models:
            line[m] = err[m].mean()
            d = np.bincount(index, weights=err[m] - err["publicada"])
            boot = d[draw].sum(1) / n[draw].sum(1)
            line["d_" + m] = (d.sum() / n.sum(), *np.percentile(boot, [2.5, 97.5]))
        # Y contra el rival de la persistencia suave.
        d = np.bincount(index, weights=err["corregida"] - err["sigue_suave"])
        boot = d[draw].sum(1) / n[draw].sum(1)
        line["vs_suave"] = (d.sum() / n.sum(), *np.percentile(boot, [2.5, 97.5]))
        out.append(line)
    return out


def show(title, lines, models=MODELS):
    print(f"\n### {title}")
    print("| a | lecturas | noches | abierto | " + " | ".join(models) + " |")
    print("|---|---|---|---|" + "---|" * len(models))
    for r in lines:
        print(f"| {r['h']:g} h | {r['n']} | {r['noches']} | {r['abierto']:.2f} | "
              + " | ".join(f"{r[m]:.3f}" for m in models) + " |")
    print("\n| a | corregida - publicada | congelada - publicada | corregida - sigue_igual "
          "| corregida - sigue_suave | barajada - publicada |")
    print("|---|---|---|---|---|---|")
    ic = lambda v: f"{v[0]:+.3f} [{v[1]:+.3f}, {v[2]:+.3f}]"  # noqa: E731
    for r in lines:
        print(f"| {r['h']:g} h | {ic(r['d_corregida'])} | {ic(r['d_congelada'])} | "
              f"{r['corregida'] - r['sigue_igual']:+.3f} | {ic(r['vs_suave'])} | "
              f"{ic(r['d_barajada'])} |")


def openings(root, safety):
    """Cuando abren respecto al ocaso, y cuantas veces acaba abierto un techo segun
    lo que decia la lectura. Todas las noches con lecturas seguidas al anochecer."""
    from astroweather.ephem import night_for
    by_night: dict = {}
    for t, opened, _ in N.roof_readings(root):
        by_night.setdefault(N.night_label(t), []).append((t, opened > 0))
    first, dense, closed_then = [], 0, {}
    for night, rows in sorted(by_night.items()):
        f = night_for(dt.datetime(night.year, night.month, night.day, 12, tzinfo=N.UTC))
        hour = lambda t: (t - f.sunset).total_seconds() / 3600      # noqa: B023,E731
        around = [hour(t) for t, _ in rows if -1.1 <= hour(t) <= 3]
        if len(around) < 6 or max(np.diff(around)) > 0.75:
            continue
        dense += 1
        start = next((t for t, o in rows if o and hour(t) > -1.5
                      and t < f.dawn_astronomical), None)
        if start:
            first.append((hour(start), (start - f.dusk_astronomical).total_seconds() / 3600))
        for i, (t, is_open) in enumerate(rows):
            if not (-1 <= hour(t) and t < f.dawn_astronomical):
                continue
            later = [o for u, o in rows[i + 1:] if 0.75 <= (u - t).total_seconds() / 3600 <= 1.25]
            if not later:
                continue
            x = hour(t)
            when = ("antes del ocaso" if x < 0 else "0-30 min tras el ocaso" if x < 0.5
                    else "30-60 min tras el ocaso" if x < 1 else "mas de 1 h tras el ocaso")
            kind = ("abierto" if is_open else "cerrado",
                    {True: "Safe", False: "Unsafe", None: "sin dato"}[safety.get(t)], when)
            c = closed_then.setdefault(kind, [0, 0, set()])
            c[0] += 1
            c[1] += later[0]
            c[2].add(night)
    first = np.array(first)
    print(f"\n### Primera lectura con el techo abierto ({dense} noches con lecturas seguidas, "
          f"{len(first)} abrieron)")
    for name, column in (("ocaso", 0), ("noche astronomica", 1)):
        print(f"  respecto a {name}: percentiles 10/25/50/75/90 = "
              + " / ".join(f"{q:+.2f} h" for q in np.percentile(first[:, column],
                                                                [10, 25, 50, 75, 90])))
    for limit in (0, 0.25, 0.5, 1, 2):
        print(f"  abiertas a ocaso {limit:+g} h: {(first[:, 0] <= limit).sum()} de {len(first)}")
    print("\n| lectura | seguridad | momento | lecturas | noches | abierto 1 h despues |")
    print("|---|---|---|---|---|---|")
    for kind, (n, opened, nights) in sorted(closed_then.items()):
        print(f"| {' | '.join(kind)} | {n} | {len(nights)} | {opened / n:.2f} |")


def with_forecast(passes, path):
    """Las mismas pasadas con OTRA probabilidad horaria (CSV `t_utc,p`), dejando
    cerradas las horas que cerraba una puerta. Para saber si la correccion
    aguanta un cambio de formula sin reajustarla. Las horas que la otra no trae se
    quitan, y una pasada a la que le falte alguna no se corrige (`forecast_gap`)."""
    import csv
    with open(path, newline="", encoding="utf-8") as f:
        other = {N._when(r["t_utc"]): float(r["p"]) for r in csv.DictReader(f)}
    return [replace(one, hours=[{**h, "p": 0.0 if h["safe"] is False else other[h["t"]]}
                                for h in one.hours if h["t"] in other]) for one in passes]


def show_night(passes, frames, night, params):
    """Una noche real, pasada a pasada: lo que se habria publicado."""
    frame = frames[night]
    print(f"\n### Noche del {night}: ocaso {frame.sunset:%H:%M}, noche astronomica "
          f"{frame.dusk_astronomical:%H:%M}-{frame.dawn_astronomical:%H:%M} UTC")
    for one in (p for p in passes if p.night == night):
        block = N.build_block((one.published_utc, one.hours), one.obs, one.now, frame, params)
        if block is None:
            continue
        cells = " ".join(f"{h['t_utc'][11:13]}:{h['p_publicada'] * 100:.0f}>"
                         f"{h['p_corregida'] * 100:.0f}" for h in block["horas"])
        print(f"{one.now:%H:%M} UTC | {one.obs.state} {block['observacion']['seguridad']} | "
              f"{block['motivo'] or 'corregida'} | prev. {one.published_utc:%H:%M} | {cells}")
        print("      " + block["texto"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--noche", type=dt.date.fromisoformat, action="append", default=[])
    parser.add_argument("--desde", type=dt.date.fromisoformat, default=EXAM_FROM)
    parser.add_argument("--sin-seguridad", action="store_true",
                        help="ignora el Safe/Unsafe: cuanto aporta mirarlo")
    parser.add_argument("--barajes", type=int, default=20)
    parser.add_argument("--aperturas", action="store_true")
    parser.add_argument("--previsiones", type=Path, default=None)
    args = parser.parse_args(argv)
    NT.astropy_offline()
    started = time.time()
    frames: dict = {}
    safety = N.safety_history(args.root)
    if args.aperturas:
        openings(args.root, safety)
        return 0
    passes = N.replay(args.root, safety=safety, frames=frames)
    print(f"{len(passes)} pasadas de {len({p.night for p in passes})} noches, "
          f"{sum(p.obs.safe is not None for p in passes)} con seguridad "
          f"({time.time() - started:.0f} s)")
    if args.sin_seguridad:      # como si el Safe/Unsafe nunca llevara la contraria
        passes = [replace(p, obs=replace(p.obs, safe=p.obs.state == "abierto")) for p in passes]
    if args.noche:
        for night in args.noche:
            show_night(passes, frames, night, N.PARAMS)
        return 0
    published = passes = N.thinned(passes)
    if args.previsiones:
        passes = with_forecast(passes, args.previsiones)
    rows, track, frozen = exam(passes, frames, first=args.desde, fitted_on=published)
    print("congelada:", asdict(frozen))
    for night, params in track[::9] + track[-1:]:
        print(f"  antes del {night}: abierto {params.open_level:+.2f}, cerrado "
              f"{params.closed_level:+.2f}, memoria {params.open_memory_h:.2f} h abierto y "
              f"{params.closed_memory_h:.2f} h cerrado")
    print("con todo:", asdict(N.fit(N.training_pairs(published, frames))))
    show("Toda la noche, todas las pasadas", table(rows))
    show("Solo pasadas en las que la lectura contaba", table(rows, keep=lambda r: r[2]))
    show("De esas, las horas que no cierra ninguna puerta", table(rows, keep=lambda r: r[2] == 2))
    gated = [r for r in rows if r[2] == 1 and r[8] and abs(r[1] - 0.5) <= 0.25]
    if gated:
        print(f"\nTecho abierto y hora cerrada por una puerta, a 0.5 h: {len(gated)} lecturas de "
              f"{len({r[0] for r in gated})} noches; seguia abierto el "
              f"{np.mean([r[4] for r in gated]):.0%}")
    show("Horas de las dos primeras de la noche astronomica", table(rows, keep=lambda r: r[3] < 2))
    show("Resto de la noche", table(rows, keep=lambda r: r[3] >= 2))
    # Un solo baraje puede salir bien por suerte: se miran varios.
    gains = {h: [] for h in HORIZONS}
    for seed in range(args.barajes):
        for r in table(exam_shuffled(rows, passes, frames, track, seed, args.desde), resamples=2):
            gains[r["h"]].append(r["d_barajada"][0])
    print(f"\n### Control: {args.barajes} barajes, Brier barajada - publicada (positivo = peor)")
    for h, g in gains.items():
        if g:
            print(f"  {h:g} h: media {np.mean(g):+.3f}, de {min(g):+.3f} a {max(g):+.3f}")
    print(f"\n({time.time() - started:.0f} s)")
    return 0


def exam_shuffled(rows, passes, frames, track, seed, first):
    """Las mismas filas con otra permutacion de noches en la columna barajada."""
    nights = [t[0] for t in track]
    examined = [p for p in passes if p.night >= first]
    out = []
    for one, fake in zip(examined, shuffled_observations(examined, frames, seed + 100)):
        params = track[bisect_right(nights, one.night) - 1][1]
        ctrl, _ = predict(one, frames[one.night], params, obs=fake)
        for t, _ in one.later:
            hour = t.replace(minute=0, second=0, microsecond=0)
            if hour in ctrl:
                out.append(ctrl[hour][1])
    assert len(out) == len(rows)
    return [r[:-1] + (q,) for r, q in zip(rows, out)]


if __name__ == "__main__":
    raise SystemExit(main())
