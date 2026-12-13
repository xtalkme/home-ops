# Jellyfin

- **URL:** `https://jellyfin.<domain>`, LAN only (envoy-internal).
- **Media:** the NAS (`${SECRET_NAS_IP}` from cluster-secrets) over NFS, mounted read-only at `/media`. Jellyfin can't write to the share: artwork and metadata go to `/config`, not next to the media.
- **Storage:** `/config` (settings, users, library database, metadata) on a 100Gi `ceph-block` volume; metadata for a large library outgrew 20Gi. `/cache` (transcodes, image cache) is an emptyDir.
- **Transcoding:** the Intel iGPU (`gpu.intel.com/i915`, `/dev/dri/renderD128`).
- **Login:** Jellyfin's own accounts, so the TV and phone apps work.

## First start

1. Open `https://jellyfin.<domain>` and finish the setup wizard. The admin you create there is the first account.
2. Add a library with folder `/media/...`.
3. **Hardware transcoding:** Dashboard → Playback → Transcoding, choose **Intel QuickSync (QSV)** with device `/dev/dri/renderD128`. Enable hardware decoding for the codecs the iGPU supports (H.264, HEVC, VP9 and AV1 on recent Intel), and hardware encoding.
4. **Trickplay:** off, nothing to set. On every start the `bootstrap` init container (`app/resources/bootstrap.sh`) turns trickplay off in each library: without hardware decoding it took minutes per video, for little benefit. A new library gets this on the first restart after it is created (e.g. `kubectl -n default rollout restart deploy/jellyfin`).
5. **Known proxies:** Dashboard → Networking, set known proxies to `10.242.0.0/16` (the pod network Envoy runs in), so Jellyfin logs the real client IPs.

## NFS

The share is exported to everyone (`*`) on the Synology. Restricting it to the cluster nodes in DSM (Control Panel → Shared Folder → NFS Permissions) is safer. Jellyfin runs as uid 1031 and gid 65538 (`users`), the owner of the media on the share, so it can read everything. The rule only needs _Read-only_ and _No mapping_. Files added later must keep that owner, or be readable by group `users` or others.
