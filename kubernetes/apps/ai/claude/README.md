# Claude Code

Claude Code in the cluster, used from the Claude app (iPhone) or claude.ai/code through [Remote Control](https://code.claude.com/docs/en/remote-control). It works on this repository only.

## Sign in once

Needs a computer with `kubectl` and a browser:

```sh
kubectl -n ai exec -it deploy/claude -c app -- claude-setup
```

Open the link it shows, sign in, and paste the code back. Then answer `y` to the questions, press Ctrl+C when Remote Control shows its link, and confirm. After that **home-ops** is in the Claude app, also after a restart. A login token from `claude setup-token` does not work for Remote Control.

## Rights

| It can                                                                | It can't                                                    |
| --------------------------------------------------------------------- | ----------------------------------------------------------- |
| Push branches under `claude/` and open pull requests, as a GitHub App | Merge without an approval by Stefan (ruleset of `main`)     |
| Read Flux, Kubernetes, metrics and logs through the MCP servers       | Change the cluster, or read Secrets: no kubeconfig or Talos |
| Encrypt new secrets                                                   | Open or change existing ones: no `age.key`                  |
| Reach the addresses in `app/networkpolicy.yaml`                       | Reach the home network or the rest of the internet          |

- **GitHub:** the App `claude-xtalkme`. Its private key is only in the container `github-token`, which hands out a token of one hour for this repository alone. Which branches it may push to is up to the rulesets on GitHub, not to the token: `prevent bypass` refuses everything outside `claude/` and `hermes/`, and `main` needs a pull request with an approval by Stefan.
- **MCP servers:** through the agentgateway with its own key, from `claude.sops.yaml` in `ai/agentgateway`. All three only read, and none can read Secrets: their service accounts have no such rights.
- **Fixed settings:** `managed-settings.json`, `managed-mcp.json` and `CLAUDE.md` in `app/resources` are read-only for Claude.
- **Most sensitive:** the sign-in to Stefan's Claude account, on the volume `claude`. Claude can read it. To revoke it, sign out of all sessions at claude.ai.

## Maintenance

- **Versions:** `app/resources/mise.toml` pins Claude Code and `gh`; Renovate updates them.
- **Restart:** sessions of the last four hours come back by themselves.
- **No backup:** only work that was not pushed is lost with the volume.
