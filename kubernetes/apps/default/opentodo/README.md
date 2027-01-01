# OpenTodo

[OpenTodo](https://github.com/OpenTodoApp/OpenTodo) keeps to-do lists.

- **URL:** `https://todo.<domain>`, LAN only (envoy-internal).
- **Login:** a local owner account, and Authentik (OIDC) for members of the group `opentodo-users` (`stefan`, `stefan.home` and Ylona). An Authentik login doesn't create an account.
- **Data:** SQLite database and attachments in the volume `opentodo` (5Gi, `ceph-block`), every night to the NAS (`components/volsync`).
- **Secret:** `OPENTODO_OIDC_CLIENT_SECRET` in `opentodo-secret` must be equal to `OPENTODO_CLIENT_SECRET` in `authentik-apps-secret`.

## First start

1. Find the one-time setup code in the log: `kubectl -n default logs deploy/opentodo`.
2. Open the URL and make the owner account with it.
3. Link Authentik under _Settings → Account → Security → Linked accounts_.

## Adding someone

1. Add the person to `opentodo-users` (`security/authentik/app/blueprints.yaml`).
2. As owner, make an invitation under _Settings → People → Users and invitations_ and send the link.
3. The person makes an account with it, and links Authentik under _Settings → Account → Security → Linked accounts_.

## MCP

Hermes has its own agent account in OpenTodo, owned by Stefan. It reaches the MCP server (`/mcp`) through the agentgateway, which chooses the tools (route `mcp-opentodo` in `ai/agentgateway/app/helmrelease.yaml`) and knows the token.

- **Sees:** only the projects that Stefan adds it to. Not the Inbox, and nothing of anyone else unless that project is added.
- **Can do:** read, add, change, move and complete tasks there, under its own name. It cannot delete tasks.
- **Reminders:** not possible. They belong to the account that sets them, so they would go to Hermes.

To connect it:

1. Under _Settings → AI → AI apps_, turn on _AI may change tasks_ and _Let AI apps and agents change my tasks_.
2. Under _Settings → AI → Agent accounts_, choose _New agent_. Name it `Hermes` and choose its projects. Leave _All your projects in_ off, otherwise it also sees new projects. Copy the token, which is shown once.
3. Replace the value of `OPENTODO_MCP_TOKEN`:

    ```sh
    mise exec -- sops kubernetes/apps/ai/agentgateway/app/opentodo.sops.yaml
    ```

To stop it at once, disable the agent account.
