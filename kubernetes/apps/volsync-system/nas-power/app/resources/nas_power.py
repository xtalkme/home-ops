"""Turns the NAS on for the nightly backups and for Jellyfin, and off again.

Checks once a minute:

- On (Wake-on-LAN) when backup work needs the NAS: the backup window
  (BACKUP_WINDOW, UTC), a VolSync ReplicationSource that is synchronizing or a
  running Kopia maintenance job. Also when someone uses Jellyfin, so the NAS
  boots while they pick something (browsing needs no NAS). Jellyfin clients
  that accept messages are told it is starting, and again when it is ready.
- Off (DSM shutdown) when the NAS is no longer needed: no backup work for
  QUIET_MINUTES and no Jellyfin stream for IDLE_MINUTES. Only if this service
  woke it or backups ran on it. A NAS turned on by hand stays on until the
  backups of the next night are done.

It never turns the NAS off when it can't read Kubernetes or Jellyfin. State is
kept in memory: after a restart the NAS stays on until the next backups.
"""

import json
import os
import re
import socket
import ssl
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from datetime import time as dtime


def minutes(name: str, default: int) -> timedelta:
    return timedelta(minutes=int(os.environ.get(name, default)))


NAS_IP = os.environ["NAS_IP"]
NAS_MAC = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", os.environ["NAS_MAC"]))
# The NAS's own /24 and the local broadcast; the pod uses the node's network
WOL_TARGETS = [".".join(NAS_IP.split(".")[:3] + ["255"]), "255.255.255.255"]
DSM_URL = os.environ.get("DSM_URL", f"https://{NAS_IP}:5001")
DSM_VERIFY_TLS = os.environ.get("DSM_VERIFY_TLS") == "true"
DSM_USER = os.environ["DSM_USER"]
DSM_PASSWORD = os.environ["DSM_PASSWORD"]
JELLYFIN_URL = os.environ["JELLYFIN_URL"].rstrip("/")
JELLYFIN_API_KEY = os.environ["JELLYFIN_API_KEY"]
# Our own API key's app name: its requests are not someone watching
IGNORE_CLIENTS = {c.strip() for c in os.environ.get("JELLYFIN_IGNORE_CLIENTS", "").split(",") if c.strip()}
WINDOW_START, WINDOW_END = (dtime.fromisoformat(t) for t in os.environ.get("BACKUP_WINDOW", "02:45-03:45").split("-"))
QUIET = minutes("QUIET_MINUTES", 10)
IDLE = minutes("IDLE_MINUTES", 30)
# After a shutdown, Jellyfin can't wake the NAS for this long (an app left open)
WAKE_COOLDOWN = minutes("WAKE_COOLDOWN_MINUTES", 15)
ACTIVE = timedelta(minutes=2)
WOL_REPEAT = timedelta(minutes=3)
SHUTDOWN_RETRY = timedelta(minutes=15)
INTERVAL = 60

SA = "/var/run/secrets/kubernetes.io/serviceaccount"

STARTING = ("NAS start op", "De films staan op de NAS, die nu opstart. Over ongeveer 2 minuten kun je kijken; bladeren kan al.", 20000)
READY = ("NAS is klaar", "Je kunt nu kijken. Veel plezier!", 10000)


def log(msg: str) -> None:
    print(f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ} {msg}", flush=True)


def nas_up() -> bool:
    """The NFS port answers: the shares the backups and Jellyfin use are there."""
    try:
        with socket.create_connection((NAS_IP, 2049), timeout=3):
            return True
    except OSError:
        return False


def wake() -> None:
    packet = b"\xff" * 6 + NAS_MAC * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in WOL_TARGETS:
            for port in (7, 9):
                s.sendto(packet, (target, port))


def kube_get(path: str) -> dict:
    with open(f"{SA}/token") as f:
        token = f.read()
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    host, port = os.environ["KUBERNETES_SERVICE_HOST"], os.environ["KUBERNETES_SERVICE_PORT"]
    req = urllib.request.Request(f"https://{host}:{port}{path}", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
        return json.load(resp)


def backup_work(now: datetime) -> list[str]:
    """What needs the NAS for backups right now."""
    work = []
    if WINDOW_START <= now.time() < WINDOW_END:
        work.append("backup window")
    for rs in kube_get("/apis/volsync.backube/v1alpha1/replicationsources")["items"]:
        for cond in rs.get("status", {}).get("conditions", []):
            if cond.get("type") == "Synchronizing" and cond.get("status") == "True":
                work.append(f"backup {rs['metadata']['namespace']}/{rs['metadata']['name']}")
    selector = urllib.parse.quote("volsync.backube/kopia-maintenance=true")
    for job in kube_get(f"/apis/batch/v1/namespaces/volsync-system/jobs?labelSelector={selector}")["items"]:
        if job.get("status", {}).get("active"):
            work.append(f"maintenance {job['metadata']['name']}")
    return work


def jellyfin_sessions() -> list[dict]:
    req = urllib.request.Request(
        f"{JELLYFIN_URL}/Sessions?activeWithinSeconds=1800",
        headers={"Authorization": f'MediaBrowser Token="{JELLYFIN_API_KEY}"'},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def can_message(session: dict) -> bool:
    commands = session.get("SupportedCommands") or (session.get("Capabilities") or {}).get("SupportedCommands") or []
    return "DisplayMessage" in commands or (not commands and session.get("SupportsRemoteControl", False))


def message(sessions: list[dict], note: tuple[str, str, int]) -> None:
    """Show a message on each client; a client that can't is skipped."""
    header, text, timeout_ms = note
    for session in sessions:
        req = urllib.request.Request(
            f"{JELLYFIN_URL}/Sessions/{session['Id']}/Message",
            data=json.dumps({"Header": header, "Text": text, "TimeoutMs": timeout_ms}).encode(),
            headers={"Authorization": f'MediaBrowser Token="{JELLYFIN_API_KEY}"', "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10):
                pass
            log(f"message '{header}' to {describe(session)}")
        except Exception as e:  # noqa: BLE001
            log(f"message '{header}' to {describe(session)} failed: {e}")


def is_user(session: dict) -> bool:
    return session.get("Client") not in IGNORE_CLIENTS and session.get("DeviceName") not in IGNORE_CLIENTS


def parse_time(value: str) -> datetime:
    # Jellyfin sends 7 decimals; Python takes at most 6
    value = re.sub(r"(\.\d{6})\d+", r"\1", value).replace("Z", "+00:00")
    t = datetime.fromisoformat(value)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def describe(session: dict) -> str:
    return f"{session.get('UserName', '?')} on {session.get('DeviceName', '?')} ({session.get('Client', '?')})"


def dsm_shutdown() -> None:
    ctx = ssl.create_default_context()
    if not DSM_VERIFY_TLS:
        # DSM's own certificate is self-signed; the NAS is on the LAN
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

    def call(params: dict) -> dict:
        req = urllib.request.Request(f"{DSM_URL}/webapi/entry.cgi", data=urllib.parse.urlencode(params).encode())
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            body = json.load(resp)
        if not body.get("success"):
            # Only the error code: never the request, it holds the password
            raise RuntimeError(f"DSM {params['api']} {params['method']}: error {body.get('error')}")
        return body.get("data") or {}

    sid = call(
        {
            "api": "SYNO.API.Auth",
            "version": "6",
            "method": "login",
            "account": DSM_USER,
            "passwd": DSM_PASSWORD,
            "session": "nas-power",
            "format": "sid",
        }
    )["sid"]
    call({"api": "SYNO.Core.System", "version": "1", "method": "shutdown", "_sid": sid})


def main() -> None:
    log(
        f"nas-power: window {WINDOW_START:%H:%M}-{WINDOW_END:%H:%M} UTC, quiet {QUIET}, "
        f"idle {IDLE}, wake cooldown {WAKE_COOLDOWN}"
    )
    armed = False  # ours to turn off: we woke it, or backups ran on it
    was_up = None
    up_since = datetime.now(timezone.utc)
    last_work = last_playback = last_shutdown = last_wol = None
    told = set()  # Jellyfin sessions told the NAS is starting

    while True:
        now = datetime.now(timezone.utc)
        up = nas_up()
        if up != was_up:
            log(f"NAS {'up' if up else 'down'}")
            if up:
                up_since = now
            was_up = up

        try:
            work = backup_work(now)
        except Exception as e:  # noqa: BLE001
            log(f"can't read backup state: {e}")
            work = None
        if work:
            last_work = now
            armed = True

        try:
            sessions = [s for s in jellyfin_sessions() if is_user(s)]
        except Exception as e:  # noqa: BLE001
            log(f"can't read Jellyfin sessions: {e}")
            sessions = None
        playing = [s for s in sessions or [] if s.get("NowPlayingItem")]
        active = [
            s for s in sessions or [] if s.get("LastActivityDate") and now - parse_time(s["LastActivityDate"]) < ACTIVE
        ]
        if playing:
            last_playback = now
        if up and told and sessions is not None:
            message([s for s in sessions if s.get("Id") in told], READY)
            told.clear()

        if not up:
            reason = None
            if work:
                reason = ", ".join(work)
            elif active and (last_shutdown is None or now - last_shutdown >= WAKE_COOLDOWN):
                reason = "Jellyfin: " + ", ".join(describe(s) for s in active)
            if reason and (last_wol is None or now - last_wol >= WOL_REPEAT):
                log(f"wake: {reason}")
                wake()
                last_wol = now
                armed = True
            if reason:
                new = [s for s in active if s.get("Id") not in told and can_message(s)]
                message(new, STARTING)
                told.update(s["Id"] for s in new)
        elif (
            armed
            and work == []
            and sessions is not None
            and not playing
            and (last_work is None or now - last_work >= QUIET)
            and now - max(t for t in (last_playback, up_since) if t) >= IDLE
            and (last_shutdown is None or now - last_shutdown >= SHUTDOWN_RETRY)
        ):
            log("shutdown: no backup work and no Jellyfin stream")
            last_shutdown = now
            try:
                dsm_shutdown()
            except Exception as e:  # noqa: BLE001
                log(f"shutdown failed, retry in {SHUTDOWN_RETRY}: {e}")
            else:
                armed = False

        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
