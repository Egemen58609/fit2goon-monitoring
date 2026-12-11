#!/usr/bin/env python3
"""
fit2goon Linux-agent (Sprint 6 Automation: Security en Modules)

Verzamelt systeeminfo (module collector) en stuurt die ondertekend via HTTPS
naar de monitoring server (module signer).

Eenmalig een sleutel maken:
    python3 agent_linux.py --genkey
    -> plak de getoonde publieke sleutel op de website bij Agent-sleutels

Draaien:
    python3 agent_linux.py --server https://192.168.88.246:5000 --cacert /opt/agent/ca.crt --once
    python3 agent_linux.py --server https://192.168.88.246:5000 --cacert /opt/agent/ca.crt
"""
import argparse
import logging
import os
import socket
import sys
import time
import urllib.error

import collector
import signer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_KEY = os.path.join(BASE_DIR, "agent_private.pem")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.FileHandler(os.path.join(BASE_DIR, "agent_linux.log")), logging.StreamHandler()],
)
log = logging.getLogger("agent")


def cmd_genkey(key_path):
    """Maak een sleutelpaar en toon wat je op de website moet registreren."""
    try:
        pem, fp = signer.generate_key(key_path)
    except FileExistsError as e:
        sys.exit(str(e))
    print(f"Private key opgeslagen in {key_path} (rechten 600, NOOIT delen)\n")
    print(f"Hostname om te registreren: {socket.gethostname()}")
    print(f"Vingerafdruk (SHA-256):     {fp}\n")
    print("Publieke sleutel (kopieer alles, inclusief BEGIN en END):")
    print(pem)


def main():
    """Lees de argumenten en verstuur metingen in een lus (of één keer met --once)."""
    ap = argparse.ArgumentParser(description="fit2goon Linux monitoring agent")
    ap.add_argument("--server", help="bijv. https://192.168.88.246:5000")
    ap.add_argument("--cacert", default=os.path.join(BASE_DIR, "ca.crt"),
                    help="CA-certificaat waarmee het servercertificaat gecontroleerd wordt")
    ap.add_argument("--key", default=DEFAULT_KEY, help="private key van deze agent")
    ap.add_argument("--genkey", action="store_true", help="maak een nieuw sleutelpaar en stop")
    ap.add_argument("--interval", type=int, default=30)
    ap.add_argument("--services", default=",".join(collector.DEFAULT_SERVICES))
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    if args.genkey:
        cmd_genkey(args.key)
        return
    if not args.server or not args.server.startswith("https://"):
        sys.exit("Geef --server op met https://")

    key = signer.load_key(args.key)
    hostname = socket.gethostname()
    services = [s for s in args.services.split(",") if s]
    log.info("Agent %s gestart, server=%s, interval=%ss, sleutel=%s..",
             hostname, args.server, args.interval, signer.public_info(key)[1][:16])

    while True:
        try:
            data = collector.collect(args.server, services)
            status, body = signer.send_signed(args.server, hostname, data, key, args.cacert)
            log.info("Verstuurd (ondertekend, HTTPS): cpu=%s%% mem=%s%% disk=%s%% -> HTTP %s %s",
                     data["cpu_percent"], data["mem_percent"], data["disk_percent"], status, body.strip())
        except urllib.error.HTTPError as e:
            log.error("Server weigerde: HTTP %s %s", e.code, e.read().decode(errors="ignore").strip())
        except (urllib.error.URLError, OSError) as e:
            log.error("Kan server niet bereiken: %s", e)
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
