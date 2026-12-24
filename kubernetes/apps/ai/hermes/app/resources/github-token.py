"""Keeps a short-lived GitHub token for Hermes in /github/token.

Runs next to Hermes and is the only container with the GitHub App's private
key. A token lasts one hour, only opens one repository, and is replaced every
45 minutes.
"""

import json
import os
import time
import urllib.request

import jwt

API = "https://api.github.com"
OWNER, REPO = os.environ["GITHUB_REPOSITORY"].split("/")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/github/token")


def call(method: str, path: str, bearer: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {bearer}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)


def new_token() -> dict:
    now = int(time.time())
    claims = {"iss": os.environ["GITHUB_APP_CLIENT_ID"], "iat": now - 60, "exp": now + 540}
    app = jwt.encode(claims, os.environ["GITHUB_APP_PRIVATE_KEY"], algorithm="RS256")
    installation = call("GET", f"/repos/{OWNER}/{REPO}/installation", app)["id"]
    return call("POST", f"/app/installations/{installation}/access_tokens", app, {"repositories": [REPO]})


def main() -> None:
    while True:
        try:
            token = new_token()
            tmp = TOKEN_FILE + ".new"
            with open(tmp, "w") as f:
                f.write(token["token"])
            os.replace(tmp, TOKEN_FILE)
            print(f"New token, valid until {token['expires_at']}", flush=True)
            time.sleep(45 * 60)
        except Exception as e:  # noqa: BLE001
            print(f"No new token, trying again in a minute: {e}", flush=True)
            time.sleep(60)


if __name__ == "__main__":
    main()
