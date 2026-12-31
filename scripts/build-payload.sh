#!/usr/bin/env bash
# Build the Flatpak extra-data payload from the official OpenDesign image.
#
# Usage: scripts/build-payload.sh <image-ref> <output-dir>
#   image-ref   e.g. ghcr.io/nexu-io/od@sha256:...
#   output-dir  receives opendesign-rootfs.tar.zst and meta.env
#
# Environment:
#   PODMAN      podman command to use (default: "podman"; CI uses "sudo podman")
#   HEALTH_PORT TCP port for the pre-packaging smoke test (default: 17456)
set -euo pipefail

image="${1:?usage: build-payload.sh <image-ref> <output-dir>}"
out="${2:?usage: build-payload.sh <image-ref> <output-dir>}"
mkdir -p "$out"
rootfs="$out/rootfs"
rm -rf "$rootfs"
mkdir -p "$rootfs"

read -r -a podman <<< "${PODMAN:-podman}"
name="opendesign-payload-export-$$"
cleanup_export() {
  "${podman[@]}" rm -f "$name" >/dev/null 2>&1 || true
}
trap cleanup_export EXIT

echo "[payload] pulling and exporting $image" >&2
"${podman[@]}" pull "$image" >&2
"${podman[@]}" create --name "$name" "$image" >/dev/null
"${podman[@]}" export "$name" | tar -x --no-same-owner -C "$rootfs"
"${podman[@]}" rm -f "$name" >/dev/null
trap - EXIT

# --- structural sanity checks ------------------------------------------------
for f in usr/local/bin/node lib/ld-musl-x86_64.so.1 app/apps/daemon/dist/cli.js; do
  [ -e "$rootfs/$f" ] || { echo "[payload] missing $f in exported rootfs" >&2; exit 1; }
done
echo "[payload] exported rootfs: $(du -sh "$rootfs" | cut -f1)" >&2

# --- smoke test: run the exported daemon straight from the rootfs ------------
# This catches a broken or incompatible image *before* anything is published.
PORT="${HEALTH_PORT:-17456}"
work="$(mktemp -d)"
daemon_pid=""
cleanup_work() {
  if [ -n "$daemon_pid" ] && kill -0 "$daemon_pid" 2>/dev/null; then
    kill "$daemon_pid" 2>/dev/null || true
    wait "$daemon_pid" 2>/dev/null || true
  fi
  rm -rf "$work"
}
trap cleanup_work EXIT

mkdir -p "$work/home"
(
  cd "$rootfs/app"
  exec env -i \
    PATH="$rootfs/usr/local/bin:/usr/bin:/bin" \
    HOME="$work/home" \
    NODE_ENV=production \
    NODE_OPTIONS=--max-old-space-size=192 \
    OD_BIND_HOST=127.0.0.1 \
    OD_PORT="$PORT" \
    OD_WEB_PORT="$PORT" \
    OD_DATA_DIR="$work/data" \
    OD_API_TOKEN=healthcheck \
    "$rootfs/lib/ld-musl-x86_64.so.1" \
      --library-path "$rootfs/lib:$rootfs/usr/lib:$rootfs/usr/local/lib" \
      "$rootfs/usr/local/bin/node" apps/daemon/dist/cli.js --no-open
) >"$work/daemon.log" 2>&1 &
daemon_pid=$!

health=""
for _ in $(seq 1 60); do
  if health="$(curl -fsS --max-time 2 "http://127.0.0.1:${PORT}/api/health" 2>/dev/null)"; then
    break
  fi
  if ! kill -0 "$daemon_pid" 2>/dev/null; then
    echo "[payload] daemon exited during smoke test" >&2
    tail -40 "$work/daemon.log" >&2 || true
    exit 1
  fi
  sleep 0.5
done
if [ -z "$health" ]; then
  echo "[payload] health check timed out" >&2
  tail -40 "$work/daemon.log" >&2 || true
  exit 1
fi
case "$health" in
  *'"ok":true'*) ;;
  *) echo "[payload] unexpected health response: $health" >&2; exit 1 ;;
esac
curl -fsS --max-time 5 "http://127.0.0.1:${PORT}/" | grep -q '<title>OpenDesign' \
  || { echo "[payload] web UI did not serve the OpenDesign page" >&2; exit 1; }
app_version="$(printf '%s' "$health" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')"
echo "[payload] smoke test OK (OpenDesign $app_version)" >&2
kill "$daemon_pid" 2>/dev/null || true
wait "$daemon_pid" 2>/dev/null || true
daemon_pid=""

# --- pack deterministically ---------------------------------------------------
tarball="$out/opendesign-rootfs.tar.zst"
echo "[payload] compressing rootfs with zstd -19" >&2
tar -C "$rootfs" \
  --sort=name --mtime='UTC 2020-01-01' --owner=0 --group=0 --numeric-owner \
  -cf - . | zstd -19 -T0 -q -f -o "$tarball"
rm -rf "$rootfs"

sha256="$(sha256sum "$tarball" | awk '{print $1}')"
size="$(stat -c %s "$tarball")"
cat > "$out/meta.env" <<EOF
PAYLOAD_SHA256=$sha256
PAYLOAD_SIZE=$size
APP_VERSION=$app_version
EOF
echo "[payload] $tarball ($size bytes, sha256 $sha256, OpenDesign $app_version)" >&2
