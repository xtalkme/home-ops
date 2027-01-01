"""Turns the NAS off after the nightly backups (CronJob nas-power-shutdown).

Runs every 15 minutes in the early morning. Shuts the NAS down through the DSM
API when it is on, no VolSync backup or Kopia maintenance is running and nobody
is streaming from Jellyfin. Otherwise it does nothing and the next run checks
again. When it can't tell, it leaves the NAS on.

DSM's certificate must match DSM_CERT_SHA256 before the password is sent.
"""

import hashlib
import http.client
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime

NAS_IP = os.environ["NAS_IP"]
DSM_PORT = int(os.environ.get("DSM_PORT", "5001"))
DSM_CERT_SHA256 = os.environ.get("DSM_CERT_SHA256", "").replace(":", "").lower()
JELLYFIN_URL = os.environ["JELLYFIN_URL"].rstrip("/")
# YYYY-MM-DD: leave the NAS on through this date (UTC), e.g. for one night
STAY_ON_UNTIL = os.environ.get("STAY_ON_UNTIL", "").strip()
SA = "/var/run/secrets/kubernetes.io/serviceaccount"
# Seconds to wait before each new try
RETRY_WAITS = (5, 15, 30)


def log(msg: str) -> None:
    print(msg, flush=True)


def nas_up() -> bool:
    """The NFS port answers."""
    try:
        with socket.create_connection((NAS_IP, 2049), timeout=5):
            return True
    except OSError:
        return False


def get_json(service: str, req: urllib.request.Request, ctx: ssl.SSLContext | None = None):
    """Tries again when the service is busy or unreachable, and names it in the error."""
    for wait in (*RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                return json.load(resp)
        except OSError as e:  # includes HTTPError, URLError and timeouts
            refused = isinstance(e, urllib.error.HTTPError) and e.code != 429 and e.code < 500
            if refused or wait is None:
                raise RuntimeError(f"{service}: {e}") from e
            log(f"{service}: {e}, trying again in {wait}s")
            time.sleep(wait)


def kube_get(path: str) -> dict:
    with open(f"{SA}/token") as f:
        token = f.read()
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    host, port = os.environ["KUBERNETES_SERVICE_HOST"], os.environ["KUBERNETES_SERVICE_PORT"]
    req = urllib.request.Request(f"https://{host}:{port}{path}", headers={"Authorization": f"Bearer {token}"})
    return get_json("Kubernetes", req, ctx)


def backup_work() -> list[str]:
    work = []
    for rs in kube_get("/apis/volsync.backube/v1alpha1/replicationsources")["items"]:
        for cond in rs.get("status", {}).get("conditions", []):
            if cond.get("type") == "Synchronizing" and cond.get("status") == "True":
                work.append(f"backup {rs['metadata']['namespace']}/{rs['metadata']['name']}")
    selector = urllib.parse.quote("volsync.backube/kopia-maintenance=true")
    for job in kube_get(f"/apis/batch/v1/namespaces/volsync-system/jobs?labelSelector={selector}")["items"]:
        if job.get("status", {}).get("active"):
            work.append(f"maintenance {job['metadata']['name']}")
    return work


def streams() -> list[str]:
    req = urllib.request.Request(
        f"{JELLYFIN_URL}/Sessions?activeWithinSeconds=900",
        headers={"Authorization": f'MediaBrowser Token="{os.environ["JELLYFIN_API_KEY"]}"'},
    )
    sessions = get_json("Jellyfin", req)
    return [
        f"{s.get('UserName', '?')} on {s.get('DeviceName', '?')}: {s['NowPlayingItem'].get('Name', '?')}"
        for s in sessions
        if s.get("NowPlayingItem")
    ]


def dsm_shutdown() -> None:
    if not DSM_CERT_SHA256:
        raise SystemExit("DSM_CERT_SHA256 is not set: refusing to send the password")
    # DSM's certificate is self-signed, so it is pinned instead of verified
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(NAS_IP, DSM_PORT, timeout=20, context=ctx)
    conn.connect()
    seen = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
    if seen != DSM_CERT_SHA256:
        conn.close()
        raise SystemExit(f"DSM certificate is {seen}, not the pinned DSM_CERT_SHA256: not sending the password")

    def call(params: dict) -> dict:
        conn.request(
            "POST",
            "/webapi/entry.cgi",
            body=urllib.parse.urlencode(params),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        body = json.loads(conn.getresponse().read())
        if not body.get("success"):
            # Only the error code: never the request, it holds the password
            raise SystemExit(f"DSM {params['api']} {params['method']}: error {body.get('error')}")
        return body.get("data") or {}

    sid = call(
        {
            "api": "SYNO.API.Auth",
            "version": "6",
            "method": "login",
            "account": os.environ["DSM_USER"],
            "passwd": os.environ["DSM_PASSWORD"],
            "session": "nas-power-shutdown",
            "format": "sid",
        }
    )["sid"]
    call({"api": "SYNO.Core.System", "version": "1", "method": "shutdown", "_sid": sid})
    conn.close()


def main() -> None:
    if STAY_ON_UNTIL and datetime.now(UTC).date() <= date.fromisoformat(STAY_ON_UNTIL):
        log(f"NAS stays on: STAY_ON_UNTIL is {STAY_ON_UNTIL}")
        return
    if not nas_up():
        log("NAS is off: nothing to do")
        return
    work = backup_work()
    if work:
        log(f"NAS stays on, still running: {', '.join(work)}")
        return
    playing = streams()
    if playing:
        log(f"NAS stays on, Jellyfin stream: {'; '.join(playing)}")
        return
    log("Backups done and no Jellyfin stream: shutting the NAS down")
    dsm_shutdown()
    log("Shutdown sent")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        # Any doubt (Kubernetes, Jellyfin or DSM unreachable) leaves the NAS on
        log(f"NAS left on: {e}")
        sys.exit(1)
