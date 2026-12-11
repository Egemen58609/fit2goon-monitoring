"""
audit - beveiligingslogboek.

Elke login (gelukt of mislukt), elke wijziging in gebruikers of agent-sleutels
en elk geweigerd agent-bericht wordt vastgelegd in de tabel security_events
én in logs/server.log. Admins zien de laatste gebeurtenissen op /security.

Gebruik:
    import audit
    audit.log_event("LOGIN_OK", username="sebas", source_ip="192.168.88.10")
"""
from datetime import datetime

import database
from logger import log

#: Soorten gebeurtenissen die als waarschuwing (WARNING) gelogd worden.
WARNING_TYPES = {"LOGIN_FAIL", "LOGIN_LOCKED", "AGENT_REJECTED", "CSRF_FAIL", "ACCESS_DENIED"}


def log_event(event_type, username=None, source_ip=None, detail=""):
    """Leg een beveiligingsgebeurtenis vast in de database en in het logbestand.

    Een databasefout wordt alleen gelogd, zodat de applicatie niet crasht.

    :param event_type: korte code, bijv. LOGIN_OK, LOGIN_FAIL, AGENT_REJECTED
    :param username: gebruiker of agent-hostname waar het om gaat
    :param source_ip: IP-adres waar het verzoek vandaan kwam
    :param detail: korte uitleg (max 255 tekens)
    """
    level = log.warning if event_type in WARNING_TYPES else log.info
    level("SECURITY %s user=%s ip=%s %s", event_type, username, source_ip, detail)
    try:
        with database.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO security_events (event_time, event_type, username, source_ip, detail) "
                "VALUES (%s,%s,%s,%s,%s)",
                (datetime.now().replace(microsecond=0), event_type,
                 (username or "")[:100], source_ip, (detail or "")[:255]),
            )
    except Exception as e:   # logboek mag de app nooit laten crashen
        log.error("Kon security event niet opslaan: %s", e)


def recent_events(limit=100):
    """Geef de laatste beveiligingsgebeurtenissen, nieuwste eerst.

    :param limit: maximaal aantal rijen
    :return: lijst met dicts
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM security_events ORDER BY id DESC LIMIT %s", (int(limit),))
        return cur.fetchall()
