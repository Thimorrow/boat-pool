#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) target=macos-arm64 ;;
  Linux-aarch64) target=linux-arm64 ;;
  Linux-x86_64) target=linux-x86_64 ;;
  *) echo "Unsupported build host" >&2; exit 1 ;;
esac
blood -V | grep -F 'blood 0.0.23 ' >/dev/null || { echo 'Expected Blood 0.0.23' >&2; exit 1; }
mkdir -p dist
blood build --release -o dist/boat-pool
dist/boat-pool --help
archive="boat-pool-$target.tar.gz"
tar -czf "dist/$archive" -C dist boat-pool -C .. LICENSE README.md AGENTS.md docs
(cd dist && shasum -a 256 "$archive" > "$archive.sha256")
