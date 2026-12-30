# Immich

- **URL:** `https://immich.<domain>`, LAN only (envoy-internal).
- **Database:** CloudNativePG cluster `immich-db`, Postgres 18 with VectorChord (`ghcr.io/tensorchord/cloudnative-vectorchord`). The `immich` role is superuser, so Immich creates and upgrades its extensions itself.
- **Queue:** `immich-valkey` (nothing persisted).
- **Video transcoding:** on the Intel iGPU (QSV, `ffmpeg` in `app/resources/immich.yaml`; the server requests `gpu.intel.com/i915`).
- **Machine learning:** `immich-machine-learning`, on an Intel iGPU (OpenVINO), 1 replica with the models kept in memory (about 6Gi). For a large job, such as Smart Search for all assets, temporarily set `replicas: 3` in the HelmRelease (one per control-plane node) and `job.smartSearch.concurrency: 9` in `app/resources/immich.yaml`. Each replica has its own model volume (`cache-immich-machine-learning-<n>`, 20Gi); those of replicas 1 and 2 are kept for this.
- **Smart search:** model `ViT-SO400M-16-SigLIP2-384__webli`, which understands Dutch searches.
    - **Changing the model** (`machineLearning.clip.modelName`): the new model needs every photo processed again. When the vector size differs, Immich empties the search index at startup. Then start _Administration → Job Queues → Smart Search → All_. Until that finishes, searching by content finds only the photos already processed; albums, faces and dates keep working.
    - The old model stays in `/cache/clip` on each model volume and can be deleted once the new one works. A model needs more than its download size: Immich also stores a version prepared for the iGPU.
- **Storage:** `immich-photos` (1Ti on `ceph-block`, in `app/pvc.yaml`) holds the photos and videos, thumbnails and encoded videos. It can grow: raise `storage` in `app/pvc.yaml`. The photos stay in the cluster, not on the NAS: the NAS is not always on.

## Descriptions

`describe/` is a CronJob (23:00 to 07:00) that writes a short Dutch description, starting with `AI:`, for every photo without one, so that Immich's search on description finds it. The local model (Muse, `ai/llama-cpp`) makes them, so no photo leaves the cluster. It uses the first names that Immich has for the faces, never replaces a description and skips videos. New photos come first; about 18 seconds per photo.

- **API keys:** Immich only lets a user change their own photos, so every user makes a key under _Account Settings → API Keys_ with `user.read`, `asset.read`, `asset.view`, `asset.update` and `face.read`. Put it in `describe/secret.sops.yaml` as `IMMICH_API_KEY_<NAME>`. A user with an empty key is skipped.
- **Check:** a text of more than 25 words or two sentences is not saved. The model then writes a new one, at most three times; after that the photo waits for the next night. It does not notice language mistakes; the prompt asks for correct Dutch. The log shows how many texts were rejected.
- **Pause:** `suspend: true` in `describe/helmrelease.yaml`.
- The model handles one request at a time, so at night another request to it can wait for one photo.
- **Undo:** the text is only in the description. Search for `AI:` as description to find them.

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
