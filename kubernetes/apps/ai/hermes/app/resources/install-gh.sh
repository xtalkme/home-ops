#!/bin/sh
# Installs the GitHub CLI on the data volume; there is no official image. A
# failed download is no reason to keep Hermes down, so it never fails
version=2.108.0
sha256=09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e
# Off the PATH: the gh there adds the token
bin=/opt/data/.local/share/gh
name=gh_"$version"_linux_amd64

"$bin/gh" --version 2>/dev/null | grep -qF "gh version $version " && exit 0
mkdir -p "$bin" && cd /tmp || exit 0
curl -fsSL --max-time 120 -o gh.tar.gz "https://github.com/cli/cli/releases/download/v$version/$name.tar.gz" &&
  echo "$sha256  gh.tar.gz" | sha256sum -c - &&
  tar -xzf gh.tar.gz "$name/bin/gh" &&
  mv "$name/bin/gh" "$bin/gh" &&
  echo "Installed gh $version" && exit 0
echo "gh $version was not installed"
exit 0
