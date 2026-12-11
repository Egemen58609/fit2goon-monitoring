"""
formatting - kleine hulpfuncties voor de weergave op de website.

Gebruik:
    from formatting import fmt_uptime, is_online
    fmt_uptime(93784)  # '1d 2u 3m'
"""
from datetime import datetime, timedelta

import config


def fmt_uptime(sec):
    """Zet seconden om naar leesbare tekst.

    >>> fmt_uptime(93784)
    '1d 2u 3m'
    >>> fmt_uptime(3700)
    '1u 1m'

    :param sec: aantal seconden (of None)
    :return: str, bijv. '1d 2u 3m', of '-' als er geen waarde is
    """
    if sec is None:
        return "-"
    sec = int(sec)
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m, _ = divmod(rem, 60)
    return f"{d}d {h}u {m}m" if d else f"{h}u {m}m"


def is_online(last_seen):
    """Bepaal of een agent online is.

    :param last_seen: datetime van de laatste meting (of None)
    :return: True als de laatste meting jonger is dan config.ONLINE_SECONDS
    """
    return last_seen is not None and datetime.now() - last_seen < timedelta(seconds=config.ONLINE_SECONDS)
