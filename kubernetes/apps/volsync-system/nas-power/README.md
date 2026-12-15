# nas-power

Turns the Synology NAS on for the nightly backups and for Jellyfin, and off again when nothing needs it. One small Python loop ([`app/resources/nas_power.py`](app/resources/nas_power.py)), checking once a minute.

- **On (Wake-on-LAN):**
    - 02:45 UTC, before the backups (03:00) and Kopia maintenance (03:30);
    - whenever a VolSync mover or maintenance job is waiting for the NAS (e.g. a backup started by hand);
    - when someone uses Jellyfin. Browsing works without the NAS (posters and metadata are in the cluster), so it boots while they pick something. Pressing play before it is up (about 1–2 minutes) can fail once; try again.
- **Messages in Jellyfin:** clients that accept remote messages (web, Android, Android TV, Jellyfin Media Player) show _NAS start op_ when nas-power wakes the NAS and _NAS is klaar_ once it is up. Others (e.g. Swiftfin, Infuse) show nothing. The texts are `STARTING` and `READY` in the script.
- **Off (DSM shutdown):** when there has been no backup work for 10 minutes and no Jellyfin stream for 30 minutes. Only a NAS that nas-power woke or that backups ran on: a NAS you turned on by hand stays on until the backups of the next night are done. A stream keeps it on.
- **Unsure means on:** if it can't read the backup state or Jellyfin, it doesn't turn the NAS off. After a restart it has forgotten who turned the NAS on, so it leaves it on until the next backups.
- **After a shutdown,** Jellyfin can't wake the NAS for 15 minutes, so an app left open doesn't turn it straight back on. If that still happens, the log names the device.

Times and limits: `BACKUP_WINDOW` in [`app/helmrelease.yaml`](app/helmrelease.yaml), `QUIET_MINUTES`, `IDLE_MINUTES` and `WAKE_COOLDOWN_MINUTES` in the script. Log: `kubectl -n volsync-system logs deploy/nas-power`.

## Setup

- **Network:** the pod uses the node's network (`hostNetwork`). A Wake-on-LAN packet is a broadcast on the NAS's own subnet and would not leave the pod network. It listens on no port.
- **NAS:** DSM → Control Panel → Hardware & Power → General → _Enable WOL on LAN 1_ (the port that is plugged in). Its MAC address is `NAS_MAC` in the secret.
- **DSM account:** shutting down needs an administrator. `power-admin` is used only for this, without 2FA (`DSM_USER`, `DSM_PASSWORD` in [`app/secret.sops.yaml`](app/secret.sops.yaml)). The API is HTTPS on port 5001; DSM's certificate is self-signed, so it isn't verified.
- **Jellyfin:** an API key with app name `GiveStorage` (Dashboard → API Keys, `JELLYFIN_API_KEY`). Its own requests don't count as someone watching (`JELLYFIN_IGNORE_CLIENTS`).
- **Edit the secret:** `sops kubernetes/apps/volsync-system/nas-power/app/secret.sops.yaml`.
