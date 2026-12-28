# Paperless-ngx

- **URL:** `https://paperless.<domain>`, LAN only (envoy-internal).
- **Database:** CloudNativePG cluster `paperless-db`. Redis-compatible queue: `paperless-valkey` (nothing persisted).
- **Storage:** `paperless-media` (50Gi, the documents) and `paperless-data` (5Gi, search index and classifier), both on `ceph-block`. They can grow: raise `size` in `app/helmrelease.yaml`.
- **OCR:** Dutch and English (`nld+eng`).

## Login

- **Authentik** (OIDC), and nothing else on the login page. Only members of two Authentik groups may sign in; membership is checked again at every login:
    - `paperless-admins` (`stefan`, `stefan.home`) become Paperless superusers;
    - `paperless-users` (the household member from `HASS_USER_USERNAME`) get the rights under [Rights](#rights).
- **Break-glass:** local superuser `admin`, at `https://paperless.<domain>/admin/`. Its password is `PAPERLESS_ADMIN_PASSWORD` in `app/secret.sops.yaml` (`sops -d` from the repo).
- **Mobile apps:** create an API token under your profile in Paperless and sign in to the app with that.

## Rights

One shared archive. `app/resources/permissions.py` applies this at every start, so change it there and not in the web UI:

- **`paperless-users`** may view, add, edit and delete documents, tags, correspondents and the like. They can't manage users, workflows, mail accounts or application settings.
- **New documents** are shared with that group by the workflow _Delen met paperless-users_, whoever uploads them.
- **Private document:** remove the group from its permissions in Paperless. The script does not touch existing documents.
- **Check:** `kubectl -n default logs deploy/paperless | grep -A3 permissions.sh` shows `Rights of paperless-users applied`.

## Backups

- **Database:** `paperless-db` is backed up continuously to Garage (WAL plus a nightly base backup), and Garage goes to the NAS every night. See [CNPG backups](../../database/garage/README.md).
- **Documents (`paperless-media`):** every night to the NAS with [VolSync](../../volsync-system/volsync/README.md). `paperless-data` is left out: `document_index reindex` and `document_create_classifier` rebuild its search index and classifier.
