#!/bin/sh
# Remove YABackup and its scheduled backups (LaunchAgents). Your settings,
# backup history, Keychain passwords and the backups themselves are NOT touched.
set -eu

uid=$(id -u)
for plist in "$HOME"/Library/LaunchAgents/com.yabackup.*.plist; do
    [ -e "$plist" ] || continue
    echo "Removing scheduled job $(basename "$plist")"
    launchctl bootout "gui/$uid" "$plist" 2>/dev/null || true
    rm -f "$plist"
done

osascript -e 'if application id "com.yabackup.app" is running then tell application id "com.yabackup.app" to quit' >/dev/null 2>&1 || true

for app in "$HOME/Applications/YABackup.app" "/Applications/YABackup.app"; do
    if [ -d "$app" ]; then
        echo "Removing $app"
        rm -rf "$app" || echo "Could not remove $app; drag it to the Bin yourself."
    fi
done

echo "YABackup is removed."
echo "Kept: your settings, backup history, the passwords in your Keychain and your"
echo "backups. Delete them yourself if you want."
