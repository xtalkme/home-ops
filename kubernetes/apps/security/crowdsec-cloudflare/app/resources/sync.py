"""Mirror CrowdSec ban decisions into a Cloudflare account IP list.

A WAF custom rule on that list (`ip.src in $<list>`) challenges or blocks
the addresses at Cloudflare's edge. This replaces the archived list-based
cs-cloudflare-bouncer and stays within the Free plan: one list of at most
10,000 items, and Cloudflare is only sent what changed.

Flow:
- The decisions stream of the CrowdSec Local API gives every active decision
  on start, then only new and deleted ones.
- The wanted set is local decisions first (this cluster's own detections and
  cscli), then the community blocklist unless INCLUDE_COMMUNITY is false,
  capped at MAX_ITEMS. Addresses in ALLOWLIST are never listed. IPv6
  addresses become their /IPV6_PREFIX.
- The difference with the Cloudflare list is applied as one delete and one
  add, each an asynchronous bulk operation that is awaited.

The Cloudflare list is read again every RESYNC_SECONDS and after any error,
so edits made elsewhere are corrected; each of these checks logs one line,
so the log shows the sync is alive even when nothing changes. Only the
standard library is used.

Cloudflare rate-limits changes to list items (HTTP 429, code 10040) without
documenting the threshold. Bulk operations are spaced BATCH_PAUSE_SECONDS
apart, and a 429 backs off from RATE_LIMIT_BACKOFF_SECONDS, doubling up to
RATE_LIMIT_BACKOFF_MAX_SECONDS. Items already added stay listed, so a large
first load simply completes over several rounds.
"""

import ipaddress
import json
import logging
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LOG = logging.getLogger("crowdsec-cloudflare")
CF_API = "https://api.cloudflare.com/client/v4"
HEALTH_FILE = pathlib.Path(os.environ.get("HEALTH_FILE", "/tmp/healthy"))
# Origins of the community blocklist; anything else was decided here
COMMUNITY_ORIGINS = {"CAPI", "lists"}
# Items per bulk operation
BATCH = 1000


class RateLimited(RuntimeError):
    """Cloudflare answered HTTP 429; retry_after is its hint in seconds, if any."""

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


def wait_alive(seconds):
    """Sleep, marking the pod healthy each minute: waiting on purpose (between
    bulk operations or out a rate limit) must not trip the liveness probe."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        HEALTH_FILE.touch()
        time.sleep(min(left, 60))


def env(name, default=None):
    value = os.environ.get(name, default)
    if value is None:
        sys.exit(f"missing environment variable {name}")
    return value


class Config:
    def __init__(self):
        self.lapi_url = env("LAPI_URL").rstrip("/")
        self.lapi_key = env("LAPI_KEY")
        self.cf_token = env("CF_API_TOKEN")
        self.cf_account = env("CF_ACCOUNT_ID")
        self.list_name = env("CF_LIST_NAME", "crowdsec")
        self.max_items = int(env("MAX_ITEMS", "10000"))
        self.include_community = env("INCLUDE_COMMUNITY", "true").lower() in (
            "1",
            "true",
            "yes",
        )
        self.interval = int(env("INTERVAL_SECONDS", "60"))
        self.resync = int(env("RESYNC_SECONDS", "3600"))
        self.ipv6_prefix = int(env("IPV6_PREFIX", "64"))
        self.batch_pause = int(env("BATCH_PAUSE_SECONDS", "60"))
        self.backoff_min = int(env("RATE_LIMIT_BACKOFF_SECONDS", "300"))
        self.backoff_max = int(env("RATE_LIMIT_BACKOFF_MAX_SECONDS", "3600"))
        self.allowlist = [
            ipaddress.ip_network(entry.strip(), strict=False)
            for entry in env("ALLOWLIST", "").split(",")
            if entry.strip()
        ]


def request(method, url, headers, body=None, timeout=60):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as err:
        detail = err.read().decode(errors="replace")[:500]
        message = f"{method} {url.split('?')[0]}: HTTP {err.code}: {detail}"
        if err.code == 429:
            retry_after = err.headers.get("Retry-After", "")
            raise RateLimited(
                message, int(retry_after) if retry_after.isdigit() else None
            ) from None
        raise RuntimeError(message) from None
    return json.loads(raw) if raw else None


def canonical(value, ipv6_prefix):
    """One spelling per network, as Cloudflare stores it; None if invalid."""
    try:
        net = ipaddress.ip_network(value, strict=False)
    except ValueError:
        return None
    if net.version == 6 and net.prefixlen > ipv6_prefix:
        net = net.supernet(new_prefix=ipv6_prefix)
    if net.prefixlen == net.max_prefixlen:
        return str(net.network_address)
    return str(net)


class Cloudflare:
    def __init__(self, cfg):
        self.cfg = cfg
        self.headers = {"Authorization": f"Bearer {cfg.cf_token}"}
        self.base = f"{CF_API}/accounts/{cfg.cf_account}/rules/lists"
        self.list_id = None

    def call(self, method, path, body=None):
        resp = request(method, self.base + path, self.headers, body)
        if not resp.get("success"):
            raise RuntimeError(f"Cloudflare {method} {path}: {resp.get('errors')}")
        return resp

    def ensure_list(self):
        for item in self.call("GET", "")["result"]:
            if item["name"] == self.cfg.list_name:
                self.list_id = item["id"]
                return
        LOG.info("creating Cloudflare IP list %s", self.cfg.list_name)
        body = {
            "name": self.cfg.list_name,
            "kind": "ip",
            "description": "CrowdSec decisions, managed by home-ops crowdsec-cloudflare",
        }
        self.list_id = self.call("POST", "", body)["result"]["id"]

    def items(self):
        """Current list content as {canonical value: item id}."""
        found, cursor = {}, None
        while True:
            query = {"per_page": 500}
            if cursor:
                query["cursor"] = cursor
            resp = self.call(
                "GET", f"/{self.list_id}/items?{urllib.parse.urlencode(query)}"
            )
            for item in resp["result"]:
                key = canonical(item.get("ip", ""), self.cfg.ipv6_prefix)
                if key:
                    found[key] = item["id"]
            cursor = (resp.get("result_info") or {}).get("cursors", {}).get("after")
            if not cursor:
                return found

    def wait(self, operation_id):
        """One bulk operation may run per account; wait for ours to finish."""
        for _ in range(120):
            resp = self.call("GET", f"/bulk_operations/{operation_id}")["result"]
            if resp["status"] == "completed":
                return
            if resp["status"] == "failed":
                raise RuntimeError(f"bulk operation failed: {resp.get('error')}")
            time.sleep(2)
        raise RuntimeError(f"bulk operation {operation_id} did not finish")

    def pause(self, start):
        """Wait between bulk operations, not before the first one."""
        if start:
            wait_alive(self.cfg.batch_pause)

    def delete(self, ids):
        for start in range(0, len(ids), BATCH):
            self.pause(start)
            body = {"items": [{"id": i} for i in ids[start : start + BATCH]]}
            self.wait(
                self.call("DELETE", f"/{self.list_id}/items", body)["result"][
                    "operation_id"
                ]
            )

    def add(self, entries):
        for start in range(0, len(entries), BATCH):
            self.pause(start)
            body = [
                {"ip": ip, "comment": comment}
                for ip, comment in entries[start : start + BATCH]
            ]
            self.wait(
                self.call("POST", f"/{self.list_id}/items", body)["result"][
                    "operation_id"
                ]
            )


class Decisions:
    """Active ban decisions from the LAPI stream, by decision id."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.active = {}

    def pull(self, startup):
        query = urllib.parse.urlencode(
            {"startup": str(startup).lower(), "scopes": "ip,range"}
        )
        resp = request(
            "GET",
            f"{self.cfg.lapi_url}/v1/decisions/stream?{query}",
            {"X-Api-Key": self.cfg.lapi_key, "User-Agent": "crowdsec-cloudflare/1"},
        )
        if startup:
            self.active = {}
        changed = startup
        for decision in resp.get("deleted") or []:
            changed |= self.active.pop(decision.get("id"), None) is not None
        for decision in resp.get("new") or []:
            if decision.get("type") != "ban" or decision.get("simulated"):
                continue
            key = canonical(decision.get("value", ""), self.cfg.ipv6_prefix)
            if key:
                self.active[decision["id"]] = (
                    key,
                    decision.get("origin", ""),
                    decision.get("scenario", ""),
                )
                changed = True
        return changed

    def wanted(self, keep):
        """Up to max_items networks: local first, then community (if
        included); already listed ones are kept before new ones so a full
        list does not churn."""
        local, community = {}, {}
        for key, origin, scenario in self.active.values():
            if any(ipaddress.ip_network(key).overlaps(a) for a in self.cfg.allowlist):
                continue
            if origin in COMMUNITY_ORIGINS:
                if not self.cfg.include_community:
                    continue
                target = community
            else:
                target = local
            target.setdefault(key, f"crowdsec {origin}: {scenario}"[:100])
        for key in local:
            community.pop(key, None)
        result = {}
        for group in (local, community):
            for key in sorted(group, key=lambda k: (k not in keep, k)):
                if len(result) >= self.cfg.max_items:
                    LOG.warning(
                        "over %d items; %d not listed",
                        self.cfg.max_items,
                        len(local) + len(community) - len(result),
                    )
                    return result
                result[key] = group[key]
        return result


def sync(cloudflare, decisions, listed):
    wanted = decisions.wanted(listed)
    remove = [listed[k] for k in listed if k not in wanted]
    add = [(k, wanted[k]) for k in wanted if k not in listed]
    if not remove and not add:
        return listed
    LOG.info("Cloudflare list: -%d +%d (%d wanted)", len(remove), len(add), len(wanted))
    cloudflare.delete(remove)
    cloudflare.add(add)
    # New items have ids only Cloudflare knows; read them back
    return cloudflare.items()


def main():
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    cfg = Config()
    cloudflare, decisions = Cloudflare(cfg), Decisions(cfg)
    listed, full, last_resync = {}, True, 0.0
    backoff = 0
    while True:
        delay = cfg.interval
        resynced = False
        try:
            if full or time.monotonic() - last_resync > cfg.resync:
                cloudflare.ensure_list()
                listed = cloudflare.items()
                last_resync = time.monotonic()
                changed = decisions.pull(startup=full) or True
                full = False
                resynced = True
            else:
                changed = decisions.pull(startup=False)
            if changed:
                listed = sync(cloudflare, decisions, listed)
            if resynced:
                LOG.info(
                    "Cloudflare list checked: %d items (%d wanted)",
                    len(listed),
                    len(decisions.wanted(listed)),
                )
            HEALTH_FILE.touch()
            backoff = 0
        except RateLimited as err:
            # Throttled, not broken: stay healthy so the liveness probe does
            # not restart the pod and begin the whole load again
            backoff = min(max(backoff * 2, cfg.backoff_min), cfg.backoff_max)
            delay = max(backoff, err.retry_after or 0)
            LOG.warning("Cloudflare rate limit; retrying in %ds", delay)
            full = True
            wait_alive(delay)
            continue
        except Exception:
            LOG.exception("sync failed; starting over")
            full = True
        time.sleep(delay)


if __name__ == "__main__":
    main()
