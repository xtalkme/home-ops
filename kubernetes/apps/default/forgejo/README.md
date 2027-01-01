# Forgejo

[Forgejo](https://forgejo.org) hosts Git repositories, container images and other packages. Flux and this repository stay on GitHub.

- **URL:** `https://git.<domain>`, LAN only (envoy-internal).
- **Login:** Authentik (OIDC), only for members of the group `forgejo-admins` (`stefan`, `stefan.home`). The first login creates the account, and members of the group are administrators in Forgejo.
- **Git:** over HTTPS only. Make an access token under _Settings → Applications_ and use it as the password.
- **Visibility:** nothing can be seen without logging in, and new repositories are private.

## Parts

- **`app/`:** Forgejo (app-template). Its volume `forgejo` (50Gi, `ceph-block`) holds the repositories, LFS files, packages and `app.ini`.
- **`app/resources/bootstrap.sh`:** runs before every start. It writes the settings from the HelmRelease to `app.ini`, updates the database, and adds or updates the Authentik login. The first start needs Authentik; if it is down, the pod tries again.
- **`db/`:** PostgreSQL (CNPG).

## Secrets

- **`SECRET_KEY`** in `forgejo-secret` encrypts secrets in the database. Never change it: two-factor logins and stored tokens would stop working.
- **`OIDC_CLIENT_SECRET`** in `forgejo-secret` must be equal to `FORGEJO_CLIENT_SECRET` in `authentik-apps-secret`.

## Backup

- **Volume:** every night to the NAS (`components/volsync`).
- **Database:** WAL and a nightly base backup to Garage (`components/cnpg-backup`).

After a restore the two can differ by some hours. `forgejo doctor check --all` in the pod shows what doesn't match.
