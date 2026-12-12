"""Set Music Assistant's published stream IP before it starts (init container).

Speakers fetch audio from the address Music Assistant advertises. Left on auto,
it picks the address its routes use to reach the speaker, which is the pod
network (unreachable from VLAN 20), because sbr keeps the IoT interface's
routes in a separate table. This writes PUBLISH_IP (the IoT VLAN address) into
settings.json under core/streams/values/publish_ip on every start, so the value
in git wins over the UI.

It never blocks Music Assistant: on errors it logs and exits 0.
"""

import json
import os
import sys

SETTINGS = "/data/settings.json"


def main() -> None:
    publish_ip = os.environ["PUBLISH_IP"]
    data = {}
    if os.path.exists(SETTINGS):
        with open(SETTINGS, encoding="utf-8") as f:
            data = json.load(f)
    values = data.setdefault("core", {}).setdefault("streams", {}).setdefault("values", {})
    if values.get("publish_ip") == publish_ip:
        print(f"publish_ip already {publish_ip}")
        return
    values["publish_ip"] = publish_ip
    tmp = f"{SETTINGS}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, SETTINGS)
    print(f"publish_ip set to {publish_ip}")


if __name__ == "__main__":
    try:
        main()
    except Exception as err:  # noqa: BLE001 - never block the start
        print(f"bootstrap failed, leaving settings.json alone: {err}", file=sys.stderr)
    sys.exit(0)
