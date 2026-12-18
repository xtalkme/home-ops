# ntfy

Push notifications to the phone. Alertmanager (kube-prometheus-stack) posts every alert to the topic `alerts`; the ntfy app subscribes to it.

- **URL:** `https://ntfy.<domain>`, on envoy-internal and envoy-external (outside the LAN too), with CrowdSec bans through `app/securitypolicy.yaml`.
- **Private:** `auth-default-access: deny-all`, no sign-up. Nothing works without a login or token.
- **Users** (`app/secret.sops.yaml`, applied on every start; changes in the web app are refused):
    - `stefan`: read-write on every topic, for the app and the web app.
    - `alertmanager`: write-only on `alerts`, through a token. The same token is in `kube-prometheus-stack/app/alertmanager-ntfy.sops.yaml`.
- **No ntfy.sh:** `upstream-base-url` is not set, and the CNP allows no traffic out of the pod. Nothing leaves the cluster.
- **iPhone, the trade-off:** instant push on iOS goes through Apple, and for a self-hosted server only through ntfy.sh as relay. Without it the app gets messages while it is open, and in the background only when iOS lets it refresh (irregular, sometimes hours later). Android has no such limit: its app keeps its own connection to this server.
- **Storage:** `/var/lib/ntfy` (1Gi `ceph-block`): the message cache (12 hours) and the auth database, rebuilt from the config on every start. No backup needed.
- **Metrics:** port 9090, ServiceMonitor.

## Phone

1. Install the ntfy app.
2. Settings → Users → add `https://ntfy.<domain>` with user `stefan` and the password.
3. Subscribe to topic `alerts` on server `https://ntfy.<domain>` (not ntfy.sh).

## Alerts

Routing is in `kube-prometheus-stack/app/helmrelease.yaml` (`alertmanager.config`):

- `critical`: priority urgent, with a 🚨 tag.
- `warning`: default priority.
- `info`, `none`, `Watchdog` and `InfoInhibitor`: not sent.

Grouped per alert name and namespace, repeated every 12 hours while it fires, and a "Resolved" message when it stops. Silence an alert in Grafana: Alerting → Silences, data source Alertmanager.

Test by hand (token from the secret):

```sh
curl -H "Authorization: Bearer <token>" -d "test" https://ntfy.<domain>/alerts
```

## Credentials

- New password for `stefan`: `docker run --rm -i binwiederhier/ntfy user hash`, then the hash in `NTFY_AUTH_USERS` (`sops kubernetes/apps/o11y/ntfy/app/secret.sops.yaml`).
- New token: `docker run --rm binwiederhier/ntfy token generate`, in both secrets.
