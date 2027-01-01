#!/bin/sh
# Atlantis runs this before every command and stops when it fails
# (ATLANTIS_FAIL_ON_PRE_WORKFLOW_HOOK_ERROR). The repository is public, so anyone can
# comment "atlantis plan", and a plan already runs code from the pull request next to
# the Proxmox token
if [ "$USER_NAME" != "xtalkme" ]; then
  echo "Only xtalkme may run Atlantis"
  exit 1
fi
