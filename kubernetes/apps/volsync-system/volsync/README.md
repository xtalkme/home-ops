# VolSync

Nightly backups of app volumes to the NAS, with [perfectra1n's fork](https://perfectra1n.github.io/volsync/usage/kopia/index.html) of VolSync and its Kopia mover.

- **How:** at 03:00 UTC each `ReplicationSource` takes a Ceph snapshot of its PVC. A mover job then backs the snapshot up with Kopia, so the app keeps running. Kopia encrypts, compresses and deduplicates: after the first run only new and changed data is written.
- **Where:** one Kopia repository on the NAS, `/volume1/volsync`, mounted over NFS in every mover at `/mnt/repository`. Each app's snapshots are separate inside it: the user is the app name and the host is its namespace.
- **Password:** `SECRET_VOLSYNC_KOPIA_PASSWORD` in cluster-secrets. **Without it the backups can't be read.** Keep a copy outside the cluster, e.g. in your password manager: `sops -d kubernetes/components/sops/cluster-secrets.sops.yaml`.
- **Retention:** 7 daily, 4 weekly and 6 monthly snapshots per app (`components/volsync/replicationsource.yaml`).
- **Maintenance:** `KopiaMaintenance/volsync-repository` (`maintenance/`) runs at 03:30 UTC. It removes the data of expired snapshots and compacts the repository.

## NAS

- **Shared folder:** `volsync`, NFS rule for the cluster nodes with _Read/Write_ and squash **_Map all users to admin_**. Movers run as the app's own uid (Immich: 1000), so the share must accept any uid. Restored files then keep the app's owner.
- **Recycle Bin:** turn it off for this share. Maintenance deletes old repository files; in the recycle bin they would keep using space.
- **On and off:** [nas-power](../nas-power/README.md) turns the NAS on at 02:45 UTC and off again when the backups and maintenance are done.
- **NAS off:** a mover waits for the NFS share and runs as soon as the NAS is back. Nothing is lost, the backup is just late. When a second night passes without a backup, `VolSyncVolumeOutOfSync` sends a message through ntfy in the morning.
- **Not off-site:** the NAS is in the same house as the cluster. A copy elsewhere (e.g. Hyper Backup from the NAS) is a separate step.

## Back up an app

Add to the app's Flux Kustomization (`ks.yaml`):

```yaml
spec:
    components:
        - ../../../../components/volsync
    dependsOn:
        - name: volsync
          namespace: volsync-system
    postBuild:
        substitute:
            APP: <app> # names the ReplicationSource and its Secret
            VOLSYNC_CLAIM: <pvc> # the PVC to back up
            # VOLSYNC_UID / VOLSYNC_GID: the app's uid/gid, default 1000
            # VOLSYNC_CACHE_CAPACITY: Kopia cache, default 4Gi
```

One component per Kustomization: an app with two volumes needs a second Kustomization or its own `ReplicationSource`.

## Status

```sh
kubectl get replicationsource -A        # LAST SYNC, NEXT SYNC
kubectl -n default describe replicationsource immich
kubectl -n default get pods -l app.kubernetes.io/created-by=volsync
kubectl -n volsync-system get kopiamaintenance volsync-repository -o yaml
```

A backup outside the schedule: set `spec.trigger.manual` on the ReplicationSource in git (any new value) instead of the schedule, and put the schedule back afterwards.

## Stuck backup

`describe replicationsource` says `data PVC not available`, and the NAS was on. Then last night's snapshot was probably never cleaned up: the CSI provisioner sometimes fails to remove its finalizer (`Failed to remove snapshot finalizer` in its log). VolSync waits for that snapshot and makes no new backup.

1. Find it. Only snapshots with a time under `DELETING` are stuck:

    ```sh
    kubectl get volumesnapshot -A -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name,DELETING:.metadata.deletionTimestamp,CONTENT:.status.boundVolumeSnapshotContentName
    ```

2. Check that the snapshot in Ceph is gone. This must say `NotFound`:

    ```sh
    kubectl get volumesnapshotcontent <content>
    ```

3. Remove the finalizer. The app's volume and the backups on the NAS are not touched:

    ```sh
    kubectl -n <namespace> patch volumesnapshot <name> --type=merge -p '{"metadata":{"finalizers":null}}'
    ```

The backup then starts again and waits for the NAS if it is off.

## Web UI

`https://kopia.<domain>` (LAN only, envoy-internal): the Kopia server in `volsync-system/kopia`, for browsing every app's snapshots and downloading files.

- **Login:** Authentik, group `kopia-admins` (Envoy SecurityPolicy). Kopia itself runs without a password behind it.
- **Read-only:** the server connects with `--readonly` and the NAS share is mounted read-only, so the UI can't change or delete snapshots. Restores of whole volumes go through a `ReplicationDestination` (above).
- **Snapshots of all apps:** choose _All Snapshots_ in the Snapshots list; the UI's own identity is `kopia-ui@volsync-system`, which has none.
- **NAS off:** the pod waits for the NFS share and starts once the NAS is back.

## Restore

Not tested yet. All of it goes through git: no `kubectl apply` by hand.

**A whole volume**, e.g. Immich:

1. Stop the app: `controllers.server.replicas: 0` in its HelmRelease.
2. Add a `ReplicationDestination` to the app's `app/` folder:

    ```yaml
    apiVersion: volsync.backube/v1alpha1
    kind: ReplicationDestination
    metadata:
        name: immich-restore
    spec:
        kopia:
            copyMethod: Direct
            destinationPVC: immich-photos
            # Removes files that are not in the snapshot
            enableFileDeletion: true
            moverSecurityContext:
                runAsUser: 1000
                runAsGroup: 1000
                fsGroup: 1000
            moverVolumes:
                - mountPath: repository
                  volumeSource:
                      nfs:
                          server: "${SECRET_NAS_IP:=nas.invalid}"
                          path: /volume1/volsync
            repository: immich-volsync
            # Latest snapshot; or restoreAsOf: "2027-01-31T23:59:59Z", or previous: 1
            sourceIdentity:
                sourceName: immich
                sourceNamespace: default
        trigger:
            manual: restore-1
    ```

3. When `kubectl -n default get replicationdestination immich-restore` shows a `LAST SYNC`, remove the file and set the replicas back.

**Single files:** connect to the repository from a PC with the [Kopia CLI or KopiaUI](https://kopia.io/docs/installation/): mount the `volsync` share, then `kopia repository connect filesystem --path <share>` with the password above. `kopia snapshot list --all` shows every app; `kopia mount` or `kopia restore` gets files out. Leave maintenance to the cluster.
