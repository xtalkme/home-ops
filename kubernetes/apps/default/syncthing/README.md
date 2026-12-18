# Syncthing

Keeps folders on the PC and phone in sync, with a copy in the cluster that is backed up to the NAS every night.

- **GUI:** `https://syncthing.<domain>`, LAN only (envoy-internal), with Syncthing's own login (`app/secret.sops.yaml`: `GUI_USER`, `GUI_PASSWORD`).
- **Sync:** devices connect to `tcp://10.42.15.204:22000` (and `quic://` on the same port), a LoadBalancer address from the pool `apps` in [`kube-system/cilium/app/networks.yaml`](../../kube-system/cilium/app/networks.yaml). Keep it outside the router's DHCP pool.
- **Home only:** `app/resources/bootstrap.sh` turns off global discovery, local discovery (it can't broadcast from the pod network), relays, NAT traversal, usage and crash reports and upgrades, on every start. The CNP allows no traffic to the internet; out only to port 22000 on the LAN. Away from home nothing syncs; it catches up at home.
- **Storage:** `/var/syncthing` on the PVC `syncthing` (200Gi `ceph-block`): keys and config (`config/`), database, and the folders. Put folders under `/var/syncthing/` (e.g. `/var/syncthing/documents`). Grow with `size` in `app/helmrelease.yaml`.
- **Backup:** every night at 03:00 UTC to the NAS with VolSync and Kopia (`components/volsync`, see `ks.yaml`). Restore and status: [VolSync](../../volsync-system/volsync/README.md). This includes the device keys, so a restore keeps the same device ID.

## Add a device

Without discovery the devices need each other's address.

1. In the GUI: Actions → Show ID, copy the cluster's device ID.
2. On the PC or phone: Add Remote Device, paste the ID, and under Advanced → Addresses set `tcp://10.42.15.204:22000` (instead of `dynamic`).
3. Accept the device in the cluster GUI. Leave its address on `dynamic`: the device connects to the cluster, not the other way round.
4. Share a folder from the device and accept it in the cluster GUI with a path under `/var/syncthing/`.

On the device, turn off global discovery and relays as well (Settings → Connections), or it keeps talking to syncthing.net.

## Changing settings

Settings in `bootstrap.sh` are reset on every start; anything else (devices, folders) is kept in `config/config.xml` on the PVC. A new GUI password: change `GUI_PASSWORD` with `sops kubernetes/apps/default/syncthing/app/secret.sops.yaml`; Reloader restarts the pod.

## Ylona's instance

[`default/syncthing-ylona`](../syncthing-ylona) is a second, separate instance with the same setup: its own login (`GUI_USER` `ylona`, in its own `app/secret.sops.yaml`), its own 200Gi PVC `syncthing-ylona` with its own nightly backup, the GUI at `https://syncthing-ylona.<domain>` and the sync address `tcp://10.42.15.205:22000`. Add her devices the same way, with that address. The two instances don't see each other's folders; to share a folder between them, add each as a device of the other.
