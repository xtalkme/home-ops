"""Generate cloudflare-tunnel.json, the Cloudflare tunnel traffic Grafana dashboard.

Run: python3 cloudflare-tunnel.py cloudflare-tunnel.json (then commit both files).
Prometheus only. Tunnel volume comes from cloudflared's QUIC counters
(quic_client_sent_bytes / quic_client_receive_bytes, one series per tunnel
connection): sent is what visitors download, received is what they upload.
Per app comes from envoy-external, the only Envoy behind the tunnel:
envoy_cluster_upstream_cx_rx_bytes_total per HTTPRoute is what the app sent
back. Its total is a bit below the tunnel's (no TLS and QUIC overhead).
Thresholds match the alerts in network/cloudflare-tunnel/app/prometheusrule.yaml.
"""

import json
import sys

PROM = {"type": "prometheus", "uid": "prometheus"}
SENT = "quic_client_sent_bytes"
RECV = "quic_client_receive_bytes"
EXT = 'pod=~"envoy-external-.*",envoy_cluster_name=~"httproute/.*"'
# httproute/<namespace>/<name>/rule/<n> -> app="<namespace>/<name>"
APP = 'label_replace({m}, "app", "$1/$2", "envoy_cluster_name", "httproute/([^/]+)/([^/]+)/.*")'
DAY_LIMIT = 5e9
WEEK_LIMIT = 20e9
APP_DAY_LIMIT = 2e9

panels = []
state = {"x": 0, "y": 0, "id": 0}


def place(p, w, h):
    state["id"] += 1
    p["id"] = state["id"]
    p["gridPos"] = {"x": state["x"], "y": state["y"], "w": w, "h": h}
    panels.append(p)
    state["x"] += w
    if state["x"] >= 24:
        state["x"], state["y"] = 0, state["y"] + h


def row(title):
    state["x"] = 0
    state["id"] += 1
    panels.append({"id": state["id"], "type": "row", "title": title, "collapsed": False,
                   "gridPos": {"x": 0, "y": state["y"], "w": 24, "h": 1}, "panels": []})
    state["y"] += 1


def target(expr, legend=None, ref="A", instant=False, interval=None):
    t = {"refId": ref, "datasource": PROM, "expr": expr, "editorMode": "code"}
    if legend:
        t["legendFormat"] = legend
    if instant:
        t["instant"], t["range"], t["format"] = True, False, "table"
    if interval:
        t["interval"] = interval
    return t


def thresholds(*steps):
    s = [{"color": "green", "value": None}]
    s += [{"color": c, "value": v} for v, c in steps]
    return {"mode": "absolute", "steps": s}


def stat(title, expr, limit=None, desc=None, w=6, h=4):
    steps = [(limit * 0.5, "yellow"), (limit, "red")] if limit else []
    place({"type": "stat", "title": title, "description": desc or "", "datasource": PROM,
           "targets": [target(expr, instant=False)],
           "fieldConfig": {"defaults": {"unit": "decbytes", "decimals": 1,
                                        "thresholds": thresholds(*steps)}, "overrides": []},
           "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                       "colorMode": "value", "graphMode": "none", "textMode": "value",
                       "justifyMode": "auto", "orientation": "auto"}}, w, h)


def timeseries(title, targets, unit, desc=None, w=12, h=8, bars=False, stack=False, limit=None):
    custom = {"drawStyle": "bars" if bars else "line", "fillOpacity": 60 if bars else 10,
              "lineWidth": 1, "showPoints": "never",
              "stacking": {"mode": "normal" if stack else "none", "group": "A"}}
    defaults = {"unit": unit, "custom": custom}
    if limit:
        custom["thresholdsStyle"] = {"mode": "dashed"}
        defaults["thresholds"] = thresholds((limit, "red"))
    place({"type": "timeseries", "title": title, "description": desc or "", "datasource": PROM,
           "targets": targets,
           "fieldConfig": {"defaults": defaults, "overrides": []},
           "options": {"legend": {"displayMode": "table", "placement": "right",
                                  "calcs": ["sum"] if bars else ["mean", "max"]},
                       "tooltip": {"mode": "multi", "sort": "desc"}}}, w, h)


def per_app(window):
    m = "sum by (envoy_cluster_name) (increase(envoy_cluster_upstream_cx_rx_bytes_total{%s}[%s]))" % (EXT, window)
    return "sort_desc(sum by (app) (%s) > 0)" % APP.format(m=m)


def per_app_up(window):
    m = "sum by (envoy_cluster_name) (increase(envoy_cluster_upstream_cx_tx_bytes_total{%s}[%s]))" % (EXT, window)
    return "sum by (app) (%s) > 0" % APP.format(m=m)


row("Tunnel volume")
stat("Downloaded, last 24h", f"sum(increase({SENT}[24h]))", DAY_LIMIT,
     "Bytes cloudflared sent to Cloudflare (what visitors downloaded). Alert above 5 GB.")
stat("Downloaded, last 7d", f"sum(increase({SENT}[7d]))", WEEK_LIMIT,
     "Alert above 20 GB. Prometheus keeps 14 days, so 7d is the longest reliable window.")
stat("Uploaded, last 24h", f"sum(increase({RECV}[24h]))", None,
     "Bytes cloudflared received from Cloudflare (requests and uploads from visitors).")
stat("Uploaded, last 7d", f"sum(increase({RECV}[7d]))")
timeseries("Throughput", [target(f"sum(rate({SENT}[$__rate_interval]))", "download (to visitors)"),
                          target(f"sum(rate({RECV}[$__rate_interval]))", "upload (from visitors)", "B")],
           "Bps", w=12)
timeseries("Per day", [target(f"sum(increase({SENT}[1d]))", "download", interval="1d"),
                       target(f"sum(increase({RECV}[1d]))", "upload", "B", interval="1d")],
           "decbytes", "Totals per day. The dashed line is the 5 GB daily alert.", w=12, bars=True,
           limit=DAY_LIMIT)

row("Per app (envoy-external, behind the tunnel)")
timeseries("Download per app", [target(
    "sum by (app) (%s)" % APP.format(m="sum by (envoy_cluster_name) (rate(envoy_cluster_upstream_cx_rx_bytes_total{%s}[$__rate_interval]))" % EXT),
    "{{app}}")], "Bps", "What each app sent back to visitors, per HTTPRoute.", w=12, stack=True)
place({"type": "table", "title": "Per app: download and upload", "datasource": PROM,
       "description": "Per HTTPRoute on envoy-external. Red: above the 2 GB per app per day alert.",
       "targets": [target(per_app("24h"), ref="A", instant=True),
                   target(per_app("7d"), ref="B", instant=True),
                   target(per_app_up("24h"), ref="C", instant=True)],
       "transformations": [
           {"id": "merge", "options": {}},
           {"id": "organize", "options": {
               "excludeByName": {"Time": True},
               "renameByName": {"app": "App", "Value #A": "Download 24h",
                                "Value #B": "Download 7d", "Value #C": "Upload 24h"},
               "indexByName": {"app": 0, "Value #A": 1, "Value #B": 2, "Value #C": 3}}},
           {"id": "sortBy", "options": {"sort": [{"field": "Download 7d", "desc": True}]}}],
       "fieldConfig": {"defaults": {"unit": "decbytes", "decimals": 1},
                       "overrides": [{"matcher": {"id": "byName", "options": "Download 24h"},
                                      "properties": [{"id": "thresholds", "value": thresholds(
                                          (APP_DAY_LIMIT * 0.5, "yellow"), (APP_DAY_LIMIT, "red"))},
                                          {"id": "custom.cellOptions",
                                           "value": {"type": "color-text"}}]}]},
       "options": {"showHeader": True, "cellHeight": "sm"}}, 12, 8)

row("Alerts")
place({"type": "table", "title": "Tunnel traffic alerts (firing or pending)", "datasource": PROM,
       "description": "Rules in network/cloudflare-tunnel/app/prometheusrule.yaml. "
                      "Notifications are not wired up yet (Alertmanager is off); this table is the place to look.",
       "targets": [target('ALERTS{alertname=~"CloudflareTunnel.*"}', instant=True)],
       "transformations": [{"id": "organize", "options": {
           "excludeByName": {"Time": True, "Value": True, "__name__": True},
           "renameByName": {"alertname": "Alert", "alertstate": "State", "app": "App",
                            "severity": "Severity"}}}],
       "fieldConfig": {"defaults": {}, "overrides": []},
       "options": {"showHeader": True, "cellHeight": "sm"}}, 24, 6)

dashboard = {
    "uid": "cloudflare-tunnel",
    "title": "Cloudflare tunnel traffic",
    "tags": ["cloudflare", "network"],
    "editable": False,
    "schemaVersion": 41,
    "time": {"from": "now-7d", "to": "now"},
    "refresh": "5m",
    "timezone": "browser",
    "templating": {"list": []},
    "annotations": {"list": []},
    "links": [],
    "panels": panels,
}

with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(dashboard, f, indent=2)
    f.write("\n")
