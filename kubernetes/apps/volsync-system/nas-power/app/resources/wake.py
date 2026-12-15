"""Wakes the NAS with Wake-on-LAN before the nightly backups (CronJob nas-power-wake).

Sends the magic packet as a broadcast on the NAS's own /24, over the pod's
second interface on the LAN (kube-system/lan). It knows only the NAS's MAC
address.
"""

import os
import re
import socket
import time

nas_ip = os.environ["NAS_IP"]
mac = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", os.environ["NAS_MAC"]))
if len(mac) != 6:
    raise SystemExit("NAS_MAC is not a MAC address")
broadcast = ".".join(nas_ip.split(".")[:3] + ["255"])
packet = b"\xff" * 6 + mac * 16

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    # A few times: one UDP packet can get lost
    for _ in range(3):
        s.sendto(packet, (broadcast, 9))
        time.sleep(1)
print(f"Wake-on-LAN sent to {broadcast}:9", flush=True)
