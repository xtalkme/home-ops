#!/bin/bash
# Keeps Claude Code reachable from the Claude app (Remote Control). Its state is
# in $HOME, on the volume
set -uo pipefail

repo=$HOME/home-ops
mkdir -p "$CLAUDE_CONFIG_DIR"
pid=
fetcher=
trap 'kill -TERM $pid $fetcher 2>/dev/null; wait; exit 0' TERM INT

# In the background, so a stop signal is handled at once
run() {
    "$@" <&0 &
    pid=$!
    wait "$pid"
}

until [ -s /github/token ]; do run sleep 2; done

# Claude Code and gh (/etc/mise/config.toml)
cd / || exit 1
until run mise install; do run sleep 60; done

until [ -d "$repo/.git" ]; do
    run git clone --quiet https://github.com/xtalkme/home-ops.git "$repo" || run sleep 60
done
cd "$repo" || exit 1
# New sessions start from origin/main, which Claude Code itself fetches only once a day
while sleep 300; do timeout 60 git fetch --quiet origin main; done &
fetcher=$!
# The repository's own tools, and its commit hooks
run mise install

while true; do
    if [ -e "$CLAUDE_CONFIG_DIR/ready" ]; then
        # The first session works in the clone itself. Fails harmlessly with local changes
        run timeout 60 git pull --quiet --ff-only
        # Brings back the sessions of the last four hours
        run claude remote-control --name home-ops --spawn worktree --permission-mode auto
        echo "Remote Control stopped, starting again in 30 seconds"
    else
        echo "Not signed in yet: kubectl -n ai exec -it deploy/claude -c app -- claude-setup"
    fi
    run sleep 30
done
