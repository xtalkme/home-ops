"""Pin Music Assistant's advertised addresses before it starts (init container).

On auto, Music Assistant advertises the pod address, which changes on every
restart and which speakers on VLAN 20 can't reach (sbr keeps the IoT
interface's routes in a separate table). This writes three settings into
settings.json on every start, so the values in git win over the UI:

- core/streams/values/publish_ip (PUBLISH_IP): where speakers fetch audio.
- core/webserver/values/base_url (BASE_URL): the URL announced over mDNS. Home
  Assistant's integration takes its URL from that announcement (and updates
  it at every discovery), and players and browsers use it for artwork and
  provider sign-in callbacks, so it has to be reachable from all of them.
- core/webserver/values/bind_ip (BIND_IP): the webserver listens on the IoT
  address only. Bound to all interfaces, Music Assistant also advertises the
  address of the default route (the pod address) as mass.local over mDNS.
  forward.py relays the pod address to it, for the Service and the probes.

It never blocks Music Assistant: on errors it logs and exits 0.
"""

import json
import os
import sys

SETTINGS = "/data/settings.json"


def main() -> None:
    wanted = {
        ("streams", "publish_ip"): os.environ["PUBLISH_IP"],
        ("webserver", "base_url"): os.environ["BASE_URL"],
        ("webserver", "bind_ip"): os.environ["BIND_IP"],
    }
    data = {}
    if os.path.exists(SETTINGS):
        with open(SETTINGS, encoding="utf-8") as f:
            data = json.load(f)
    changed = False
    for (domain, key), value in wanted.items():
        values = data.setdefault("core", {}).setdefault(domain, {}).setdefault("values", {})
        if values.get(key) == value:
            print(f"{domain}.{key} already {value}")
            continue
        values[key] = value
        changed = True
        print(f"{domain}.{key} set to {value}")
    if not changed:
        return
    tmp = f"{SETTINGS}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, SETTINGS)


if __name__ == "__main__":
    try:
        main()
    except Exception as err:  # noqa: BLE001 - never block the start
        print(f"bootstrap failed, leaving settings.json alone: {err}", file=sys.stderr)
    sys.exit(0)
