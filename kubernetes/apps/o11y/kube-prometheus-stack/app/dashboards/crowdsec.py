"""Generate crowdsec.json, the CrowdSec Grafana dashboard.

Run: python3 crowdsec.py crowdsec.json (then commit both files).
Status, detections and the log pipeline come from CrowdSec's Prometheus
metrics. Bans per IP come from VictoriaLogs: the LAPI logs one line per
decision it stores, `(<machine>/<origin>) <scenario> by ip <ip> (<country>/<asn>)
: <duration> <action> on Ip <ip>` (models.Alert.FormatAsStrings), and the
community blocklist is not logged per IP. Blocked requests come from Envoy's
access log, also in VictoriaLogs. Table helpers follow
cloudflare-ingress.py.
"""

import json
import sys

PROM = {"type": "prometheus", "uid": "prometheus"}
LOGS = {"type": "victoriametrics-logs-datasource", "uid": "victorialogs"}
COMMUNITY = 'origin=~"CAPI|lists"'
# Pod log path -> app (deployment) name: drop the pod hashes
APP = (
    'label_replace({m}, "app", "$1", "source",'
    ' "/var/log/containers/(.+?)(-[a-z0-9]{{6,10}})?-[a-z0-9]{{5}}_.*")'
)
LAPI = '{kubernetes.pod_namespace="security",kubernetes.container_name="crowdsec-lapi"}'
# One field per part of the LAPI's decision line; cscli bans with a free-text
# reason do not match and are left out
BAN = (
    LAPI + ' " by " | extract_regexp `msg="\\((?P<machine>[^/)]+)/(?P<origin>[^)]+)\\)'
    ' (?P<scenario>\\S+)(?: for \\d+/\\d+ decisions)? by (?:ip|range) (?P<ip>[^ "]+)'
    "(?: \\((?P<country>[A-Z]*)(?:/(?P<asn>\\d+))?\\))? : (?:\\(simulated (?:alert|decision)\\))?"
    "(?P<duration>\\S+) (?P<action>\\S+) on `"
    " | filter ip:*"
)
# Requests the CrowdSec bouncer made Envoy refuse: a banned IP, or an exploit
# attempt caught by AppSec. A 403 from an app itself has via_upstream here.
BLOCKED = (
    '{kubernetes.pod_namespace="network",kubernetes.container_name="envoy",kubernetes.pod_name=~"envoy-external-.*"}'
    ' log.response_code_details:="ext_authz_denied"'
)
SYNC = '{kubernetes.pod_namespace="security",kubernetes.container_name="app",kubernetes.pod_name=~"crowdsec-cloudflare-.*"}'
# Clicking an IP or country opens the ingress dashboard filtered on it
INGRESS = "/d/cloudflare-ingress?${__url_time_range}"
LINKS = {
    "IP": [
        {
            "title": "Requests from ${__value.raw}",
            "url": INGRESS + "&var-client_ip=${__value.raw}",
        }
    ],
    "Country": [
        {
            "title": "Requests from ${__value.raw}",
            "url": INGRESS + "&var-country=${__value.raw}",
        }
    ],
}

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
    state["id"] += 1
    panels.append(
        {
            "id": state["id"],
            "type": "row",
            "title": title,
            "collapsed": False,
            "gridPos": {"x": 0, "y": state["y"], "w": 24, "h": 1},
            "panels": [],
        }
    )
    state["y"] += 1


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


def logs(expr, qtype, legend=None):
    t = {
        "refId": "A",
        "datasource": LOGS,
        "expr": expr,
        "queryType": qtype,
        "editorMode": "code",
    }
    if legend:
        t["legendFormat"] = legend
    return t


def stat(title, expr, unit="none", steps=None, mappings=None, w=4, h=4, desc=None):
    place(
        {
            "type": "stat",
            "title": title,
            "datasource": PROM,
            "targets": [prom(expr, instant=True)],
            "fieldConfig": {
                "defaults": {
                    "unit": unit,
                    "mappings": mappings or [],
                    "thresholds": {
                        "mode": "absolute",
                        "steps": steps or [{"color": "blue", "value": None}],
                    },
                },
                "overrides": [],
            },
            "options": {
                "colorMode": "background",
                "graphMode": "none",
                "reduceOptions": {"calcs": ["lastNotNull"]},
            },
        },
        w,
        h,
        desc,
    )


def timeseries(title, targets, unit="short", bars=False, w=12, h=8, desc=None, ds=PROM):
    custom = (
        {"drawStyle": "bars", "fillOpacity": 60, "stacking": {"mode": "normal"}}
        if bars
        else {"fillOpacity": 10}
    )
    place(
        {
            "type": "timeseries",
            "title": title,
            "datasource": ds,
            "targets": targets,
            "fieldConfig": {
                "defaults": {"unit": unit, "custom": custom},
                "overrides": [],
            },
            "options": {
                "legend": {
                    "displayMode": "table",
                    "placement": "right",
                    "calcs": ["sum" if bars else "lastNotNull"],
                },
                "tooltip": {"mode": "multi", "sort": "desc"},
            },
        },
        w,
        h,
        desc,
    )


def links(columns):
    return [
        {
            "matcher": {"id": "byName", "options": name},
            "properties": [{"id": "links", "value": LINKS[name]}],
        }
        for _, name in columns
        if name in LINKS
    ]


def top_table(title, expr, columns, value, w=8, h=8, desc=None):
    """Instant stats query, one frame per row with the by-fields as labels."""
    rename = dict(columns)
    rename["Value"] = value
    index = {name: i for i, name in enumerate([*dict(columns), "Value"])}
    place(
        {
            "type": "table",
            "title": title,
            "datasource": LOGS,
            "targets": [logs(expr, "stats")],
            "transformations": [
                {"id": "labelsToFields", "options": {"mode": "columns"}},
                {"id": "merge", "options": {}},
                {
                    "id": "organize",
                    "options": {
                        "excludeByName": {"Time": True, "__name__": True},
                        "indexByName": index,
                        "renameByName": rename,
                    },
                },
                {"id": "sortBy", "options": {"sort": [{"field": value, "desc": True}]}},
            ],
            "options": {"showHeader": True, "cellHeight": "sm"},
            "fieldConfig": {"defaults": {}, "overrides": links(columns)},
        },
        w,
        h,
        desc,
    )


def log_table(title, expr, columns, w=24, h=10, desc=None):
    """Log query as a table: fields other than _time and _msg arrive in a JSON
    'labels' field, extracted into columns."""
    fields = ", ".join(["_time"] + [c for c, _ in columns])
    rename = dict(columns)
    index = {"Time": 0} | {c: i + 1 for i, (c, _) in enumerate(columns)}
    place(
        {
            "type": "table",
            "title": title,
            "datasource": LOGS,
            "targets": [
                dict(
                    logs(
                        expr + " | fields " + fields + " | sort by (_time desc)",
                        "instant",
                    ),
                    maxLines=500,
                )
            ],
            "transformations": [
                {
                    "id": "extractFields",
                    "options": {
                        "source": "labels",
                        "format": "json",
                        "replace": False,
                        "keepTime": False,
                    },
                },
                {
                    "id": "organize",
                    "options": {
                        "excludeByName": {
                            "Line": True,
                            "id": True,
                            "labels": True,
                            "streams": True,
                            "streamId": True,
                            "tsNs": True,
                        },
                        "indexByName": index,
                        "renameByName": rename,
                    },
                },
            ],
            "options": {
                "showHeader": True,
                "cellHeight": "sm",
                "sortBy": [{"displayName": "Time", "desc": True}],
            },
            "fieldConfig": {
                "defaults": {},
                "overrides": [
                    {
                        "matcher": {"id": "byName", "options": "Time"},
                        "properties": [{"id": "custom.width", "value": 170}],
                    }
                ]
                + links(columns),
            },
        },
        w,
        h,
        desc,
    )


UP = [
    {
        "type": "value",
        "options": {
            "0": {"text": "Down", "color": "red"},
            "1": {"text": "Up", "color": "green"},
        },
    },
    {
        "type": "special",
        "options": {"match": "null", "result": {"text": "Down", "color": "red"}},
    },
]
RED_GREEN = [{"color": "red", "value": None}, {"color": "green", "value": 1}]
top = " | sort by (n desc) | limit 20"

row("Status")
stat(
    "Local API",
    'max(up{namespace="security",job="crowdsec-service"})',
    mappings=UP,
    steps=RED_GREEN,
)
stat(
    "Agents reporting",
    'count(time() - cs_machines_last_heartbeat_timestamp{exported_machine=~"crowdsec-agent-.*"} < 300) or vector(0)',
    steps=RED_GREEN,
    desc="Agents with a heartbeat to the LAPI in the last 5 minutes (one per node).",
)
stat(
    "Database",
    'max(up{namespace="security",job="security/crowdsec-db"})',
    mappings=UP,
    steps=RED_GREEN,
)
stat(
    "Local bans",
    f'sum(cs_active_decisions{{action="ban",{COMMUNITY.replace("=~", "!~")}}}) or vector(0)',
    desc="Active bans from this cluster's own detections and cscli.",
)
stat(
    "Community blocklist",
    f'sum(cs_active_decisions{{action="ban",{COMMUNITY}}}) or vector(0)',
    desc="Active bans received from CrowdSec's Central API.",
)
stat(
    "Last blocklist pull",
    "time() - max(cs_capi_last_pull_timestamp)",
    unit="s",
    steps=[
        {"color": "green", "value": None},
        {"color": "orange", "value": 10800},
        {"color": "red", "value": 21600},
    ],
    desc="The LAPI pulls the community blocklist about every 2 hours.",
)

row("Detections")
timeseries(
    "Alerts by scenario",
    [
        prom(
            "sum by (name) (increase(cs_bucket_overflowed_total[$__rate_interval]))",
            "{{name}}",
        )
    ],
    bars=True,
    desc="A scenario overflows when a source crosses its threshold; the LAPI then bans it (4h by default).",
)
timeseries(
    "Active bans by origin",
    [prom('sum by (origin) (cs_active_decisions{action="ban"})', "{{origin}}")],
    desc="crowdsec: own detections; cscli: manual; CAPI/lists: community blocklist.",
)
log_table(
    "Bans",
    BAN,
    [
        ("ip", "IP"),
        ("country", "Country"),
        ("asn", "AS"),
        ("scenario", "Scenario"),
        ("origin", "Origin"),
        ("duration", "Duration"),
        ("action", "Action"),
    ],
    desc="Each decision the LAPI stored, from its log. Click an IP or country for its requests on the ingress dashboard.",
)
top_table(
    "Bans by country",
    BAN + " | stats by (country) count() n" + top,
    [("country", "Country")],
    "Bans",
)
top_table(
    "Bans by scenario",
    BAN + " | stats by (scenario) count() n" + top,
    [("scenario", "Scenario")],
    "Bans",
)
top_table(
    "Bans by AS", BAN + " | stats by (asn) count() n" + top, [("asn", "AS")], "Bans"
)

row("Blocked by Envoy")
timeseries(
    "Blocked requests by country",
    [
        logs(
            BLOCKED + " | stats by (log.country) count() requests",
            "statsRange",
            "{{log.country}}",
        )
    ],
    bars=True,
    desc="Requests Envoy refused on CrowdSec's verdict. Requests Cloudflare stops at its edge never get here.",
    ds=LOGS,
)
top_table(
    "Blocked requests by IP",
    BLOCKED + " | stats by (log.client_ip, log.country) count() n" + top,
    [("log.client_ip", "IP"), ("log.country", "Country")],
    "Requests",
    w=12,
)
log_table(
    "Blocked requests",
    BLOCKED,
    [
        ("log.client_ip", "IP"),
        ("log.country", "Country"),
        ("log.method", "Method"),
        ("log.authority", "Host"),
        ("log.path", "Path"),
        ("log.user_agent", "User agent"),
    ],
    desc="What blocked clients asked for. Click an IP to see all its requests, including those that got through.",
)

row("Log pipeline")
timeseries(
    "Lines read",
    [
        prom(
            "sum by (app) ("
            + APP.format(m="rate(cs_filesource_hits_total[$__rate_interval])")
            + ")",
            "{{app}}",
        )
    ],
    unit="reqps",
    w=8,
)
timeseries(
    "Lines parsed / unparsed",
    [
        prom(
            "sum by (app) ("
            + APP.format(m="rate(cs_parser_hits_ok_total[$__rate_interval])")
            + ")",
            "{{app}} parsed",
        ),
        prom(
            "sum by (app) ("
            + APP.format(m="rate(cs_parser_hits_ko_total[$__rate_interval])")
            + ")",
            "{{app}} unparsed",
            ref="B",
        ),
    ],
    unit="reqps",
    w=8,
    desc="Unparsed Authentik lines are expected: only its events (login_failed, …) are parsed, not request logs.",
)
timeseries(
    "Lines whitelisted",
    [
        prom(
            "sum by (reason) (rate(cs_node_wl_hits_ok_total[$__rate_interval]))",
            "{{reason}}",
        )
    ],
    unit="reqps",
    w=8,
    desc="Lines whose source is never judged, such as private addresses.",
)
timeseries(
    "Events per scenario",
    [
        prom(
            "sum by (name) (rate(cs_bucket_poured_total[$__rate_interval]))", "{{name}}"
        )
    ],
    unit="reqps",
    desc="Parsed lines poured into each scenario's bucket.",
)
timeseries(
    "Bouncer pulls",
    [
        prom(
            "sum by (bouncer) (rate(cs_lapi_bouncer_requests_total[$__rate_interval]))",
            "{{bouncer}}",
        )
    ],
    unit="reqps",
    desc="Decision stream requests by bouncers, such as crowdsec-cloudflare.",
)

row("Cloudflare list sync")
place(
    {
        "type": "logs",
        "title": "crowdsec-cloudflare",
        "datasource": LOGS,
        "targets": [logs(SYNC, "instant")],
        "options": {
            "showTime": True,
            "wrapLogMessage": True,
            "sortOrder": "Descending",
            "enableLogDetails": True,
        },
    },
    24,
    10,
    "What the sync sent to the Cloudflare IP list, and errors.",
)

dash = {
    "title": "CrowdSec",
    "uid": "crowdsec",
    "tags": ["crowdsec", "security"],
    "timezone": "browser",
    "editable": True,
    "schemaVersion": 41,
    "time": {"from": "now-24h", "to": "now"},
    "refresh": "1m",
    "panels": panels,
    "templating": {"list": []},
}
with open(sys.argv[1], "w") as f:
    f.write(json.dumps(dash, indent=2) + "\n")
