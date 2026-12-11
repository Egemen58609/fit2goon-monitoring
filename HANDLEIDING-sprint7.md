# Handleiding Sprint 7 Automation: grafieken en CI/CD

Volg de delen op volgorde. Deel 1 kan thuis, deel 2 en 3 alleen als de schoolkit aan staat.
Achteraan staat de lijst met screenshots voor Canvas.

---

## Deel 1: code in git en de CI-straat (op je laptop, kan thuis)

### 1.1 Repository maken op GitHub
1. Ga naar https://github.com/new
2. Repository name: `fit2goon-monitoring`
3. Kies **Private** (verplicht: later draait er een runner op jullie server, dat mag niet bij een publieke repo).
4. Vink **niets** aan (geen README, geen .gitignore). Klik **Create repository**.

### 1.2 Code uitpakken en pushen (PowerShell)
```powershell
cd $HOME\Downloads
Expand-Archive .\sprint7-fit2goon-monitoring.zip -DestinationPath . -Force
cd .\fit2goon-monitoring
git init
git add .
git status
```
**Controle:** in de lijst van `git status` mogen **geen** bestanden staan die eindigen op `.env`, `.key` of `.pem`.
De `.gitignore` houdt ze tegen.

```powershell
git commit -m "Sprint 7: grafieken met matplotlib en CI/CD met GitHub Actions"
git branch -M main
git remote add origin https://github.com/egemen58609/fit2goon-monitoring.git
git push -u origin main
```
Verwacht: een inlogvenster van GitHub (kies *Sign in with your browser*), daarna `branch 'main' set up to track 'origin/main'`.

### 1.3 De CI-straat bekijken
1. Ga naar https://github.com/egemen58609/fit2goon-monitoring/actions
2. Klik op de run **"Sprint 7: grafieken met matplotlib ..."** van de workflow **CI - checks, tests en security**.
3. Na ongeveer 1 tot 2 minuten zijn alle vier de jobs groen:
   - Code checks (flake8)
   - Tests (pytest + doctests) op Python 3.9
   - Tests (pytest + doctests) op Python 3.12
   - Security checks (Bandit + pip-audit)

De workflow **CD - deploy naar rocky1** blijft op *Queued* (wachten) staan. Dat is normaal: er is nog geen
runner. Je kunt hem annuleren of laten staan. Doe je deel 3 niet, verwijder dan `.github/workflows/deploy.yml`
en push opnieuw.

Verwachte uitvoer per job:

| Job | Stap | Je ziet |
|---|---|---|
| Code checks | Stijl en complexiteit | `0` |
| Tests | Test with pytest | `38 passed` |
| Security | Bandit | `No issues identified.` |
| Security | pip-audit (server en agent) | `No known vulnerabilities found` |
| Security | Controle geheimen | `Geen .env, .key of .pem bestanden gevonden.` |

---

## Deel 2: grafieken op rocky1 zetten (schoolkit aan)

### 2.1 Code naar rocky1 kopieren (PowerShell op je laptop, in de map Downloads)
```powershell
cd $HOME\Downloads
scp -r .\fit2goon-monitoring root@192.168.88.246:/root/
```
Wachtwoord: `Pa$$w0rd`. Lukt scp niet? Maak dan op rocky1 (Proxmox-console) een clone met
`git clone https://github.com/egemen58609/fit2goon-monitoring.git /root/fit2goon-monitoring`
(gebruikersnaam en als wachtwoord een GitHub-token met de scope `repo`).

### 2.2 Back-up, matplotlib en nieuwe code (op rocky1 als root)
```bash
cp -a /opt/monitoring /opt/monitoring-sprint6-backup
dnf -y install python3-pip rsync
pip3 install matplotlib
cp -r /root/fit2goon-monitoring/server/. /opt/monitoring/
systemctl restart monitoring
systemctl status monitoring --no-pager
```
Verwacht: `Active: active (running)`. Controleer ook:
```bash
journalctl -u monitoring -n 15 --no-pager
curl --cacert /etc/monitoring/ca.crt https://192.168.88.246:5000/api/health
```
Verwacht: `{"database":"ok","status":"ok"}`.

### 2.3 Grafieken bekijken
1. Open https://192.168.88.246:5000 en log in. Heb je nog geen account? Op rocky1:
   `cd /opt/monitoring && bash -c 'set -a; . /etc/monitoring/monitoring.env; python3 manage.py create-admin egemen'`
2. Op het **Dashboard** staan bovenaan nu twee grafieken.
3. Klik bovenin op **Grafieken**. Naast de titel staat **live, bijgewerkt hh:mm:ss**. Die tijd verspringt elke
   10 seconden en de grafieken worden opnieuw getekend.
4. Klik bij een agent op **details**. Daar staan drie grafieken met de knoppen **15 min, 1 uur, 6 uur, 24 uur**.

Tip voor een mooie grafiek: laat op rocky1 even de CPU stijgen met
`timeout 90 sh -c 'while :; do :; done' &` en kijk hoe de lijn op de grafiekenpagina omhoog gaat.

**Terugdraaien** als er iets misgaat:
```bash
rm -rf /opt/monitoring && cp -a /opt/monitoring-sprint6-backup /opt/monitoring && systemctl restart monitoring
```

---

## Deel 3 (optioneel, boven niveau): automatische deploy naar rocky1

rocky1 zit in een prive-netwerk, GitHub kan er niet bij. Daarom installeer je op rocky1 een
**self-hosted runner**: die maakt zelf een uitgaande verbinding met GitHub en haalt de deploy-taak op.
De runner draait als aparte gebruiker `ghrunner` (niet als root) en mag via sudo alleen het deploy-script starten.

### 3.1 Voorbereiden (rocky1, als root)
```bash
dnf -y install rsync tar libicu
useradd -m ghrunner
install -o root -g root -m 755 /root/fit2goon-monitoring/deploy/monitoring-deploy.sh /usr/local/sbin/monitoring-deploy
echo 'ghrunner ALL=(root) NOPASSWD: /usr/local/sbin/monitoring-deploy' > /etc/sudoers.d/ghrunner
chmod 440 /etc/sudoers.d/ghrunner
visudo -cf /etc/sudoers.d/ghrunner
```
Verwacht bij de laatste regel: `/etc/sudoers.d/ghrunner: parsed OK`.

### 3.2 Runner installeren
1. Ga op GitHub naar je repo, **Settings, Actions, Runners, New self-hosted runner**, kies **Linux, x64**.
2. Op rocky1:
```bash
su - ghrunner
mkdir actions-runner && cd actions-runner
```
3. Kopieer van de GitHub-pagina de regels bij **Download** (`curl -o ...` en `tar xzf ...`) en voer ze uit.
4. Configureren, met het token van de GitHub-pagina:
```bash
./config.sh --url https://github.com/egemen58609/fit2goon-monitoring --token <TOKEN-VAN-GITHUB> --name rocky1 --labels rocky1 --unattended
exit
```
5. Als service starten (weer als root):
```bash
cd /home/ghrunner/actions-runner
./svc.sh install ghrunner
./svc.sh start
./svc.sh status
```
Verwacht: `active (running)`. Op GitHub staat de runner **rocky1** nu op **Idle** (groen).

### 3.3 Testen
Maak een kleine wijziging op je laptop, bijvoorbeeld in `server/templates/charts.html` de tekst onder de titel,
en push:
```powershell
git add .
git commit -m "Test automatische deploy"
git push
```
Eerst draait de CI. Is die groen, dan start **CD - deploy naar rocky1** vanzelf. In de log van de stap
*Uitrollen* zie je onder andere `Back-up gemaakt`, `Service monitoring herstart` en
`Healthcheck OK, deploy van ... geslaagd`. Ververs de website: je wijziging staat erop.

Faalt de healthcheck, dan zet het script automatisch de back-up terug (rollback).

---

## Screenshots voor Canvas

| # | Wat | Waar |
|---|---|---|
| 1 | **Randvoorwaarde**: Scripting sprint 6 (matplotlib en OO) op niveau | Canvas, je beoordeling |
| 2 | Grafiekenpagina met **live, bijgewerkt** en echte data van de agents | https://192.168.88.246:5000/grafieken |
| 3 | Detailpagina van een agent met de drie grafieken | klik op *details* bij een agent |
| 4 | De repository met de code in git | https://github.com/egemen58609/fit2goon-monitoring |
| 5 | Actions-run met alle jobs groen | Actions, run openen (de *Summary*) |
| 6 | Job **Tests**, stap *Test with pytest* opengeklapt: `38 passed` | in de run, job Tests |
| 7 | Job **Security**: stappen Bandit en pip-audit opengeklapt | in de run, job Security |
| 8 | (optioneel) Run **CD - deploy naar rocky1** groen met `Healthcheck OK` | Actions |

Bonus voor screenshot 7: zet tijdelijk een onveilige regel in de code, bijvoorbeeld in `server/app.py`
`app.run(debug=True)`, en push. De job Security wordt rood (Bandit B201). Haal de regel weg en push opnieuw.
Zo laat je zien dat de straat echt fouten tegenhoudt.

---

## Problemen

| Probleem | Oplossing |
|---|---|
| `git push` geweigerd: *refusing to allow ... workflow* | opnieuw inloggen: `git credential-manager github logout`, daarna opnieuw `git push` |
| Grafiek toont *Nog geen metingen in deze periode* | draaien de agents? `systemctl status monitor-agent` op de agent. Kies een langere periode |
| Website geeft 500 na de update | `journalctl -u monitoring -n 30`. Meestal ontbreekt matplotlib: `pip3 install matplotlib` |
| `ModuleNotFoundError: matplotlib` in de service | pip installeerde voor een andere Python: `/usr/bin/python3 -m pip install matplotlib` |
| Deploy blijft op *Queued* | runner staat uit (kit uit) of `./svc.sh status` geeft een fout |
| Bandit geeft `WARNING nosec encountered ... but no failed test` | bekende melding van Bandit bij regels over meerdere lijnen, niet erg. Het resultaat telt: `No issues identified` |
