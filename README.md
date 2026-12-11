# fit2goon monitoring

Monitoringsysteem van team fit2goon (HU, TICT-CSC-VS3C). Agents op Linux en Windows sturen elke 30 seconden
ondertekende metingen naar een centrale Flask-server met MariaDB. De website toont de gegevens in tabellen
en, vanaf Sprint 7, in live grafieken.

| Sprint | Wat |
|---|---|
| 4 en 5 | agents, centrale server, MariaDB, tabellen op de website (Sebastian Godziejewski) |
| 6 | security (HTTPS, login, RSA-handtekeningen) en eigen modules (Sebastian Godziejewski) |
| 7 | grafieken met matplotlib en een CI/CD-straat met GitHub Actions (Egemen Hasdemir) |

## Mappen

```
server/            Flask-server (app.py, web.py, api.py, charts.py, database.py, ...)
server/templates/  HTML-templates
agents/linux/      Linux-agent (Python)
agents/windows/    Windows-agent (PowerShell)
tests/             pytest-tests en doctests (draaien zonder database)
deploy/            script voor automatische uitrol naar rocky1
docs/              pydoc-documentatie van de modules (Sprint 6)
.github/workflows/ ci.yml (checks, tests, security) en deploy.yml (uitrol)
```

## Grafieken (Sprint 7)

`server/charts.py` tekent met matplotlib (backend Agg, geen scherm nodig) PNG-afbeeldingen uit de database.

| URL | Grafiek |
|---|---|
| `/grafieken` | pagina met alle grafieken, ververst elke 10 seconden zichzelf |
| `/chart/overview/current.png` | staafdiagram: CPU, RAM en disk per agent op dit moment |
| `/chart/overview/cpu.png` en `mem.png` | CPU of RAM van alle agents door de tijd |
| `/chart/agent/<host>/usage.png` | CPU, RAM en disk van een agent, met grenzen 70 en 90 % |
| `/chart/agent/<host>/network.png` | netwerkverkeer in MB per minuut |
| `/chart/agent/<host>/load.png` | load average en aantal processen |

Alle grafiekroutes zitten achter de login. Met `?minutes=` kies je de periode (5 minuten tot 24 uur, wordt begrensd).

## CI/CD

`.github/workflows/ci.yml` draait bij elke push:

| Job | Tool | Controleert |
|---|---|---|
| Code checks | flake8 | syntaxfouten, stijl, complexiteit |
| Tests | pytest | 38 tests en doctests, op Python 3.9 (zoals rocky1) en 3.12 |
| Security | Bandit | onveilige constructies in de Python-code |
| Security | pip-audit | bekende kwetsbaarheden (CVE's) in de dependencies |
| Security | eigen check | er staan geen .env, .key of .pem bestanden in git |

`.github/workflows/deploy.yml` rolt na een groene CI automatisch uit naar rocky1 via een self-hosted runner,
met back-up, healthcheck en automatische rollback.

### Bandit-uitzonderingen (# nosec) en waarom

| Plek | Melding | Waarom veilig |
|---|---|---|
| `agents/linux/collector.py` | B404, B603 subprocess | vast programma met volledig pad, lijst met argumenten, geen shell |
| `agents/linux/signer.py` | B310 urlopen | er wordt eerst gecontroleerd dat de URL met https:// begint |
| `server/config.py` | B104 bind op 0.0.0.0 | agents in het LAN moeten de server bereiken; firewall laat alleen 5000/tcp toe |
| `server/database.py` | B608 SQL-string | kolomnamen komen uit een vaste lijst in de code, waarden gaan als parameter mee |

## Lokaal testen

```
pip install -r server/requirements.txt -r requirements-dev.txt
python -m pytest
flake8 server agents/linux tests
bandit -r server agents/linux
pip-audit -r server/requirements.txt
```
