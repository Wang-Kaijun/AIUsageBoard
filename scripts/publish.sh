#!/usr/bin/env bash
# Publish a new version from the already-pushed main branch. Bug fixes go to Beta by default.
set -euo pipefail
cd "$(dirname "$0")/.."
PROJECT_DIR="$PWD"
source "$PROJECT_DIR/scripts/_package_common.sh"

version="${1:?Usage: bash scripts/publish.sh x.y.z 'release notes' [beta|stable]}"
notes="${2:?Release notes are required}"
export RELEASE_CHANNEL="${3:-beta}"
export APP_BUILD="$(TZ=UTC date +%y%j%H%M%S)"
export UB_UNIVERSAL=1 UB_UPDATE_CHECK_URL="$DEFAULT_UPDATE_CHECK_URL"
validate_version "$version"
case "$RELEASE_CHANNEL" in
    beta) tag="v$version-beta.$APP_BUILD"; options=(--prerelease --latest=false) ;;
    stable) tag="v$version"; options=(--latest) ;;
    *) echo "Expected beta or stable" >&2; exit 1 ;;
esac
commit=$(git rev-parse HEAD)
if [ -n "$(git status --porcelain)" ] || [ "$commit" != "$(gh api "repos/$APP_REPOSITORY/commits/main" --jq .sha)" ]; then
    echo "Publish from a clean checkout matching GitHub main." >&2
    exit 1
fi
latest=$(gh api "repos/$APP_REPOSITORY/releases/latest" --jq .tag_name)
python3 - "$version" "$latest" <<'PY'
import sys
def number(v):
    parts = list(map(int, v.lstrip("v").split(".")))
    return parts + [0] * (3 - len(parts))
if number(sys.argv[1]) <= number(sys.argv[2]):
    sys.exit("Choose a version newer than the current stable release.")
PY
bash scripts/release.sh "$version" "$notes"
gh release create "$tag" --repo "$APP_REPOSITORY" --target "$commit" "${options[@]}" \
    --title "$APP_NAME ${tag#v}" --notes "$notes" \
    "dist/$APP_NAME-$version.zip" "dist/$APP_NAME-$version-arm64.zip" \
    "dist/$APP_NAME-$version-x86_64.zip" dist/version.json
