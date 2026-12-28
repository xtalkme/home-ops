# scanservjs

[scanservjs](https://github.com/sbs20/scanservjs) is a web page for the scanner of the Canon PIXMA MG5750. It works from any device with a browser, without drivers or Bonjour: the printer does not announce its scanner reliably over mDNS, so macOS does not find it.

- **URL:** `https://scan.<domain>`, LAN only (envoy-internal).
- **Login:** Authentik, only for members of the group `scanservjs-users` (`stefan`, `stefan.home` and the household member from `HASS_USER_USERNAME`). They all see the same list of scans.
- **Scans:** kept in `scanservjs` (5Gi, `ceph-block`) until someone deletes them in the app. There is no backup: download a scan or send it to Paperless.

## Scanner

- **Address:** `10.42.20.75` on IoT VLAN 20. Give the printer a fixed IP in UniFi. If the address changes, update `app/resources/pixma.conf` and `app/networkpolicy.yaml`.
- **Driver:** SANE's `pixma`, over Canon's own protocol (BJNP, port 8612).
- **Scanner missing in the app:** switch the printer on, then use the refresh button next to the scanner.

## Paperless

Two ways, both with the token `PAPERLESS_TOKEN` (while that is empty, both are hidden):

- **While scanning:** the format _PDF → Paperless_ uploads the PDF as soon as the scan is finished.
- **Afterwards:** the action _Naar Paperless_ on a scan under _Files_.

If an upload fails, the browser shows the error and the scan stays under _Files_. The token has all rights of the Paperless user it belongs to, who also becomes the owner of every upload; Paperless [shares it](../paperless/README.md#rights) with the other users. To set or replace it:

1. In Paperless: user icon → _My Profile_ → _API Auth Token_.
2. Run `sops kubernetes/apps/default/scanservjs/app/paperless.sops.yaml` and fill in `PAPERLESS_TOKEN`.
3. Commit and merge. Reloader restarts the app.
