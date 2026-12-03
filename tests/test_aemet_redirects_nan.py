"""Revision externa de fetch_aemet: redirecciones, forma de la URL de datos y NaN."""
from __future__ import annotations

import pytest

from astroweather.workers import fetch_aemet


class _Resp:
    def __init__(self, cuerpo, status=200):
        self._cuerpo = cuerpo
        self.status_code = status
        self.encoding = None

    def json(self):
        return self._cuerpo


def _simula(monkeypatch, url_datos, status_datos=200, status_sobre=200):
    kws = []

    def get(url, **kw):
        kws.append((url, kw))
        if url.startswith(fetch_aemet.BASE):
            return _Resp({"estado": 200, "datos": url_datos}, status_sobre)
        return _Resp([{"ok": 1}], status_datos)
    monkeypatch.setattr(fetch_aemet.requests, "get", get)
    return kws


OK = "https://opendata.aemet.es/opendata/sh/abc"


def test_ningun_get_sigue_redirecciones(monkeypatch):
    kws = _simula(monkeypatch, OK)
    payload, _ = fetch_aemet._get("/x", "KEY")
    assert payload == [{"ok": 1}]
    assert len(kws) == 2
    assert all(kw.get("allow_redirects") is False for _, kw in kws)


def test_redireccion_en_el_segundo_get_se_rechaza(monkeypatch):
    _simula(monkeypatch, OK, status_datos=302)
    payload, nota = fetch_aemet._get("/x", "KEY")
    assert payload is None and nota


def test_redireccion_en_el_sobre_se_rechaza(monkeypatch):
    kws = _simula(monkeypatch, OK, status_sobre=301)
    payload, nota = fetch_aemet._get("/x", "KEY")
    assert payload is None and nota and len(kws) == 1


def test_error_http_en_datos_se_rechaza(monkeypatch):
    _simula(monkeypatch, OK, status_datos=500)
    payload, nota = fetch_aemet._get("/x", "KEY")
    assert payload is None and nota


@pytest.mark.parametrize("url", [
    "https://user@opendata.aemet.es/opendata/sh/abc",
    "https://@opendata.aemet.es/opendata/sh/abc",
    "https://user:pw@opendata.aemet.es/opendata/sh/abc",
    "https://opendata.aemet.es:8443/opendata/sh/abc",
    "https://sub.opendata.aemet.es/opendata/sh/abc",
    "https://evil.com\\@opendata.aemet.es/x",
    " https://opendata.aemet.es/opendata/sh/abc",
    "https://opendata.aemet.es/opendata/sh/abc ",
    "\thttps://opendata.aemet.es/opendata/sh/abc",
    "https://opendata.aemet.es/opendata/sh/abc\n",
    "https://opendata.aemet.es/opendata/sh/a\x00bc",
    "https://opendata.aemet.es/otra/ruta",
    "https://opendata.aemet.es/",
    "https://opendata.aemet.es/opendatax/sh/abc",
])
def test_url_de_datos_invalida(url):
    assert fetch_aemet._url_de_datos_valida(url) is False


@pytest.mark.parametrize("url", [
    OK,
    "HTTPS://OPENDATA.AEMET.ES/opendata/sh/abc",
    "https://opendata.aemet.es:443/opendata/sh/abc",
])
def test_url_de_datos_valida(url):
    assert fetch_aemet._url_de_datos_valida(url) is True


@pytest.mark.parametrize("v", ["nan", "NaN", "inf", "-inf", "Infinity", float("nan"), float("inf")])
def test_number_no_finito_es_none(v):
    assert fetch_aemet._number(v) is None


def test_number_normal():
    assert fetch_aemet._number("12,5") == 12.5
    assert fetch_aemet._number("Ip") == 0.0
    assert fetch_aemet._number(None) is None
    assert fetch_aemet._number("abc") is None
