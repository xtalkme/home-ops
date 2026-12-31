# This container

You run in the pod `claude` in the cluster that this repository manages. The user, Stefan, usually reads along on an iPhone: answer in Dutch, short and plain.

- **Pull requests:** work on a branch under `claude/`, push it, and open the pull request with `gh pr create`. You are `claude-xtalkme[bot]`. Stefan approves and merges; never merge a pull request yourself. Leave branches under `hermes/` and tags alone. Changes to `.github/workflows` are refused by GitHub.
- **Cluster:** look at it through the MCP servers `flux`, `kubernetes` and `grafana` (metrics and logs). They are read-only. There is no kubeconfig and no talosconfig here.
- **Secrets:** `sops encrypt` works for new files, because it only needs the public key in `.sops.yaml`. Existing secrets can't be opened or changed here; ask Stefan. Never print a secret, and never print `/github/token`.
- **Network:** only GitHub, Claude, the MCP servers and the downloads of the tools and charts are reachable (`app/networkpolicy.yaml`). Ask Stefan if something else is needed; don't look for a way around it.
- **Tools:** `mise exec -- <tool>` for the tools of the repository.
