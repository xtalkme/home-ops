# Forgejo runner

Runs Forgejo Actions jobs for Forgejo on Han (`http://10.42.15.13:3000`).

- **Label `buildkit`:** jobs run in the runner container itself (host mode), with
  `git`, `bash` and `buildctl`. There is no Docker and no Node.js, so JavaScript
  actions such as `actions/checkout` don't work: clone with `git` instead.
- **Building images:** `buildctl` talks to a rootless BuildKit sidecar
  (`BUILDKIT_HOST` is set). That sidecar is the only container without seccomp,
  because rootless BuildKit needs its own user namespace; it runs as uid 1000
  without privileges. The layer cache is an `emptyDir` and is gone after a restart.
- **Registry:** Forgejo's own registry, over HTTP. Talos allows that in
  [`talos/all/51-registries.yaml`](../../../../talos/all/51-registries.yaml).
- **One job at a time** (`capacity: 1`).

## Registration

The runner is global and called `k8s`. It was registered on Han with a shared
secret:

```sh
docker exec -i forgejo forgejo forgejo-cli actions register --secret-stdin - --name k8s < secret
```

`secret.sops.yaml` holds the UUID that command prints and the token, which is
the whole 40-character secret (not only part of it). To replace it, register
again with a new secret and update both keys.
