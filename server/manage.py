"""
manage - beheer vanaf de commandline (op de server zelf).

Nodig om de eerste admin aan te maken, want de website zelf vereist al een login.

Gebruik (met de instellingen uit monitoring.env geladen):
    sudo bash -c 'set -a; . /etc/monitoring/monitoring.env; python3 manage.py create-admin sebas'
    sudo bash -c 'set -a; . /etc/monitoring/monitoring.env; python3 manage.py list-users'
    sudo bash -c 'set -a; . /etc/monitoring/monitoring.env; python3 manage.py unlock sebas'
"""
import argparse
import getpass
import sys

import auth
import database


def cmd_create_admin(username):
    """Vraag twee keer een wachtwoord en maak een admin-gebruiker aan.

    :param username: naam van de nieuwe admin
    """
    pw = getpass.getpass("Wachtwoord: ")
    if pw != getpass.getpass("Nogmaals: "):
        sys.exit("Wachtwoorden zijn niet gelijk.")
    try:
        auth.create_user(username, pw, "admin")
    except ValueError as e:
        sys.exit(f"Fout: {e}")
    print(f"Admin {username} aangemaakt.")


def cmd_list_users():
    """Toon alle gebruikers met rol en laatste login."""
    for u in auth.list_users():
        print(f"{u['id']:>3}  {u['username']:<20} {u['role']:<7} laatste login: {u['last_login']}  "
              f"geblokkeerd tot: {u['locked_until'] or '-'}")


def cmd_unlock(username):
    """Hef de blokkade van een account op (na te veel foute pogingen).

    :param username: gebruikersnaam
    """
    with database.connect() as conn, conn.cursor() as cur:
        n = cur.execute("UPDATE users SET failed_logins=0, locked_until=NULL WHERE username=%s", (username,))
    print("Ontgrendeld." if n else "Gebruiker niet gevonden.")


def main():
    """Lees de commandline-argumenten en voer het juiste commando uit."""
    ap = argparse.ArgumentParser(description="Beheer van de fit2goon monitoring server")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("create-admin").add_argument("username")
    sub.add_parser("list-users")
    sub.add_parser("unlock").add_argument("username")
    args = ap.parse_args()

    database.init_db()
    if args.cmd == "create-admin":
        cmd_create_admin(args.username)
    elif args.cmd == "list-users":
        cmd_list_users()
    elif args.cmd == "unlock":
        cmd_unlock(args.username)


if __name__ == "__main__":
    main()
