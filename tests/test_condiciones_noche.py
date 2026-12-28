"""De donde sale cada dato de los consejos: de la noche de la que se habla (28-12-2026)."""

import datetime as dt
from types import SimpleNamespace as NS

import pytest

from astroweather import webexport
from astroweather.queries import night_surface
from astroweather.site import NERPIO

UTC = dt.timezone.utc
DUSK = dt.datetime(2026, 12, 28, 18, 30, tzinfo=UTC)


def _skies(alturas, paso=60, sol=-40.0):
    return [NS(t_utc=DUSK + dt.timedelta(minutes=paso * i), moon_altitude=a,
               predicted_mag=21.75 if a <= 0 else 19.0, is_night=sol < -18)
            for i, a in enumerate(alturas)]


def test_the_night_splits_at_moonrise():
    luna = webexport._partir_por_luna(_skies([-30, -20, -10, -1, 10, 30, 40]))
    assert luna["moonless"] == (DUSK, DUSK + dt.timedelta(hours=3))
    assert luna["moonless_hours"] == 3.0
    assert (luna["sky_dark"], luna["sky_moon"]) == (21.75, 19.0)


def test_it_takes_the_longest_moonless_run_not_the_sum():
    """Una Luna de verano sale y se pone dentro de la noche: dos tramos."""
    luna = webexport._partir_por_luna(_skies([-5, -1, 10, 20, 5, -5, -10, -20, -30]))
    assert luna["moonless_hours"] == 3.0
    assert luna["moonless"][0] == DUSK + dt.timedelta(hours=5)


@pytest.mark.parametrize("alturas,arriba", [([-30, -20, -5], False), ([10, 30, 50], True)])
def test_a_night_all_of_one_kind_has_nothing_to_split(alturas, arriba):
    luna = webexport._partir_por_luna(_skies(alturas))
    assert luna["moonless"] is None and luna["moon_up"] is arriba


def test_a_moon_up_only_in_twilight_does_not_count():
    cielo = _skies([20], sol=-10.0) + _skies([-5, -10, -20])
    assert webexport._partir_por_luna(cielo)["moon_up"] is False


def _sensor(**kw):
    base = dict(rh_out=95.0, dew_margin=0.5, wind_ms=12.0, meteo_fresh=True)
    return lambda site=None: NS(**{**base, **kw})


PREVISTA = {"humidity": 50.0, "dew_margin": 6.0, "wind": 3.0}


@pytest.fixture
def prevista(monkeypatch):
    monkeypatch.setattr(webexport, "night_surface", lambda *a, **k: dict(PREVISTA))


def _alrededor_de_ahora(horas):
    ahora = dt.datetime.now(UTC) + dt.timedelta(hours=horas)
    return [NS(t_utc=ahora + dt.timedelta(hours=h), is_night=True) for h in range(-2, 3)]


def test_tomorrow_never_carries_the_sensor_of_now(monkeypatch, prevista):
    monkeypatch.setattr(webexport.site_now, "fetch", _sensor())
    assert webexport._superficie([], _alrededor_de_ahora(24), NERPIO, None) == PREVISTA


def test_the_night_under_way_listens_to_the_sensor(monkeypatch, prevista):
    monkeypatch.setattr(webexport.site_now, "fetch", _sensor(dew_margin=9.0))
    dato = webexport._superficie([], _alrededor_de_ahora(0), NERPIO, None)
    assert dato["humidity"] == 95.0 and dato["wind"] == 12.0
    assert dato["dew_margin"] == 6.0          # lo peor que queda manda


@pytest.mark.parametrize("malo", [dict(meteo_fresh=False),
                                  dict(rh_out=None, dew_margin=None, wind_ms=None),
                                  dict(rh_out=float("nan"), dew_margin=None, wind_ms=-3.0)])
def test_a_stale_or_broken_sensor_leaves_the_forecast(monkeypatch, prevista, malo):
    monkeypatch.setattr(webexport.site_now, "fetch", _sensor(**malo))
    assert webexport._superficie([], _alrededor_de_ahora(0), NERPIO, None) == PREVISTA


def test_without_an_archive_the_surface_is_unknown_not_invented(tmp_path):
    assert night_surface(DUSK, DUSK + dt.timedelta(hours=9), root=tmp_path) == {
        "humidity": None, "dew_margin": None, "wind": None}


def _con_filas(monkeypatch, filas):
    from astroweather import queries
    conexion = NS(execute=lambda *a, **k: NS(fetchall=lambda: filas))
    monkeypatch.setattr(queries, "connect", lambda root=None: conexion)


def test_the_forecast_loses_its_local_bias(monkeypatch):
    """El modelo da 8 puntos de mas de humedad, 2 grados de menos de margen y la mitad
    del viento; el sesgo se mide solo con horas de NOCHE y anteriores."""
    filas = []
    for d in range(1, 13):
        for h in (20, 21, 22, 23, 0, 1, 2, 3, 12):
            t = dt.datetime(2026, 12, 12, h, tzinfo=UTC) + dt.timedelta(days=d)
            torcido = 40.0 if h == 12 else 8.0
            filas.append((t, 60.0 + torcido, 3.0, 2.0, 60.0, 5.0, 4.0))
    noche = [(DUSK + dt.timedelta(hours=i), 70.0, 4.0 - i, 2.5, None, None, None)
             for i in range(3)]
    filas = [f for f in filas if f[0] < DUSK] + noche
    _con_filas(monkeypatch, filas)
    dato = night_surface(DUSK, DUSK + dt.timedelta(hours=9))
    assert dato == {"humidity": 62.0, "dew_margin": 4.0, "wind": 4.5}


def test_with_few_pairs_nothing_is_corrected_nor_published(monkeypatch):
    noche = [(DUSK, 70.0, 4.0, 2.5, None, None, None)]
    _con_filas(monkeypatch, noche)
    assert set(night_surface(DUSK, DUSK + dt.timedelta(hours=9)).values()) == {None}


def test_planets_only_count_with_the_sun_down():
    """El 28-12-2026 se publico "Venus (70°)": esta a 37° como mucho, y de dia."""
    from astroweather.ephem import night_for
    noche = night_for(DUSK, NERPIO)
    nombres = {p[0]: p[1] for p in
               webexport._planetas_de_noche(noche.adaptive_hours(10, 30), NERPIO)}
    assert nombres["Marte"] == pytest.approx(63, abs=1.5)
    assert nombres["Júpiter"] == pytest.approx(65, abs=1.5)
    assert "Venus" not in nombres      # sube a 37°, pero con el Sol fuera


def test_the_surface_query_runs_against_a_real_archive(tmp_path):
    """Las otras pruebas sustituyen la conexion: esta ejecuta el SQL sobre Parquet."""
    import duckdb
    (tmp_path / "forecasts").mkdir()
    (tmp_path / "measurements").mkdir()
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    horas = """SELECT TIMESTAMPTZ '2026-12-10 00:00:00+00' + to_hours(CAST(i AS INTEGER)) AS h
               FROM range(0, 480) r(i)"""
    con.execute(f"""COPY (
        SELECT 'nerpio' AS site_id, 'ecmwf_ifs' AS model, CAST(NULL AS INTEGER) AS member,
               date_trunc('day', h) AS run_utc, h AS valid_utc, h AS retrieved_at,
               70.0 AS rh2m, 8.0 AS t2m, 4.0 AS td2m, 2.0 AS wind10m FROM ({horas}))
        TO '{(tmp_path / "forecasts" / "f.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'nerpio' AS site_id, 'astrocamp_meteo' AS source, 'meteo' AS instrument_id,
               'METEO' AS instrument_type, h AS t_utc, 1 AS pipeline_version,
               h AS retrieved_at, 60.0 AS rh, 8.0 AS t2m, 2.0 AS dew_point, 5.0 AS wind,
               CAST(NULL AS DOUBLE) AS sky_mag_raw, CAST(NULL AS DOUBLE) AS t_sky_ir,
               TRUE AS roof_open FROM ({horas}) WHERE h < TIMESTAMPTZ '{DUSK.isoformat()}')
        TO '{(tmp_path / "measurements" / "m.parquet").as_posix()}' (FORMAT PARQUET)""")
    dato = night_surface(DUSK, DUSK + dt.timedelta(hours=9), "nerpio", tmp_path)
    assert dato == {"humidity": 60.0, "dew_margin": 6.0, "wind": 5.0}


def _archivo_empatado(tmp_path, orden):
    """Cuatro modelos y dos fuentes de aerosol con la MISMA etiqueta de pasada."""
    import duckdb
    (tmp_path / "forecasts").mkdir(parents=True)
    (tmp_path / "measurements").mkdir()
    con = duckdb.connect()
    con.execute("SET TimeZone = 'UTC'")
    viento = {"ecmwf_ifs025": 10.0, "gfs_seamless": 30.0, "icon_seamless": 20.0,
              "meteofrance_seamless": 40.0}
    filas = [f"('{m}', {v}, NULL, NULL)" for m, v in viento.items()]
    filas += ["('cams_ads', NULL, 0.30, 0.20)", "('cams_openmeteo', NULL, 0.10, NULL)"]
    filas = ", ".join(filas[::orden])
    con.execute(f"""COPY (
        SELECT 'nerpio' AS site_id, model, CAST(NULL AS INTEGER) AS member,
               TIMESTAMPTZ '2026-12-28 00:00:00+00' AS run_utc,
               TIMESTAMPTZ '2026-12-28 18:00:00+00' + to_hours(CAST(i AS INTEGER)) AS valid_utc,
               TIMESTAMPTZ '2026-12-28 06:00:00+00' AS retrieved_at,
               CAST(v AS DOUBLE) AS v200, CAST(v AS DOUBLE) AS v250, CAST(v AS DOUBLE) AS v300,
               CAST(t AS DOUBLE) AS aod_total, CAST(d AS DOUBLE) AS aod_dust
        FROM range(0, 12) r(i), (VALUES {filas}) AS f(model, v, t, d))
        TO '{(tmp_path / "forecasts" / "f.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (
        SELECT 'nerpio' AS site_id, 'x' AS instrument_id, 'TESS' AS instrument_type,
               TIMESTAMPTZ '2026-12-28 18:00:00+00' AS t_utc, 1 AS pipeline_version,
               TIMESTAMPTZ '2026-12-28 18:00:00+00' AS retrieved_at,
               21.0 AS sky_mag_raw, 1.0 AS t_sky_ir, TRUE AS roof_open)
        TO '{(tmp_path / "measurements" / "m.parquet").as_posix()}' (FORMAT PARQUET)""")


@pytest.mark.parametrize("orden", [1, -1])
def test_tied_runs_are_broken_the_same_way_every_time(tmp_path, orden):
    """`run_utc` es el dia: los cuatro modelos empatan, y ganaba uno al azar."""
    from astroweather.queries import night_inputs, night_series
    from astroweather.seeingterciles import nightly_jets
    _archivo_empatado(tmp_path, orden)
    fin = DUSK + dt.timedelta(hours=9)
    dato = night_inputs(DUSK, fin, "nerpio", tmp_path)
    assert (dato["jet_speed"], dato["jet_source"]) == (10.0, "ecmwf")
    assert (dato["aod_total"], dato["aod_dust"]) == (0.30, 0.20)
    serie = night_series(DUSK, fin, "nerpio", tmp_path)
    assert serie and {(h["jet_speed"], h["aod_total"]) for h in serie.values()} == {(10.0, 0.30)}
    assert set(nightly_jets(tmp_path, fin).values()) == {10.0}
