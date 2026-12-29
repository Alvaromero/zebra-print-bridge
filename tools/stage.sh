#!/usr/bin/env bash
# Install the program's files under a root folder: what every package has in common.
# Used by build_deb.sh and by packaging/arch/PKGBUILD.  Usage: tools/stage.sh <root>
set -euo pipefail
umask 022

SRC="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$1"
NAME=zebra-print-bridge
OPT="$ROOT/opt/$NAME"

install -d "$OPT/zebra_print_bridge/static" "$ROOT/usr/bin"
install -m 644 "$SRC"/zebra_print_bridge/*.py "$OPT/zebra_print_bridge/"
install -m 644 "$SRC"/zebra_print_bridge/static/* "$OPT/zebra_print_bridge/static/"
install -m 644 "$SRC/README.md" "$SRC/ROADMAP.md" "$SRC/config.example.json" "$OPT/"

for cmd in zebra-print-bridge:zebra_print_bridge zebra-print-bridge-ctl:zebra_print_bridge.control \
           zebra-print-bridge-tray:zebra_print_bridge.tray; do
  cat >"$ROOT/usr/bin/${cmd%%:*}" <<LAUNCHER
#!/bin/sh
PYTHONPATH=/opt/$NAME exec /usr/bin/python3 -m ${cmd#*:} "\$@"
LAUNCHER
  chmod 755 "$ROOT/usr/bin/${cmd%%:*}"
done

install -D -m 644 "$SRC/packaging/zebra-print-bridge.service" "$ROOT/usr/lib/systemd/user/zebra-print-bridge.service"
install -D -m 644 "$SRC/packaging/70-zebra-print-bridge.rules" "$ROOT/usr/lib/udev/rules.d/70-zebra-print-bridge.rules"
install -d "$ROOT/usr/lib/modules-load.d"
echo usblp >"$ROOT/usr/lib/modules-load.d/zebra-print-bridge.conf"
chmod 644 "$ROOT/usr/lib/modules-load.d/zebra-print-bridge.conf"
install -D -m 644 "$SRC/packaging/zebra-print-bridge.desktop" "$ROOT/usr/share/applications/zebra-print-bridge.desktop"
install -D -m 644 "$SRC/packaging/zebra-print-bridge-tray.desktop" "$ROOT/etc/xdg/autostart/zebra-print-bridge-tray.desktop"
install -D -m 644 "$SRC/zebra_print_bridge/static/icon.svg" "$ROOT/usr/share/icons/hicolor/scalable/apps/zebra-print-bridge.svg"
