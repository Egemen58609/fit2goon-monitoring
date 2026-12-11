"""
web - de website (Flask Blueprint): inloggen, dashboard, gebruikersbeheer,
agent-sleutels en het beveiligingslogboek.

Pagina's:
    /login, /logout          inloggen en uitloggen
    /                        overzicht van alle agents         (ingelogd)
    /agent/<hostname>        details van één agent             (ingelogd)
    /account                 eigen wachtwoord wijzigen          (ingelogd)
    /users                   gebruikers beheren                 (admin)
    /agents/keys             agents registreren en intrekken    (admin)
    /security                beveiligingslogboek                (admin)
    /grafieken               live grafieken van alle agents     (ingelogd, Sprint 7)
    /chart/overview/<soort>.png           PNG-grafiek over alle agents
    /chart/agent/<hostname>/<soort>.png   PNG-grafiek van één agent

Gebruik:
    from web import bp as web_bp
    app.register_blueprint(web_bp)
"""
from datetime import datetime
from urllib.parse import urlparse

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, session, url_for

import agent_security
import audit
import auth
import charts
import database
from formatting import is_online

#: De blueprint met alle webpagina's.
bp = Blueprint("web", __name__)

#: Tijdvakken die je op de website kunt kiezen voor grafieken (label, minuten).
RANGES = (("15 min", 15), ("1 uur", 60), ("6 uur", 360), ("24 uur", 1440))
#: Standaard tijdvak voor grafieken, in minuten.
DEFAULT_MINUTES = 60


def _safe_next(target):
    """Sta alleen interne doorverwijzingen toe na inloggen (geen open redirect).

    :param target: waarde van ?next=
    :return: veilig pad, standaard '/'
    """
    if target and target.startswith("/") and not target.startswith("//") and not urlparse(target).netloc:
        return target
    return url_for("web.index")


# ---------------------------------------------------------------- inloggen
@bp.route("/login", methods=["GET", "POST"])
def login():
    """Inlogpagina. Bij POST wordt het wachtwoord gecontroleerd via auth.check_login."""
    if request.method == "POST":
        user, error = auth.check_login(request.form.get("username", "").strip(),
                                       request.form.get("password", ""), request.remote_addr)
        if user:
            auth.login_user(user)
            return redirect(_safe_next(request.args.get("next")))
        flash(error, "error")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    """Uitloggen (via POST, zodat een link op een andere site je niet kan uitloggen)."""
    auth.logout_user()
    flash("Je bent uitgelogd.", "ok")
    return redirect(url_for("web.login"))


# ---------------------------------------------------------------- dashboard
@bp.route("/")
@auth.login_required
def index():
    """Overzicht van alle agents, met per agent een tabel van de laatste 10 metingen."""
    agents = database.get_overview()
    for a in agents:
        a["online"] = is_online(a["last_seen"])
    return render_template("index.html", agents=agents, now=datetime.now())


@bp.route("/agent/<hostname>")
@auth.login_required
def agent_detail(hostname):
    """Detailpagina van één agent: 24-uurs statistieken, services en de laatste 100 metingen."""
    result = database.get_agent_detail(hostname)
    if not result:
        abort(404)
    agent, rows, stats, services = result
    agent["online"] = is_online(agent["last_seen"])
    return render_template("agent.html", agent=agent, rows=rows, stats=stats, services=services,
                           ranges=RANGES, minutes=chart_minutes(), kinds=charts.AGENT_KINDS)


# ---------------------------------------------------------------- grafieken (Sprint 7)
def chart_minutes():
    """Lees ?minutes= uit de URL en houd het binnen 5 minuten tot 24 uur.

    :return: int, standaard DEFAULT_MINUTES
    """
    minutes = request.args.get("minutes", DEFAULT_MINUTES, type=int)
    return max(5, min(minutes or DEFAULT_MINUTES, 1440))


def png_response(png):
    """Stuur een PNG terug die de browser niet mag cachen (anders is hij niet live).

    :param png: afbeelding als bytes
    :return: Flask Response
    """
    resp = Response(png, mimetype="image/png")
    resp.headers["Cache-Control"] = "no-store, max-age=0"
    return resp


@bp.route("/grafieken")
@auth.login_required
def grafieken():
    """Pagina met live grafieken van alle agents. De afbeeldingen verversen zichzelf."""
    agents = database.get_overview()
    for a in agents:
        a["online"] = is_online(a["last_seen"])
    return render_template("charts.html", agents=agents, ranges=RANGES, minutes=chart_minutes())


@bp.route("/chart/overview/<kind>.png")
@auth.login_required
def chart_overview(kind):
    """PNG-grafiek over alle agents: 'current' (staven), 'cpu' of 'mem' (lijnen)."""
    if kind not in charts.OVERVIEW_KINDS:
        abort(404)
    if kind == "current":
        return png_response(charts.overview_current_chart(database.get_overview()))
    rows = database.get_history_all(chart_minutes())
    return png_response(charts.overview_history_chart(rows, f"{kind}_percent"))


@bp.route("/chart/agent/<hostname>/<kind>.png")
@auth.login_required
def chart_agent(hostname, kind):
    """PNG-grafiek van één agent: 'usage', 'network' of 'load'."""
    if kind not in charts.AGENT_KINDS:
        abort(404)
    rows = database.get_series(hostname, chart_minutes())
    return png_response(charts.agent_chart(rows, kind, hostname))


# ---------------------------------------------------------------- eigen account
@bp.route("/account", methods=["GET", "POST"])
@auth.login_required
def account():
    """Eigen wachtwoord wijzigen. Het huidige wachtwoord moet opnieuw ingevuld worden."""
    if request.method == "POST":
        user, _ = auth.check_login(session["username"], request.form.get("current", ""), request.remote_addr)
        if not user:
            flash("Huidig wachtwoord klopt niet.", "error")
        elif request.form.get("new") != request.form.get("confirm"):
            flash("De nieuwe wachtwoorden zijn niet gelijk.", "error")
        else:
            try:
                auth.set_password(user["id"], request.form.get("new", ""))
                audit.log_event("PASSWORD_CHANGED", user["username"], request.remote_addr, "eigen wachtwoord")
                flash("Wachtwoord gewijzigd.", "ok")
            except ValueError as e:
                flash(str(e), "error")
    return render_template("account.html")


# ---------------------------------------------------------------- gebruikersbeheer
@bp.route("/users", methods=["GET", "POST"])
@auth.admin_required
def users():
    """Gebruikersbeheer: toevoegen, rol wijzigen, wachtwoord resetten en verwijderen."""
    if request.method == "POST":
        action = request.form.get("action")
        me = session["username"]
        ip = request.remote_addr
        try:
            if action == "create":
                name = request.form.get("username", "").strip()
                auth.create_user(name, request.form.get("password", ""), request.form.get("role", "viewer"))
                audit.log_event("USER_CREATED", name, ip, f"door {me}, rol {request.form.get('role')}")
                flash(f"Gebruiker {name} aangemaakt.", "ok")
            else:
                target = auth.get_user(int(request.form.get("user_id", 0)))
                if not target:
                    raise ValueError("Gebruiker bestaat niet.")
                if action == "delete":
                    if target["username"] == me:
                        raise ValueError("Je kunt jezelf niet verwijderen.")
                    if target["role"] == "admin" and auth.count_admins() <= 1:
                        raise ValueError("Er moet minstens één admin blijven.")
                    auth.delete_user(target["id"])
                    audit.log_event("USER_DELETED", target["username"], ip, f"door {me}")
                    flash(f"Gebruiker {target['username']} verwijderd.", "ok")
                elif action == "role":
                    role = request.form.get("role")
                    if target["role"] == "admin" and role != "admin" and auth.count_admins() <= 1:
                        raise ValueError("Er moet minstens één admin blijven.")
                    auth.set_role(target["id"], role)
                    audit.log_event("USER_ROLE", target["username"], ip, f"rol {role} door {me}")
                    flash(f"Rol van {target['username']} is nu {role}.", "ok")
                elif action == "reset":
                    auth.set_password(target["id"], request.form.get("password", ""))
                    audit.log_event("PASSWORD_RESET", target["username"], ip, f"door {me}")
                    flash(f"Wachtwoord van {target['username']} gereset.", "ok")
                else:
                    raise ValueError("Onbekende actie.")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(url_for("web.users"))
    return render_template("users.html", users=auth.list_users(), roles=auth.ROLES)


# ---------------------------------------------------------------- agent-sleutels
@bp.route("/agents/keys", methods=["GET", "POST"])
@auth.admin_required
def agent_keys():
    """Agents registreren met hun publieke sleutel, intrekken, weer toestaan of verwijderen."""
    if request.method == "POST":
        action = request.form.get("action")
        me = session["username"]
        ip = request.remote_addr
        try:
            if action == "register":
                host = request.form.get("hostname", "").strip()
                fp = agent_security.register_agent(host, request.form.get("public_key", ""), me)
                audit.log_event("AGENT_REGISTERED", host, ip, f"door {me}, fingerprint {fp[:16]}..")
                flash(f"Agent {host} geregistreerd. Vingerafdruk: {fp}", "ok")
            elif action in ("disable", "enable"):
                host = agent_security.set_agent_enabled(int(request.form.get("key_id", 0)), action == "enable")
                audit.log_event("AGENT_" + ("ENABLED" if action == "enable" else "REVOKED"), host, ip, f"door {me}")
                flash(f"Agent {host} {'weer toegestaan' if action == 'enable' else 'ingetrokken'}.", "ok")
            elif action == "delete":
                host = agent_security.delete_agent_key(int(request.form.get("key_id", 0)))
                audit.log_event("AGENT_KEY_DELETED", host, ip, f"door {me}")
                flash(f"Sleutel van {host} verwijderd.", "ok")
            else:
                raise ValueError("Onbekende actie.")
        except ValueError as e:
            flash(str(e), "error")
        return redirect(url_for("web.agent_keys"))
    return render_template("agent_keys.html", keys=agent_security.list_agent_keys())


# ---------------------------------------------------------------- beveiligingslog
@bp.route("/security")
@auth.admin_required
def security():
    """Laatste 100 beveiligingsgebeurtenissen (logins, geweigerde agents, beheeracties)."""
    return render_template("security.html", events=audit.recent_events(100))
