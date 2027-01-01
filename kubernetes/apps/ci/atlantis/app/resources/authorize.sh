#!/bin/sh
# Atlantis runs this before every command and continues only when the last line is
# "pass". The repository is public, so anyone can comment "atlantis plan", and a
# plan already runs code from the pull request next to the Proxmox token
if [ "$USER_NAME" = "xtalkme" ]; then
  echo pass
else
  echo "Only xtalkme may run Atlantis"
fi
