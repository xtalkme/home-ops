#!/bin/sh
# Library options that must survive a rebuild. Jellyfin keeps them per library
# in /config/root/default/<library>/options.xml; this runs before every start.
# A new library (e.g. after a rebuild) gets them on the first restart after it
# is created.
set -eu

# set_option FILE KEY VALUE: replace the element, or add it when missing
set_option() {
  if grep -q "<$2>" "$1"; then
    sed -i "s|<$2>[^<]*</$2>|<$2>$3</$2>|" "$1"
  else
    sed -i "s|</LibraryOptions>|  <$2>$3</$2>\n</LibraryOptions>|" "$1"
  fi
}

found=false
for options in /config/root/default/*/options.xml; do
  [ -f "$options" ] || continue
  found=true
  # Trickplay (seek bar previews) off: without hardware decoding it takes
  # minutes per video, and the NAS share is read-only
  set_option "$options" EnableTrickplayImageExtraction false
  set_option "$options" SaveTrickplayWithMedia false
  echo "Trickplay off: $options"
done
$found || echo "No libraries yet"
