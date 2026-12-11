"""
database - alles wat met MariaDB te maken heeft: verbinding, tabellen en
de queries voor metingen.

Tabellen (allemaal InnoDB):
    agents           één rij per machine die data stuurt
    measurements     één rij per meting van een agent
    service_status   status van services per meting
    users            gebruikers van de website (Sprint 6)
    agent_keys       publieke sleutels van toegestane agents (Sprint 6)
    security_events  logboek van logins en geweigerde agent-berichten (Sprint 6)

Sprint 7: get_series en get_history_all leveren de data voor de grafieken.

Gebruik:
    import database
    database.init_db()
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1")
"""
from datetime import datetime

import pymysql

import config
from logger import log

#: CREATE TABLE-statements. Bestaande tabellen uit Sprint 5 blijven staan.
SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS agents (
        id           INT AUTO_INCREMENT PRIMARY KEY,
        hostname     VARCHAR(100) NOT NULL UNIQUE,
        os           VARCHAR(50),
        os_version   VARCHAR(150),
        ip_address   VARCHAR(45),
        first_seen   DATETIME NOT NULL,
        last_seen    DATETIME NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS measurements (
        id               BIGINT AUTO_INCREMENT PRIMARY KEY,
        agent_id         INT NOT NULL,
        measured_at      DATETIME NOT NULL,
        cpu_percent      DECIMAL(5,1),
        mem_percent      DECIMAL(5,1),
        mem_used_mb      INT,
        mem_total_mb     INT,
        disk_percent     DECIMAL(5,1),
        disk_free_gb     DECIMAL(10,1),
        uptime_seconds   BIGINT,
        load_1min        DECIMAL(6,2) NULL,
        process_count    INT,
        logged_in_users  INT,
        net_sent_mb      DECIMAL(12,1),
        net_recv_mb      DECIMAL(12,1),
        top_process      VARCHAR(100),
        INDEX idx_agent_time (agent_id, measured_at),
        CONSTRAINT fk_meas_agent FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS service_status (
        id              BIGINT AUTO_INCREMENT PRIMARY KEY,
        measurement_id  BIGINT NOT NULL,
        service_name    VARCHAR(100) NOT NULL,
        status          VARCHAR(30) NOT NULL,
        CONSTRAINT fk_svc_meas FOREIGN KEY (measurement_id) REFERENCES measurements(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id             INT AUTO_INCREMENT PRIMARY KEY,
        username       VARCHAR(50) NOT NULL UNIQUE,
        password_hash  VARCHAR(255) NOT NULL,
        role           ENUM('admin','viewer') NOT NULL DEFAULT 'viewer',
        created_at     DATETIME NOT NULL,
        last_login     DATETIME NULL,
        failed_logins  INT NOT NULL DEFAULT 0,
        locked_until   DATETIME NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS agent_keys (
        id              INT AUTO_INCREMENT PRIMARY KEY,
        hostname        VARCHAR(100) NOT NULL UNIQUE,
        public_key_pem  TEXT NOT NULL,
        fingerprint     CHAR(64) NOT NULL,
        enabled         TINYINT(1) NOT NULL DEFAULT 1,
        created_at      DATETIME NOT NULL,
        created_by      VARCHAR(50),
        last_used       DATETIME NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE IF NOT EXISTS security_events (
        id          BIGINT AUTO_INCREMENT PRIMARY KEY,
        event_time  DATETIME NOT NULL,
        event_type  VARCHAR(40) NOT NULL,
        username    VARCHAR(100),
        source_ip   VARCHAR(45),
        detail      VARCHAR(255),
        INDEX idx_time (event_time)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]

#: Numerieke velden die een agent kan meesturen.
NUMERIC_FIELDS = [
    "cpu_percent", "mem_percent", "mem_used_mb", "mem_total_mb", "disk_percent",
    "disk_free_gb", "uptime_seconds", "load_1min", "process_count",
    "logged_in_users", "net_sent_mb", "net_recv_mb",
]


def connect():
    """Open een nieuwe verbinding met MariaDB.

    Rijen komen terug als dict (kolomnaam -> waarde) en autocommit staat aan.

    :return: pymysql.connections.Connection
    """
    return pymysql.connect(
        host=config.DB_HOST, port=config.DB_PORT, user=config.DB_USER,
        password=config.DB_PASS, database=config.DB_NAME,
        cursorclass=pymysql.cursors.DictCursor, autocommit=True,
    )


def init_db():
    """Maak alle tabellen aan die nog niet bestaan (veilig om vaker te draaien)."""
    with connect() as conn, conn.cursor() as cur:
        for stmt in SCHEMA:
            cur.execute(stmt)
    log.info("Database %s op %s gecontroleerd, tabellen aanwezig", config.DB_NAME, config.DB_HOST)


def _to_number(value):
    """Zet een waarde om naar float, of None als dat niet kan."""
    try:
        return float(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None


def save_measurement(data, ip):
    """Sla één meting van een agent op.

    Maakt de agent aan als hij nog niet bestaat, anders wordt alleen
    last_seen bijgewerkt. Daarna komen de meting en de services erin.

    :param data: dict met de JSON van de agent (moet 'hostname' bevatten)
    :param ip: IP-adres van de agent
    :return: id van de nieuwe meting
    """
    now = datetime.now().replace(microsecond=0)
    hostname = str(data["hostname"])[:100]
    values = [_to_number(data.get(f)) for f in NUMERIC_FIELDS]

    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO agents (hostname, os, os_version, ip_address, first_seen, last_seen)
               VALUES (%s,%s,%s,%s,%s,%s)
               ON DUPLICATE KEY UPDATE os=VALUES(os), os_version=VALUES(os_version),
                   ip_address=VALUES(ip_address), last_seen=VALUES(last_seen)""",
            (hostname, data.get("os"), data.get("os_version"), ip, now, now),
        )
        cur.execute("SELECT id FROM agents WHERE hostname=%s", (hostname,))
        agent_id = cur.fetchone()["id"]

        # Kolomnamen komen uit de vaste lijst NUMERIC_FIELDS; de waarden gaan
        # altijd als parameter (%s) mee, dus geen SQL-injectie mogelijk.
        cols = ", ".join(NUMERIC_FIELDS)
        ph = ", ".join(["%s"] * len(NUMERIC_FIELDS))
        cur.execute(
            f"INSERT INTO measurements (agent_id, measured_at, {cols}, top_process) "  # nosec B608
            f"VALUES (%s, %s, {ph}, %s)",
            (agent_id, now, *values, (data.get("top_process") or "")[:100]),
        )
        meas_id = cur.lastrowid

        for s in data.get("services") or []:
            if isinstance(s, dict) and s.get("name"):
                cur.execute(
                    "INSERT INTO service_status (measurement_id, service_name, status) VALUES (%s,%s,%s)",
                    (meas_id, str(s["name"])[:100], str(s.get("status", "unknown"))[:30]),
                )
    return meas_id


def get_overview():
    """Haal alle agents op met hun laatste meting, de laatste 10 metingen en het totaal.

    :return: lijst met dicts, één per agent
    """
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT a.*, m.cpu_percent, m.mem_percent, m.disk_percent, m.uptime_seconds, m.measured_at
               FROM agents a
               LEFT JOIN measurements m ON m.id = (SELECT MAX(id) FROM measurements WHERE agent_id = a.id)
               ORDER BY a.hostname"""
        )
        agents = cur.fetchall()
        for a in agents:
            cur.execute("SELECT * FROM measurements WHERE agent_id=%s ORDER BY id DESC LIMIT 10", (a["id"],))
            a["recent"] = cur.fetchall()
            cur.execute("SELECT COUNT(*) AS n FROM measurements WHERE agent_id=%s", (a["id"],))
            a["total"] = cur.fetchone()["n"]
    return agents


def get_agent_detail(hostname):
    """Haal de details van één agent op.

    :param hostname: hostname van de agent
    :return: tuple (agent, rows, stats, services) of None als de agent niet bestaat
    """
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM agents WHERE hostname=%s", (hostname,))
        agent = cur.fetchone()
        if not agent:
            return None
        cur.execute("SELECT * FROM measurements WHERE agent_id=%s ORDER BY id DESC LIMIT 100", (agent["id"],))
        rows = cur.fetchall()
        cur.execute(
            """SELECT ROUND(AVG(cpu_percent),1) cpu_avg, MAX(cpu_percent) cpu_max,
                      ROUND(AVG(mem_percent),1) mem_avg, MAX(mem_percent) mem_max,
                      COUNT(*) n, MIN(measured_at) first_m
               FROM measurements WHERE agent_id=%s AND measured_at > NOW() - INTERVAL 1 DAY""",
            (agent["id"],),
        )
        stats = cur.fetchone()
        services = []
        if rows:
            cur.execute(
                "SELECT service_name, status FROM service_status WHERE measurement_id=%s ORDER BY service_name",
                (rows[0]["id"],),
            )
            services = cur.fetchall()
    return agent, rows, stats, services


#: Kolommen die de grafieken per agent nodig hebben.
SERIES_FIELDS = ("measured_at", "cpu_percent", "mem_percent", "disk_percent", "load_1min",
                 "process_count", "net_sent_mb", "net_recv_mb")


def get_series(hostname, minutes):
    """Metingen van één agent over de laatste minuten, oudste eerst (voor grafieken).

    :param hostname: hostname van de agent
    :param minutes: hoeveel minuten terug
    :return: lijst met dicts (leeg als de agent niet bestaat of geen metingen heeft)
    """
    # cols komt uit de vaste tuple SERIES_FIELDS, niet uit invoer van een gebruiker.
    # hostname en minutes gaan als parameter (%s) mee.
    cols = ", ".join("m." + f for f in SERIES_FIELDS)
    sql = (f"SELECT {cols} FROM measurements m JOIN agents a ON a.id = m.agent_id "  # nosec B608
           "WHERE a.hostname = %s AND m.measured_at > NOW() - INTERVAL %s MINUTE ORDER BY m.measured_at")
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, (hostname, int(minutes)))
        return cur.fetchall()


def get_history_all(minutes):
    """CPU en RAM van alle agents over de laatste minuten, oudste eerst.

    :param minutes: hoeveel minuten terug
    :return: lijst met dicts (hostname, measured_at, cpu_percent, mem_percent)
    """
    with connect() as conn, conn.cursor() as cur:
        cur.execute(
            """SELECT a.hostname, m.measured_at, m.cpu_percent, m.mem_percent
               FROM measurements m JOIN agents a ON a.id = m.agent_id
               WHERE m.measured_at > NOW() - INTERVAL %s MINUTE
               ORDER BY m.measured_at""",
            (int(minutes),),
        )
        return cur.fetchall()


def ping():
    """Controleer of de database bereikbaar is.

    :return: True als SELECT 1 lukt
    :raises pymysql.MySQLError: als de database niet bereikbaar is
    """
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT 1")
    return True
