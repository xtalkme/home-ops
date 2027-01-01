# OpenTodo

[OpenTodo](https://github.com/OpenTodoApp/OpenTodo) keeps to-do lists.

- **URL:** `https://todo.<domain>`, LAN only (envoy-internal).
- **Login:** a local owner account, and Authentik (OIDC) for members of the group `opentodo-users` (`stefan`, `stefan.home` and the household member). An Authentik login doesn't create an account.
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

The MCP server is on at `/mcp` (streamable HTTP), read-only. A client needs a token from the app (`Authorization: Bearer ot_…`). No client uses it yet: the agentgateway (`ai/agentgateway`) needs a route and a token for it, and the network policy here must then let it in.
