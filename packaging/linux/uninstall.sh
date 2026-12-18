#!/bin/sh
# Remove YABackup for the current user. Your settings, backup history,
# saved passwords (keyring) and the backups themselves are NOT touched.
set -eu

data_home=${XDG_DATA_HOME:-$HOME/.local/share}
config_home=${XDG_CONFIG_HOME:-$HOME/.config}
opt="$HOME/.local/opt/yabackup"

# Stop and remove YABackup's systemd user timers, so nothing calls the
# removed program. The jobs themselves stay in the config.
if command -v systemctl >/dev/null 2>&1; then
    for unit in "$config_home"/systemd/user/yabackup-*.timer; do
        [ -e "$unit" ] || continue
        systemctl --user disable --now "$(basename "$unit")" 2>/dev/null || true
    done
fi
rm -f "$config_home"/systemd/user/yabackup-*.service "$config_home"/systemd/user/yabackup-*.timer
command -v systemctl >/dev/null 2>&1 && systemctl --user daemon-reload 2>/dev/null || true
rm -f "$config_home/autostart/yabackup.desktop"

if [ -L "$HOME/.local/bin/yabackup" ]; then
    rm -f "$HOME/.local/bin/yabackup"
fi
rm -f "$data_home/applications/yabackup.desktop"
for dir in "$data_home"/icons/hicolor/*/apps; do
    rm -f "$dir/yabackup.png" "$dir/yabackup.svg"
done
rm -rf "$opt"

command -v update-desktop-database >/dev/null 2>&1 &&
    update-desktop-database -q "$data_home/applications" || true

echo "YABackup is removed."
echo "Kept: your settings ($config_home/yabackup), history ($data_home/yabackup),"
echo "the passwords in your keyring and your backups. Delete them yourself if you want."
