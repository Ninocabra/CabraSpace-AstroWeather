"""Tests for the AstroCamp page scraper (SPEC v8 section 3.1, note 7).

Every case here is a mistake the page actually invites.
"""

from datetime import datetime, timedelta, timezone

import pytest

from astroweather.site import NERPIO
from astroweather.workers.scrape_astrocamp import parse, to_rows, _sky_verdict

NOW = datetime.now(timezone.utc)
FRESH = (NOW - timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S")

PAGE = """
<table><tr><td></td></tr>
<tr><th>Cloud<th>Date time<th>SkyTemp<th>Temp<th>S.I.</tr>
<tr><td>3<td>2025-07-21 21:12:45<td>-6.21<td>26.99<td>2.1</tr>
<tr><td>4<td>{fresh}<td>-15.77<td>17.55<td>0.1</tr>
</table>
<table><tr><th>Meteo<th>Date time<th>Temp Out<th>Hum.Out<th>Dew<th>Wind(km/h)
<th>Dir(deg)<th>Temp In<th>Hum.In<th>Pressure<th>Rain</tr>
<tr><td>1<td>{fresh}<td>18.6<td>48<td>7.37<td>18<td>303<td>22.6<td>39<td>843.3<td></tr>
<tr><td>3<td>2025-04-06 07:44:12<td>18<td>32.4<td>1.23<td>4<td>300<td>9.2<td>70<td>840.4<td>0</tr>
</table>
<table><tr><th>S1R1</th><td>Closed</td><th>S1R2</th><td>Open</td></tr></table>
<table><tr><td></td></tr>
<tr><th>Date time<th>AstroCamp Safety log</tr>
<tr><td>{fresh}<td>Status: Safe.  Sky1(4) is Clear..</tr>
</table>
<table><tr><th>Observatory Open Dark Time Statistics</th></tr>
<tr><th>Night Open Hours</th><td>Jan</td><td>Feb</td><td>Mar</td><td>Abr</td><td>May</td>
<td>Jun</td><td>Jul</td><td>Aug</td><td>Sep</td><td>Oct</td><td>Nov</td><td>Dec</td>
<th>Total Hours</th><th>Open Days</th></tr>
<tr><th>2019</th><td>221</td><td>277</td><td>230</td><td>98</td><td>164</td><td>201</td>
<td>197</td><td>235</td><td>155</td><td>230</td><td>80</td><td>192</td>
<td>2278</td><td>279</td></tr>
</table>
""".format(fresh=FRESH)


def test_timestamps_are_utc_not_local():
    """The page publishes UTC; its own UT field matches to the second.

    Reading them as Europe/Madrid pushed every sensor two hours into the past
    and made the live units look stale.
    """
    parsed = parse(PAGE)
    live = [c for c in parsed["cloudwatchers"] if c["id"] == "cloudwatcher4"][0]
    age_minutes = (NOW - live["t_utc"]).total_seconds() / 60
    assert 0 <= age_minutes < 10


def test_frozen_sensors_are_dropped_and_live_ones_kept():
    """A CloudWatcher stuck since 2025 sits in the table next to a live one."""
    rows = to_rows(parse(PAGE), NERPIO, NOW)
    watchers = [r for r in rows if r["instrument_type"] == "CloudWatcher"]
    stations = [r for r in rows if r["instrument_type"] == "WeatherStation"]

    assert [w["instrument_id"] for w in watchers] == ["cloudwatcher4"]
    assert [s["instrument_id"] for s in stations] == ["meteo1"]
    assert watchers[0]["t_sky_ir"] == -15.77
    assert watchers[0]["t_sky_ir_semantics"] == "aag_cloudwatcher_skytemp"


def test_wind_is_converted_to_metres_per_second():
    """The page prints km/h; every formula in the spec expects m/s."""
    station = parse(PAGE)["meteo"][0]
    assert abs(station["wind_ms"] - 5.0) < 0.01      # 18 km/h


def test_header_is_found_below_title_and_empty_rows():
    """Some tables open with a blank row, the statistics one with a title."""
    parsed = parse(PAGE)
    assert parsed["cloudwatchers"], "blank first row hid the cloud table"
    assert parsed["safety_log"], "blank first row hid the safety log"
    assert parsed["open_hours"]["2019"]["total"] == 2278


def test_observatory_sky_verdict_is_read_from_the_safety_log():
    assert _sky_verdict(parse(PAGE)["safety_log"]) is True


def test_roof_state_drives_the_censoring_flag():
    """Roofs shut means nobody observed -- not that the weather was bad."""
    rows = to_rows(parse(PAGE), NERPIO, NOW)
    roof = [r for r in rows if r["instrument_type"] == "RoofStatus"][0]
    assert roof["roof_open"] is True          # S1R2 is open in the fixture
    assert roof["censored"] is False
    assert roof["quality_flags"] == "open=1/2"


def _page(sky, log, at=NOW, sensor="4"):
    """La pagina con la franja de estado (`Sky (n)`) y el log que se pidan."""
    stamp = (at - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
    strip = f"<th>Sky ({sensor})</th><td bgcolor=red>{sky}</td>" if sky else ""
    lines = f"<tr><td>{stamp}<td>Status: Safe.  Sky1(4) is {log}..</tr>" if log else ""
    return (f"<table><tr><th>Humidity (1)</th><td bgcolor=green>Dry</td>{strip}</tr></table>"
            "<table><tr><th>Cloud<th>Date time<th>SkyTemp<th>Temp<th>S.I.</tr>"
            f"<tr><td>{sensor}<td>{stamp}<td>-2.00<td>10.00<td>3.1</tr></table>"
            f"<table><tr><th>Date time<th>AstroCamp Safety log</tr>{lines}</table>")


@pytest.mark.parametrize("sky, log, expected", [
    ("Cloudy", None, False),       # se guardaba nulo: la lectura dejaba de contar
    ("Cloudy", "Clear", False),    # se guardaba despejado: la verdad al reves
    ("Cloudy", "Cloudy", False),
    ("Clear", None, True),
    ("Clear", "Cloudy", True),
    (None, "Clear", True),         # el sensor calla: el log es el respaldo
    (None, "Cloudy", False),
    (None, None, None),
])
def test_the_sensor_own_verdict_wins_over_the_log(sky, log, expected):
    """`False or x` es `x`: un "nublado" del sensor no es una falta de dato."""
    rows = to_rows(parse(_page(sky, log)), NERPIO, NOW)
    flags = [r["clear_flag"] for r in rows if r["instrument_type"] == "CloudWatcher"]
    assert flags == [expected]


def test_an_archived_page_is_judged_at_the_time_it_was_retrieved():
    """Releer el crudo de hace meses tiene que dar las mismas filas que aquel dia:
    contra el reloj de pared todo saldria caducado y no daria ninguna."""
    then = datetime(2026, 9, 10, 0, 2, 4, tzinfo=timezone.utc)
    rows = to_rows(parse(_page("Cloudy", None, at=then)), NERPIO, then)
    assert [r["instrument_type"] for r in rows] == ["CloudWatcher"]
    late = to_rows(parse(_page("Cloudy", None, at=then)), NERPIO, then + timedelta(hours=1))
    assert late == [], "un sensor congelado sigue sin entrar"
    # La estacion, igual: una viva y una congelada.
    page = parse(PAGE)
    page["meteo"] = [{**page["meteo"][0], "id": name, "t_utc": then - timedelta(minutes=age)}
                     for name, age in (("meteo1", 1), ("meteo9", 60))]
    stations = [r["instrument_id"] for r in to_rows(page, NERPIO, then)
                if r["instrument_type"] == "WeatherStation"]
    assert stations == ["meteo1"]
