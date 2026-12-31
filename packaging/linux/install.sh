#!/bin/sh
# Install YABackup @VERSION@ for the current user (no root needed).
#   app        the folder you choose (default ~/.local/opt/yabackup)
#   command    ~/.local/bin/yabackup
#   menu       ~/.local/share/applications/yabackup.desktop
#   icons      ~/.local/share/icons/hicolor/*/apps/yabackup.{png,svg}
#   autostart  ~/.config/autostart/yabackup.desktop (if you want it)
#
# Usage: ./install.sh [--autostart | --no-autostart] [FOLDER]
# Without a terminal it asks nothing: default folder, autostart left as it is.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
data_home=${XDG_DATA_HOME:-$HOME/.local/share}
config_home=${XDG_CONFIG_HOME:-$HOME/.config}
default_opt="$HOME/.local/opt/yabackup"
bin="$HOME/.local/bin"

usage() {
    echo "Usage: $0 [--autostart | --no-autostart] [FOLDER]"
    echo "Installs YABackup to FOLDER (default $default_opt)."
}

opt=""
autostart=""
for arg in "$@"; do
    case $arg in
        --autostart) autostart=yes ;;
        --no-autostart) autostart=no ;;
        -h | --help) usage; exit 0 ;;
        -*) usage >&2; exit 2 ;;
        *) opt=$arg ;;
    esac
done

if [ ! -x "$here/YABackup/YABackup" ]; then
    echo "error: $here/YABackup/YABackup not found; run this from the unpacked zip." >&2
    exit 1
fi

interactive=no
[ -t 0 ] && interactive=yes

if [ -z "$opt" ] && [ "$interactive" = yes ]; then
    printf 'Install YABackup to [%s]: ' "$default_opt"
    read -r opt || opt=""
fi
[ -n "$opt" ] || opt=$default_opt

# ~ and relative paths -> absolute path, without a trailing slash
case $opt in
    "~") opt=$HOME ;;
    "~/"*) opt="$HOME/${opt#"~/"}" ;;
esac
case $opt in
    /*) ;;
    *) opt="$PWD/$opt" ;;
esac
while [ "${opt%/}" != "$opt" ] && [ "$opt" != / ]; do opt=${opt%/}; done

# These characters would need escaping in the menu entry; keep it simple.
case $opt in
    *[\"\\\`\$%\|\&]*)
        echo "error: the folder name may not contain \" \\ \` \$ % | or &." >&2
        exit 1 ;;
esac

# The folder is replaced as a whole, so only accept a new or empty folder,
# or one that already holds YABackup.
if [ -e "$opt" ] && [ ! -x "$opt/YABackup" ]; then
    if [ ! -d "$opt" ] || [ -n "$(ls -A "$opt")" ]; then
        echo "error: $opt exists and is not an earlier YABackup install." >&2
        echo "Choose a new or empty folder, for example $opt/yabackup" >&2
        exit 1
    fi
fi

autostart_entry="$config_home/autostart/yabackup.desktop"
if [ -z "$autostart" ]; then
    # No answer and no terminal: keep what is there (updated to this folder).
    autostart=no
    [ -e "$autostart_entry" ] && autostart=yes
    if [ "$interactive" = yes ]; then
        printf 'Start YABackup at login (in the tray)? [Y/n]: '
        read -r answer || answer=""
        case $answer in
            [nN]*) autostart=no ;;
            *) autostart=yes ;;
        esac
    fi
fi

# An earlier install in another folder is left alone; say so.
previous=""
if [ -L "$bin/yabackup" ]; then
    previous=$(dirname "$(readlink "$bin/yabackup")")
    [ "$previous" != "$opt" ] && [ -x "$previous/YABackup" ] || previous=""
fi

echo "Installing YABackup @VERSION@ to $opt"
rm -rf "$opt.new"
mkdir -p "$(dirname "$opt")"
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

# Same entry as YABackup's own "Start on login" setting writes, so the
# setting shows it and can turn it off again.
if [ "$autostart" = yes ]; then
    mkdir -p "$config_home/autostart"
    cat > "$autostart_entry" <<EOF
[Desktop Entry]
Type=Application
Name=YABackup
Comment=Encrypted, deduplicated backups (restic)
Exec="$opt/YABackup" "--minimized"
Icon=drive-harddisk
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
else
    rm -f "$autostart_entry"
fi

command -v update-desktop-database >/dev/null 2>&1 &&
    update-desktop-database -q "$data_home/applications" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 &&
    gtk-update-icon-cache -q -t "$data_home/icons/hicolor" || true
# KDE: refresh the menu now instead of at the next login.
for tool in kbuildsycoca6 kbuildsycoca5; do
    if command -v "$tool" >/dev/null 2>&1; then
        "$tool" >/dev/null 2>&1 || true
        break
    fi
done

echo "Done. Start YABackup from your application menu, or run: $bin/yabackup"
[ "$autostart" = yes ] && echo "YABackup starts in the tray when you log in."
case ":$PATH:" in
    *":$bin:"*) ;;
    *) echo "Note: $bin is not on your PATH; add it to use the 'yabackup' command." ;;
esac
if [ -n "$previous" ]; then
    echo "Note: an earlier install is still in $previous; delete that folder yourself."
fi
