#!/bin/sh
# Copies the public repository to /repo/home-ops and refreshes it every 5 minutes
export HOME=/tmp
url=https://github.com/xtalkme/home-ops.git
while :; do
  if [ -d /repo/home-ops/.git ]; then
    git -C /repo/home-ops fetch -q --depth 1 origin main &&
      git -C /repo/home-ops reset -q --hard FETCH_HEAD
  else
    rm -rf /repo/new && git clone -q --depth 1 "$url" /repo/new && mv /repo/new /repo/home-ops
  fi
  sleep 300
done
