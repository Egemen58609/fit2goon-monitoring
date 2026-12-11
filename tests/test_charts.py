"""Tests voor charts.py: worden er echte PNG-afbeeldingen gemaakt?"""
from datetime import datetime, timedelta

import pytest

import charts
from conftest import FAKE_AGENTS, make_rows

PNG_HEADER = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("kind", charts.AGENT_KINDS)
def test_agent_chart_geeft_png(kind):
    png = charts.agent_chart(make_rows(), kind, "rocky1")
    assert png.startswith(PNG_HEADER)
    assert len(png) > 5000  # echte grafiek, niet een leeg plaatje


def test_agent_chart_zonder_data_geeft_melding():
    png = charts.agent_chart([], "usage", "rocky1")
    assert png.startswith(PNG_HEADER)


def test_onbekende_grafiek_geeft_fout():
    with pytest.raises(ValueError):
        charts.agent_chart(make_rows(), "bestaat-niet", "rocky1")


def test_load_grafiek_zonder_load_average_windows():
    rows = [dict(r, load_1min=None) for r in make_rows()]
    assert charts.agent_chart(rows, "load", "MSI").startswith(PNG_HEADER)


def test_overview_current_chart():
    assert charts.overview_current_chart(FAKE_AGENTS).startswith(PNG_HEADER)


def test_overview_current_chart_zonder_metingen():
    agents = [dict(a, measured_at=None) for a in FAKE_AGENTS]
    assert charts.overview_current_chart(agents).startswith(PNG_HEADER)


@pytest.mark.parametrize("field", ["cpu_percent", "mem_percent"])
def test_overview_history_chart(field):
    rows = [dict(r, hostname=h) for h in ("a", "b") for r in make_rows()]
    assert charts.overview_history_chart(rows, field).startswith(PNG_HEADER)


def test_net_rate_reset_na_herstart_geeft_geen_negatieve_waarde():
    t = datetime(2026, 12, 11, 12, 0, 0)
    rows = [{"measured_at": t, "net_recv_mb": 500},
            {"measured_at": t + timedelta(seconds=60), "net_recv_mb": 2}]
    assert charts.net_rate(rows, "net_recv_mb") == [None, None]


def test_net_rate_ontbrekende_waarde():
    t = datetime(2026, 12, 11, 12, 0, 0)
    rows = [{"measured_at": t, "net_recv_mb": None},
            {"measured_at": t + timedelta(seconds=30), "net_recv_mb": 10}]
    assert charts.net_rate(rows, "net_recv_mb") == [None, None]
