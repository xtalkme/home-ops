#!/usr/bin/env bash
#MISE description="Print the secret link to the zon site"
set -euo pipefail

# Only requests under this secret path reach the site (see
# kubernetes/apps/default/zon). Change SECRET_ZON_PATH in cluster-secrets to
# revoke the link.
secrets="$(git rev-parse --show-toplevel)/kubernetes/components/sops/cluster-secrets.sops.yaml"
domain="$(sops --decrypt --extract '["stringData"]["SECRET_DOMAIN"]' "${secrets}")"
path="$(sops --decrypt --extract '["stringData"]["SECRET_ZON_PATH"]' "${secrets}")"
echo "https://zon.${domain}/${path}/"
