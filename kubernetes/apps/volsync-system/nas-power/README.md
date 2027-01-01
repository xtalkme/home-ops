# nas-power

Turns the Synology NAS on for the nightly backups and off again afterwards. The NAS is usually off; the backups need it from 03:00 UTC.

- **On, `nas-power-wake` (02:45 UTC):** a CronJob sends a Wake-on-LAN packet ([`wake.py`](app/resources/wake.py)).
- **Off, `nas-power-shutdown` (every 15 minutes, 04:00–07:45 UTC):** a CronJob shuts the NAS down through the DSM API when it is on, no VolSync backup or Kopia maintenance is running and no Jellyfin stream is playing ([`shutdown.py`](app/resources/shutdown.py)). Otherwise the next run checks again. If it can't tell (Kubernetes, Jellyfin or DSM unreachable), it leaves the NAS on. It first asks Kubernetes and Jellyfin up to four times; the log names the one that failed.
- **Keep it on:** set `STAY_ON_UNTIL` in `app/helmrelease.yaml` to a date (`YYYY-MM-DD`, UTC). Up to and including that date the shutdown job leaves the NAS on; after it, the normal schedule applies again without another change. For one night, use the date of the next morning.
- **Always off after the backups:** a NAS you turned on by hand is also turned off in the morning, unless something is streaming. Still running after 07:45? It stays on until the next night.
- **Logs:** `kubectl -n volsync-system logs job/<job>`; the last run of each is kept.

## Security

The two jobs are split so neither has both: `nas-power-wake` gets a second interface on the LAN (a Wake-on-LAN broadcast can't leave the pod network; see below) but only knows the NAS's MAC address and runs for seconds. `nas-power-shutdown` has the DSM password and has no LAN interface, with read-only access to ReplicationSources and the maintenance Jobs (`app/rbac.yaml`).

- **DSM account:** shutting down needs an administrator. `power-admin` exists only for this, without 2FA. Whoever has this password can do anything on the NAS, including deleting the backups, so keep it in the SOPS secret only.
- **Certificate pin:** DSM's certificate is self-signed. `nas-power-shutdown` sends the password only if the certificate's SHA-256 matches `DSM_CERT_SHA256`; otherwise it refuses and leaves the NAS on. After DSM gets a new certificate, update it:

    ```sh
    openssl s_client -connect <NAS>:5001 </dev/null 2>/dev/null | openssl x509 -outform DER | sha256sum
    sops kubernetes/apps/volsync-system/nas-power/app/secret.sops.yaml   # DSM_CERT_SHA256
    ```

## Setup

- **LAN interface:** `nas-power-wake` attaches to `kube-system/lan` (macvlan on bond0, [`multus/networks/lan.yaml`](../../kube-system/multus/networks/lan.yaml)) as `10.42.15.210` with MAC `ae:93:ab:46:a7:00` (`app/helmrelease.yaml`). That address must stay outside the router's DHCP pool.
- **NAS:** DSM → Control Panel → Hardware & Power → General → _Enable WOL on LAN 1_. Its MAC address is `NAS_MAC` in the secret.
- **Jellyfin:** an API key with app name `GiveStorage` (Dashboard → API Keys, `JELLYFIN_API_KEY`), only to see whether something is playing.
- **Secret:** [`app/secret.sops.yaml`](app/secret.sops.yaml): `NAS_MAC`, `DSM_USER`, `DSM_PASSWORD`, `DSM_CERT_SHA256`, `JELLYFIN_API_KEY`.
