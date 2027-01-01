# Atlantis

[Atlantis](https://www.runatlantis.io) runs OpenTofu (`terraform/`) from pull requests.

1. Open a pull request that changes `terraform/`.
2. Comment `atlantis plan`. The plan appears as a comment.
3. Approve the pull request and comment `atlantis apply`.
4. Merge.

- **Web interface:** `https://atlantis.<domain>`, LAN only. User `stefan`, password `ATLANTIS_WEB_PASSWORD` in `atlantis-secret`.
- **Webhook:** `https://atlantis-webhook.<domain>/events`, the only path that is open to the internet.
- **Without the cluster:** Atlantis and the state are both in the cluster. To repair the cluster itself, restore Garage's volume from the NAS first.

## Security

The repository is public, and Atlantis advises against that. A plan can already run code from the pull request, next to the Proxmox token. Therefore:

- only `xtalkme` may give commands (`resources/authorize.sh`);
- nothing is planned automatically, and pull requests from forks are refused. **Read the changes in `terraform/` before you comment `atlantis plan`**, also in pull requests from bots;
- a pull request cannot change these settings (`resources/repos.yaml`);
- the network policy only allows GitHub, the provider registry, Garage and Proxmox;
- the pod cannot use the Kubernetes API.

**Everyone can read the plans.** OpenTofu hides values marked as sensitive, but not addresses and names.

`apply` needs an approval, and GitHub does not let you approve your own pull request. For one you opened yourself, run `mise run apply` in `terraform/`.

## First installation

Do all of this on one branch. Atlantis is off until then: also remove `replicas: 0` from `app/helmrelease.yaml` there.

1. **State.** The [garage-operator](../../database/garage/README.md) has already made the bucket `tofu-state` and the key. Show the key:

    ```sh
    kubectl -n ci get secret atlantis-garage -o json | jq '.data | map_values(@base64d)'
    ```

    Add both to `terraform/secrets.sops.yaml` as `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` (`mise exec -- sops terraform/secrets.sops.yaml`). Then move the state:

    ```sh
    kubectl -n database port-forward svc/garage 3900 & # keep this running
    cd terraform
    cp terraform.tfstate ~/terraform.tfstate.backup # first: migrate empties the file
    mise run migrate # answer yes
    mise run plan # must not want to create, replace or destroy a VM
    git rm terraform.tfstate # only when the plan above is right
    ```

    Keep the backup until Atlantis works. Commit both changes. Atlantis refuses to work while `terraform.tfstate` is still in the repository.

2. **Proxmox token.** Use the one from `terraform/secrets.sops.yaml`.

3. **GitHub App.** Create one under [Developer settings](https://github.com/settings/apps/new):
    - webhook URL `https://atlantis-webhook.<domain>/events`, with `ATLANTIS_GH_WEBHOOK_SECRET` from `atlantis-secret` as its secret;
    - repository permissions: Actions (read), Administration (read), Checks (write), Commit statuses (write), Contents (read), Issues (write), Pull requests (write);
    - events: Issue comment, Pull request, Pull request review, Push;
    - only on this account. Generate a private key and install the app on `home-ops` only.

4. **Secret.** Remove the two `AWS_*` lines (that key comes from `atlantis-garage`) and replace every other `FILL_IN`:

    ```sh
    mise exec -- sops kubernetes/apps/ci/atlantis/app/secret.sops.yaml
    ```

    `ATLANTIS_GH_APP_KEY` is the whole private key file. `TF_VAR_state_passphrase` is the one from `terraform/secrets.sops.yaml`.

After the merge, test it with a comment `atlantis plan` in a pull request that changes `terraform/`.
