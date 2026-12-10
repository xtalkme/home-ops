"""Generate cloudflare-ingress.json, the Cloudflare ingress & Authentik Grafana dashboard.

Run: python3 cloudflare-ingress.py cloudflare-ingress.json (then commit both files).
Queries use VictoriaLogs (LogsQL); see the comments on the helpers for the
shape the victoriametrics-logs-datasource plugin returns.
"""
import json
import sys

DS = {"type": "victoriametrics-logs-datasource", "uid": "victorialogs"}
EXT = '{kubernetes.pod_namespace="network",kubernetes.container_name="envoy",kubernetes.pod_name=~"envoy-external-.*"}'
TUN = EXT + " log.cf_ray:*"
AK = '{kubernetes.pod_namespace="security"} log.action:*'
# Dashboard variable client_ip, matched as a prefix (empty matches everything).
# Backticks: LogsQL rejects the regex escapes inside double quotes.
IP = " log.client_ip:~`^${client_ip:regex}`"
DIRECT_IP = " log.downstream_direct_ip:~`^${client_ip:regex}`"
# Dashboard variable country: a Cloudflare / GeoIP country code, case-insensitive
# prefix (two letters match exactly; empty matches everything, also no country).
COUNTRY = " log.country:~`(?i)^${country:regex}`"
AK_COUNTRY = " log.context.geo.country:~`(?i)^${country:regex}`"
TUN_IP = TUN + IP + COUNTRY
AK_IP = AK + IP + AK_COUNTRY
# Clicking an IP or country in a table sets that filter and keeps the other
DASH = "/d/cloudflare-ingress?${__url_time_range}"
LINKS = {
    "ip": [{"title": "Filter dashboard on ${__value.raw}",
            "url": DASH + "&var-client_ip=${__value.raw}&${country:queryparam}"}],
    "country": [{"title": "Filter dashboard on ${__value.raw}",
                 "url": DASH + "&var-country=${__value.raw}&${client_ip:queryparam}"}],
}
LINK_COLUMNS = {"Client IP": "ip", "Source IP": "ip", "Country": "country"}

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


def target(expr, qtype, legend=None):
    t = {"refId": "A", "datasource": DS, "expr": expr, "queryType": qtype, "editorMode": "code"}
    if legend:
        t["legendFormat"] = legend
    return t


def row(title):
    state["x"] = 0
    state["id"] += 1
    panels.append({"id": state["id"], "type": "row", "title": title, "collapsed": False,
                   "gridPos": {"x": 0, "y": state["y"], "w": 24, "h": 1}, "panels": []})
    state["y"] += 1


def timeseries(title, expr, legend, w=12, h=8):
    place({"type": "timeseries", "title": title, "datasource": DS,
           "targets": [target(expr, "statsRange", legend)],
           "fieldConfig": {"defaults": {"custom": {"drawStyle": "bars", "fillOpacity": 60,
                                                   "stacking": {"mode": "normal"}}}, "overrides": []},
           "options": {"legend": {"displayMode": "table", "placement": "right", "calcs": ["sum"]},
                       "tooltip": {"mode": "multi", "sort": "desc"}}}, w, h)


def ip_links(columns):
    return [{"matcher": {"id": "byName", "options": name},
             "properties": [{"id": "links", "value": LINKS[LINK_COLUMNS[name]]}]}
            for _, name in columns if name in LINK_COLUMNS]


def top_table(title, expr, columns, value, w=8, h=8, desc=None):
    """Instant stats query: the plugin returns one frame per row with the
    by-fields as labels, so turn labels into columns and merge the frames."""
    rename = dict(columns)
    rename["Value"] = value
    index = {name: i for i, name in enumerate(list(dict(columns)) + ["Value"])}
    p = {"type": "table", "title": title, "datasource": DS,
         "targets": [target(expr, "stats")],
         "transformations": [
             {"id": "labelsToFields", "options": {"mode": "columns"}},
             {"id": "merge", "options": {}},
             {"id": "organize", "options": {"excludeByName": {"Time": True, "__name__": True},
                                            "indexByName": index, "renameByName": rename}},
             {"id": "sortBy", "options": {"sort": [{"field": value, "desc": True}]}},
         ],
         "options": {"showHeader": True, "cellHeight": "sm"},
         "fieldConfig": {"defaults": {}, "overrides": ip_links(columns)}}
    if desc:
        p["description"] = desc
    place(p, w, h)


def log_table(title, expr, columns, w=24, h=10, desc=None):
    """Raw log query shown as a table: the plugin puts every field except _time
    and _msg in a JSON 'labels' field, so extract it into columns."""
    fields = ", ".join(["_time"] + [c for c, _ in columns])
    rename = dict(columns)
    rename["Time"] = "Time"
    index = {"Time": 0}
    index.update({c: i + 1 for i, (c, _) in enumerate(columns)})
    p = {"type": "table", "title": title, "datasource": DS,
         "targets": [dict(target(expr + " | fields " + fields + " | sort by (_time desc)", "instant"), maxLines=500)],
         "transformations": [
             {"id": "extractFields", "options": {"source": "labels", "format": "json", "replace": False, "keepTime": False}},
             {"id": "organize", "options": {
                 "excludeByName": {"Line": True, "id": True, "labels": True, "streams": True, "streamId": True,
                                   "tsNs": True},
                 "indexByName": index, "renameByName": rename}},
         ],
         "options": {"showHeader": True, "cellHeight": "sm",
                     "sortBy": [{"displayName": "Time", "desc": True}]},
         "fieldConfig": {"defaults": {}, "overrides": [
             {"matcher": {"id": "byName", "options": "Time"},
              "properties": [{"id": "custom.width", "value": 170}]}] + ip_links(columns)}}
    if desc:
        p["description"] = desc
    place(p, w, h)


top = " | sort by (n desc) | limit 20"

row("Cloudflare tunnel → envoy-external")
timeseries("Requests by status", TUN_IP + " | stats by (log.response_code) count() requests", "{{log.response_code}}")
timeseries("Requests by host", TUN_IP + " | stats by (log.authority) count() requests", "{{log.authority}}")
top_table("Top client IPs", TUN_IP + " | stats by (log.client_ip, log.country) count() n" + top,
          [("log.client_ip", "Client IP"), ("log.country", "Country")], "Requests")
top_table("Requests by country", TUN_IP + " | stats by (log.country) count() n" + top,
          [("log.country", "Country")], "Requests")
top_table("Top user agents", TUN_IP + " | stats by (log.user_agent) count() n" + top,
          [("log.user_agent", "User agent")], "Requests")
top_table("4xx/5xx by host and path",
          TUN_IP + " log.response_code:>=400 | stats by (log.authority, log.path, log.response_code) count() n | sort by (n desc) | limit 25",
          [("log.authority", "Host"), ("log.path", "Path"), ("log.response_code", "Status")], "Requests", w=12,
          desc="Scanners show up here as many 404s on paths that do not exist.")
top_table("Not through the tunnel",
          EXT + " -log.cf_ray:*" + DIRECT_IP + " | stats by (log.downstream_direct_ip, log.authority) count() n" + top,
          [("log.downstream_direct_ip", "Source IP"), ("log.authority", "Host")], "Requests", w=12,
          desc="envoy-external requests without a Cf-Ray header: sent straight to the LAN address instead of through Cloudflare."
               " Not filtered on Country: these requests carry no Cloudflare country.")
top_table("Calls by IP, host and path",
          TUN_IP + " | stats by (log.client_ip, log.method, log.authority, log.path, log.response_code) count() n"
                   " | sort by (n desc) | limit 50",
          [("log.client_ip", "Client IP"), ("log.method", "Method"), ("log.authority", "Host"),
           ("log.path", "Path"), ("log.response_code", "Status")], "Requests", w=24, h=10,
          desc="What each client called. Set Client IP above, or click an IP, to see one client only.")
log_table("Recent tunnel requests", TUN_IP,
          [("log.client_ip", "Client IP"), ("log.country", "Country"), ("log.method", "Method"),
           ("log.authority", "Host"), ("log.path", "Path"), ("log.response_code", "Status"),
           ("log.user_agent", "User agent")])

row("Authentik")
timeseries("Login events",
           AK_IP + " log.action:in(login, login_failed, authorize_application, logout) | stats by (log.action) count() events",
           "{{log.action}}")
top_table("Failed logins by IP",
          AK_IP + ' log.action:="login_failed" | stats by (log.client_ip, log.context.geo.country) count() n' + top,
          [("log.client_ip", "Client IP"), ("log.context.geo.country", "Country")], "Failures", w=12,
          desc="Many failures from one IP is a brute-force signal.")
log_table("Logins and app access",
          AK_IP + " log.action:in(login, login_failed, authorize_application, logout)",
          [("log.action", "Action"), ("log.user.username", "User"), ("log.context.username", "Username tried"),
           ("log.context.authorized_application.name", "Application"), ("log.client_ip", "Client IP"),
           ("log.context.geo.country", "Country"), ("log.context.geo.city", "City")])
log_table("All Authentik events",
          AK_IP,
          [("log.action", "Action"), ("log.user.username", "User"), ("log.client_ip", "Client IP"),
           ("log.context.http_request.path", "Path"), ("log.context.message", "Message")],
          desc="Every Authentik event. Most useful with Client IP set: everything one client did in Authentik.")
log_table("Security-relevant events",
          AK_IP + " log.action:in(suspicious_request, password_set, impersonation_started, impersonation_ended,"
               " secret_view, secret_rotate, policy_exception, system_exception, configuration_error)",
          [("log.action", "Action"), ("log.user.username", "User"), ("log.client_ip", "Client IP"),
           ("log.context.message", "Message")])

dash = {"title": "Cloudflare ingress & Authentik", "uid": "cloudflare-ingress",
        "tags": ["cloudflare", "envoy", "authentik", "security"],
        "timezone": "browser", "editable": True, "schemaVersion": 41,
        "time": {"from": "now-24h", "to": "now"}, "refresh": "1m",
        "panels": panels, "templating": {"list": [
            {"type": "textbox", "name": "client_ip", "label": "Client IP",
             "description": "Show one client only. Prefix match: 203.0.113. matches the whole /24. Empty shows all.",
             "query": "", "current": {"text": "", "value": ""}, "hide": 0},
            {"type": "textbox", "name": "country", "label": "Country",
             "description": "Country code, e.g. NL or US (Cloudflare for tunnel requests, GeoIP for Authentik)."
                            " Empty shows all.",
             "query": "", "current": {"text": "", "value": ""}, "hide": 0}]}}
with open(sys.argv[1], "w") as f:
    f.write(json.dumps(dash, indent=2) + "\n")
