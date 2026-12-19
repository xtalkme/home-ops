"""Bring /config in line with git before Home Assistant starts (init container).

Home Assistant keeps some settings where a ConfigMap can't reach them, so this
script applies them on every start:

0. configuration.yaml: copies the file from git (the ConfigMap at /git-config)
   to /config. It is a plain file there, not a mount, so HA's backup restore
   can replace the whole directory. A different file already there (e.g. the
   one a restored backup brought) is kept as configuration.yaml.previous.
1. hass-oidc-auth: installs the release in AUTH_OIDC_VERSION into
   custom_components/auth_oidc if another version (or none) is there. The zip is
   checked against the sha256 GitHub publishes for the release asset.
2. HTTP server: sets use_x_forwarded_for, TRUSTED_PROXIES and
   LOGIN_ATTEMPTS_THRESHOLD (failed logins before an IP is banned) in the stable
   HTTP config (.storage/http). Since HA 2026.8 these exist only in the UI and
   that file; a fresh install creates it on first start, so they apply from the
   second start on.
3. IP bans: when IP_BANS_RESET differs from the value recorded by the last
   reset, moves ip_bans.yaml aside (ip_bans.yaml.reset-<value>), so Home
   Assistant starts with no bans. Changing the value in git lifts every ban
   once; restarts with the same value leave new bans alone.

It never blocks Home Assistant: on errors it logs and exits 0, so the local
login keeps working.
"""

import hashlib
import io
import json
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

CONFIG = Path(os.environ.get("HASS_CONFIG_DIR", "/config"))
GIT_CONFIG = Path(os.environ.get("GIT_CONFIG_DIR", "/git-config"))
REPO = "christiaangoossens/hass-oidc-auth"
ASSET = "hass-oidc-auth.zip"
HEADERS = {"User-Agent": "home-ops-hass-bootstrap", "Accept": "application/vnd.github+json"}


def log(msg: str) -> None:
    print(f"bootstrap: {msg}", flush=True)


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def sync_configuration() -> None:
    want = (GIT_CONFIG / "configuration.yaml").read_text()
    dest = CONFIG / "configuration.yaml"
    if dest.is_file() and dest.read_text() == want:
        log("configuration.yaml matches git")
        return
    if dest.is_file():
        shutil.copyfile(dest, CONFIG / "configuration.yaml.previous")
        log("kept the replaced configuration.yaml as configuration.yaml.previous")
    tmp = dest.with_name("configuration.yaml.bootstrap.tmp")
    tmp.write_text(want)
    os.replace(tmp, dest)
    log("configuration.yaml copied from git")


def install_auth_oidc(tag: str) -> None:
    dest = CONFIG / "custom_components" / "auth_oidc"
    want = tag.removeprefix("v")
    manifest = dest / "manifest.json"
    if manifest.exists() and json.loads(manifest.read_text())["version"] == want:
        log(f"auth_oidc {want} already installed")
        return

    release = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/tags/{tag}"))
    asset = next(a for a in release["assets"] if a["name"] == ASSET)
    digest = asset.get("digest") or ""
    if not digest.startswith("sha256:"):
        raise RuntimeError(f"no sha256 digest published for {ASSET} in {tag}")
    data = fetch(asset["browser_download_url"])
    if hashlib.sha256(data).hexdigest() != digest.removeprefix("sha256:"):
        raise RuntimeError(f"{ASSET} {tag} does not match its published sha256")

    tmp = dest.with_name(".auth_oidc.new")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in zf.namelist():
            if name.startswith("/") or ".." in Path(name).parts:
                raise RuntimeError(f"unsafe path in {ASSET}: {name}")
        zf.extractall(tmp)
    got = json.loads((tmp / "manifest.json").read_text())
    if got.get("domain") != "auth_oidc" or got.get("version") != want:
        raise RuntimeError(f"unexpected manifest in {ASSET}: {got.get('domain')} {got.get('version')}")

    shutil.rmtree(dest, ignore_errors=True)
    tmp.rename(dest)
    log(f"installed auth_oidc {want}")


def set_http_config(wanted: dict) -> None:
    path = CONFIG / ".storage" / "http"
    if not path.exists():
        log("no .storage/http yet (first start); HTTP settings apply from the next start")
        return
    doc = json.loads(path.read_text())
    stable = doc["data"]["stable"]
    changes = {k: v for k, v in wanted.items() if stable.get(k) != v}
    if not changes:
        log("HTTP settings already set")
        return
    stable.update(changes)
    tmp = path.with_name("http.bootstrap.tmp")
    tmp.write_text(json.dumps(doc, indent=2))
    os.replace(tmp, path)
    log(f"set HTTP settings {changes}")


def http_config_from_env() -> dict:
    threshold = int(os.environ["LOGIN_ATTEMPTS_THRESHOLD"])
    if threshold < 1:
        raise ValueError("LOGIN_ATTEMPTS_THRESHOLD must be 1 or more")
    return {
        "use_x_forwarded_for": True,
        "trusted_proxies": os.environ["TRUSTED_PROXIES"].split(","),
        # Bans need ip_ban_enabled (HA's default); kept on explicitly
        "ip_ban_enabled": True,
        "login_attempts_threshold": threshold,
    }


def reset_ip_bans(value: str) -> None:
    if not value:
        return
    marker = CONFIG / ".ip_bans_reset"
    if marker.exists() and marker.read_text().strip() == value:
        log(f"IP bans already reset for {value}")
        return
    bans = CONFIG / "ip_bans.yaml"
    if bans.exists():
        bans.replace(CONFIG / f"ip_bans.yaml.reset-{value}")
        log(f"IP bans cleared (old list kept as ip_bans.yaml.reset-{value})")
    else:
        log("no IP bans to clear")
    marker.write_text(value + "\n")


def main() -> int:
    steps = (
        ("configuration.yaml", sync_configuration),
        ("auth_oidc", lambda: install_auth_oidc(os.environ["AUTH_OIDC_VERSION"])),
        ("HTTP settings", lambda: set_http_config(http_config_from_env())),
        ("IP bans reset", lambda: reset_ip_bans(os.environ.get("IP_BANS_RESET", ""))),
    )
    for name, step in steps:
        try:
            step()
        except Exception as exc:  # never block Home Assistant from starting
            log(f"WARNING: {name} not applied: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
