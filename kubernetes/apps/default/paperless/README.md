# Paperless-ngx

- **URL:** `https://paperless.<domain>`, LAN only (envoy-internal).
- **Database:** CloudNativePG cluster `paperless-db`. Redis-compatible queue: `paperless-valkey` (nothing persisted).
- **Storage:** `paperless-media` (50Gi, the documents) and `paperless-data` (5Gi, search index and classifier), both on `ceph-block`. They can grow: raise `size` in `app/helmrelease.yaml`.
- **OCR:** Dutch and English (`nld+eng`).

## Login

- **Authentik** (OIDC), and nothing else on the login page. Only members of the Authentik group `paperless-admins` (`stefan`, `stefan.home`) may sign in. They become Paperless superusers; this is checked again at every login.
- **Break-glass:** local superuser `admin`, at `https://paperless.<domain>/admin/`. Its password is `PAPERLESS_ADMIN_PASSWORD` in `app/secret.sops.yaml` (`sops -d` from the repo).
- **Mobile apps:** create an API token under your profile in Paperless and sign in to the app with that.

## Backups

- **Database:** `paperless-db` is backed up continuously to Garage (WAL plus a nightly base backup), and Garage goes to the NAS every night. See [CNPG backups](../../database/garage/README.md).
- **Documents (`paperless-media`, `paperless-data`):** no backup yet. Ceph keeps 2 copies, which protects against a failed disk, not against deletion or a lost cluster. Use **Documents → Export** (or `document_exporter`) until they are added to VolSync.
