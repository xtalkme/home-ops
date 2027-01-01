#!/bin/bash
# Runs before every start: writes app.ini from the environment, updates the
# database, and adds or updates the Authentik login, which Forgejo keeps in its
# database instead of in app.ini
set -euo pipefail

/usr/local/bin/docker-setup.sh
forgejo migrate

login=(
  --name authentik
  --provider openidConnect
  --key forgejo
  --secret "$OIDC_CLIENT_SECRET"
  --auto-discover-url "$OIDC_DISCOVERY_URL"
  --scopes openid --scopes email --scopes profile
  --group-claim-name groups
  --admin-group forgejo-admins
  # Authentik already asks for a second factor
  --skip-local-2fa
)
sources=$(forgejo admin auth list)
id=$(awk '$2 == "authentik" { print $1 }' <<< "$sources")
if [[ -n "$id" ]]; then
  forgejo admin auth update-oauth --id "$id" "${login[@]}"
else
  forgejo admin auth add-oauth "${login[@]}"
fi
