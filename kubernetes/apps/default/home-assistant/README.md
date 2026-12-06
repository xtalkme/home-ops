# Home Assistant

- **URL:** `https://hass.<domain>`, on envoy-internal (LAN) and envoy-external (Cloudflare tunnel).
- **IoT network:** a second interface on VLAN 20, at `10.42.20.210/24`. It is a macvlan on `bond0.20`, through Multus (`kube-system/iot`). Discovery (mDNS/SSDP), and all traffic to or from 10.42.20.210, goes over it. That includes clients on other VLANs opening `http://10.42.20.210:8123`. Connections HA starts itself (to devices, the cluster, the internet) use the pod network; the node's address is the source, and the UDM routes them to VLAN 20.
- **History:** the recorder writes to the CloudNativePG cluster `home-assistant-db`.
- **Login:** Home Assistant's own login, plus Authentik through the [hass-oidc-auth](https://github.com/christiaangoossens/hass-oidc-auth) integration. There is no Envoy auth in front, so the companion apps and long-lived tokens keep working.

## Before the first deploy

1. Connect k8s-0 to a switch port that carries VLAN 20 tagged, with the node network (10.42.15.0/24) untagged.
2. Apply the Talos change that creates `bond0.20`: `mise run //talos:apply-node k8s-0`. It shows a diff first.

Until `bond0.20` exists, the pod stays in ContainerCreating with a Multus/macvlan error.

## After the first start

These settings live in `/config`, not in this repository.

1. Open `https://hass.<domain>` and finish onboarding. The owner account you create here is the local fallback login.
2. Trust Envoy: Settings → System → Network → HTTP server.
    - Turn on **Trust X-Forwarded-For**.
    - Add the pod network `10.242.0.0/16` to **Trusted proxies**.
      Requests through Envoy are blocked until this is set.
3. Add this to `/config/configuration.yaml`, then restart:

    ```yaml
    recorder:
        db_url: !env_var HASS_DB_URL

    auth_oidc:
        client_id: home-assistant
        discovery_url: https://auth.<domain>/application/o/home-assistant/.well-known/openid-configuration
        display_name: Authentik
        features:
            # Authentik sends groups in the profile scope; it has no "groups" scope
            include_groups_scope: false
        roles:
            admin: home-assistant-admins
            # Members of neither group are refused
            user: home-assistant-users
    ```

4. Install **OpenID Connect/SSO Authentication** (hass-oidc-auth) from HA's built-in **Marketplace**, then restart. Since 2026.12 the Marketplace replaces HACS; don't install HACS separately.
5. Log in with **Authentik** as `stefan`. You become an HA admin, because hass-oidc-auth reads the role only when it first creates the user.
6. **Companion app:** sign in with the code shown in the app, at `https://hass.<domain>/auth/oidc/device`.

Keep the local owner login as a fallback. Don't remove the `homeassistant` auth provider.

## Users

- **Admins:** members of the Authentik group `home-assistant-admins` (`stefan`).
- **Normal users:** members of `home-assistant-users`. Their account is created by the blueprint, with username, display name and e-mail taken from `HASS_USER_*` in `authentik-secret`. Edit those with `sops kubernetes/apps/security/authentik/app/secret.sops.yaml`.
- **New user's first login:** generate a one-time password link with `kubectl -n security exec deploy/authentik-worker -- ak create_recovery_key 60 <username>`. On that first login they enrol a passkey or e-mail code, then sign in to HA with **Authentik**.
- **Roles are set once:** hass-oidc-auth assigns the HA role only when it creates the HA user, on first login. To change it later, use Settings → People in HA.

## Devices

- **Network Zigbee/Thread coordinator on VLAN 20:** add it in ZHA (or Zigbee2MQTT) by IP. For example, `socket://<ip>:6638` for an SLZB-06.
- **Matter and Thread** need IPv6 on the IoT interface, which this setup doesn't give yet.
