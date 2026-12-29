#!/usr/bin/env bash
# Install the pacman package in a throwaway container, use it and remove it.
# Usage: tools/check_arch_package.sh <package.pkg.tar.zst> [image]   (archlinux:base or manjarolinux/base)
# USB, the top-bar icon and starting at login need a real desktop: they are not checked here.
set -euo pipefail

if [[ "${1:-}" != --in-container ]]; then
  PACKAGE="$(realpath "$1")"
  exec docker run --rm -v "$PACKAGE:/$(basename "$PACKAGE"):ro" -v "$(realpath "$0"):/check.sh:ro" \
    "${2:-archlinux:base}" bash /check.sh --in-container "/$(basename "$PACKAGE")"
fi

step() { echo "== $*"; }
step "$(. /etc/os-release && echo "$PRETTY_NAME")"
pacman -Sy --noconfirm >/dev/null 2>&1
step "install"
pacman -U --noconfirm "$2" 2>&1 | tail -4
pacman -Qkk zebra-print-bridge
useradd -m tester
as_user() { runuser -u tester -- env HOME=/home/tester "$@"; }
cd /home/tester
step "commands: $(python3 --version), bridge $(as_user zebra-print-bridge --version)"
as_user zebra-print-bridge >/tmp/bridge.log 2>&1 &
for _ in $(seq 50); do curl -sf -o /dev/null http://127.0.0.1:9100/ui && break; sleep 0.1; done
step "print a label like a website does"
curl -sf -H 'Origin: http://localhost' -d '{"device":{"uid":"virtual:zd421-203"},"data":"^XA^FDhola^FS^XZ"}' http://127.0.0.1:9100/write
curl -sf http://127.0.0.1:9100/ui/api/state | python3 -c '
import json, sys
job = json.load(sys.stdin)["jobs"][-1]
assert job["kind"] == "label" and not job["error"], job
print("job", job["id"], job["printer"])'
as_user zebra-print-bridge-ctl diagnose | grep -E "^(System|Service|USB)"
step "optional packages are named for pacman"
as_user env PYTHONPATH=/opt/zebra-print-bridge python3 -c 'from zebra_print_bridge.distro import install_command as i; print(i("tray"))' | tee /tmp/hint
grep -q "pacman -S" /tmp/hint
# shellcheck disable=SC2046
pacman -Si $(sed 's/.*-S //' /tmp/hint) python-pillow poppler libnotify >/dev/null
as_user zebra-print-bridge-ctl stop
step "remove"
pacman -R --noconfirm zebra-print-bridge >/dev/null
if find /opt /usr /etc -name '*zebra*print*bridge*' | grep .; then echo "files left behind" >&2; exit 1; fi
step "OK"
