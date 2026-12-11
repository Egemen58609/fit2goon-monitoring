"""
auth - gebruikersbeheer en inloggen voor de website.

Wat deze module regelt:
    * wachtwoorden worden nooit leesbaar opgeslagen, alleen als hash
      (PBKDF2-SHA256 met 600.000 rondes en een unieke salt per gebruiker)
    * inloggen met controle op wachtwoord, en blokkeren na te veel mislukte pogingen
    * rollen: 'admin' (mag gebruikers en agents beheren) en 'viewer' (alleen kijken)
    * decorators login_required en admin_required om pagina's af te schermen
    * CSRF-token voor alle formulieren (POST zonder geldig token wordt geweigerd)

Gebruik:
    import auth
    auth.create_user("sebas", "EenLangWachtwoord!", "admin")

    @app.route("/geheim")
    @auth.login_required
    def geheim(): ...
"""
import re
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

import audit
import config
import database

#: Hash-methode voor wachtwoorden (werkzeug-formaat).
HASH_METHOD = "pbkdf2:sha256:600000"
#: Toegestane rollen.
ROLES = ("admin", "viewer")
#: Toegestane tekens in een gebruikersnaam.
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,50}$")
#: Hash van een willekeurig wachtwoord. Wordt gebruikt als een gebruiker niet
#: bestaat, zodat inloggen even lang duurt en je niet kunt raden welke namen bestaan.
_DUMMY_HASH = generate_password_hash(secrets.token_hex(16), method=HASH_METHOD)


# ---------------------------------------------------------------- validatie
def validate_username(username):
    """Controleer of een gebruikersnaam geldig is.

    :param username: voorgestelde gebruikersnaam
    :return: foutmelding, of None als hij goed is
    """
    if not USERNAME_RE.match(username or ""):
        return "Gebruikersnaam: 3 tot 50 tekens, alleen letters, cijfers, punt, streepje en underscore."
    return None


def validate_password(password):
    """Controleer of een wachtwoord sterk genoeg is.

    Eisen: minimaal MIN_PASSWORD_LENGTH tekens, een hoofdletter, een kleine letter en een cijfer.

    :param password: voorgesteld wachtwoord
    :return: foutmelding, of None als het goed is
    """
    p = password or ""
    if len(p) < config.MIN_PASSWORD_LENGTH:
        return f"Wachtwoord moet minimaal {config.MIN_PASSWORD_LENGTH} tekens zijn."
    if not (re.search(r"[A-Z]", p) and re.search(r"[a-z]", p) and re.search(r"[0-9]", p)):
        return "Wachtwoord moet een hoofdletter, een kleine letter en een cijfer bevatten."
    return None


# ---------------------------------------------------------------- gebruikers (CRUD)
def create_user(username, password, role="viewer"):
    """Maak een nieuwe gebruiker aan.

    :param username: gebruikersnaam
    :param password: wachtwoord in platte tekst (wordt direct gehasht)
    :param role: 'admin' of 'viewer'
    :raises ValueError: als naam, wachtwoord of rol ongeldig is of de naam al bestaat
    """
    err = validate_username(username) or validate_password(password)
    if err:
        raise ValueError(err)
    if role not in ROLES:
        raise ValueError("Rol moet admin of viewer zijn.")
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE username=%s", (username,))
        if cur.fetchone():
            raise ValueError(f"Gebruiker {username} bestaat al.")
        cur.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (%s,%s,%s,%s)",
            (username, generate_password_hash(password, method=HASH_METHOD), role, datetime.now()),
        )


def list_users():
    """Geef alle gebruikers (zonder wachtwoordhash).

    :return: lijst met dicts
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, username, role, created_at, last_login, failed_logins, locked_until "
                    "FROM users ORDER BY username")
        return cur.fetchall()


def get_user(user_id):
    """Haal één gebruiker op via zijn id.

    :param user_id: id uit de tabel users
    :return: dict of None
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM users WHERE id=%s", (user_id,))
        return cur.fetchone()


def set_password(user_id, password):
    """Zet een nieuw wachtwoord en hef een eventuele blokkade op.

    :param user_id: id van de gebruiker
    :param password: nieuw wachtwoord in platte tekst
    :raises ValueError: als het wachtwoord niet aan de eisen voldoet
    """
    err = validate_password(password)
    if err:
        raise ValueError(err)
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET password_hash=%s, failed_logins=0, locked_until=NULL WHERE id=%s",
                    (generate_password_hash(password, method=HASH_METHOD), user_id))


def set_role(user_id, role):
    """Wijzig de rol van een gebruiker.

    :param user_id: id van de gebruiker
    :param role: 'admin' of 'viewer'
    :raises ValueError: bij een onbekende rol
    """
    if role not in ROLES:
        raise ValueError("Rol moet admin of viewer zijn.")
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET role=%s WHERE id=%s", (role, user_id))


def delete_user(user_id):
    """Verwijder een gebruiker.

    :param user_id: id van de gebruiker
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM users WHERE id=%s", (user_id,))


def count_admins():
    """Tel het aantal admins (er moet er altijd minstens één blijven).

    :return: int
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) n FROM users WHERE role='admin'")
        return cur.fetchone()["n"]


# ---------------------------------------------------------------- inloggen
def check_login(username, password, source_ip):
    """Controleer een inlogpoging.

    Na MAX_FAILED_LOGINS mislukte pogingen wordt het account LOCKOUT_MINUTES
    minuten geblokkeerd. Elke poging komt in het beveiligingslogboek.

    :param username: ingevulde gebruikersnaam
    :param password: ingevuld wachtwoord
    :param source_ip: IP-adres van de bezoeker
    :return: tuple (user_dict, None) bij succes, of (None, foutmelding)
    """
    now = datetime.now()
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM users WHERE username=%s", (username,))
        user = cur.fetchone()

        if not user:
            check_password_hash(_DUMMY_HASH, password or "")   # zelfde rekentijd als een echte check
            audit.log_event("LOGIN_FAIL", username, source_ip, "onbekende gebruiker")
            return None, "Onjuiste gebruikersnaam of wachtwoord."

        if user["locked_until"] and user["locked_until"] > now:
            audit.log_event("LOGIN_LOCKED", username, source_ip, f"geblokkeerd tot {user['locked_until']}")
            return None, "Account tijdelijk geblokkeerd door te veel mislukte pogingen. Probeer het later opnieuw."

        if not check_password_hash(user["password_hash"], password or ""):
            failed = user["failed_logins"] + 1
            locked = now + timedelta(minutes=config.LOCKOUT_MINUTES) if failed >= config.MAX_FAILED_LOGINS else None
            cur.execute("UPDATE users SET failed_logins=%s, locked_until=%s WHERE id=%s",
                        (0 if locked else failed, locked, user["id"]))
            detail = f"fout wachtwoord ({failed}/{config.MAX_FAILED_LOGINS})"
            audit.log_event("LOGIN_FAIL", username, source_ip,
                            detail + (", account geblokkeerd" if locked else ""))
            return None, "Onjuiste gebruikersnaam of wachtwoord."

        cur.execute("UPDATE users SET failed_logins=0, locked_until=NULL, last_login=%s WHERE id=%s",
                    (now, user["id"]))
    audit.log_event("LOGIN_OK", username, source_ip)
    return user, None


def login_user(user):
    """Zet de gebruiker in de (ondertekende) sessiecookie.

    De sessie wordt eerst leeggemaakt (tegen session fixation).

    :param user: dict uit de tabel users
    """
    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["role"] = user["role"]
    session["csrf"] = secrets.token_urlsafe(32)


def logout_user():
    """Log de huidige gebruiker uit door de sessie te wissen."""
    audit.log_event("LOGOUT", session.get("username"), request.remote_addr)
    session.clear()


def current_user():
    """Geef de ingelogde gebruiker uit de database, of None.

    Wordt bij elk verzoek opnieuw opgehaald, zodat een verwijderde gebruiker
    of een gewijzigde rol direct effect heeft.

    :return: dict of None
    """
    uid = session.get("user_id")
    return get_user(uid) if uid else None


def login_required(view):
    """Decorator: pagina alleen voor ingelogde gebruikers, anders naar /login."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            session.clear()
            return redirect(url_for("web.login", next=request.path))
        session["role"] = user["role"]
        return view(*args, **kwargs)
    return wrapper


def admin_required(view):
    """Decorator: pagina alleen voor admins. Anderen krijgen 403 Forbidden."""
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            audit.log_event("ACCESS_DENIED", session.get("username"), request.remote_addr, request.path)
            abort(403)
        return view(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------- CSRF
def csrf_token():
    """Geef het CSRF-token van deze sessie (maakt er een aan als het nog niet bestaat).

    :return: str, wordt als verborgen veld in elk formulier gezet
    """
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def check_csrf():
    """Controleer bij elk POST-formulier of het CSRF-token klopt, anders 400.

    Bedoeld voor app.before_request. De agent-API (/api/...) gebruikt geen
    cookies maar een digitale handtekening, en wordt daarom overgeslagen.
    """
    if request.method != "POST" or request.path.startswith("/api/"):
        return
    sent = request.form.get("csrf_token", "")
    if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
        audit.log_event("CSRF_FAIL", session.get("username"), request.remote_addr, request.path)
        flash("Formulier verlopen, probeer het opnieuw.", "error")
        abort(400)
