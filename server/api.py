"""
api - de API waar de agents hun metingen naartoe sturen (Flask Blueprint).

Endpoints:
    POST /api/metrics   meting van een agent, alleen met geldige digitale handtekening
    GET  /api/health    controle of server en database werken (geen gevoelige info)

Gebruik:
    from api import bp as api_bp
    app.register_blueprint(api_bp)
"""
import pymysql
from flask import Blueprint, jsonify, request

import agent_security
import audit
import database
from logger import log

#: De blueprint met alle /api-routes.
bp = Blueprint("api", __name__, url_prefix="/api")


@bp.route("/metrics", methods=["POST"])
def receive_metrics():
    """Ontvang een meting.

    Eerst wordt de handtekening gecontroleerd (agent_security.verify_request).
    Klopt die niet, dan antwoordt de server 401 en komt het in het beveiligingslogboek.

    :return: 201 met measurement_id, 400/401 bij fouten, 500 bij een databasefout
    """
    hostname, error = agent_security.verify_request(request)
    if error:
        audit.log_event("AGENT_REJECTED", hostname, request.remote_addr, error)
        return jsonify(error="unauthorized", reason=error), 401

    data = request.get_json(silent=True)
    if not data:
        return jsonify(error="JSON body verplicht"), 400

    try:
        meas_id = database.save_measurement(data, data.get("ip_address") or request.remote_addr)
    except pymysql.MySQLError as e:
        log.error("Databasefout bij opslaan meting van %s: %s", hostname, e)
        return jsonify(error="database error"), 500

    log.info("Meting %s opgeslagen van %s (%s), handtekening OK: cpu=%s%% mem=%s%% disk=%s%%",
             meas_id, hostname, request.remote_addr,
             data.get("cpu_percent"), data.get("mem_percent"), data.get("disk_percent"))
    return jsonify(status="ok", measurement_id=meas_id, signature="valid"), 201


@bp.route("/health")
def health():
    """Healthcheck voor monitoring. Geeft geen foutdetails prijs.

    :return: 200 als de database bereikbaar is, anders 500
    """
    try:
        database.ping()
        return jsonify(status="ok", database="ok")
    except pymysql.MySQLError as e:
        log.error("Healthcheck: database niet bereikbaar: %s", e)
        return jsonify(status="error", database="unreachable"), 500
