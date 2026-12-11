"""Tests voor de grafiekpagina's en -routes in web.py (zonder echte database)."""
import pytest

import database
import web

PNG_HEADER = b"\x89PNG\r\n\x1a\n"

CHART_URLS = [
    "/grafieken",
    "/chart/overview/current.png",
    "/chart/overview/cpu.png",
    "/chart/agent/rocky1/usage.png",
]


@pytest.mark.parametrize("url", CHART_URLS)
def test_grafieken_alleen_na_inloggen(client, url):
    """Zonder login stuurt de server je door naar /login (geen data zonder sessie)."""
    r = client.get(url)
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


@pytest.mark.parametrize("url", [
    "/chart/overview/current.png", "/chart/overview/cpu.png", "/chart/overview/mem.png",
    "/chart/agent/rocky1/usage.png", "/chart/agent/rocky1/network.png", "/chart/agent/rocky1/load.png",
])
def test_grafiek_is_png_en_niet_gecachet(logged_in, url):
    r = logged_in.get(url)
    assert r.status_code == 200
    assert r.mimetype == "image/png"
    assert r.data.startswith(PNG_HEADER)
    assert "no-store" in r.headers["Cache-Control"]


def test_onbekende_soort_geeft_404(logged_in):
    assert logged_in.get("/chart/agent/rocky1/hack.png").status_code == 404
    assert logged_in.get("/chart/overview/hack.png").status_code == 404


def test_agent_zonder_data_geeft_toch_png(logged_in):
    r = logged_in.get("/chart/agent/onbekend/usage.png")
    assert r.status_code == 200
    assert r.data.startswith(PNG_HEADER)


def test_grafiekenpagina_toont_live_grafieken(logged_in):
    r = logged_in.get("/grafieken")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert html.count('class="live-chart"') >= 3
    assert "rocky1" in html and "nextcloud01" in html


@pytest.mark.parametrize("asked, expected", [("99999", 1440), ("1", 5), ("abc", 60), ("360", 360)])
def test_periode_wordt_begrensd(logged_in, monkeypatch, asked, expected):
    """Een gebruiker kan via ?minutes= de database niet laten zoeken over jaren data."""
    seen = {}

    def fake_series(host, minutes):
        seen["minutes"] = minutes
        return []
    monkeypatch.setattr(database, "get_series", fake_series)
    logged_in.get(f"/chart/agent/rocky1/usage.png?minutes={asked}")
    assert seen["minutes"] == expected


def test_security_headers_ook_op_grafieken(logged_in):
    r = logged_in.get("/chart/overview/current.png")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_ranges_zijn_oplopend():
    minutes = [m for _, m in web.RANGES]
    assert minutes == sorted(minutes)


def test_agentpagina_heeft_grafieken_en_periodekeuze(logged_in):
    html = logged_in.get("/agent/rocky1?minutes=360").get_data(as_text=True)
    assert html.count('class="live-chart"') == 3
    assert "minutes=360" in html
    assert 'class="active"' in html


def test_onbekende_agent_geeft_404(logged_in):
    assert logged_in.get("/agent/bestaat-niet").status_code == 404
