"""Generate proxmox-cooling.json, the Proxmox cooling Grafana dashboard.

Run: python3 proxmox-cooling.py proxmox-cooling.json (then commit both files).
The host metrics come from node exporter on the Proxmox host
(ansible/proxmox.yaml), the GPU metrics from hardware/nvidia-gpu-exporter
and ansible/desktop.yaml: each card is passed through to a VM, so the host
cannot read it.
"""

import json
import sys

PROM = {"type": "prometheus", "uid": "prometheus"}
BLUE = [{"color": "blue", "value": None}]

panels = []
state = {"x": 0, "y": 0, "id": 0}


def place(p, w, h, desc=None):
    state["id"] += 1
    p["id"] = state["id"]
    p["gridPos"] = {"x": state["x"], "y": state["y"], "w": w, "h": h}
    if desc:
        p["description"] = desc
    panels.append(p)
    state["x"] += w
    if state["x"] >= 24:
        state["x"], state["y"] = 0, state["y"] + h


def row(title):
    state["x"] = 0
    place({"type": "row", "title": title, "collapsed": False, "panels": []}, 24, 1)


def prom(expr, legend=None, ref="A", instant=False):
    t = {
        "refId": ref,
        "datasource": PROM,
        "expr": expr,
        "editorMode": "code",
        "range": not instant,
        "instant": instant,
    }
    if legend:
        t["legendFormat"] = legend
    return t


def limits(orange, red):
    return [
        {"color": "green", "value": None},
        {"color": "orange", "value": orange},
        {"color": "red", "value": red},
    ]


def stat(title, expr, unit="none", steps=None, decimals=None, desc=None):
    defaults = {
        "unit": unit,
        "thresholds": {"mode": "absolute", "steps": steps or BLUE},
    }
    if decimals is not None:
        defaults["decimals"] = decimals
    place(
        {
            "type": "stat",
            "title": title,
            "datasource": PROM,
            "targets": [prom(expr, instant=True)],
            "fieldConfig": {"defaults": defaults, "overrides": []},
            "options": {
                "colorMode": "background",
                "graphMode": "none",
                "reduceOptions": {"calcs": ["lastNotNull"]},
            },
        },
        4,
        4,
        desc,
    )


def timeseries(title, series, unit, top=None, w=12, desc=None):
    defaults = {"unit": unit, "min": 0, "custom": {"fillOpacity": 10}}
    if top is not None:
        defaults["max"] = top
    place(
        {
            "type": "timeseries",
            "title": title,
            "datasource": PROM,
            "targets": [
                prom(expr, legend, ref=chr(65 + i))
                for i, (legend, expr) in enumerate(series)
            ],
            "fieldConfig": {"defaults": defaults, "overrides": []},
            "options": {
                "legend": {
                    "displayMode": "table",
                    "placement": "bottom",
                    "calcs": ["lastNotNull", "mean", "max"],
                },
                "tooltip": {"mode": "multi", "sort": "desc"},
            },
        },
        w,
        8,
        desc,
    )


def rpm(chip, sensor):
    return (
        f'max(node_hwmon_fan_rpm{{job="proxmox", sensor="{sensor}"}} * on (instance, chip)'
        f' group_left () node_hwmon_chip_names{{job="proxmox", chip_name="{chip}"}})'
    )


def temp(chip, sensor="temp1"):
    return (
        f'max(node_hwmon_temp_celsius{{job="proxmox", sensor="{sensor}"}} * on (instance, chip)'
        f' group_left () node_hwmon_chip_names{{job="proxmox", chip_name="{chip}"}})'
    )


def at_least(orange, green):
    return [
        {"color": "red", "value": None},
        {"color": "orange", "value": orange},
        {"color": "green", "value": green},
    ]


CPU = temp("coretemp")
COOLANT = temp("x53")
PUMP = rpm("x53", "fan1")
RADIATOR = rpm("nct6687", "fan1")
CASE = rpm("nct6687", "fan3")
LOAD = '1 - avg(rate(node_cpu_seconds_total{job="proxmox", mode="idle"}[$__rate_interval]))'


def gpus(metric):
    return [
        ("RTX 3080 Ti", f'max(nvidia_smi_{metric}{{instance="k8s-gpu-0"}})'),
        ("RTX 2060", f'max(nvidia_smi_{metric}{{instance="linux-desktop"}})'),
    ]


GPU_TEMP = dict(gpus("temperature_gpu"))
OFF = "Empty while the desktop VM is off."

row("Now")
stat("CPU", CPU, "celsius", limits(75, 85), 0, "Full load normally gives 65 °C.")
stat(
    "RTX 3080 Ti",
    GPU_TEMP["RTX 3080 Ti"],
    "celsius",
    limits(83, 88),
    0,
    "Full load normally gives 80 °C.",
)
stat("RTX 2060", GPU_TEMP["RTX 2060"], "celsius", limits(83, 88), 0, OFF)
stat("Coolant", COOLANT, "celsius", limits(40, 50), 1)
stat("Pump", PUMP, "rotrpm", at_least(500, 1500), 0, "Set to 70%, about 2050 rpm.")
stat("Radiator fans", RADIATOR, "rotrpm", at_least(300, 600), 0, "They follow the CPU temperature.")

row("History")
timeseries(
    "Temperature",
    [("CPU", CPU), *gpus("temperature_gpu"), ("Coolant", COOLANT), ("SSD", temp("nvme"))],
    "celsius",
)
timeseries(
    "Fans and pump",
    [("Pump", PUMP), ("Radiator fans", RADIATOR), ("Case fan", CASE)],
    "rotrpm",
)
timeseries("Load", [("CPU", LOAD), *gpus("utilization_gpu_ratio")], "percentunit", top=1, w=8)
timeseries("GPU fans", gpus("fan_speed_ratio"), "percentunit", top=1, w=8)
timeseries("GPU power", gpus("power_draw_watts"), "watt", w=8)

dash = {
    "title": "Proxmox cooling",
    "uid": "proxmox-cooling",
    "tags": ["proxmox", "gpu"],
    "timezone": "browser",
    "editable": True,
    "schemaVersion": 41,
    "time": {"from": "now-1h", "to": "now"},
    "refresh": "30s",
    "panels": panels,
    "templating": {"list": []},
}
with open(sys.argv[1], "w") as f:
    f.write(json.dumps(dash, indent=2) + "\n")
