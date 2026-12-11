"""
signer - sleutelbeheer, digitale handtekening en veilig versturen voor de agent.

* generate_key()  maakt een RSA-2048 sleutelpaar; de private key wordt
  opgeslagen met rechten 600 (alleen root kan hem lezen)
* sign()          ondertekent timestamp + nonce + body met RSA/SHA-256
* send_signed()   stuurt de meting via HTTPS. Het servercertificaat wordt
  gecontroleerd tegen ca.crt (onze eigen CA), zodat de agent niet met een nep-server praat.

Gebruik:
    import signer
    key = signer.load_key("/opt/agent/agent_private.pem")
    status, body = signer.send_signed("https://192.168.88.246:5000", "rocky1", payload, key, "ca.crt")
"""
import base64
import hashlib
import json
import os
import secrets
import ssl
import time
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def generate_key(path):
    """Maak een nieuw RSA-sleutelpaar en sla de private key op.

    :param path: pad voor de private key (PEM)
    :return: tuple (public_key_pem, fingerprint)
    :raises FileExistsError: als er al een sleutel staat (niet per ongeluk overschrijven)
    """
    if os.path.exists(path):
        raise FileExistsError(f"{path} bestaat al. Verwijder hem eerst als je echt een nieuwe sleutel wilt.")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # direct met rechten 600
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    return public_info(key)


def load_key(path):
    """Laad de private key van de agent.

    :param path: pad naar de PEM-file
    :return: RSAPrivateKey
    """
    with open(path, "rb") as f:
        return serialization.load_pem_private_key(f.read(), password=None)


def public_info(private_key):
    """Publieke sleutel (PEM) en vingerafdruk bij een private key.

    :param private_key: RSAPrivateKey
    :return: tuple (public_key_pem, sha256_fingerprint_hex)
    """
    pub = private_key.public_key()
    pem = pub.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    der = pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return pem, hashlib.sha256(der).hexdigest()


def sign(private_key, timestamp, nonce, body):
    """Onderteken een bericht.

    Ondertekend wordt: timestamp + "\\n" + nonce + "\\n" + body
    (precies hetzelfde als agent_security.signed_message op de server).

    :param private_key: RSAPrivateKey
    :param timestamp: str, unix-tijd
    :param nonce: str, eenmalige willekeurige waarde
    :param body: bytes, de JSON die verstuurd wordt
    :return: str, handtekening in base64
    """
    msg = f"{timestamp}\n{nonce}\n".encode() + body
    sig = private_key.sign(msg, padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(sig).decode()


def build_request(server, hostname, payload, private_key, timestamp=None, nonce=None):
    """Bouw een ondertekend HTTP-verzoek (nog niet versturen).

    :param server: basis-URL, bijv. https://192.168.88.246:5000
    :param hostname: naam van deze agent (moet geregistreerd zijn op de server)
    :param payload: dict met de meting
    :param private_key: RSAPrivateKey
    :param timestamp: optioneel, standaard nu
    :param nonce: optioneel, standaard willekeurig
    :return: urllib.request.Request
    """
    body = json.dumps(payload).encode()
    ts = str(timestamp if timestamp is not None else int(time.time()))
    nonce = nonce or secrets.token_urlsafe(24)
    return urllib.request.Request(
        server.rstrip("/") + "/api/metrics",
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Agent": hostname,
            "X-Timestamp": ts,
            "X-Nonce": nonce,
            "X-Signature": sign(private_key, ts, nonce, body),
        },
    )


def tls_context(cafile):
    """TLS-instellingen: alleen certificaten van onze eigen CA vertrouwen, minimaal TLS 1.2.

    :param cafile: pad naar ca.crt
    :return: ssl.SSLContext
    """
    ctx = ssl.create_default_context(cafile=cafile)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


def send(req, cafile):
    """Verstuur een verzoek over HTTPS.

    :param req: urllib.request.Request
    :param cafile: pad naar ca.crt
    :return: tuple (http_status, response_body)
    :raises urllib.error.HTTPError: bij 4xx/5xx
    """
    # Alleen https:// toestaan, zodat er nooit file:// of http:// gebruikt wordt (Bandit B310).
    if not req.full_url.lower().startswith("https://"):
        raise ValueError("Alleen https:// is toegestaan voor de server-URL")
    with urllib.request.urlopen(req, timeout=10, context=tls_context(cafile)) as r:  # nosec B310
        return r.status, r.read().decode()


def send_signed(server, hostname, payload, private_key, cafile):
    """Onderteken en verstuur een meting in één stap.

    :return: tuple (http_status, response_body)
    """
    return send(build_request(server, hostname, payload, private_key), cafile)
