# Garage and CNPG backups

Garage is a small S3 server. Here it holds the backups of every CloudNativePG database and the state of OpenTofu; it is not meant for app data.

```
Postgres (CNPG) ──WAL, continuous; base backup 02:00 UTC──▶ Garage (bucket cnpg, Ceph volume)
                                                              │
                                                              └──VolSync/Kopia, 03:00 UTC──▶ NAS
```

- **Why in the cluster:** WAL is archived every few minutes and must always have somewhere to go. If archiving fails, WAL piles up on the database volume and Postgres stops when it is full. The NAS is not always on, so it can't be the target itself; it gets a nightly copy of Garage's volume instead (`components/volsync`, see `ks.yaml`).
- **Garage:** a single node (`--single-node`), metadata in sqlite, data and metadata on the `garage` PVC (20Gi, `ceph-block`). On every start `--default-bucket` makes sure bucket `cnpg` and the access key exist (from cluster-secrets: `SECRET_GARAGE_ACCESS_KEY`, `SECRET_GARAGE_SECRET_KEY`; RPC secret `SECRET_GARAGE_RPC_SECRET`).
- **Barman Cloud plugin:** `database/barman-cloud`, next to the CNPG operator. Each database's backups are in `cnpg/<cluster name>/`.
- **Retention:** 14 days of base backups and WAL (`retentionPolicy` in `components/cnpg-backup/objectstore.yaml`). Within those days a database can be restored to any moment.
- **Alerts:** `CNPGWALArchivingFailing` (WAL segments waiting to be archived for 30 minutes) and `CNPGWALArchivingErrors` (`barman-cloud/app/prometheusrule.yaml`), sent to ntfy by Alertmanager.

## Buckets and keys

The [garage-operator](https://github.com/rajsinghtech/garage-operator) (`database/garage-operator`) makes them from manifests. It reaches Garage through the admin API, with the token in `app/admin.sops.yaml`; Garage itself still runs from `app/`.

- **`buckets/`:** the connection to Garage, which namespaces may use which bucket, and the buckets.
    - `cnpg`: the database backups. Garage made it and its key itself (`--default-bucket`). The key stays outside the operator, so that nothing can delete the key of the backups.
    - `tofu-state`: the state of OpenTofu.
- **`keys/`:** one folder for each key, each with its own Kustomization in `ks.yaml`. The operator puts the key in a Secret in the namespace of the app: `atlantis` becomes `ci/atlantis-garage`.
- **Deleting:** removing a manifest from Git deletes nothing (`prune: disabled`). Deleting a `GarageBucket` with kubectl keeps the bucket (`deletionPolicy: Retain`), but deleting a `GarageKey` deletes the key for good.
- **New app in another namespace:** add the namespace to `watchNamespaces` of the operator and to the grant in `buckets/garage.yaml`.

**`bucketId`:** the operator only takes over a bucket that already exists when its manifest has the ID. A new, empty Garage gives `cnpg` another ID. Remove the old one then, and `kubectl -n database describe garagebucket cnpg` shows the new one.

## Back up a database

In the database's Flux Kustomization (the one with the `Cluster`):

```yaml
spec:
    components:
        - ../../../../components/cnpg-backup
    dependsOn:
        - name: barman-cloud
          namespace: database
        - name: garage
          namespace: database
    postBuild:
        substitute:
            CNPG_CLUSTER: <cluster name>
```

The component adds the plugin to the Cluster, which restarts the database pod once (a short outage with one instance).

## Status

```sh
kubectl get backups -A                           # base backups (phase completed)
kubectl -n <ns> get objectstore,scheduledbackup
kubectl -n <ns> get cluster <name> -o jsonpath='{.status.conditions}'   # ContinuousArchiving
kubectl -n <ns> logs <name>-1 -c plugin-barman-cloud
```

## Restore

Not tested yet. All of it goes through git. CNPG restores into a **new** Cluster (it can't restore over a running one):

1. Stop the app, e.g. `replicas: 0` in its HelmRelease.
2. In the app's `db/`, replace the Cluster's `bootstrap.initdb` with a recovery from the ObjectStore and give the Cluster a new name. Then point the app at the new name, or delete the old Cluster first and keep the name:

    ```yaml
    spec:
        bootstrap:
            recovery:
                source: origin
                # Optional, any moment within retention:
                # recoveryTarget:
                #   targetTime: "2027-01-31 23:00:00+00"
        externalClusters:
            - name: origin
              plugin:
                  name: barman-cloud.cloudnative-pg.io
                  parameters:
                      barmanObjectName: <old cluster name> # the ObjectStore
                      serverName: <old cluster name> # folder in cnpg/
    ```

    The new Cluster must not archive into the old cluster's folder: keep `CNPG_CLUSTER` at the new name (the component then writes to `cnpg/<new name>/`).

3. When the Cluster is healthy, start the app again.

**After losing the cluster:** first restore Garage's volume from the NAS (VolSync `ReplicationDestination` for `garage`, see the [VolSync README](../../volsync-system/volsync/README.md)), then restore the databases as above. They come back as of the last copy to the NAS (03:00 UTC).
