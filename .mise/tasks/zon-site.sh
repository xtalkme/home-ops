#!/usr/bin/env bash
#MISE description="Encrypt the files for the zon site into its Secret"
#USAGE arg "<dir>" help="Folder with the site files; each file is served under its own name"
set -euo pipefail

# The repo is public and the site is only meant for people with the link, so
# the pages are never committed in plaintext: they go into the SOPS-encrypted
# Secret zon-site, which the pod mounts as its web root. Plaintext never
# touches disk here. Commit the result and open a PR as usual.
dir="${usage_dir:?}"
out="$(git rev-parse --show-toplevel)/kubernetes/apps/default/zon/app/site.sops.yaml"

args=()
total=0
for f in "${dir}"/*; do
    [[ -f "${f}" ]] || continue
    args+=("--from-file=${f}")
    total=$((total + $(wc -c < "${f}")))
done
if ((${#args[@]} == 0)); then
    mise run //:log error "No files in folder" dir "${dir}"
    exit 1
fi
# A Secret holds at most 1 MiB, and base64 makes the files a third bigger
if ((total > 700 * 1024)); then
    mise run //:log error "Files too big for one Secret (max ~700 KiB)" bytes "${total}"
    exit 1
fi

kubectl create secret generic zon-site "${args[@]}" --dry-run=client --output=yaml |
    yq '.metadata.annotations."kustomize.toolkit.fluxcd.io/substitute" = "disabled" | del(.metadata.creationTimestamp)' |
    sops --encrypt --filename-override "${out}" --input-type yaml --output-type yaml /dev/stdin > "${out}.tmp"
mv "${out}.tmp" "${out}"
mise run //:log info "Site encrypted" files "${#args[@]}" file "${out}"
