"""
fit2goon monitoring server (Sprint 6 Automation: Security en Modules)

Dit bestand start alleen de applicatie. Het echte werk zit in eigen modules:

    config.py          instellingen (uit /etc/monitoring/monitoring.env)
    logger.py          centrale logging naar logs/server.log
    database.py        MariaDB: verbinding, tabellen, queries voor metingen
    auth.py            gebruikersbeheer, wachtwoord-hashing, login, rollen, CSRF
    agent_security.py  digitale handtekeningen van agents controleren (RSA)
    audit.py           beveiligingslogboek (tabel security_events)
    formatting.py      weergavehulpjes (uptime, online/offline)
    api.py             Blueprint /api/... voor de agents
    web.py             Blueprint met de webpagina's (incl. grafiekroutes)
    charts.py          grafieken met matplotlib (Sprint 7)

Starten:  sudo python3 app.py   (luistert op HTTPS, poort uit config.LISTEN_PORT)
"""
import sys
from datetime import timedelta

from flask import Flask

import auth
import config
import database
from api import bp as api_bp
from formatting import fmt_uptime
from logger import log
from web import bp as web_bp


def create_app():
    """Bouw de Flask-applicatie met veilige instellingen en alle blueprints.

    :return: Flask app
    :raises SystemExit: als SECRET_KEY of DB_PASS niet is ingesteld
    """
    if not config.SECRET_KEY or not config.DB_PASS:
        sys.exit("SECRET_KEY en DB_PASS moeten ingesteld zijn (zie /etc/monitoring/monitoring.env)")

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=config.SECRET_KEY,
        SESSION_COOKIE_SECURE=True,      # cookie alleen over HTTPS
        SESSION_COOKIE_HTTPONLY=True,    # JavaScript kan de cookie niet lezen
        SESSION_COOKIE_SAMESITE="Lax",   # cookie niet meesturen vanaf andere sites
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=config.SESSION_MINUTES),
        MAX_CONTENT_LENGTH=64 * 1024,    # agent-berichten zijn klein, grote POSTs weigeren
    )
    app.jinja_env.filters["uptime"] = fmt_uptime
    app.jinja_env.globals["csrf_token"] = auth.csrf_token
    app.before_request(auth.check_csrf)

    @app.after_request
    def security_headers(resp):
        """Extra HTTP-headers tegen clickjacking, MIME-sniffing en downgrade naar HTTP."""
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        return resp

    app.register_blueprint(api_bp)
    app.register_blueprint(web_bp)
    return app


if __name__ == "__main__":
    application = create_app()
    database.init_db()
    log.info("Monitoring server start op https://%s:%d", config.LISTEN_HOST, config.LISTEN_PORT)
    application.run(host=config.LISTEN_HOST, port=config.LISTEN_PORT,
                    ssl_context=(config.TLS_CERT, config.TLS_KEY))
