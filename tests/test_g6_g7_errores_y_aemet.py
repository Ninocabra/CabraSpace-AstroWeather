# -*- coding: utf-8 -*-
"""G6 y G7 de la auditoria del 02-12-2026.

G6: el texto crudo de una excepcion no se publica. Puede llevar rutas del
runner, URLs con claves en la query o cuerpos de respuesta de un tercero, y los
JSON van a un repo publico. En el JSON, solo el NOMBRE del tipo; el detalle, al
log.

G7: antes de pedir la URL `datos` que devuelve AEMET hay que comprobar que es
https y que el host es el de AEMET: el sobre viene de un tercero y el siguiente
GET lo hace el runner, con red.
"""

from __future__ import annotations

import datetime as dt
import logging

import pytest

import astroweather.nightview as nightview
from astroweather import health
from astroweather.workers import fetch_aemet

SECRETO = "C:\\runner\\_work\\token=ghp_SECRETO123 /home/runner/clave"


def test_clouds_error_publica_solo_el_tipo_y_el_detalle_va_al_log(monkeypatch, caplog):
    def revienta(site):
        raise RuntimeError(SECRETO)
    monkeypatch.setattr(nightview, "fetch_cloud_grid", revienta)
    with caplog.at_level(logging.WARNING):
        salida = nightview.build()
    assert salida["clouds_available"] is False
    assert salida["clouds_error"] == "RuntimeError"
    assert "SECRETO" not in str(salida["clouds_error"])
    # el detalle NO se pierde: esta en el log
    assert any("SECRETO123" in r.getMessage() for r in caplog.records)


def test_health_guard_publica_solo_el_tipo_y_el_detalle_va_al_log(tmp_path, monkeypatch, caplog):
    import astroweather.nightscore as nightscore

    def revienta(root):
        raise ValueError(SECRETO)
    monkeypatch.setattr(nightscore, "latest_scores", revienta)
    with caplog.at_level(logging.WARNING):
        bloque = health.compute(tmp_path, dt.datetime(2026, 12, 2, 22, 0, tzinfo=dt.timezone.utc))
    nota = bloque["nota"]
    assert nota["nivel"] == "aviso"
    assert "ValueError" in nota["motivo"]
    assert "SECRETO" not in nota["motivo"]
    assert any("SECRETO123" in r.getMessage() for r in caplog.records)


# --- G7 -----------------------------------------------------------------------

class _Resp:
    def __init__(self, cuerpo):
        self._cuerpo = cuerpo
        self.encoding = None

    def json(self):
        return self._cuerpo


def _simula(monkeypatch, url_datos):
    llamadas = []

    def get(url, **kw):
        assert kw.get("allow_redirects") is False, "G7: no se siguen redirecciones"
        llamadas.append(url)
        if url.startswith(fetch_aemet.BASE):
            return _Resp({"estado": 200, "datos": url_datos})
        return _Resp([{"ok": 1}])
    monkeypatch.setattr(fetch_aemet.requests, "get", get)
    return llamadas


def test_url_de_datos_legitima_se_sigue(monkeypatch):
    llamadas = _simula(monkeypatch, "https://opendata.aemet.es/opendata/sh/abc123")
    payload, nota = fetch_aemet._get("/x", "KEY")
    assert payload == [{"ok": 1}] and nota == ""
    assert len(llamadas) == 2


@pytest.mark.parametrize("url", [
    "http://opendata.aemet.es/opendata/sh/abc",          # sin TLS
    "https://evil.example.com/opendata/sh/abc",          # otro host
    "https://opendata.aemet.es.evil.com/x",              # sufijo enganoso
    "https://user@evil.com/x",
    "https://user@opendata.aemet.es/opendata/sh/abc",    # userinfo
    "https://@opendata.aemet.es/opendata/sh/abc",        # userinfo vacio
    "https://opendata.aemet.es:8443/opendata/sh/abc",    # puerto
    "https://sub.opendata.aemet.es/opendata/sh/abc",     # subdominio
    "https://evil.com\\@opendata.aemet.es/x",            # barra invertida
    "https://evil.com/?h=opendata.aemet.es",
    "file:///etc/passwd",
    "",
    None,
    123,
])
def test_url_de_datos_ajena_no_se_pide(monkeypatch, url):
    llamadas = _simula(monkeypatch, url)
    payload, nota = fetch_aemet._get("/x", "KEY")
    assert payload is None and nota
    assert len(llamadas) == 1, "no debe hacerse el segundo GET"


def test_url_de_datos_mayusculas_es_valida(monkeypatch):
    llamadas = _simula(monkeypatch, "HTTPS://OPENDATA.AEMET.ES/opendata/sh/abc")
    payload, _ = fetch_aemet._get("/x", "KEY")
    assert payload == [{"ok": 1}] and len(llamadas) == 2
