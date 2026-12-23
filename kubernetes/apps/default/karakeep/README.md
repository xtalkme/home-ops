# Karakeep

[Karakeep](https://karakeep.app) saves links, notes and images. It crawls each page, then tags and summarizes it with the local AI.

- **URL:** `https://karakeep.<domain>`, LAN only (envoy-internal). Away from home, neither the site nor the share button of the app works.
- **Login:** Authentik (OIDC), only for members of the group `karakeep-users` (`stefan`, `stefan.home`). The password login is off, and the login page sends you straight to Authentik.
    - On the first login Karakeep creates the account. **The first account becomes the admin.**
    - Signups stay on in Karakeep, because an OIDC login can only create its account that way. Authentik's policy binding decides who gets in.

## Parts

All three run from `app/helmrelease.yaml` (app-template):

- **`karakeep`:**
    - the web app and the workers (crawling, AI, OCR), one pod;
    - data in `karakeep-data` (5Gi, `ceph-block`): the SQLite database (WAL mode) and the stored pages, screenshots and images;
    - it runs as uid 1000; the image's s6-overlay starts the migrations, the web app and the workers.
- **`chrome`:** Karakeep's own headless Chrome image, which the workers use to crawl pages.
- **`meilisearch`:** the search index, in `karakeep-meilisearch` (2Gi). It isn't backed up: after a loss, rebuild it under _Admin → Background jobs → Reindex_.

## Local AI

- **Route:** Karakeep calls the agentgateway (`ai/agentgateway`) with its own client key (`OPENAI_API_KEY` in `karakeep-secret`, `KARAKEEP_API_KEY` in `agentgateway-secret`: keep the two equal).
- **Allowed model:** `muse-glimmer-30b`, on llama.cpp on the GPU node (`ai/llama-cpp`). The old name `gemma-4-12b` reaches the same model. The model also reads images, so it tags image bookmarks too.
- **Settings:**
    - tags are in Dutch (`INFERENCE_LANG`) and every bookmark gets a summary;
    - at most 8k tokens of a page go to the model;
    - a job may take up to 5 minutes, because Hermes uses the same GPU.
- **Usage:** in the agentgateway metrics under `client="karakeep"`.
- **No AI result:** look for a time-out or 401 in the workers' log (`kubectl -n default logs deploy/karakeep`), then check whether Ollama is reachable. Failed jobs can be retried under _Admin → Background jobs_.

## Network

`app/networkpolicy.yaml`:

- **`karakeep` and `chrome`:** both reach only the internet over HTTP(S), not the LAN or other pods. Karakeep fetches any URL that is saved, so this also blocks links to internal addresses.
    - Karakeep may also reach Chrome, Meilisearch, the agentgateway and DNS.
    - It reaches Authentik through its public address.
- **`meilisearch`:** reaches nothing, and only Karakeep can reach it.
- **Ingress:** only envoy-internal reaches Karakeep.

## Backup

- **When and where:** every night at 03:00 UTC, VolSync makes a Kopia backup of `karakeep-data` to the NAS (`components/volsync`, set up in `ks.yaml`).
- **Consistency:** it backs up a Ceph snapshot, taken while Karakeep keeps running. In WAL mode SQLite recovers from such a snapshot as from a crash, so there is no need to stop the app first.
- **Restore and status:** see [VolSync](../../volsync-system/volsync/README.md).

## Obsidian

- **Bookmarks as notes:** a Karakeep plugin in Obsidian writes bookmarks as notes into the vault, with the tags and summary.
- **API key:** create one in Karakeep under _Settings → API keys_, and use `https://karakeep.<domain>` as the server.
