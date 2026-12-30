"""Generate gpu.json, the GPU and local model Grafana dashboard.

Run: python3 gpu.py gpu.json (then commit both files).
The GPU metrics come from hardware/nvidia-gpu-exporter, the model metrics from
ai/llama-cpp: llama.cpp for Muse and Strata for Qwen4, which uses the same metric
names. Only the RTX 3080 Ti, which runs one of them at a time: the RTX
2060 of the desktop is on the Proxmox cooling dashboard. Speeds divide tokens by
the time spent on them, so idle time does not lower them.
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


def speed(tokens, seconds):
    return (
        f"sum by (model) (rate(llamacpp:{tokens}[$__rate_interval]))"
        f" / (sum by (model) (rate(llamacpp:{seconds}[$__rate_interval])) > 0)"
    )


row("GPU now")
stat(
    "GPU usage",
    'max(nvidia_smi_utilization_gpu_ratio{instance="k8s-gpu-0"})',
    "percentunit",
    decimals=0,
)
stat(
    "Memory used",
    'max(nvidia_smi_memory_used_bytes{instance="k8s-gpu-0"} / nvidia_smi_memory_total_bytes{instance="k8s-gpu-0"})',
    "percentunit",
    decimals=0,
    desc="The local model keeps almost all of the card's memory in use, also when idle.",
)
stat(
    "Temperature",
    'max(nvidia_smi_temperature_gpu{instance="k8s-gpu-0"})',
    "celsius",
    limits(80, 88),
)
stat("Fan", 'max(nvidia_smi_fan_speed_ratio{instance="k8s-gpu-0"})', "percentunit", decimals=0)
stat("Power", 'sum(nvidia_smi_power_draw_watts{instance="k8s-gpu-0"})', "watt", decimals=0)
stat(
    "Energy, last 24 hours",
    'sum(avg_over_time(nvidia_smi_power_draw_watts{instance="k8s-gpu-0"}[24h])) * 24 / 1000',
    "kwatth",
    decimals=1,
    desc="Average power of the card times 24 hours. Too rough until a full day is measured.",
)

row("GPU")
timeseries(
    "Usage",
    [
        ("GPU", 'max(nvidia_smi_utilization_gpu_ratio{instance="k8s-gpu-0"})'),
        ("Memory bus", 'max(nvidia_smi_utilization_memory_ratio{instance="k8s-gpu-0"})'),
    ],
    "percentunit",
    top=1,
)
timeseries(
    "Memory",
    [
        ("Used", 'sum(nvidia_smi_memory_used_bytes{instance="k8s-gpu-0"})'),
        ("Total", 'sum(nvidia_smi_memory_total_bytes{instance="k8s-gpu-0"})'),
    ],
    "bytes",
)
timeseries("Temperature", [("GPU", 'max(nvidia_smi_temperature_gpu{instance="k8s-gpu-0"})')], "celsius", w=8)
timeseries(
    "Power",
    [
        ("Draw", 'sum(nvidia_smi_power_draw_watts{instance="k8s-gpu-0"})'),
        ("Limit", 'sum(nvidia_smi_enforced_power_limit_watts{instance="k8s-gpu-0"})'),
    ],
    "watt",
    w=8,
)
timeseries(
    "PCIe traffic",
    [
        ("To the card", 'sum(nvidia_smi_pcie_throughput_rx_bytes_per_second{instance="k8s-gpu-0"})'),
        ("From the card", 'sum(nvidia_smi_pcie_throughput_tx_bytes_per_second{instance="k8s-gpu-0"})'),
    ],
    "Bps",
    w=8,
)

row("Local models")
timeseries(
    "Writing speed",
    [("{{model}}", speed("tokens_predicted_total", "tokens_predicted_seconds_total"))],
    "none",
    desc="Tokens per second while the model writes an answer. Gaps: no requests.",
)
timeseries(
    "Reading speed",
    [("{{model}}", speed("prompt_tokens_total", "prompt_seconds_total"))],
    "none",
    desc="Tokens per second while the model reads a prompt. Gaps: no requests.",
)
timeseries(
    "Tokens per hour",
    [
        ("Read, {{model}}", "sum by (model) (increase(llamacpp:prompt_tokens_total[1h]))"),
        ("Written, {{model}}", "sum by (model) (increase(llamacpp:tokens_predicted_total[1h]))"),
    ],
    "short",
)
timeseries(
    "Requests",
    [
        ("Running, {{model}}", "sum by (model) (llamacpp:requests_processing)"),
        ("Waiting, {{model}}", "sum by (model) (llamacpp:requests_deferred)"),
    ],
    "none",
    desc="A model handles one request at a time; others wait. Requests that wait for a switch of model are not counted.",
)

dash = {
    "title": "GPU and local model",
    "uid": "gpu",
    "tags": ["gpu", "ai"],
    "timezone": "browser",
    "editable": True,
    "schemaVersion": 41,
    "time": {"from": "now-6h", "to": "now"},
    "refresh": "30s",
    "panels": panels,
    "templating": {"list": []},
}
with open(sys.argv[1], "w") as f:
    f.write(json.dumps(dash, indent=2) + "\n")
