#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
npm install --prefix "$tmp" --ignore-scripts --no-audit --no-fund livekit-client@2.26.3
src="$tmp/node_modules/livekit-client"
file="$src/dist/livekit-client.umd.js"
echo "d82d9d2075fd0b0dfb28d3f00f2e6149932f2f04289f00c29f0bbb18cc246eac  $file" | sha256sum -c -
# The bundle's last line names its source map. Django's style step (collectstatic with ManifestStaticFilesStorage, as on
# diginorth.net) follows that name and stops if the file is missing, so the map is copied too, also checked.
echo "e826d71db527395b8d316864f3d62bb98a9d83f4e8edf46e6e1ed8cd22db46e4  $file.map" | sha256sum -c -
dest=../config/static/live/vendor
mkdir -p "$dest"
cp "$file" "$file.map" "$src/LICENSE" "$dest/"
