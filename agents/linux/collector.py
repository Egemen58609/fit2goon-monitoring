"""
collector - verzamelt systeeminformatie op een Linux-machine met psutil.

Gebruik:
    import collector
    data = collector.collect("https://192.168.88.246:5000", ["sshd", "crond"])
"""
import os
import platform
import shutil
import socket
# subprocess is nodig voor 'systemctl is-active'. Altijd met een lijst van
# argumenten (geen shell) en een vast programma, zie service_status().
import subprocess  # nosec B404
import time

import psutil

#: Volledig pad naar systemctl (geen zoektocht via $PATH, Bandit B607).
SYSTEMCTL = shutil.which("systemctl") or "/usr/bin/systemctl"

#: Services die standaard gecontroleerd worden.
DEFAULT_SERVICES = ["sshd", "firewalld", "chronyd", "crond", "mariadb", "httpd"]


def local_ip(server_url):
    """IP-adres van de eigen interface waarmee de server bereikt wordt.

    :param server_url: bijv. https://192.168.88.246:5000
    :return: str of None
    """
    host = server_url.split("//")[-1].split(":")[0].split("/")[0]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((host, 80))
            return s.getsockname()[0]
    except OSError:
        return None


def os_version():
    """Leesbare naam van het besturingssysteem uit /etc/os-release.

    :return: str, bijv. 'Rocky Linux 9.4 (Blue Onyx)'
    """
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.platform()


def service_status(name):
    """Status van een systemd-service.

    :param name: naam van de service
    :return: dict {'name': .., 'status': 'active' / 'inactive' / 'unknown' ..}
    """
    try:
        # Geen shell, vast programma met volledig pad, servicenaam als los argument:
        # er kan geen extra commando "meegesmokkeld" worden.
        r = subprocess.run([SYSTEMCTL, "is-active", "--", name],  # nosec B603
                           capture_output=True, text=True, timeout=5)
        status = r.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        status = "unknown"
    return {"name": name, "status": status}


def top_process():
    """Het proces dat het meeste geheugen gebruikt.

    :return: str, bijv. 'mariadbd (180 MB)'
    """
    best, best_mem = None, -1
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            mem = p.info["memory_info"].rss if p.info["memory_info"] else 0
            if mem > best_mem:
                best, best_mem = p.info["name"], mem
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return f"{best} ({best_mem // 1048576} MB)" if best else ""


def collect(server, services):
    """Verzamel één complete meting.

    :param server: URL van de server (om het juiste eigen IP te bepalen)
    :param services: lijst met servicenamen om te controleren
    :return: dict die als JSON naar de server gaat
    """
    vm = psutil.virtual_memory()
    du = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    return {
        "hostname": socket.gethostname(),
        "os": "Linux",
        "os_version": os_version(),
        "ip_address": local_ip(server),
        "cpu_percent": psutil.cpu_percent(interval=1),
        "mem_percent": vm.percent,
        "mem_used_mb": (vm.total - vm.available) // 1048576,
        "mem_total_mb": vm.total // 1048576,
        "disk_percent": du.percent,
        "disk_free_gb": round(du.free / 1073741824, 1),
        "uptime_seconds": int(time.time() - psutil.boot_time()),
        "load_1min": round(os.getloadavg()[0], 2),
        "process_count": len(psutil.pids()),
        "logged_in_users": len({u.name for u in psutil.users()}),
        "net_sent_mb": round(net.bytes_sent / 1048576, 1),
        "net_recv_mb": round(net.bytes_recv / 1048576, 1),
        "top_process": top_process(),
        "services": [service_status(s) for s in services],
    }
