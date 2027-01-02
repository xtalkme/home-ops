# ntfy

Push notifications to the phone. Alertmanager (kube-prometheus-stack) posts every alert to the topic `alerts`, Flux posts updates to `updates`, CrowdSec posts bans to `security`, and the dispatcher of the AI agents posts to `tasks` when a task waits for Stefan; the ntfy app subscribes to all four.

- **URL:** `https://ntfy.<domain>`, on envoy-internal and envoy-external (outside the LAN too), with CrowdSec bans through `app/securitypolicy.yaml`.
- **Private:** `auth-default-access: deny-all`, no sign-up. Nothing works without a login or token.
- **Users** (`app/secret.sops.yaml`, applied on every start; changes in the web app are refused):
    - `stefan`: read-write on every topic, for the app and the web app.
    - `alertmanager`: write-only on `alerts`, through a token. The same token is in `kube-prometheus-stack/app/alertmanager-ntfy.sops.yaml`.
    - `flux`: write-only on `updates`, through a token. The same token is in `flux-system/flux-operator/instance/notifications.sops.yaml`.
    - `crowdsec`: write-only on `security`, through a token. The same token is in `security/crowdsec/app/ntfy.sops.yaml`.
    - `dispatcher`: write-only on `tasks`, through a token. The same token is in `ai/agents/dispatcher/ntfy.sops.yaml`.
- **iPhone:** Apple push needs `upstream-base-url: https://ntfy.sh`. Per message only its ID and a SHA-256 hash of the topic URL go to ntfy.sh; the app then fetches the message from this server with its login. The CNP allows ntfy.sh on 443 and nothing else outside the cluster.
- **Storage:** `/var/lib/ntfy` (1Gi `ceph-block`): the message cache (12 hours) and the auth database, rebuilt from the config on every start. No backup needed.
- **Metrics:** port 9090, ServiceMonitor.

## Phone

1. Install the ntfy app.
2. Settings → Users → add `https://ntfy.<domain>` with user `stefan` and the password.
3. Subscribe to the topics `alerts`, `updates`, `security` and `tasks` on server `https://ntfy.<domain>` (not ntfy.sh).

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

## Updates

Flux's notification-controller posts to `updates` (`flux-system/flux-operator/instance/notifications.yaml`):

- **Renovate update merged**, with a link to the pull request. Flux recognises it by the branch in the merge commit (`xtalkme/renovate/…`); other merges are not sent. Flux only sees the newest commit, so of several merges in quick succession it may report just the last.
- **App updated** or **update failed** (priority high), for every HelmRelease, whatever caused the update.

`app/resources/flux.yml` turns Flux's JSON into the message. A HelmRelease in a new namespace needs an extra entry under `eventSources`.

## Security

CrowdSec posts every IP or range that this cluster bans to `security`: the first at once, those in the 5 minutes after it together in one message (`profiles.yaml` and `notifications` in `security/crowdsec/app/helmrelease.yaml`). Community blocklist entries are not sent. A button per IP opens the Grafana ingress dashboard filtered on it; Grafana is only reachable on the LAN or through the VPN.

Test with a ban on an address reserved for documentation:

```sh
kubectl -n security exec deploy/crowdsec-lapi -- cscli decisions add --ip 203.0.113.7 --duration 10m --reason test
```

## Credentials

- New password for `stefan`: `docker run --rm -i binwiederhier/ntfy user hash`, then the hash in `NTFY_AUTH_USERS` (`sops kubernetes/apps/o11y/ntfy/app/secret.sops.yaml`).
- New token: `docker run --rm binwiederhier/ntfy token generate`, in `NTFY_AUTH_TOKENS` and in the secret of the sender.
