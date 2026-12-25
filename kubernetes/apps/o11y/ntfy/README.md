# ntfy

Push notifications to the phone. Alertmanager (kube-prometheus-stack) posts every alert to the topic `alerts`, and a GitHub workflow posts every merged Renovate update to the topic `renovate`; the ntfy app subscribes to both.

- **URL:** `https://ntfy.<domain>`, on envoy-internal and envoy-external (outside the LAN too), with CrowdSec bans through `app/securitypolicy.yaml`.
- **Private:** `auth-default-access: deny-all`, no sign-up. Nothing works without a login or token.
- **Users** (`app/secret.sops.yaml`, applied on every start; changes in the web app are refused):
    - `stefan`: read-write on every topic, for the app and the web app.
    - `alertmanager`: write-only on `alerts`, through a token. The same token is in `kube-prometheus-stack/app/alertmanager-ntfy.sops.yaml`.
    - `renovate`: write-only on `renovate`, through a token that is also a GitHub Actions secret.
- **iPhone:** Apple push needs `upstream-base-url: https://ntfy.sh`. Per message only its ID and a SHA-256 hash of the topic URL go to ntfy.sh; the app then fetches the message from this server with its login. The CNP allows ntfy.sh on 443 and nothing else outside the cluster.
- **Storage:** `/var/lib/ntfy` (1Gi `ceph-block`): the message cache (12 hours) and the auth database, rebuilt from the config on every start. No backup needed.
- **Metrics:** port 9090, ServiceMonitor.

## Phone

1. Install the ntfy app.
2. Settings → Users → add `https://ntfy.<domain>` with user `stefan` and the password.
3. Subscribe to the topics `alerts` and `renovate` on server `https://ntfy.<domain>` (not ntfy.sh).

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

## Renovate updates

`.github/workflows/renovate-notify.yaml` runs when a Renovate pull request is merged, by Renovate or by hand, and posts its title and link. It says that the update is in `main`; Flux rolls it out after that, and a failed rollout comes in as an alert.

It needs two repository secrets (GitHub → Settings → Secrets and variables → Actions):

- `NTFY_HOST`: `ntfy.<domain>`, without `https://`. A secret because the workflow logs are public.
- `NTFY_RENOVATE_TOKEN`: the `tk_...` part of the `renovate` entry in `NTFY_AUTH_TOKENS`.

## Credentials

- New password for `stefan`: `docker run --rm -i binwiederhier/ntfy user hash`, then the hash in `NTFY_AUTH_USERS` (`sops kubernetes/apps/o11y/ntfy/app/secret.sops.yaml`).
- New token: `docker run --rm binwiederhier/ntfy token generate`, in both places: for `alertmanager` the two SOPS secrets, for `renovate` the SOPS secret and the GitHub Actions secret.
