#!/bin/sh
# Runs once at install/update time inside the Flatpak sandbox (offline, only
# the runtime /usr and /app/extra are bound). Unpacks the official OpenDesign
# rootfs payload and removes the archive so it does not sit on disk twice.
set -eu

extra_root="${EXTRA_ROOT:-/app/extra}"
archive="opendesign-rootfs.tar.zst"

cd "$extra_root"
[ -f "$archive" ] || { echo "missing extra-data: $archive" >&2; exit 1; }

rm -rf rootfs
mkdir -p rootfs
bsdtar --no-same-owner -xf "$archive" -C rootfs

[ -x rootfs/usr/local/bin/node ] || { echo "node missing after unpack" >&2; exit 1; }
[ -x rootfs/lib/ld-musl-x86_64.so.1 ] || { echo "musl loader missing after unpack" >&2; exit 1; }
[ -f rootfs/app/apps/daemon/dist/cli.js ] || { echo "OpenDesign daemon missing after unpack" >&2; exit 1; }

rm -f "$archive"
