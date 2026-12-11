#!/usr/bin/env python3
"""
attack_demo - laat zien dat de server alleen echte, ondertekende berichten accepteert.

Voert 6 tests uit tegen /api/metrics en toont per test de HTTP-status:
    1. geen handtekening                         -> 401 verwacht
    2. ondertekend met een onbekende sleutel     -> 401 verwacht
    3. geldig ondertekend, daarna data aangepast -> 401 verwacht
    4. bericht met een timestamp van 10 min oud  -> 401 verwacht
    5. echt, geldig bericht                      -> 201 verwacht
    6. exact hetzelfde bericht nog een keer      -> 401 verwacht (replay)

Gebruik (op een geregistreerde agent):
    python3 attack_demo.py --server https://192.168.88.246:5000 --cacert ca.crt --key agent_private.pem
"""
import argparse
import json
import socket
import time
import urllib.error
import urllib.request

from cryptography.hazmat.primitives.asymmetric import rsa

import collector
import signer


def try_request(req, cafile):
    """Verstuur een verzoek en geef (status, reden) terug, ook bij een fout."""
    try:
        status, body = signer.send(req, cafile)
    except urllib.error.HTTPError as e:
        status, body = e.code, e.read().decode(errors="ignore")
    try:
        info = json.loads(body)
        reason = info.get("reason") or f"opgeslagen als meting {info.get('measurement_id')}"
    except ValueError:
        reason = body.strip()[:80]
    return status, reason


def main():
    """Voer alle tests uit en print een overzicht."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", required=True)
    ap.add_argument("--cacert", required=True)
    ap.add_argument("--key", required=True)
    args = ap.parse_args()

    key = signer.load_key(args.key)
    host = socket.gethostname()
    data = collector.collect(args.server, ["sshd"])
    url = args.server.rstrip("/") + "/api/metrics"
    results = []

    # 1. geen handtekening
    req = urllib.request.Request(url, data=json.dumps(data).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    results.append(("1. Geen handtekening", 401, *try_request(req, args.cacert)))

    # 2. onbekende sleutel (aanvaller maakt zijn eigen sleutel)
    fake_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    req = signer.build_request(args.server, host, data, fake_key)
    results.append(("2. Verkeerde sleutel", 401, *try_request(req, args.cacert)))

    # 3. geldig ondertekend, daarna cpu aangepast (man-in-the-middle)
    req = signer.build_request(args.server, host, data, key)
    tampered = dict(data, cpu_percent=1.0)
    req.data = json.dumps(tampered).encode()
    results.append(("3. Data aangepast na ondertekenen", 401, *try_request(req, args.cacert)))

    # 4. oude timestamp
    req = signer.build_request(args.server, host, data, key, timestamp=int(time.time()) - 600)
    results.append(("4. Timestamp 10 minuten oud", 401, *try_request(req, args.cacert)))

    # 5. echt bericht
    req = signer.build_request(args.server, host, data, key)
    results.append(("5. Geldig ondertekend bericht", 201, *try_request(req, args.cacert)))

    # 6. hetzelfde bericht opnieuw (replay)
    results.append(("6. Zelfde bericht nogmaals (replay)", 401, *try_request(req, args.cacert)))

    print(f"\nBeveiligingstest tegen {url} als agent '{host}'\n")
    print(f"{'Test':<38} {'Verwacht':<9} {'Kreeg':<6} {'Resultaat':<9} Reden van de server")
    print("-" * 110)
    ok = 0
    for name, expected, got, reason in results:
        good = expected == got
        ok += good
        print(f"{name:<38} {expected:<9} {got:<6} {'GOED' if good else 'FOUT':<9} {reason}")
    print("-" * 110)
    print(f"{ok}/{len(results)} tests zoals verwacht\n")


if __name__ == "__main__":
    main()
