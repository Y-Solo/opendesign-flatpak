#!/usr/bin/env python3
"""Update the managed extra-data block of the Flatpak manifest.

The manifest pins the rootfs payload by URL, SHA-256 and size. The publish
workflow runs this script after building the payload and before building the
Flatpak, so the manifest is the single source of truth for what gets shipped.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

BEGIN = "      # BEGIN opendesign-rootfs-extra-data"
END = "      # END opendesign-rootfs-extra-data"


def fail(message: str) -> None:
    print(f"update-manifest: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="app.nexu.OpenDesign.yml")
    parser.add_argument("--url", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--size", required=True, type=int)
    args = parser.parse_args()

    if not re.fullmatch(r"[0-9a-f]{64}", args.sha256):
        fail(f"invalid sha256: {args.sha256!r}")
    if args.size <= 0:
        fail(f"invalid size: {args.size}")
    if not args.url.startswith("https://") or any(ch.isspace() for ch in args.url):
        fail(f"invalid url: {args.url!r}")

    block = "\n".join(
        [
            BEGIN,
            "      # Managed by scripts/update-manifest.py from the publish workflow: one",
            "      # payload asset per official image digest, SHA-256 and size pinned here.",
            "      - type: extra-data",
            "        filename: opendesign-rootfs.tar.zst",
            "        only-arches:",
            "          - x86_64",
            f"        url: {args.url}",
            f"        sha256: {args.sha256}",
            f"        size: {args.size}",
            END,
        ]
    )

    path = pathlib.Path(args.manifest)
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.DOTALL)
    if not pattern.search(text):
        fail(f"managed extra-data block not found in {path}")
    updated = pattern.sub(lambda _match: block, text, count=1)
    path.write_text(updated, encoding="utf-8")
    print(f"update-manifest: updated {path} ({args.url}, {args.size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
