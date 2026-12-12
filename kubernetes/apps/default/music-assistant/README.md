# Music Assistant

- **URL:** `https://music.<domain>`, LAN only (envoy-internal). In the cluster: `http://music-assistant.default.svc.cluster.local:8095`.
- **IoT network:** a second interface on VLAN 20 at `10.42.20.211/24` (macvlan via Multus `kube-system/iot`, like Home Assistant). Sonos, AirPlay and Chromecast players are discovered there, and they fetch the audio from `10.42.20.211:8097`.
- **Published stream IP:** an init container (`app/resources/bootstrap.py`) writes `10.42.20.211` into `settings.json` on every start. On auto, Music Assistant would advertise the pod address, which the speakers can't reach. Don't change it in the UI; change `PUBLISH_IP` in `app/helmrelease.yaml`.
- **Storage:** `/data` (settings, library database, cache) on a 10Gi `ceph-block` volume.

## First start

1. Within 15 minutes of the pod starting, open `https://music.<domain>/setup` and create the admin user. That is Music Assistant's own login. If the page has closed, restart the pod: `kubectl -n default rollout restart deploy/music-assistant`.
2. Add the player providers (Sonos, AirPlay, Google Cast) and music providers (streaming services) under Settings.
3. **Home Assistant:** add the Music Assistant integration in HA with URL `http://music-assistant.default.svc.cluster.local:8095` and sign in when it asks. To play on HA media players, add the Home Assistant player provider in Music Assistant.

Music library files on the NAS come later (NFS), together with Jellyfin.
