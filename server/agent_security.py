"""
agent_security - zorgt dat alleen geregistreerde agents data mogen posten.

Hoe het werkt (digitale handtekening met RSA):
    1. Elke agent maakt zelf een RSA-sleutelpaar (2048 bit). De private key
       blijft op de agent, de server krijgt alleen de publieke sleutel.
    2. Een admin registreert die publieke sleutel op de website (/agents/keys).
    3. Bij elke meting ondertekent de agent:  timestamp + "\\n" + nonce + "\\n" + body
       met zijn private key (RSA PKCS#1 v1.5, SHA-256), en stuurt mee:
           X-Agent      hostname van de agent
           X-Timestamp  unix-tijd in seconden
           X-Nonce      willekeurige eenmalige waarde
           X-Signature  handtekening in base64
    4. De server controleert:
           * is de agent geregistreerd en niet ingetrokken?
           * is de timestamp niet ouder dan MAX_CLOCK_SKEW seconden?
           * is de nonce niet al eerder gebruikt? (tegen replay)
           * klopt de handtekening met de publieke sleutel?  (echtheid + niet aangepast)
           * komt de hostname in de body overeen met X-Agent?
    5. Het verkeer zelf gaat over HTTPS (TLS), dus is versleuteld.

Omdat de server alleen publieke sleutels kent, kan zelfs iemand die de database
steelt geen geldige berichten namens een agent maken.

Gebruik:
    import agent_security
    hostname, fout = agent_security.verify_request(request)
"""
import base64
import hashlib
import re
import threading
import time
from datetime import datetime

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

import config
import database

#: Minimale RSA-sleutellengte in bits.
MIN_KEY_BITS = 2048

_nonces = {}                 # nonce -> tijdstip waarop hij gezien is
_nonce_lock = threading.Lock()


# ---------------------------------------------------------------- sleutels
def _b64(s):
    """Decodeer base64 uit een XML-element."""
    return int.from_bytes(base64.b64decode(s), "big")


def load_public_key(text):
    """Lees een publieke RSA-sleutel in.

    Ondersteunt PEM (Linux-agent) en het XML-formaat van .NET
    (<RSAKeyValue><Modulus>..</Modulus><Exponent>..</Exponent></RSAKeyValue>, Windows-agent).

    :param text: de sleutel als tekst
    :return: cryptography RSAPublicKey
    :raises ValueError: als het geen geldige RSA-sleutel van minimaal 2048 bit is
    """
    text = (text or "").strip()
    if text.startswith("-----BEGIN"):
        key = serialization.load_pem_public_key(text.encode())
    elif "<RSAKeyValue>" in text:
        mod = re.search(r"<Modulus>(.*?)</Modulus>", text, re.S)
        exp = re.search(r"<Exponent>(.*?)</Exponent>", text, re.S)
        if not (mod and exp):
            raise ValueError("XML-sleutel mist Modulus of Exponent.")
        if "<D>" in text or "<P>" in text:
            raise ValueError("Dit is een PRIVATE key. Plak alleen de publieke sleutel.")
        key = rsa.RSAPublicNumbers(_b64(exp.group(1).strip()), _b64(mod.group(1).strip())).public_key()
    else:
        raise ValueError("Onbekend formaat. Plak een PEM-sleutel of de RSAKeyValue-XML.")
    if not isinstance(key, rsa.RSAPublicKey):
        raise ValueError("Alleen RSA-sleutels worden ondersteund.")
    if key.key_size < MIN_KEY_BITS:
        raise ValueError(f"Sleutel is te kort ({key.key_size} bit), minimaal {MIN_KEY_BITS}.")
    return key


def to_pem(key):
    """Zet een publieke sleutel om naar PEM-tekst.

    :param key: RSAPublicKey
    :return: str
    """
    return key.public_bytes(serialization.Encoding.PEM,
                            serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def fingerprint(key):
    """SHA-256 vingerafdruk van een publieke sleutel (hex).

    Dezelfde waarde toont de agent na het aanmaken van zijn sleutel, zodat je
    kunt controleren dat je de juiste sleutel hebt geregistreerd.

    :param key: RSAPublicKey
    :return: str met 64 hex-tekens
    """
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()


# ---------------------------------------------------------------- beheer (CRUD)
def register_agent(hostname, public_key_text, created_by):
    """Registreer (of vervang) de publieke sleutel van een agent.

    :param hostname: hostname zoals de agent die meestuurt
    :param public_key_text: publieke sleutel (PEM of XML)
    :param created_by: gebruikersnaam van de admin
    :return: vingerafdruk van de sleutel
    :raises ValueError: bij een ongeldige hostname of sleutel
    """
    hostname = (hostname or "").strip()
    if not re.match(r"^[A-Za-z0-9_.-]{1,100}$", hostname):
        raise ValueError("Ongeldige hostname.")
    key = load_public_key(public_key_text)
    fp = fingerprint(key)
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO agent_keys (hostname, public_key_pem, fingerprint, enabled, created_at, created_by)
               VALUES (%s,%s,%s,1,%s,%s)
               ON DUPLICATE KEY UPDATE public_key_pem=VALUES(public_key_pem), fingerprint=VALUES(fingerprint),
                   enabled=1, created_at=VALUES(created_at), created_by=VALUES(created_by)""",
            (hostname, to_pem(key), fp, datetime.now(), created_by),
        )
    return fp


def list_agent_keys():
    """Geef alle geregistreerde agents met vingerafdruk en status.

    :return: lijst met dicts
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, hostname, fingerprint, enabled, created_at, created_by, last_used "
                    "FROM agent_keys ORDER BY hostname")
        return cur.fetchall()


def set_agent_enabled(key_id, enabled):
    """Trek de sleutel van een agent in (enabled=False) of zet hem weer aan.

    :param key_id: id uit agent_keys
    :param enabled: True of False
    :return: hostname van de agent, of None als het id niet bestaat
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE agent_keys SET enabled=%s WHERE id=%s", (1 if enabled else 0, key_id))
        cur.execute("SELECT hostname FROM agent_keys WHERE id=%s", (key_id,))
        row = cur.fetchone()
    return row["hostname"] if row else None


def delete_agent_key(key_id):
    """Verwijder de sleutel van een agent definitief.

    :param key_id: id uit agent_keys
    :return: hostname van de agent, of None
    """
    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT hostname FROM agent_keys WHERE id=%s", (key_id,))
        row = cur.fetchone()
        cur.execute("DELETE FROM agent_keys WHERE id=%s", (key_id,))
    return row["hostname"] if row else None


# ---------------------------------------------------------------- controle per bericht
def _nonce_is_new(nonce):
    """Onthoud een nonce. Geeft False als hij al eerder gebruikt is (replay).

    Nonces ouder dan 2 x MAX_CLOCK_SKEW worden opgeruimd: die berichten zouden
    toch al op de timestamp afgekeurd worden.
    """
    now = time.time()
    with _nonce_lock:
        for n, t in list(_nonces.items()):
            if now - t > 2 * config.MAX_CLOCK_SKEW:
                del _nonces[n]
        if nonce in _nonces:
            return False
        _nonces[nonce] = now
        return True


def signed_message(timestamp, nonce, body):
    """Bouw de bytes die ondertekend worden. Agent en server doen precies hetzelfde.

    :param timestamp: str, unix-tijd
    :param nonce: str
    :param body: bytes, de ruwe JSON-body
    :return: bytes
    """
    return f"{timestamp}\n{nonce}\n".encode() + body


def verify_request(req):
    """Controleer of een POST op /api/metrics van een geregistreerde agent komt.

    :param req: Flask request
    :return: tuple (hostname, None) als alles klopt, anders (hostname_of_None, reden)
    """
    hostname = req.headers.get("X-Agent", "").strip()
    ts = req.headers.get("X-Timestamp", "").strip()
    nonce = req.headers.get("X-Nonce", "").strip()
    sig_b64 = req.headers.get("X-Signature", "").strip()

    if not (hostname and ts and nonce and sig_b64):
        return hostname or None, "handtekening-headers ontbreken"
    if not ts.isdigit() or abs(time.time() - int(ts)) > config.MAX_CLOCK_SKEW:
        return hostname, "timestamp te oud of ongeldig (klok gelijk zetten?)"
    if not re.match(r"^[A-Za-z0-9_-]{16,64}$", nonce):
        return hostname, "ongeldige nonce"

    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT public_key_pem, enabled FROM agent_keys WHERE hostname=%s", (hostname,))
        row = cur.fetchone()
    if not row:
        return hostname, "agent is niet geregistreerd"
    if not row["enabled"]:
        return hostname, "sleutel van deze agent is ingetrokken"

    try:
        signature = base64.b64decode(sig_b64, validate=True)
        key = serialization.load_pem_public_key(row["public_key_pem"].encode())
        key.verify(signature, signed_message(ts, nonce, req.get_data()), padding.PKCS1v15(), hashes.SHA256())
    except (InvalidSignature, ValueError):
        return hostname, "handtekening klopt niet (verkeerde sleutel of data aangepast)"

    # pas NA een geldige handtekening de nonce onthouden, anders kan een aanvaller nonces 'opmaken'
    if not _nonce_is_new(nonce):
        return hostname, "nonce al gebruikt (replay-aanval)"

    data = req.get_json(silent=True) or {}
    if str(data.get("hostname", "")) != hostname:
        return hostname, "hostname in body komt niet overeen met X-Agent"

    with database.connect() as conn, conn.cursor() as cur:
        cur.execute("UPDATE agent_keys SET last_used=%s WHERE hostname=%s", (datetime.now(), hostname))
    return hostname, None
