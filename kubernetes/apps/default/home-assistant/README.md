# Home Assistant

- **URL:** `https://hass.<domain>`, on envoy-internal (LAN) and envoy-external (Cloudflare tunnel).
- **IoT network:** a second interface on VLAN 20, at `10.42.20.210/24`. It is a macvlan on `bond0.20`, through Multus (`kube-system/iot`). Discovery (mDNS/SSDP), and all traffic to or from 10.42.20.210, goes over it. That includes clients on other VLANs opening `http://10.42.20.210:8123`. Connections HA starts itself (to devices, the cluster, the internet) use the pod network; the node's address is the source, and the UDM routes them to VLAN 20.
- **History:** the recorder writes to the CloudNativePG cluster `home-assistant-db`.
- **Login:** Home Assistant's own login, plus Authentik through the [hass-oidc-auth](https://github.com/christiaangoossens/hass-oidc-auth) integration. There is no Envoy auth in front, so the companion apps and long-lived tokens keep working.

## Managed in git

All of this comes from this directory, through Flux:

- **`app/resources/configuration.yaml`:** mounted read-only over `/config/configuration.yaml`. It sets the recorder, the `auth_oidc` (Authentik) settings and the UI includes. Reloader restarts HA when it changes.
- **`app/resources/bootstrap.py`:** an init container, run before HA starts, for what HA keeps outside `configuration.yaml`:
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

## Users

- **Admins:** members of the Authentik group `home-assistant-admins` (`stefan`, and `stefan.home` for use from home).
- **Normal users:** members of `home-assistant-users`. Their account is created by the blueprint, with username, display name and e-mail taken from `HASS_USER_*` in `authentik-secret`. Edit those with `sops kubernetes/apps/security/authentik/app/secret.sops.yaml`.
- **A new user's first login:** print a one-time link with `mise run //kubernetes:authentik-recovery-link <username>`. With that link they set a password and enrol a passkey or e-mail code, then sign in to HA with **Authentik**.
- **Roles are set once:** hass-oidc-auth assigns the HA role only when it creates the HA user, on first login. To change it later, use Settings → People in HA.

## Local AI (voice assistant)

Home Assistant can use Muse, the local model, as its conversation agent, through the agentgateway on `https://ai.<domain>/v1` (LAN only). This works for any Home Assistant on the LAN, also one outside the cluster.

- **Key:** `HOME_ASSISTANT_API_KEY` in `ai/agentgateway/app/secret.sops.yaml`. It only gives access to `muse-glimmer-30b`: no Claude models and no MCP servers.
- **Setup:** _Settings → Devices & services → Add integration → llama.cpp_ (HA 2026.8 or newer), with the URL above and the key, then model `muse-glimmer-30b`.
- **AI tools:** choose _Device control_, which only reaches the entities you expose to Assist.
- **Assistant:** in _Settings → Voice assistants_, select this conversation agent and keep _Prefer handling commands locally_ on. Fixed sentences then stay in Home Assistant (about 0.1 s); only the rest goes to the model (3 s or more).
- **Locks:** don't expose a lock. Expose a script that only locks, so that no sentence can unlock a door.
- **Usage:** in the agentgateway metrics under `client="home-assistant"`.

## Devices

- **Network Zigbee/Thread coordinator on VLAN 20:** add it in ZHA (or Zigbee2MQTT) by IP. For example, `socket://<ip>:6638` for an SLZB-06.
- **Matter and Thread** need IPv6 on the IoT interface, which this setup doesn't give yet.
