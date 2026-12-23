"""The satellite study (docs/satelite_2026-12.md): the parts that could lie in silence.

No network and no pandas: only the geometry, the reading of the picture and the
arithmetic of the scores.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import io
import math
from pathlib import Path

import numpy as np
import pytest

SPEC = importlib.util.spec_from_file_location(
    "estudio_satelite", Path(__file__).resolve().parents[1] / "tools" / "estudio_satelite.py")
sat = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sat)

SLOT = dt.datetime(2026, 12, 20, 20, 15)
WHITE, GREEN, BLUE, BLACK = (255, 255, 255), (0, 192, 0), (0, 0, 255), (0, 0, 0)


class Answer:
    def __init__(self, picture=None, served=SLOT, status=200, text=""):
        self.status_code, self.text, self.content = status, text, b""
        self.headers = {"content-type": "text/xml"}
        if picture is not None:
            from PIL import Image
            buffer = io.BytesIO()
            Image.fromarray(picture.astype(np.uint8)).save(buffer, "PNG")
            self.content = buffer.getvalue()
            self.headers = {"content-type": "image/png"}
        if served:
            self.headers["warning"] = ("99 Nearest value used: time="
                                       f"{served:%Y-%m-%dT%H:%M:%S}.000Z  (msg_fes:clm)")


def picture(colour) -> np.ndarray:
    return np.full((sat.PIXELS, sat.PIXELS, 3), colour)


# --- geometry -------------------------------------------------------------------

def test_satellite_height_over_nerpio():
    # Independent route: the triangle Earth centre - site - satellite.
    earth, orbit = 6378.137, 42164.0
    c = math.acos(math.cos(math.radians(38.16583)) * math.cos(math.radians(2.32672)))
    slant = math.sqrt(earth ** 2 + orbit ** 2 - 2 * earth * orbit * math.cos(c))
    expected = 180 - math.degrees(math.acos((earth ** 2 + slant ** 2 - orbit ** 2)
                                            / (2 * earth * slant)))
    assert sat.satellite_zenith_deg() == pytest.approx(expected, abs=1e-6)


def test_a_cloud_is_drawn_away_from_the_satellite():
    east, north = sat.parallax_km(10.0)
    assert north == pytest.approx(9.7, abs=0.1)      # the satellite is to the south
    assert -1.0 < east < 0.0                          # and slightly to the east
    # From the southern hemisphere the shift must flip.
    assert sat.parallax_km(10.0, lat=-38.0)[1] < -9


def test_the_deciding_footprint_lies_north_of_the_site():
    _, y = sat.cell_offsets_km()
    centres = [y[mask].mean() for mask in sat.footprints()["sat"]]
    assert centres == sorted(centres)
    assert centres[0] > 2 and centres[-1] == pytest.approx(9.7, abs=0.3)


def test_the_first_row_of_the_tile_is_the_north():
    x, y = sat.cell_offsets_km()
    assert y[0, 0] > 0 > y[-1, 0]
    assert x[0, 0] < 0 < x[0, -1]


def test_the_request_is_longitude_first_and_centred_on_the_site():
    params = sat.tile_params(SLOT)
    west, south, east, north = map(float, params["bbox"].split(","))
    assert params["crs"] == "CRS:84"
    assert (west + east) / 2 == pytest.approx(sat.SITE_LON, abs=1e-4)
    assert (south + north) / 2 == pytest.approx(sat.SITE_LAT, abs=1e-4)
    assert params["time"] == "2026-12-20T20:15:00Z"


# --- reading the picture ----------------------------------------------------------

@pytest.mark.parametrize("colour, cloud, valid", [
    (WHITE, True, True), (GREEN, False, True), ((0, 190, 0), False, True),
    (BLUE, False, True), (BLACK, False, False), ((128, 128, 128), False, False)])
def test_only_the_legend_colours_count(colour, cloud, valid):
    got_cloud, got_valid = sat.classify(picture(colour))
    assert got_cloud.all() == cloud and got_cloud.any() == cloud
    assert got_valid.all() == valid and got_valid.any() == valid


def test_an_empty_picture_is_no_data_and_never_clear():
    cloud, valid = sat.classify(picture(BLACK))
    assert math.isnan(sat.cloud_cover(cloud, valid, sat.footprints()["sat"]))


def test_a_half_empty_picture_does_not_count_either():
    x, _ = sat.cell_offsets_km()
    cloud, valid = np.zeros(x.shape, bool), x > -3
    assert math.isnan(sat.cloud_cover(cloud, valid, sat.footprints()["sat"]))
    assert sat.cloud_cover(cloud, x > -30, sat.footprints()["sat"]) == 0.0


def test_a_picture_of_another_time_is_discarded():
    assert sat.read_tile(Answer(picture(GREEN)), SLOT)[0] == "ok"
    for served in (SLOT - dt.timedelta(minutes=15), None):
        assert sat.read_tile(Answer(picture(GREEN), served=served), SLOT)[0] == "absent"


def test_errors_are_not_taken_for_missing_images():
    assert sat.read_tile(Answer(text="No nearest match found"), SLOT)[0] == "absent"
    assert sat.read_tile(Answer(text="Internal error"), SLOT)[0] == "error"
    assert sat.read_tile(Answer(picture(GREEN), status=429), SLOT)[0] == "error"


def test_cover_is_the_mean_of_the_three_heights():
    # Cloud only in the northern band that belongs to the high level.
    _, y = sat.cell_offsets_km()
    discs = sat.footprints()["sat"]
    cloud = y > 12
    valid = np.ones_like(cloud)
    shares = [cloud[d].mean() for d in discs]
    assert shares[0] == shares[1] == 0 < shares[2] < 0.5
    assert sat.cloud_cover(cloud, valid, discs) == pytest.approx(shares[2] / 3)


# --- arithmetic -------------------------------------------------------------------

def test_kappa_against_a_worked_example():
    # Cohen 1960 style table: 20 yes-yes, 5 yes-no, 10 no-yes, 15 no-no -> 0.4.
    assert sat.kappa_of(np.array([20, 5, 10, 15])) == pytest.approx(0.4)
    assert sat.kappa_of(np.array([25, 0, 0, 25])) == pytest.approx(1.0)
    assert sat.kappa_of(np.array([0, 25, 25, 0])) == pytest.approx(-1.0)


def test_counts_are_kept_apart_by_night_and_by_direction():
    says = [1, 1, 1, 0, 0, 1]
    truth = [1, 0, 0, 1, 0, 1]
    counts = sat.night_counts(says, truth, ["a", "a", "a", "a", "a", "b"])
    assert counts.tolist() == [[1, 2, 1, 1], [1, 0, 0, 0]]    # says yes and it is no: 2


def test_auc_and_its_direction():
    assert sat.auc([0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]) == pytest.approx(0.75)
    assert sat.auc([0.9, 0.1], [0, 1]) == 0.0


def test_prequential_never_uses_the_night_it_scores():
    rng = np.random.default_rng(3)
    nights = np.repeat(np.arange(40), 8)
    x = rng.uniform(size=(320, 1))
    y = (x[:, 0] > 0.5).astype(float)
    before = sat.prequential(x, y, nights)
    altered = y.copy()
    altered[nights >= 30] = 1 - altered[nights >= 30]
    after = sat.prequential(x, altered, nights)
    assert np.isnan(before[nights < 20]).all() and np.isfinite(before[nights >= 20]).all()
    assert np.allclose(before[(nights >= 20) & (nights <= 30)], after[(nights >= 20) & (nights <= 30)])
    assert not np.allclose(before[nights > 30], after[nights > 30])


def test_a_forecast_issued_days_before_only_knows_the_nights_of_then():
    rng = np.random.default_rng(5)
    days = np.repeat(np.arange("2026-09-01", "2026-10-11", dtype="datetime64[D]"), 8)
    x = rng.uniform(size=(320, 1))
    y = (x[:, 0] > 0.5).astype(float)
    altered, changed = y.copy(), np.datetime64("2026-10-01")
    altered[days == changed] = 1 - altered[days == changed]
    for lead in (0, 1, 3):
        for unit in ("datetime64[D]", "datetime64[ns]"):      # pandas hands over nanoseconds
            nights = days.astype(unit)
            moved = ~np.isclose(sat.prequential(x, y, nights, lead=lead),
                                sat.prequential(x, altered, nights, lead=lead), equal_nan=True)
            assert days[moved].min() == changed + lead + 1


def test_what_is_stored_can_be_read_back():
    import zlib
    tile = picture(GREEN)
    tile[:10] = WHITE
    tile[10:20] = BLACK
    cloud, valid = (np.unpackbits(np.frombuffer(b, np.uint8)).astype(bool).reshape(tile.shape[:2])
                    for b in sat.pack(tile.astype(np.uint8), "clm"))
    assert cloud[:10].all() and not cloud[10:].any()
    assert valid[:10].all() and not valid[10:20].any() and valid[20:].all()
    blob, nothing = sat.pack(tile.astype(np.uint8), "fog")
    assert nothing is None and zlib.decompress(blob) == tile.astype(np.uint8).tobytes()
    assert sat.tile_params(SLOT, "fog")["layers"] == "msg_fes:rgb_fog"
    assert sat.tile_params(SLOT)["layers"] == "msg_fes:clm"


@pytest.mark.parametrize("flag, cloudy", [
    (0b00110010, False), (0b01110010, False), (0b10110010, True), (0b11110010, True),
    (0b11110011, None)])
def test_viirs_flag(flag, cloudy):
    assert sat.viirs_cloudy(flag) is cloudy


def test_dark_hours_match_the_ephemeris_of_the_project():
    from astroweather.ephem import sun_positions
    hours = [dt.datetime(2026, month, 21, hour) for month in (3, 6, 9, 12) for hour in range(24)]
    mids = [h.replace(tzinfo=dt.timezone.utc) + dt.timedelta(minutes=30) for h in hours]
    expected = [s.altitude < -18.0 for s in sun_positions(mids)]
    assert sat.is_dark(hours).tolist() == expected
    assert 0 < sum(expected) < len(hours)


def test_slots_between_two_dates_are_the_dark_ones():
    slots = sat.slots_between("2026-12-20", "2026-12-21", (15, 45))
    assert len(slots) == 2 * len({s.hour for s in slots}) and {s.minute for s in slots} == {15, 45}
    assert slots[0] == dt.datetime(2026, 12, 20, 0, 15) and slots[-1] == dt.datetime(2026, 12, 20, 23, 45)
    assert not {s.hour for s in slots} & set(range(7, 18))     # day and twilight in December
    summer = sat.slots_between("2026-06-20", "2026-06-21", (0,))
    assert 4 <= len(summer) <= 6


# --- the download -----------------------------------------------------------------

def _fake_service(monkeypatch, answers):
    """`answers` maps a slot to its Answer; the real pauses are skipped."""
    import requests

    class Session:
        def get(self, url, params, timeout):
            return answers[dt.datetime.strptime(params["time"], "%Y-%m-%dT%H:%M:%SZ")]

    monkeypatch.setattr(requests, "Session", Session)
    monkeypatch.setattr(sat.time, "sleep", lambda seconds: None)


def test_errors_are_retried_later_and_never_stored(tmp_path, monkeypatch):
    slots = [SLOT + dt.timedelta(minutes=15 * k) for k in range(3)]
    answers = {slots[0]: Answer(picture(WHITE), served=slots[0]),
               slots[1]: Answer(picture(GREEN), served=slots[0]),      # another image
               slots[2]: Answer(status=503)}
    _fake_service(monkeypatch, answers)
    db = tmp_path / "clm.sqlite"
    with pytest.raises(SystemExit, match="INCOMPLETO"):
        sat.fetch(slots, db)
    stored = lambda: dict(sat.open_db(db).execute("SELECT t, status FROM slot").fetchall())
    assert stored() == {slots[0].isoformat(): "ok", slots[1].isoformat(): "absent"}

    answers[slots[2]] = Answer(picture(GREEN), served=slots[2])
    del answers[slots[0]], answers[slots[1]]                           # must not be asked again
    sat.fetch(slots, db)
    assert stored()[slots[2].isoformat()] == "ok"


def test_a_slot_not_published_yet_is_left_for_the_next_run(tmp_path, monkeypatch):
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, second=0, microsecond=0)
    slots = [now - dt.timedelta(days=1), now - dt.timedelta(minutes=10), now + dt.timedelta(days=1)]
    _fake_service(monkeypatch, {s: Answer(picture(GREEN), served=slots[0]) for s in slots})
    sat.fetch(slots, tmp_path / "clm.sqlite")
    stored = sat.open_db(tmp_path / "clm.sqlite").execute("SELECT t FROM slot").fetchall()
    assert stored == [(slots[0].isoformat(),)]


def test_a_damaged_picture_is_an_error_and_not_a_crash():
    answer = Answer(picture(GREEN))
    for content in (b"", answer.content[:60]):
        answer.content = content
        assert sat.read_tile(answer, SLOT) == ("error", None)


def test_a_new_month_does_not_wipe_the_previous_years(tmp_path):
    pd = pytest.importorskip("pandas")
    hours = pd.to_datetime(["2026-12-01 20:00", "2026-12-01 21:00", "2026-12-01 22:00"])
    path = tmp_path / "serie.csv.gz"
    pd.DataFrame({"h": hours[:2], "sat": [0.1, 0.2]}).to_csv(path, index=False)
    joined = sat.join_series(pd.DataFrame({"h": hours[1:], "sat": [0.8, 0.9]}), path)
    assert joined.h.tolist() == hours.tolist() and joined.sat.tolist() == [0.1, 0.8, 0.9]


def test_it_stops_asking_when_the_service_is_down(tmp_path, monkeypatch):
    asked = []

    class Down(dict):
        def __getitem__(self, slot):
            asked.append(slot)
            return Answer(status=503)

    _fake_service(monkeypatch, Down())
    slots = [SLOT + dt.timedelta(minutes=15 * k) for k in range(200)]
    with pytest.raises(SystemExit, match="INCOMPLETO"):
        sat.fetch(slots, tmp_path / "clm.sqlite")
    assert len(set(asked)) < 2 * sat.MAX_CONSECUTIVE_FAILURES


def test_hours_join_several_downloads_without_counting_a_slot_twice(tmp_path, monkeypatch):
    pytest.importorskip("pandas")
    hour = SLOT.replace(minute=0)
    half = [hour + dt.timedelta(minutes=m) for m in (15, 45)]
    _fake_service(monkeypatch, {half[0]: Answer(picture(WHITE), served=half[0]),
                                half[1]: Answer(picture(GREEN), served=half[1])})
    sat.fetch(half, tmp_path / "a.sqlite")
    sat.fetch(half[:1], tmp_path / "b.sqlite")
    table = sat.hourly_cover([tmp_path / "a.sqlite", tmp_path / "b.sqlite"])
    assert table.n_slots.tolist() == [2] and table.sat.tolist() == [0.5]
    assert table.h[0] == hour
