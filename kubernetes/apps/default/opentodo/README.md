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

Hermes can read, add, change and complete Stefan's tasks, but not delete them. It reaches the MCP server (`/mcp`) through the agentgateway, which chooses the tools (route `mcp-opentodo` in `ai/agentgateway/app/helmrelease.yaml`) and knows the token. Hermes sees everything that Stefan sees, also shared projects.

To make the token:

1. Under _Settings → AI → AI apps_, turn on _AI may change tasks_ and _Let AI apps and agents change my tasks_.
2. On the same page, step _Token_, choose _Can make changes_ and then _Create token_. With _Read only_, Hermes can only look.
3. Replace the value of `OPENTODO_MCP_TOKEN`:

    ```sh
    mise exec -- sops kubernetes/apps/ai/agentgateway/app/opentodo.sops.yaml
    ```

4. Optional, under _Instructions for AI apps_: `My time zone is Europe/Amsterdam.` Without it, "today" counts in UTC.

To stop it at once, turn off one of the two switches or revoke the token.
