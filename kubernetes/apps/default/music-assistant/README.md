# Music Assistant

- **URL:** `https://music.<domain>`, LAN only (envoy-internal).
- **IoT network:** a second interface on VLAN 20 at `10.42.20.211/24` (macvlan via Multus `kube-system/iot`, like Home Assistant). Sonos, AirPlay and Chromecast players are discovered there, and they fetch the audio from `10.42.20.211:8097`.
- **Advertised addresses:** an init container (`app/resources/bootstrap.py`) writes three settings into `settings.json` on every start. On auto, Music Assistant would advertise the pod address, which changes at every restart and which the speakers can't reach. Don't change them in the UI; change the env in `app/helmrelease.yaml`.
    - `PUBLISH_IP` (`10.42.20.211`): where speakers fetch the audio.
    - `BASE_URL` (`http://10.42.20.211:8095`): the URL announced over mDNS. Home Assistant's integration takes its URL from that announcement, and updates it at every discovery, so a URL typed in by hand doesn't stick. Players and browsers use it too, for artwork and for provider sign-in callbacks. That rules out the cluster service name: it doesn't resolve outside the cluster.
    - `BIND_IP` (`10.42.20.211`): the webserver listens on the IoT address only. Bound to all interfaces, Music Assistant also announces the pod address as `mass.local` over mDNS, and the UniFi mDNS proxy carries that to every VLAN.
- **Relay:** with the webserver off the pod address, a sidecar (`app/resources/forward.py`) accepts on the pod address `:8095` and passes each connection to `10.42.20.211:8095`. The Service, the Envoy route and in-cluster clients go through it. The app's probes call `http://10.42.20.211:8095/info` directly, so a dead webserver still fails them.
- **Storage:** `/data` (settings, library database, cache) on a 10Gi `ceph-block` volume.

## First start

1. Within 15 minutes of the pod starting, open `https://music.<domain>/setup` and create the admin user. That is Music Assistant's own login. If the page has closed, restart the pod: `kubectl -n default rollout restart deploy/music-assistant`.
2. Add the player providers (Sonos, AirPlay, Google Cast) and music providers (streaming services) under Settings.
3. **Home Assistant:** add the discovered Music Assistant integration in HA (URL `http://10.42.20.211:8095`) and sign in when it asks. To play on HA media players, add the Home Assistant player provider in Music Assistant.

Music library files on the NAS come later (NFS), together with Jellyfin.
