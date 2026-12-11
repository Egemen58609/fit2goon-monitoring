"""
charts - grafieken van de meetgegevens met matplotlib (Sprint 7).

Alle functies krijgen gewone Python-data binnen (lijsten met dicts uit
database.py) en geven een PNG-afbeelding terug als bytes. Ze praten zelf niet
met de database, zodat ze los te testen zijn.

matplotlib draait met de backend "Agg": die tekent naar een bestand of naar
het geheugen en heeft geen scherm nodig. Dat is nodig op een server zonder GUI.

Grafieken per agent (agent_chart):
    usage     CPU %, RAM % en disk % door de tijd, met de grenzen 70 en 90 %
    network   netwerkverkeer uit en in, in MB per minuut
    load      load average (1 min) en het aantal processen

Grafieken over alle agents:
    overview_current_chart   staafdiagram met de laatste CPU/RAM/disk per agent
    overview_history_chart   CPU of RAM van alle agents samen in één lijngrafiek

Gebruik:
    import charts
    png = charts.agent_chart(rows, "usage", "rocky1")
"""
import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")  # geen scherm nodig: altijd vóór pyplot importeren
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

#: Soorten grafieken die per agent beschikbaar zijn.
AGENT_KINDS = ("usage", "network", "load")
#: Soorten grafieken over alle agents samen.
OVERVIEW_KINDS = ("current", "cpu", "mem")

#: Kleuren die in het hele dashboard hetzelfde betekenen.
COLORS = {"cpu": "#1f6feb", "mem": "#8250df", "disk": "#bf8700",
          "sent": "#0a7b34", "recv": "#cf222e", "load": "#1f6feb", "proc": "#6b7785"}
#: Grenzen voor oranje en rood, gelijk aan de kleuren in de tabellen.
WARN_LEVEL = 70
CRIT_LEVEL = 90


def to_float(value):
    """Zet een waarde uit de database om naar float, of None.

    >>> to_float("12.5")
    12.5
    >>> to_float(None) is None
    True
    >>> to_float("geen getal") is None
    True
    """
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def net_rate(rows, field):
    """Reken een oplopende teller (MB sinds opstart) om naar MB per minuut.

    De agents sturen het totale netwerkverkeer sinds het opstarten van de
    machine. Voor een grafiek is het verschil per minuut interessanter. Als de
    teller kleiner wordt (de machine is herstart) of als er geen tijdsverschil
    is, wordt dat punt None, zodat er geen onzinpiek in de grafiek komt.

    >>> from datetime import datetime as dt
    >>> rows = [
    ...     {"measured_at": dt(2026, 12, 11, 12, 0, 0), "net_sent_mb": 100},
    ...     {"measured_at": dt(2026, 12, 11, 12, 0, 30), "net_sent_mb": 103},
    ...     {"measured_at": dt(2026, 12, 11, 12, 1, 0), "net_sent_mb": 1},
    ... ]
    >>> net_rate(rows, "net_sent_mb")
    [None, 6.0, None]

    :param rows: metingen, oudste eerst, met 'measured_at' en het veld
    :param field: naam van de teller, bijv. 'net_sent_mb'
    :return: lijst met MB/min, even lang als rows
    """
    rates = [None]
    for prev, cur in zip(rows, rows[1:]):
        a, b = to_float(prev.get(field)), to_float(cur.get(field))
        seconds = (cur["measured_at"] - prev["measured_at"]).total_seconds()
        if a is None or b is None or seconds <= 0 or b < a:
            rates.append(None)
        else:
            rates.append(round((b - a) / seconds * 60, 2))
    return rates


def _new_figure(title, width=9.0, height=3.2):
    """Maak een lege figuur in de stijl van het dashboard."""
    fig, ax = plt.subplots(figsize=(width, height), dpi=100)
    fig.patch.set_facecolor("white")
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold", color="#1d2733")
    ax.grid(True, color="#e3e8ee", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.tick_params(colors="#4a5562", labelsize=8)
    return fig, ax


def _time_axis(ax):
    """Zet de x-as in uren:minuten."""
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=8))


def _percent_axis(ax):
    """Y-as van 0 tot 100 %, met wat ruimte erboven voor de legenda."""
    ax.set_ylim(0, 118)
    ax.set_yticks(range(0, 101, 20))


def _to_png(fig):
    """Sla de figuur op als PNG in het geheugen en geef de bytes terug."""
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)  # belangrijk: anders loopt het geheugen van de server vol
    return buf.getvalue()


def empty_chart(title, message="Nog geen metingen in deze periode"):
    """Grafiek met alleen een melding, voor als er (nog) geen data is.

    :return: PNG als bytes
    """
    fig, ax = _new_figure(title)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.text(0.5, 0.5, message, ha="center", va="center", color="#6b7785",
            fontsize=11, transform=ax.transAxes)
    return _to_png(fig)


def _footer(ax, rows):
    """Zet onderin de tijd van de laatste meting, zodat je ziet dat hij live is."""
    last = rows[-1]["measured_at"].strftime("%H:%M:%S")
    ax.text(1.0, -0.22, f"laatste meting {last}, getekend {datetime.now():%H:%M:%S}",
            ha="right", va="top", fontsize=7, color="#6b7785", transform=ax.transAxes)


def agent_chart(rows, kind, hostname):
    """Teken een grafiek voor één agent.

    :param rows: metingen van die agent, oudste eerst (database.get_series)
    :param kind: een van AGENT_KINDS
    :param hostname: naam van de agent, komt in de titel
    :return: PNG als bytes
    :raises ValueError: bij een onbekende soort grafiek
    """
    if kind not in AGENT_KINDS:
        raise ValueError(f"onbekende grafiek: {kind}")
    titles = {"usage": f"{hostname}: CPU, RAM en disk (%)",
              "network": f"{hostname}: netwerkverkeer (MB per minuut)",
              "load": f"{hostname}: load average en processen"}
    if not rows:
        return empty_chart(titles[kind])

    times = [r["measured_at"] for r in rows]
    fig, ax = _new_figure(titles[kind])

    if kind == "usage":
        for field, label, key in (("cpu_percent", "CPU", "cpu"), ("mem_percent", "RAM", "mem"),
                                  ("disk_percent", "Disk", "disk")):
            ax.plot(times, [to_float(r.get(field)) for r in rows], label=label,
                    color=COLORS[key], linewidth=1.6)
        ax.axhline(WARN_LEVEL, color="#f0a020", linewidth=1, linestyle="--")
        ax.axhline(CRIT_LEVEL, color="#cf222e", linewidth=1, linestyle="--")
        _percent_axis(ax)
        ax.set_ylabel("%", fontsize=8)
    elif kind == "network":
        ax.plot(times, net_rate(rows, "net_sent_mb"), label="uit", color=COLORS["sent"], linewidth=1.6)
        ax.plot(times, net_rate(rows, "net_recv_mb"), label="in", color=COLORS["recv"], linewidth=1.6)
        ax.set_ylim(bottom=0)
        ax.set_ylabel("MB/min", fontsize=8)
    else:  # load
        loads = [to_float(r.get("load_1min")) for r in rows]
        if any(v is not None for v in loads):
            ax.plot(times, loads, label="load 1 min", color=COLORS["load"], linewidth=1.6)
        else:
            ax.text(0.01, 0.92, "geen load average (Windows)", fontsize=8,
                    color="#6b7785", transform=ax.transAxes)
        ax.set_ylim(bottom=0)
        ax.set_ylabel("load", fontsize=8)
        ax2 = ax.twinx()
        ax2.plot(times, [to_float(r.get("process_count")) for r in rows], label="processen",
                 color=COLORS["proc"], linewidth=1.2, linestyle=":")
        ax2.set_ylabel("processen", fontsize=8)
        ax2.tick_params(colors="#4a5562", labelsize=8)
        ax2.spines["top"].set_visible(False)
        ax2.legend(loc="upper right", fontsize=8, frameon=False)

    _time_axis(ax)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(loc="upper left", fontsize=8, frameon=False, ncol=3)
    _footer(ax, rows)
    return _to_png(fig)


def overview_current_chart(agents):
    """Staafdiagram met de laatste CPU, RAM en disk van elke agent.

    :param agents: lijst met dicts uit database.get_overview (hostname, cpu_percent, ...)
    :return: PNG als bytes
    """
    title = "Huidige belasting per agent (%)"
    agents = [a for a in agents if a.get("measured_at")]
    if not agents:
        return empty_chart(title, "Nog geen agents met metingen")

    names = [a["hostname"] for a in agents]
    width = 0.26
    fig, ax = _new_figure(title, height=3.4)
    for i, (field, label, key) in enumerate((("cpu_percent", "CPU", "cpu"), ("mem_percent", "RAM", "mem"),
                                             ("disk_percent", "Disk", "disk"))):
        values = [to_float(a.get(field)) or 0 for a in agents]
        xs = [n + (i - 1) * width for n in range(len(agents))]
        bars = ax.bar(xs, values, width, label=label, color=COLORS[key])
        ax.bar_label(bars, fmt="%.0f", fontsize=7, padding=2)
    ax.set_xticks(range(len(agents)))
    ax.set_xticklabels(names, fontsize=9)
    ax.axhline(CRIT_LEVEL, color="#cf222e", linewidth=1, linestyle="--")
    ax.set_ylim(0, 105)
    ax.legend(loc="upper right", fontsize=8, frameon=False, ncol=3)
    ax.text(1.0, -0.16, f"getekend {datetime.now():%H:%M:%S}", ha="right", va="top",
            fontsize=7, color="#6b7785", transform=ax.transAxes)
    return _to_png(fig)


def overview_history_chart(rows, field="cpu_percent"):
    """Lijngrafiek met één lijn per agent, bijvoorbeeld de CPU van alle machines.

    :param rows: dicts met hostname, measured_at en het veld, oudste eerst
    :param field: 'cpu_percent' of 'mem_percent'
    :return: PNG als bytes
    """
    label = {"cpu_percent": "CPU", "mem_percent": "RAM"}.get(field, field)
    title = f"{label} van alle agents (%)"
    if not rows:
        return empty_chart(title)

    per_host = {}
    for r in rows:
        per_host.setdefault(r["hostname"], []).append(r)
    fig, ax = _new_figure(title)
    for host, host_rows in sorted(per_host.items()):
        ax.plot([r["measured_at"] for r in host_rows], [to_float(r.get(field)) for r in host_rows],
                label=host, linewidth=1.6)
    ax.axhline(CRIT_LEVEL, color="#cf222e", linewidth=1, linestyle="--")
    _percent_axis(ax)
    _time_axis(ax)
    ax.legend(loc="upper left", fontsize=8, frameon=False, ncol=4)
    _footer(ax, rows)
    return _to_png(fig)
