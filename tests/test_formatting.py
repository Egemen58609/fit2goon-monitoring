"""Tests voor formatting.py."""
from datetime import datetime, timedelta

import config
from formatting import fmt_uptime, is_online


def test_uptime_zonder_waarde():
    assert fmt_uptime(None) == "-"


def test_uptime_minder_dan_een_dag():
    assert fmt_uptime(3 * 3600 + 5 * 60) == "3u 5m"


def test_online_en_offline():
    assert is_online(datetime.now())
    assert not is_online(datetime.now() - timedelta(seconds=config.ONLINE_SECONDS + 5))
    assert not is_online(None)
