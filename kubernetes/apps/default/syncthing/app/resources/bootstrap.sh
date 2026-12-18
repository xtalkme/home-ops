#!/bin/sh
# Syncthing settings that must survive a rebuild, applied before every start.
# Home only: no syncthing.net (global discovery, relays, usage reports, crash
# reports, upgrades), devices connect to the LAN address.
set -eu
home=/var/syncthing/config
cfg="$home/config.xml"

# Keys and config on the first start; the GUI login (from the secret) every time
printf '%s' "$GUI_PASSWORD" | syncthing generate --home="$home" --no-port-probing --gui-user="$GUI_USER" --gui-password=-

# set_option NAME VALUE: one element under <options>
set_option() {
  if grep -q "<$1>" "$cfg"; then
    sed -i "s|<$1>[^<]*</$1>|<$1>$2</$1>|" "$cfg"
  else
    sed -i "s|</options>|    <$1>$2</$1>\n    </options>|" "$cfg"
  fi
}
set_option globalAnnounceEnabled false
set_option localAnnounceEnabled false
set_option relaysEnabled false
set_option natEnabled false
set_option urAccepted -1
set_option crashReportingEnabled false
set_option autoUpgradeIntervalH 0
set_option startBrowser false
# Fixed ports instead of "default" (which also means relays)
sed -i '/<listenAddress>/d' "$cfg"
sed -i "s|</options>|    <listenAddress>tcp://0.0.0.0:22000</listenAddress>\n        <listenAddress>quic://0.0.0.0:22000</listenAddress>\n    </options>|" "$cfg"
# New folders (added in the GUI or auto-accepted) go on the volume; the
# default is empty, which means / (read-only)
sed -i 's|<folder id="" label="" path="[^"]*"|<folder id="" label="" path="/var/syncthing"|' "$cfg"
echo "Syncthing config ready"
