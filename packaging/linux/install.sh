#!/bin/sh
# Install YABackup @VERSION@ for the current user (no root needed).
#   app      ~/.local/opt/yabackup
#   command  ~/.local/bin/yabackup
#   menu     ~/.local/share/applications/yabackup.desktop
#   icons    ~/.local/share/icons/hicolor/*/apps/yabackup.{png,svg}
set -eu

here=$(cd "$(dirname "$0")" && pwd)
data_home=${XDG_DATA_HOME:-$HOME/.local/share}
opt="$HOME/.local/opt/yabackup"
bin="$HOME/.local/bin"

if [ ! -x "$here/YABackup/YABackup" ]; then
    echo "error: $here/YABackup/YABackup not found; run this from the unpacked zip." >&2
    exit 1
fi

echo "Installing YABackup @VERSION@ to $opt"
rm -rf "$opt.new"
mkdir -p "$HOME/.local/opt"
cp -a "$here/YABackup" "$opt.new"
cp "$here/uninstall.sh" "$opt.new/uninstall.sh"
rm -rf "$opt"
mv "$opt.new" "$opt"

mkdir -p "$bin"
ln -sfn "$opt/YABackup" "$bin/yabackup"

for size in 16 24 32 48 64 128 256 512; do
    dir="$data_home/icons/hicolor/${size}x${size}/apps"
    mkdir -p "$dir"
    cp "$opt/share/yabackup-$size.png" "$dir/yabackup.png"
done
mkdir -p "$data_home/icons/hicolor/scalable/apps"
cp "$opt/share/yabackup.svg" "$data_home/icons/hicolor/scalable/apps/yabackup.svg"

mkdir -p "$data_home/applications"
sed -e "s|^Exec=.*|Exec=\"$opt/YABackup\"|" -e "s|^Icon=.*|Icon=yabackup|" \
    "$opt/share/yabackup.desktop" > "$data_home/applications/yabackup.desktop"

command -v update-desktop-database >/dev/null 2>&1 &&
    update-desktop-database -q "$data_home/applications" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 &&
    gtk-update-icon-cache -q -t "$data_home/icons/hicolor" || true

echo "Done. Start YABackup from your application menu, or run: $bin/yabackup"
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "Note: $bin is not on your PATH; add it to use the 'yabackup' command." ;;
esac
