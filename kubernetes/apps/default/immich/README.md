# Immich

- **URL:** `https://immich.<domain>`, LAN only (envoy-internal).
- **Database:** CloudNativePG cluster `immich-db`, Postgres 18 with VectorChord (`ghcr.io/tensorchord/cloudnative-vectorchord`). The `immich` role is superuser, so Immich creates and upgrades its extensions itself.
- **Queue:** `immich-valkey` (nothing persisted).
- **Video transcoding:** on the Intel iGPU (QSV, `ffmpeg` in `app/resources/immich.yaml`; the server requests `gpu.intel.com/i915`).
- **Machine learning:** `immich-machine-learning`, on the Intel iGPUs (OpenVINO): 3 replicas, one per control-plane node. Each has its own model volume (`cache-immich-machine-learning-<n>`, 20Gi).
- **Smart search:** model `ViT-SO400M-16-SigLIP2-384__webli`, which understands Dutch searches.
    - **Changing the model** (`machineLearning.clip.modelName`): the new model needs every photo processed again. When the vector size differs, Immich empties the search index at startup. Then start _Administration → Job Queues → Smart Search → All_. Until that finishes, searching by content finds only the photos already processed; albums, faces and dates keep working.
    - The old model stays in `/cache/clip` on each model volume and can be deleted once the new one works. A model needs more than its download size: Immich also stores a version prepared for the iGPU.
- **Storage:** `immich-photos` (1Ti on `ceph-block`, in `app/pvc.yaml`) holds the photos and videos, thumbnails and encoded videos. It can grow: raise `storage` in `app/pvc.yaml`. The photos stay in the cluster, not on the NAS: the NAS is not always on.

## Settings

`app/resources/immich.yaml` is Immich's config file (`IMMICH_CONFIG_FILE`), so **Administration → Settings is read-only**. Change settings in git. Copy a key from the [config file docs](https://docs.immich.app/install/config-file) and change only what differs from the defaults. The `config` init container fills in the OIDC client secret from `immich-secret`.

## Login

- **Authentik** only: password login is off and the login page goes straight to Authentik.
- Only members of the Authentik groups `immich-admins` (`stefan`, `stefan.home`) and `immich-users` (the household member from `HASS_USER_USERNAME`) may sign in. Authentik's `immich` scope sends `immich_role: admin` for `immich-admins` and `user` for the rest; Immich applies it at every login. With `autoRegister` the Immich account is created at the first OAuth login.
- **First start:** sign in with Authentik right after the first deploy. As long as no admin exists, Immich may offer admin sign-up to whoever opens it first.
- **Mobile app:** server URL `https://immich.<domain>`, then **Login with OAuth** (redirect `app.immich:///oauth-callback`). Works on the LAN only.
- **Break-glass:** set `passwordLogin.enabled: true` in git, then `kubectl -n default exec deploy/immich-server -- immich-admin reset-admin-password`.

## Backups

- **Library:** `immich-photos` is backed up every night at 03:00 UTC to the NAS with VolSync and Kopia (`components/volsync`, set up in `ks.yaml`). Restore and status: [VolSync](../../volsync-system/volsync/README.md).
- **Database:** Immich dumps its database every night to `/data/backups` (Administration → Jobs), on the same volume, so the volume backup includes it. Restore it with Immich's [database restore](https://docs.immich.app/administration/backup-and-restore).
- Ceph's own 2 copies protect against a failed disk, not against deletion or a lost cluster.
