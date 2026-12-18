#!/bin/sh
# Install YABackup @VERSION@ to ~/Applications and open it (no admin rights needed).
# Usage: install.command [--no-open]
set -eu

open_app=1
[ "${1:-}" = "--no-open" ] && open_app=0

here=$(cd "$(dirname "$0")" && pwd)
apps="$HOME/Applications"
app="$apps/YABackup.app"

if [ ! -d "$here/YABackup.app" ]; then
    echo "error: $here/YABackup.app not found; run this from the unpacked zip." >&2
    exit 1
fi

# Quit a running copy first, so it is not replaced while it runs.
osascript -e 'if application id "com.yabackup.app" is running then tell application id "com.yabackup.app" to quit' >/dev/null 2>&1 || true

echo "Installing YABackup @VERSION@ to $app"
mkdir -p "$apps"
rm -rf "$app.new"
ditto "$here/YABackup.app" "$app.new"
rm -rf "$app"
mv "$app.new" "$app"

if [ "$open_app" = 1 ]; then
    echo "Opening YABackup. If macOS says it cannot check the app for malicious"
    echo "software, see INSTALL.txt (\"First launch\")."
    open "$app"
fi
