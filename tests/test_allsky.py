"""Tests de la allsky de AstroCamp (29-08-2026).

Lo que hay que proteger aqui no es el parseo, es lo que el proveedor NO manda:
las series vienen etiquetadas `"HH:MM:SS"`, sin fecha y sin zona. Si la
reconstruccion se equivoca al cruzar la medianoche, la serie queda desplazada un
dia entero y nadie se entera hasta que alguien intente cruzarla con el TESS.
"""

import datetime as dt
import math

import pytest

from astroweather.workers import fetch_allsky

UTC = dt.timezone.utc


def _payload(sqm, stars=None):
    datos = {"sqm": [{"x": x, "y": y} for x, y in sqm]}
    if stars is not None:
        datos["stars"] = [{"x": x, "y": y} for x, y in stars]
    return {"chart_data": datos, "message": ""}


def _iso(moments):
    return [m.strftime("%Y-%m-%d %H:%M:%S") for m in moments]


def test_the_labels_are_utc():
    """Dos descargas REALES del archivo, una de verano y otra de invierno.

    Hasta el 23-12-2026 las etiquetas se leian en hora de Madrid y la serie quedaba
    2 h (o 1 h) adelantada. Los tests de entonces inventaban las etiquetas ya en hora
    local, asi que daban la razon al fallo.
    """
    summer = fetch_allsky._timestamps(
        ["12:03:45", "12:04:00"], dt.datetime(2026, 8, 29, 12, 4, 15, tzinfo=UTC))
    winter = fetch_allsky._timestamps(
        ["12:12:03", "12:12:18"], dt.datetime(2026, 12, 20, 12, 12, 22, tzinfo=UTC))

    assert _iso(summer) == ["2026-08-29 12:03:45", "2026-08-29 12:04:00"]
    assert _iso(winter) == ["2026-12-20 12:12:03", "2026-12-20 12:12:18"]
    assert all(m.utcoffset() == dt.timedelta(0) for m in summer + winter)


@pytest.mark.parametrize("retrieved, last", [
    # 00:31 y 01:59 de Madrid en verano; 00:01 y 00:59 en invierno. Aqui es donde la
    # fecha LOCAL ya es la del dia siguiente y las filas salian fechadas en el futuro.
    (dt.datetime(2026, 9, 1, 22, 31, 15, tzinfo=UTC), "22:31:03"),
    (dt.datetime(2026, 9, 1, 23, 59, 50, tzinfo=UTC), "23:59:44"),
    (dt.datetime(2026, 12, 5, 23, 1, 55, tzinfo=UTC), "23:01:44"),
    (dt.datetime(2026, 12, 5, 23, 59, 50, tzinfo=UTC), "23:59:44"),
])
def test_after_local_midnight_nothing_is_dated_in_the_future(retrieved, last):
    moments = fetch_allsky._timestamps(["20:00:00", last], retrieved)

    assert all(m <= retrieved for m in moments)
    assert moments[-1].date() == retrieved.date()
    assert retrieved - moments[-1] < dt.timedelta(minutes=1)


def test_a_series_that_crosses_midnight():
    """La hora SUBE al ir hacia atras: se ha cruzado la medianoche, y solo una vez."""
    moments = fetch_allsky._timestamps(
        ["23:58:00", "23:59:00", "00:00:00", "01:00:00", "02:29:00"],
        dt.datetime(2026, 8, 30, 2, 29, 20, tzinfo=UTC))

    assert _iso(moments) == ["2026-08-29 23:58:00", "2026-08-29 23:59:00",
                             "2026-08-30 00:00:00", "2026-08-30 01:00:00",
                             "2026-08-30 02:29:00"]
    assert moments == sorted(moments), "la serie tiene que quedar creciente"


def test_the_last_label_can_belong_to_yesterday():
    """Recogida 5 s despues de la medianoche UTC, ultimo fotograma de antes."""
    moments = fetch_allsky._timestamps(
        ["23:59:30", "23:59:45"], dt.datetime(2026, 12, 6, 0, 0, 5, tzinfo=UTC))
    assert _iso(moments) == ["2026-12-05 23:59:30", "2026-12-05 23:59:45"]


def test_a_server_clock_slightly_ahead_does_not_cost_a_day():
    """`retrieved_at` se sella ANTES de pedir: el ultimo punto puede ser posterior."""
    same_day = fetch_allsky._timestamps(
        ["10:00:00", "10:00:15"], dt.datetime(2026, 9, 3, 10, 0, 10, tzinfo=UTC))
    across = fetch_allsky._timestamps(
        ["23:59:50", "00:00:05"], dt.datetime(2026, 9, 3, 23, 59, 58, tzinfo=UTC))
    assert _iso(same_day) == ["2026-09-03 10:00:00", "2026-09-03 10:00:15"]
    assert _iso(across) == ["2026-09-03 23:59:50", "2026-09-04 00:00:05"]


def test_two_labels_out_of_order_do_not_move_the_rest_a_day():
    """Un ajuste de reloj de segundos no es una medianoche."""
    moments = fetch_allsky._timestamps(
        ["10:00:00", "10:00:16", "10:00:15", "10:00:30"],
        dt.datetime(2026, 9, 3, 10, 0, 40, tzinfo=UTC))
    assert {m.date() for m in moments} == {dt.date(2026, 9, 3)}


@pytest.mark.parametrize("change_day", [dt.date(2026, 10, 25), dt.date(2027, 3, 28)])
def test_the_clock_change_leaves_the_series_alone(change_day):
    """Octubre repite una hora local y marzo se la salta; en UTC no pasa nada."""
    start = dt.datetime(change_day.year, change_day.month, change_day.day, tzinfo=UTC)
    truth = [start - dt.timedelta(hours=1) + dt.timedelta(minutes=5 * i) for i in range(60)]
    moments = fetch_allsky._timestamps([t.strftime("%H:%M:%S") for t in truth],
                                       truth[-1] + dt.timedelta(seconds=9))
    assert moments == truth


def test_a_stopped_camera_keeps_its_old_hour():
    """Ultimo fotograma de hace cuatro horas: es viejo, no de otro dia."""
    moments = fetch_allsky._timestamps(
        ["18:00:00", "18:30:00"], dt.datetime(2026, 9, 3, 22, 30, tzinfo=UTC))
    assert _iso(moments) == ["2026-09-03 18:00:00", "2026-09-03 18:30:00"]


@pytest.mark.parametrize("retrieved, offset_h", [
    (dt.datetime(2026, 12, 20, 12, 12, 22, tzinfo=UTC), 1),
    (dt.datetime(2026, 7, 20, 23, 30, 0, tzinfo=UTC), 2),
])
def test_a_server_that_moves_to_local_time_is_refused_not_guessed(retrieved, offset_h):
    label = (retrieved + dt.timedelta(hours=offset_h, seconds=-10)).strftime("%H:%M:%S")
    with pytest.raises(ValueError, match="huso"):
        fetch_allsky._timestamps([label], retrieved)


def test_a_refused_download_keeps_its_raw(tmp_path, monkeypatch):
    """Rechazar no puede ser perder: el crudo se guarda antes de interpretarlo."""
    now = dt.datetime(2026, 12, 20, 12, 12, 22, tzinfo=UTC)
    monkeypatch.setattr(fetch_allsky, "utcnow", lambda: now)
    monkeypatch.setattr(fetch_allsky, "fetch", lambda window_s: _payload([("13:12:10", 5000.0)]))
    with pytest.raises(ValueError):
        fetch_allsky.run(root=tmp_path)
    assert len(list((tmp_path / "raw").rglob("*.json.gz"))) == 1
    assert not (tmp_path / "measurements").exists()


def test_an_unreadable_label_is_a_hole_not_a_crash():
    moments = fetch_allsky._timestamps(
        ["10:00:00", None, "ayer", "10:01:00"], dt.datetime(2026, 9, 3, 10, 1, 5, tzinfo=UTC))
    assert [m is None for m in moments] == [False, True, True, False]


def test_the_adu_becomes_an_instrumental_magnitude_and_says_so():
    """El `sqm` del panel son cuentas, no mag/arcsec2. Publicarlo como si lo
    fuera seria inventarse el punto cero, que es justo lo que se investiga."""
    descarga = dt.datetime(2026, 8, 29, 10, 0, tzinfo=dt.timezone.utc)
    filas = fetch_allsky.to_rows(_payload([("09:59:45", 3230223.884)]), descarga)

    assert len(filas) == 1
    fila = filas[0]
    assert fila["sky_mag_raw"] == pytest.approx(-2.5 * math.log10(3230223.884))
    assert "zero_point_arbitrario" in fila["quality_flags"]
    assert fila["instrument_type"] == "ALLSKY"
    assert fila["instrument_id"] != "stars289", "no confundirla con el fotometro"


def test_a_dead_reading_is_dropped_not_stored_as_zero():
    """Un cero en el ADU no es un cielo infinitamente oscuro, es un hueco."""
    descarga = dt.datetime(2026, 8, 29, 10, 0, tzinfo=dt.timezone.utc)
    filas = fetch_allsky.to_rows(
        _payload([("09:58:00", 0.0), ("09:59:00", None), ("09:59:30", 2500000.0)]),
        descarga)

    assert len(filas) == 1


def test_the_star_count_travels_with_its_reading():
    """Es verdad de nubes independiente del modelo y del fotometro."""
    descarga = dt.datetime(2026, 8, 29, 22, 0, tzinfo=dt.timezone.utc)
    filas = fetch_allsky.to_rows(
        _payload([("21:59:00", 120000.0), ("21:59:30", 118000.0)],
                 stars=[("21:59:00", 412), ("21:59:30", 0)]),
        descarga)

    assert [f["star_count"] for f in filas] == [412, 0]


def test_the_measured_ceiling_is_written_down_not_guessed():
    """4.612 puntos y 19,2 h: medido pidiendo 6 h, 24 h, 72 h y 720 h. La
    ventana por defecto tiene que caber con solape dentro de ese tope."""
    assert fetch_allsky.MEASURED_CAP_POINTS == 4612
    assert (fetch_allsky.DEFAULT_WINDOW_S / fetch_allsky.CADENCE_S
            < fetch_allsky.MEASURED_CAP_POINTS)

# ------------------------------------------- la hora del fotograma (21-09-2026)

class _Respuesta:
    def __init__(self, cabecera):
        self.headers = {"Last-Modified": cabecera} if cabecera else {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _con_cabecera(monkeypatch, cabecera):
    monkeypatch.setattr(fetch_allsky.urllib.request, "urlopen",
                        lambda *a, **k: _Respuesta(cabecera))


def test_la_hora_del_fotograma_sale_de_la_camara_y_en_utc(monkeypatch):
    """La unica razon de que esto exista: el proxy por el que la web ve la
    imagen sella con la hora en que la BAJO el, no con la de la exposicion."""
    _con_cabecera(monkeypatch, "Mon, 21 Sep 2026 16:46:57 GMT")

    cuando = fetch_allsky.frame_utc()

    assert cuando.isoformat() == "2026-09-21T16:46:57+00:00"
    assert cuando.tzinfo is not None, "sin zona no se puede comparar con nada"


def test_una_camara_que_no_contesta_no_inventa_una_hora(monkeypatch):
    """Callar es correcto; una hora inventada convierte una camara congelada en
    una camara que parece al dia."""
    def _revienta(*a, **k):
        raise OSError("sin ruta al host")
    monkeypatch.setattr(fetch_allsky.urllib.request, "urlopen", _revienta)

    assert fetch_allsky.frame_utc() is None


def test_sin_cabecera_tampoco(monkeypatch):
    _con_cabecera(monkeypatch, None)
    assert fetch_allsky.frame_utc() is None


def test_una_cabecera_ilegible_no_tumba_la_recogida(monkeypatch):
    _con_cabecera(monkeypatch, "ayer por la tarde")
    assert fetch_allsky.frame_utc() is None
