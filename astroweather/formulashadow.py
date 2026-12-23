"""La sombra: las DOS formulas de P(techo abierto), calculadas y archivadas siempre.

POR QUE. Cambiar la formula que se publica mirando solo un retroanalisis es fiarse
de una medida hecha sobre el mismo otono en que se eligio. Aqui se guarda, en cada
pasada de prevision y para las noches 0 a 4, lo que habria dicho la vigente y lo que
habria dicho la de capas (`rooflayers.py`) con los datos de ESE momento: hora a hora
y el veredicto. Se comparan contra el techo sin publicar nada.

NO PUEDE ESTORBAR. Corre despues de publicar (`scheduler.JOBS`, trabajo `sombra`) y
`run` no lanza nunca. No es por educacion: el colector reintenta en la pasada
siguiente, media hora despues, todo trabajo que falla, y los minutos de Actions estan
contados. Un fallo queda en el log como ERROR y en la
salud (`formulas.nivel`), que avisa si la ultima sombra es vieja.

QUE GUARDA (`schema.FORMULA_SHADOW_SCHEMA`, almacen `formula_shadow`, de solo anadir):
una fila por pasada, noche y formula. `formula` es la que se PIDIO y `formula_used` la
que contesto: si la de capas no se pudo usar, su fila lleva lo que se habria
publicado, que es la vigente, y `reason` dice por que. La nube cruda de WeatherNext
no se guarda (sus terminos), solo la probabilidad; tampoco la del plan B de la vigente,
que puede ser suya sin que el informe lo diga.

COMO SE PUNTUA. `nightscore.run_daily` anota en `night_scores.shadow_json` la
probabilidad de cada formula a las 16 UTC de 0 a 4 dias antes (la hora de lo publicado,
`nighttruth.pick_publication`) y lo que se equivoco hora a hora, y `summary` lo compara con
el techo. Si conviene cambiar la que se publica lo dice `formulacontest.examine`, con esas
mismas notas.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path

import numpy as np

from . import nighttruth as NT
from . import rooflayers
from .numeros import volcar
from .queries import DATA_ROOT
from .site import NERPIO, Site

logger = logging.getLogger("astroweather.formulashadow")
UTC = dt.timezone.utc
DATASET = "formula_shadow"
VERSION = "formulashadow/1"
LEADS = rooflayers.LEAD_DAYS
# Con menos noches, un intervalo remuestreado sale estrecho por casualidad.
MIN_NIGHTS_FOR_INTERVAL = 10
RESAMPLES = 2000
# Dos pasadas de prevision perdidas (van cada 6 h) y se avisa.
STALE_HOURS = 13.0


# --- calcular y archivar ---------------------------------------------------------------

def _row(report, formula: str, lead_days: int, computed: dt.datetime, site: Site) -> dict:
    from .webexport import UMBRAL_ABRIR
    p_open = round(float(report.opening_probability), 3)
    window = report.verdict_window
    public = not (report.cloud_from_plan_b
                  or (report.cloud_model or "").startswith("weathernext"))
    hours = [{"t": h.t_utc.isoformat(),
              "c": h.cloud_total if public else None,
              "p": None if h.clear_probability is None else round(float(h.clear_probability), 3),
              "pu": round(float(h.usable_probability), 3),
              "s": h.safety.safe_to_open, "l": h.limiting} for h in report.hours]
    return {
        "site_id": site.site_id, "date": report.night, "computed_utc": computed,
        "lead_days": lead_days, "formula": formula, "formula_used": report.formula,
        "published": formula == rooflayers.published_formula(),
        "reason": report.formula_warning, "p_open": p_open, "open": p_open >= UMBRAL_ABRIR,
        "window_from": window[0] if window else None, "window_to": window[1] if window else None,
        "expected_h": float(report.usable_hours), "truth_curve": report.cloud_truth,
        "cloud_model": report.cloud_model, "curve_fitted": report.curve_fitted_at,
        "hours_json": volcar(hours, separators=(",", ":"))[1],
        "retrieved_at": computed, "pipeline_version": VERSION,
    }


def rows_for(now: dt.datetime, site: Site = NERPIO, root: Path | None = None) -> list[dict]:
    """Las dos formulas para las noches 0 a 4. Lo que falle se anota y no arrastra al resto."""
    from .tonight import Sources, report
    days = [now + dt.timedelta(days=d) for d in LEADS]
    sources = Sources(days, now, site, root)
    out = []
    for lead, day in zip(LEADS, days):
        for formula in rooflayers.FORMULAS:
            try:
                found = report(day, site, root, formula=formula, sources=sources)
                if found.hours:
                    out.append(_row(found, formula, lead, now, site))
            except Exception:                       # noqa: BLE001
                logger.exception("sombra: %s a %d dias no se pudo calcular", formula, lead)
    return out


def run(site: Site = NERPIO, root: Path | None = None, now: dt.datetime | None = None) -> str:
    """Una pasada de la sombra. No lanza NUNCA (ver la cabecera)."""
    try:
        from .archive import write_canonical
        now = (now or dt.datetime.now(UTC)).replace(microsecond=0)
        try:
            rooflayers.ensure(root)
        except Exception as error:                  # noqa: BLE001 -- la vigente se archiva igual
            logger.error("sombra: sin ajuste de capas -- %s: %s", type(error).__name__, error)
        rows = rows_for(now, site, root)
        if not rows:
            logger.error("sombra: ninguna fila que archivar")
            return "sombra vacia"
        write_canonical(rows, dataset=DATASET, site_id=site.site_id, root=root)
        fallen = sum(1 for r in rows if r["formula"] != r["formula_used"])
        return (f"{len(rows)} filas" + (f", {fallen} de capas salieron con la vigente"
                                        if fallen else ""))
    except Exception as error:                      # noqa: BLE001
        logger.exception("sombra: la pasada no se pudo archivar")
        return f"sombra fallida: {type(error).__name__}"


# --- leer y puntuar ---------------------------------------------------------------------

def read(root: Path | None, first: dt.date, last: dt.date) -> list[dict]:
    """Las filas de las noches [first, last]."""
    import duckdb
    base = Path(root or DATA_ROOT) / DATASET
    if not base.is_dir() or not any(base.rglob("*.parquet")):
        return []
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    cursor = con.execute(f"""
        SELECT date, computed_utc, lead_days, formula, formula_used, published, p_open,
               cloud_model, hours_json
        FROM read_parquet('{base.as_posix()}/**/*.parquet', union_by_name=true)
        WHERE date BETWEEN ? AND ? AND p_open IS NOT NULL
        ORDER BY computed_utc
    """, [first, last])
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def decisive_pass(rows: list[dict], night: dt.date, lead: int) -> dict | None:
    """{formula: fila} de la pasada que vale para `night` a `lead` dias: la ultima de ESE
    dia hasta las DECISION_HOUR_UTC que tenga todas las formulas. Si la sombra estuvo
    parada, lo de dias anteriores no cuenta como dicho hoy."""
    day = night - dt.timedelta(days=lead)
    cutoff = dt.datetime(day.year, day.month, day.day, NT.DECISION_HOUR_UTC, tzinfo=UTC)
    passes: dict = {}
    for r in rows:
        if (r["date"] == night and r["lead_days"] == lead
                and NT.aware(r["computed_utc"]) <= cutoff):
            passes.setdefault(r["computed_utc"], {})[r["formula"]] = r
    whole = [k for k, v in passes.items() if set(v) == set(rooflayers.FORMULAS)]
    return passes[max(whole)] if whole else None


def roof_by_hour(samples, night: dt.date) -> dict[dt.datetime, float]:
    """{hora UTC: fraccion de lecturas con algun techo abierto} de las horas de noche
    astronomica de `night`, de `nighttruth.roof_samples`. Las mismas horas y la misma
    cuenta que `roofcalibration.dark_roof_hours`, sin releer el archivo entero."""
    frame = NT.night_frames([night])[night]
    if not frame["dusk"] or not frame["dawn"]:
        return {}
    seen: dict = {}
    for when, opened, _ in samples:
        hour = when.replace(minute=0, second=0, microsecond=0)
        if frame["dusk"] < hour + dt.timedelta(minutes=30) < frame["dawn"]:
            seen.setdefault(hour, []).append(1.0 if opened > 0 else 0.0)
    return {h: sum(v) / len(v) for h, v in seen.items()}


def _hourly_brier(chosen: dict, roof: dict[dt.datetime, float]) -> dict | None:
    """El Brier hora a hora de cada formula esa noche, con lo que ensenaba (`pu`, con sus
    puertas) y en las MISMAS horas: las que tienen las dos y lectura del techo."""
    said = {f: {dt.datetime.fromisoformat(h["t"]): h["pu"]
                for h in json.loads(r.get("hours_json") or "[]") if h["pu"] is not None}
            for f, r in chosen.items()}
    hours = sorted(set(roof).intersection(*said.values()))
    if not hours:
        return None
    truth = np.array([1.0 if roof[h] >= 0.5 else 0.0 for h in hours])
    return {"n": len(hours),
            **{f: round(float(np.mean((np.array([p[h] for h in hours]) - truth) ** 2)), 4)
               for f, p in said.items()}}


def issued(rows: list[dict], night: dt.date, roof: dict | None = None) -> str | None:
    """Lo que decia cada formula de `night` a las DECISION_HOUR_UTC de 0 a 4 dias antes
    (`decisive_pass`), en el JSON de `night_scores.shadow_json`:

        {"0": {"vigente": 0.72, "capas": 0.81, "publicada": "vigente",
               "horas": {"n": 10, "vigente": 0.1412, "capas": 0.0931}},
         "1": {..., "caida": true}, ...}

    `caida` quiere decir que la de capas no se pudo usar y contesto la vigente, y
    `publicada` cual de las dos se estaba publicando. `horas` es el Brier hora a hora
    contra `roof` (`roof_by_hour`); sin lecturas del techo no sale."""
    out = {}
    for lead in LEADS:
        chosen = decisive_pass(rows, night, lead)
        if chosen is None:
            continue
        entry = {f: round(float(chosen[f]["p_open"]), 3) for f in rooflayers.FORMULAS}
        if chosen[rooflayers.FORMULA_LAYERS]["formula_used"] != rooflayers.FORMULA_LAYERS:
            entry["caida"] = True
        shown = [f for f, r in chosen.items() if r.get("published")]
        if shown:
            entry["publicada"] = shown[0]
        hourly = _hourly_brier(chosen, roof) if roof else None
        if hourly:
            entry["horas"] = hourly
        out[str(lead)] = entry
    return json.dumps(out, sort_keys=True, separators=(",", ":")) if out else None


def published_entry(rows: list[dict], night: dt.date, formula: str) -> dict | None:
    """Lo que la sombra archivo de `formula` el dia de `night`, con la forma de una noche
    publicada (`nighttruth.parse_publication`). Es lo que necesita el examen de una formula
    para rehacer sus noches cuando la que se publicaba era OTRA (`curvecontest.RoofCurve`):
    la nube y las puertas de lo publicado no son las suyas."""
    chosen = decisive_pass(rows, night, 0)
    if chosen is None or chosen[formula]["formula_used"] != formula:
        return None
    row = chosen[formula]
    return {"night": night, "p_open": float(row["p_open"]), "cloud_model": row["cloud_model"],
            "hours": [{"t": NT.hour_key(dt.datetime.fromisoformat(h["t"])), "cloud": h["c"],
                       "p_clear": h["p"], "p_usable": h["pu"], "safe": h["s"], "limits": h["l"]}
                      for h in json.loads(row["hours_json"] or "[]")]}


def _interval(difference: np.ndarray) -> list | None:
    """IC95 de la media, remuestreando noches: aqui hay UN valor por noche, asi que es
    lo mismo que `skill.NightBootstrap` y se puede hacer de una vez."""
    from .skill import SEED
    n = len(difference)
    if n < MIN_NIGHTS_FOR_INTERVAL:
        return None
    draws = np.random.default_rng(SEED).integers(0, n, (RESAMPLES, n))
    low, high = np.percentile(difference[draws].mean(axis=1), [2.5, 97.5])
    return [round(float(low), 3), round(float(high), 3)]


def summary(scores: dict, root: Path | None = None, now: dt.datetime | None = None) -> dict:
    """El acumulado de las dos formulas contra el techo, por antelacion. `scores` es
    `nightscore.latest_scores`. `dif_brier` es capas menos vigente: negativo, gana capas."""
    from .webexport import UMBRAL_ABRIR
    now = now or dt.datetime.now(UTC)
    by_lead, first, last = [], None, None
    for lead in LEADS:
        cases = []
        for night, row in sorted(scores.items()):
            text = row.get("shadow_json")
            entry = json.loads(text).get(str(lead)) if text else None
            if entry and row.get("roof_opened") is not None:
                cases.append((night, 1.0 if row["roof_opened"] else 0.0, entry))
        block = {"dias": lead, "noches": len(cases)}
        if cases:
            nights = [n for n, _, _ in cases]
            first = min(nights) if first is None else min(first, *nights)
            last = max(nights) if last is None else max(last, *nights)
            opened = np.array([o for _, o, _ in cases])
            p = {f: np.array([e[f] for _, _, e in cases], float) for f in rooflayers.FORMULAS}
            squared = {f: (p[f] - opened) ** 2 for f in rooflayers.FORMULAS}
            difference = (squared[rooflayers.FORMULA_LAYERS] - squared[rooflayers.FORMULA_CURRENT])
            block.update({
                "noches_abiertas": int(opened.sum()),
                "aciertos": {f: int(((p[f] >= UMBRAL_ABRIR) == (opened > 0.5)).sum())
                             for f in rooflayers.FORMULAS},
                "brier": {f: round(float(squared[f].mean()), 3) for f in rooflayers.FORMULAS},
                "dif_brier": round(float(difference.mean()), 3),
                "dif_brier_ic95": _interval(difference),
                "caidas_a_vigente": sum(1 for _, _, e in cases if e.get("caida")),
            })
        by_lead.append(block)
    newest = newest_pass(root)
    age = (now - newest).total_seconds() / 3600.0 if newest else None
    fresh = age is not None and age <= STALE_HOURS
    return {"nivel": "ok" if fresh else "aviso",
            "motivo": ("al dia" if fresh else "aun no hay ninguna sombra archivada" if age is None
                       else "la ultima sombra archivada es vieja"),
            "publicada": rooflayers.published_formula(),
            "sombra": next(f for f in rooflayers.FORMULAS if f != rooflayers.published_formula()),
            "ultima_utc": newest.isoformat(timespec="seconds") if newest else None,
            "desde": first.isoformat() if first else None,
            "hasta": last.isoformat() if last else None,
            "por_antelacion": by_lead}


def newest_pass(root: Path | None = None) -> dt.datetime | None:
    """Cuando se archivo la ultima, por el nombre del fichero: la salud corre en cada
    pasada y no hace falta abrir nada."""
    stamps = [p.name[:16] for p in (Path(root or DATA_ROOT) / DATASET).rglob("*.parquet")]
    try:
        return dt.datetime.strptime(max(stamps), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:                              # ninguno, o un nombre ajeno
        return None


if __name__ == "__main__":
    print("[formulashadow]", run())
