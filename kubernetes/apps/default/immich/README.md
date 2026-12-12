# Immich

- **URL:** `https://immich.<domain>`, LAN only (envoy-internal).
- **Database:** CloudNativePG cluster `immich-db`, Postgres 18 with VectorChord (`ghcr.io/tensorchord/cloudnative-vectorchord`). The `immich` role is superuser, so Immich creates and upgrades its extensions itself.
- **Queue:** `immich-valkey` (nothing persisted).
- **Machine learning:** `immich-machine-learning`, on the CPU. Models are cached on `immich-model-cache`.
- **Storage:** `immich-library` (300Gi on `ceph-block`) holds the photos and videos, thumbnails and encoded videos. It can grow: raise `size` in `app/helmrelease.yaml`.

## Settings

`app/resources/immich.yaml` is Immich's config file (`IMMICH_CONFIG_FILE`), so **Administration → Settings is read-only**. Change settings in git. Copy a key from the [config file docs](https://docs.immich.app/install/config-file) and change only what differs from the defaults. The `config` init container fills in the OIDC client secret from `immich-secret`.

## Login

- **Authentik** only: password login is off and the login page goes straight to Authentik.
- Only members of the Authentik group `immich-admins` (`stefan`, `stefan.home`) may sign in. Authentik's `immich` scope sends `immich_role: admin` for them; Immich applies it at every login.
- **First start:** sign in with Authentik right after the first deploy. As long as no admin exists, Immich may offer admin sign-up to whoever opens it first.
- **Mobile app:** server URL `https://immich.<domain>`, then **Login with OAuth** (redirect `app.immich:///oauth-callback`). Works on the LAN only.
- **Break-glass:** set `passwordLogin.enabled: true` in git, then `kubectl -n default exec deploy/immich-server -- immich-admin reset-admin-password`.

## Backups

There are none yet. Ceph keeps 2 copies, which protects against a failed disk, not against deletion or a lost cluster. Immich's own database dump (Administration → Jobs) lands on the same volume, so it doesn't count.
