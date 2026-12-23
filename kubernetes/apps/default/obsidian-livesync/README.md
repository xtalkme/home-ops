# Obsidian LiveSync

CouchDB as the sync server for [Self-hosted LiveSync](https://github.com/vrtmrz/obsidian-livesync), a plugin for the regular Obsidian apps (desktop, iOS, Android). The vault syncs through the cluster, end-to-end encrypted: CouchDB only holds encrypted chunks.

- **URL:** `https://obsidian.<domain>`, LAN only (envoy-internal). Away from home Obsidian keeps working offline and syncs once you're back.
- **Login:** CouchDB's own basic auth with the user `livesync`, whose password is in `obsidian-livesync-secret` (`sops -d kubernetes/apps/default/obsidian-livesync/app/secret.sops.yaml`). LiveSync can't use Authentik (OIDC).
    - The user is CouchDB's admin, because LiveSync creates the database itself.
- **Config:** `app/resources/livesync.ini`, mounted in `default.d`:
    - single node, login required;
    - large requests and documents allowed;
    - CORS for the Obsidian apps.

    Changes made in CouchDB's UI (Fauxton) or by LiveSync's _Fix_ buttons last only until the next restart; make them in this file instead.

- **Runs as:** CouchDB's own uid 5984, with a read-only root filesystem. The entrypoint writes the admin from the Secret to `local.d/docker.ini` (an emptyDir) at every start.
- **Network:** only envoy-internal reaches CouchDB, and CouchDB reaches nothing (`app/networkpolicy.yaml`).

## Backup

- **When and where:** every night at 03:00 UTC, VolSync makes a Kopia backup of the PVC `obsidian-livesync` to the NAS (`components/volsync`, set up in `ks.yaml`, as uid 5984). Restore and status: see [VolSync](../../volsync-system/volsync/README.md).
- **Two keys needed:** the vault in CouchDB is encrypted with your LiveSync passphrase. Without that passphrase, the backup is of no use. Keep it in your password manager.
- **Extra copies:** every device also has the complete vault locally.

## Setting up Obsidian

On the first device:

1. Install the community plugin **Self-hosted LiveSync**.
2. In its setup wizard, choose manual setup and fill in:
    - **URI:** `https://obsidian.<domain>`
    - **Username / password:** `livesync` and the password from the Secret
    - **Database name:** `obsidian` (lowercase)
    - **End-to-end encryption:** on, with your own passphrase
    - **Path obfuscation:** on
3. Choose _LiveSync_ as sync mode.
4. Copy the **Setup URI** from the plugin.

On every other device:

1. Install the plugin.
2. Choose _Use the copied setup URI_.
3. Enter the passphrase of the setup URI.

## Local AI in Obsidian (Copilot)

The community plugin **Copilot** talks to the agentgateway on `https://ai.<domain>/v1` (LAN only), with the client key `obsidian`.

- **Key:** `OBSIDIAN_API_KEY` in `ai/agentgateway/app/secret.sops.yaml`.
- **Chat model:** _Settings → Model → Add custom model_:
    - name `muse-glimmer-30b` (the old name `gemma-4-12b` reaches the same model);
    - provider _OpenAI Format_;
    - base URL `https://ai.<domain>/v1`;
    - the key;
    - _Enable CORS_ on.
- **Embedding model:** _Settings → QA → Add custom embedding model_:
    - name `embed`;
    - provider _OpenAI Format_;
    - the same base URL and key.

    Then index the vault for _Vault QA_.

- **Key in the vault:** plugin settings are stored in the vault, so the key also syncs to your other devices, end-to-end encrypted. If the key leaks, replace it in the agentgateway Secret and in Copilot.

## Karakeep bookmarks as notes

1. Install a Karakeep sync plugin: search for _Karakeep_ under _Community plugins_.
2. Configure it with:
    - server `https://karakeep.<domain>`;
    - an API key from Karakeep (_Settings → API keys_);
    - a folder in the vault, for example `Karakeep/`.

The notes, with Karakeep's AI tags and summary, sync to every device through LiveSync.
