#!/usr/bin/env bash
# Build the source zip a Windows build is allowed to start from.
#
# The zip carries a COMMIT file naming the exact commit it was cut from: a
# source archive with no commit in it cannot be told apart from an older one,
# and a build from an unverified tree is a build nobody can sign off.
#
#   scripts/make_source_zip.sh [<commit>] [<output.zip>]
#
# Defaults: HEAD, and /downloads/omnianalyzer-src-<short sha>.zip
set -euo pipefail

commit="${1:-HEAD}"
root="$(git rev-parse --show-toplevel)"
cd "$root"

sha="$(git rev-parse "$commit")"
short="$(git rev-parse --short "$commit")"
tree="$(git rev-parse "$commit^{tree}")"
oneline="$(git log -1 --pretty=%h\ %s "$commit")"
out="${2:-/downloads/omnianalyzer-src-$short.zip}"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

git archive --format=zip --prefix=omnianalyzer/ -o "$work/src.zip" "$commit"
( cd "$work" && unzip -q src.zip )
{
  echo "sha: $sha"
  echo "short: $short"
  echo "tree: $tree"
  echo "oneline: $oneline"
  echo "cut_at: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$work/omnianalyzer/COMMIT"

rm -f "$out"
( cd "$work" && zip -qr "$out" omnianalyzer )
echo "wrote $out"
echo "sha: $sha"
sha256sum "$out"
