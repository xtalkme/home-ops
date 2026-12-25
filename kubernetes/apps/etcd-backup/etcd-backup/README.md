# etcd-backup

Nightly snapshot of etcd, the database of Kubernetes: every object in the cluster, including the Secrets.

- **02:30 UTC:** the CronJob saves a snapshot to the PVC `etcd-backup` on Ceph. It runs on any control plane and reads etcd on that node. The NAS is not needed.
- **03:00 UTC:** [VolSync](../../volsync-system/volsync/README.md) backs the PVC up to the NAS with Kopia, encrypted, together with the other apps. Kept: 7 daily, 4 weekly, 6 monthly.
- **Access:** `talos/control-plane/10-talos-api-access.yaml` lets only this namespace ask for a Talos account, with only the role `os:etcd:backup`. Whoever can create pods here can read all of etcd.
- **Alerts:** `EtcdBackupMissing`, `EtcdBackupNeverSucceeded`, and `VolSyncVolumeOutOfSync` for the upload to the NAS.

A snapshot by hand, to `.private/etcd/` on the PC: `mise run //talos:etcd-snapshot`.

## Restore

Not tested yet. **Only when etcd has lost its quorum for good** (two or three control planes gone). With one broken node, reset and rejoin that node instead; for a deleted object, revert or reconcile it through git.

**Needed, outside the cluster:** this repository, the SOPS key `age.key`, and the NAS turned on. Without `age.key` neither the Talos secrets nor the Kopia password can be read.

**What a snapshot does not hold:** the data in volumes. It brings back the objects that point to them. If the Ceph disks or Rook's data on the nodes (`/var/lib/rook`) are gone too, the volumes come back empty or not at all, and the apps have to be restored from VolSync and the database backups. In that case a fresh bootstrap from git is often simpler than this restore.

1. **Get the snapshot.** Mount the NAS share `volsync` on the PC and connect with the [Kopia CLI](https://kopia.io/docs/installation/); the password is `SECRET_VOLSYNC_KOPIA_PASSWORD`:

    ```sh
    sops -d kubernetes/components/sops/cluster-secrets.sops.yaml
    kopia repository connect filesystem --path <share> --readonly
    kopia snapshot list --all | grep -A8 etcd-backup
    kopia restore <snapshot id> ./etcd-restore
    ```

2. **Look at the nodes.** `talosctl -n <ip> service etcd` on each control plane. Recovery starts from an empty etcd: every control plane must be in the state `Preparing`. Follow the [Talos disaster recovery guide](https://docs.siderolabs.com/talos/v1.14/build-and-extend-talos/cluster-operations-and-maintenance/disaster-recovery) for the version in `talos/topf.yaml`. It wipes only `EPHEMERAL`, which also holds `/var/lib/rook`: read the warning above first.
3. **Recover on one control plane,** once:

    ```sh
    talosctl -n 10.42.15.46 bootstrap --recover-from=./etcd-restore/etcd.snapshot
    ```

4. The other control planes join by themselves. Check with `talosctl -n 10.42.15.46 etcd members` and `kubectl get nodes`, then let Flux reconcile.
5. Delete `./etcd-restore`: it holds every Secret of the cluster.
