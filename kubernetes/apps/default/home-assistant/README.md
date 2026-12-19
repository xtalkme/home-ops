# Home Assistant

- **URL:** `https://hass.<domain>`, on envoy-internal (LAN) and envoy-external (Cloudflare tunnel).
- **IoT network:** a second interface on VLAN 20, at `10.42.20.210/24`. It is a macvlan on `bond0.20`, through Multus (`kube-system/iot`). Discovery (mDNS/SSDP), and all traffic to or from 10.42.20.210, goes over it. That includes clients on other VLANs opening `http://10.42.20.210:8123`. Connections HA starts itself (to devices, the cluster, the internet) use the pod network; the node's address is the source, and the UDM routes them to VLAN 20.
- **History:** the recorder writes to the CloudNativePG cluster `home-assistant-db`.
- **Login:** Home Assistant's own login, plus Authentik through the [hass-oidc-auth](https://github.com/christiaangoossens/hass-oidc-auth) integration. There is no Envoy auth in front, so the companion apps and long-lived tokens keep working.

## Managed in git

All of this comes from this directory, through Flux:

- **`app/resources/configuration.yaml`:** sets the recorder, the `auth_oidc` (Authentik) settings and the UI includes. Reloader restarts HA when it changes.
- **`app/resources/bootstrap.py`:** an init container, run before HA starts:
    - It copies `configuration.yaml` from git to `/config/configuration.yaml`. It is a plain file there, not a mount, because HA's backup restore deletes everything in `/config` and would fail halfway on a mounted file. If the file on the volume differs from git, the bootstrap keeps the old one as `configuration.yaml.previous`.
    - It installs hass-oidc-auth at `AUTH_OIDC_VERSION` (pinned in `app/helmrelease.yaml`, updated by Renovate), checked against the sha256 GitHub publishes for the release. Don't install it from the Marketplace.
    - It sets the HTTP server settings, which since HA 2026.8 live only in `.storage/http`:
        - the trusted proxies (`TRUSTED_PROXIES`, the pod network Envoy runs in);
        - `LOGIN_ATTEMPTS_THRESHOLD`: after that many failed logins, the client IP is banned. The route is on the internet, so this protects the local password login. Bans are listed in `/config/ip_bans.yaml` and never expire; to lift them all, set `IP_BANS_RESET` in the HelmRelease to a new value (e.g. today's date). The bootstrap then moves the list aside once on the next start.

Automations, scripts and scenes made in the UI stay on the `/config` volume.

## Before the first deploy

1. Connect k8s-0 to a switch port that carries VLAN 20 tagged, with the node network (10.42.15.0/24) untagged.
2. Merge the Talos change that creates `bond0.20`, then apply it from `main`: `mise run //talos:apply-node k8s-0`. It shows a diff first.

Until `bond0.20` exists, the pod stays in ContainerCreating with a Multus/macvlan error.

## First start

1. Open `http://10.42.20.210:8123` and finish onboarding. The owner account you create here is the local fallback login. Keep it, and don't remove the `homeassistant` auth provider.
2. Restart HA once: `kubectl -n default rollout restart deploy/home-assistant`. On a fresh volume, `.storage/http` only exists after the first start, so these HTTP settings apply from the second start; `https://hass.<domain>` returns 400 until then.
3. Log in at `https://hass.<domain>` with **Authentik**.
4. **Companion app:** sign in with the code shown in the app, at `https://hass.<domain>/auth/oidc/device`.

## Restoring a backup (e.g. from HAOS)

1. In HA: **Settings → System → Backups**, upload the backup and restore it. Leave the history (database) out. The recorder writes to PostgreSQL, so the old SQLite history would go unused. The backup must not be newer than the HA version here.
2. HA restarts inside the container with the restored `/config`, including the old `configuration.yaml`. Login with Authentik and `https://hass.<domain>` don't work yet.
3. Restart the pod: `kubectl -n default rollout restart deploy/home-assistant`. The bootstrap then puts back `configuration.yaml` from git, hass-oidc-auth and the HTTP settings. It keeps the restored file as `configuration.yaml.previous`.
4. Merge whatever the old `configuration.yaml.previous` set into `app/resources/configuration.yaml`, through a PR.
5. Add-ons are not part of a restore outside HAOS. Each one you still need becomes its own app in the cluster.

**Authentik after a restore:** the restore brings back the old users, which have only a local login. While `automatic_user_linking` is on in `configuration.yaml`, the first Authentik login links to the HA user whose local username equals the Authentik username. That user keeps its dashboards, person and app tokens. A user with no match gets a new HA account. Once everyone has logged in with Authentik once, turn `automatic_user_linking` off again: the links stay.

The restore replaces the users too. Afterwards, set up HA-MCP again (the `ha-mcp` user and its token for agentgateway), and add the Music Assistant integration again.

## Users

- **Admins:** members of the Authentik group `home-assistant-admins` (`stefan`, and `stefan.home` for use from home).
- **Normal users:** members of `home-assistant-users`. Their account is created by the blueprint, with username, display name and e-mail taken from `HASS_USER_*` in `authentik-secret`. Edit those with `sops kubernetes/apps/security/authentik/app/secret.sops.yaml`.
- **A new user's first login:** print a one-time link with `mise run //kubernetes:authentik-recovery-link <username>`. With that link they set a password and enrol a passkey or e-mail code, then sign in to HA with **Authentik**.
- **Roles are set once:** hass-oidc-auth assigns the HA role only when it creates the HA user, on first login. To change it later, use Settings → People in HA.

## Devices

- **Network Zigbee/Thread coordinator on VLAN 20:** add it in ZHA (or Zigbee2MQTT) by IP. For example, `socket://<ip>:6638` for an SLZB-06.
- **Matter and Thread** need IPv6 on the IoT interface, which this setup doesn't give yet.
