#!/usr/bin/env bash
# Build dist/zebra-print-bridge-<version>-1-any.pkg.tar.zst, for Manjaro and Arch Linux.
# Uses makepkg when it is installed; anywhere else, Docker with the official Arch image.
# Install it with:  sudo pacman -U dist/zebra-print-bridge-<version>-1-any.pkg.tar.zst
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$SRC/zebra_print_bridge/__init__.py")"
PACKAGE="zebra-print-bridge-$VERSION-1-any.pkg.tar.zst"
mkdir -p "$SRC/dist"

if [[ "${1:-}" == --in-container ]]; then  # as root in the image; makepkg refuses to run as root
  useradd -m -u "$2" builder
  exec runuser -u builder -- env OUT=/out "$0"
elif command -v makepkg >/dev/null; then
  BUILD="$(mktemp -d)"
  trap 'rm -rf "$BUILD"' EXIT
  cp "$SRC"/packaging/arch/* "$BUILD/"
  (cd "$BUILD" && ZPB_SRC="$SRC" ZPB_VERSION="$VERSION" PKGDEST="$BUILD" PACKAGER="Alvaro Romero <10608006+Alvaromero@users.noreply.github.com>" PKGEXT=.pkg.tar.zst makepkg --nodeps --force >&2)
  install -m 644 "$BUILD/$PACKAGE" "${OUT:-$SRC/dist}/$PACKAGE"
elif command -v docker >/dev/null; then
  docker run --rm --network none -v "$SRC:/src:ro" -v "$SRC/dist:/out" archlinux:base-devel \
    /src/tools/build_arch.sh --in-container "$(id -u)" >&2
else
  echo "makepkg or docker is needed to build the pacman package" >&2
  exit 1
fi
[[ -n "${OUT:-}" ]] || echo "$SRC/dist/$PACKAGE"
