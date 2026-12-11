"""
config - alle instellingen van de fit2goon monitoring server op één plek.

Waarden komen uit omgevingsvariabelen. Op de server staan ze in
/etc/monitoring/monitoring.env (alleen leesbaar voor root, chmod 600), zodat
wachtwoorden en sleutels niet meer in de broncode staan.

Gebruik:
    import config
    print(config.DB_HOST)
"""
import os

#: Map waarin dit bestand staat.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- database
#: Hostname of IP van de MariaDB-server.
DB_HOST = os.environ.get("DB_HOST", "localhost")
#: Poort van MariaDB.
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
#: Databasegebruiker van de monitoring-applicatie.
DB_USER = os.environ.get("DB_USER", "monitor")
#: Wachtwoord van de databasegebruiker (hoort in monitoring.env te staan).
DB_PASS = os.environ.get("DB_PASS", "")
#: Naam van de database.
DB_NAME = os.environ.get("DB_NAME", "monitoring")

# ---------------------------------------------------------------- webserver
#: Adres waarop de server luistert. 0.0.0.0 = alle netwerkkaarten, nodig omdat
#: de agents op andere machines in het LAN staan. De firewall op rocky1 laat
#: alleen poort 5000/tcp door en al het verkeer is HTTPS met login of handtekening.
LISTEN_HOST = os.environ.get("LISTEN_HOST", "0.0.0.0")  # nosec B104
#: Poort waarop de server luistert (HTTPS).
LISTEN_PORT = int(os.environ.get("LISTEN_PORT", "5000"))
#: TLS-certificaat van de server (ondertekend door de eigen CA, IP in subjectAltName).
TLS_CERT = os.environ.get("TLS_CERT", "/etc/monitoring/server.crt")
#: Private key die bij het TLS-certificaat hoort.
TLS_KEY = os.environ.get("TLS_KEY", "/etc/monitoring/server.key")
#: Geheime sleutel waarmee Flask de sessiecookie ondertekent.
SECRET_KEY = os.environ.get("SECRET_KEY", "")
#: Na zoveel minuten zonder activiteit moet je opnieuw inloggen.
SESSION_MINUTES = int(os.environ.get("SESSION_MINUTES", "30"))

# ---------------------------------------------------------------- beveiliging
#: Na zoveel mislukte inlogpogingen wordt een account tijdelijk geblokkeerd.
MAX_FAILED_LOGINS = 5
#: Zolang (minuten) blijft een account geblokkeerd.
LOCKOUT_MINUTES = 5
#: Minimale lengte van een wachtwoord.
MIN_PASSWORD_LENGTH = 10
#: Maximaal verschil (seconden) tussen de tijd van de agent en de server.
#: Oudere berichten worden geweigerd (bescherming tegen replay).
MAX_CLOCK_SKEW = 60

# ---------------------------------------------------------------- monitoring
#: Een agent is "online" als zijn laatste meting jonger is dan dit (seconden).
ONLINE_SECONDS = 120

#: Map voor logbestanden.
LOG_DIR = os.path.join(BASE_DIR, "logs")
