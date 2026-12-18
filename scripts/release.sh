#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT_DIR="$PWD"
source "$PROJECT_DIR/scripts/_package_common.sh"
export UB_UPDATE_CHECK_URL="${UB_UPDATE_CHECK_URL-$DEFAULT_UPDATE_CHECK_URL}"

VERSION="${1:-$DEFAULT_VERSION}"
validate_version "$VERSION"
RELEASE_CHANNEL="${RELEASE_CHANNEL:-stable}"
APP_BUILD="${APP_BUILD:-$(TZ=UTC date +%y%j%H%M%S)}"
[[ "$APP_BUILD" =~ ^[1-9][0-9]{0,14}$ ]] || { echo "Invalid build" >&2; exit 1; }
case "$RELEASE_CHANNEL" in
    stable) tag="v$VERSION" ;;
    beta)
        [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Beta requires x.y.z" >&2; exit 1; }
        tag="v$VERSION-beta.$APP_BUILD" ;;
    *) echo "Expected stable or beta" >&2; exit 1 ;;
esac

if [ "$#" -ge 2 ]; then
    notes="$2"
else
    last_tag=$(git describe --tags --abbrev=0 2>/dev/null || true)
    notes=""
    if [ -n "$last_tag" ]; then
        notes=$(git log "${last_tag}..HEAD" --format="- %s")
    fi
fi

build_app_bundle "$VERSION"

archive="$APP_NAME-$VERSION.zip"
download_url="https://github.com/$APP_REPOSITORY/releases/download/$tag/$archive"
staging_dir=$(mktemp -d "$DIST_DIR/.release.XXXXXX")
trap 'rm -rf "$staging_dir"' EXIT

ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$staging_dir/$archive"
if [ "${UB_UNIVERSAL:-0}" = 1 ]; then
    for arch in arm64 x86_64; do
        app="$staging_dir/$arch/$APP_NAME.app"
        mkdir -p "$staging_dir/$arch"
        ditto "$APP_BUNDLE" "$app"
        exe="$app/Contents/MacOS/$APP_NAME"
        lipo "$APP_BUNDLE/Contents/MacOS/$APP_NAME" -thin "$arch" -output "$exe"
        codesign --force --deep --sign - "$app"
        codesign --verify --deep --strict "$app"
        ditto -c -k --sequesterRsrc --keepParent "$app" "$staging_dir/$APP_NAME-$VERSION-$arch.zip"
    done
fi
python3 - "$staging_dir/version.json" "$VERSION" "$APP_BUILD" "$download_url" "$notes" "$RELEASE_CHANNEL" <<'PY'
import json
import sys
from datetime import datetime, timezone

path, version, build, download_url, notes, channel = sys.argv[1:]
metadata = {
    "channel": channel,
    "updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "latestVersion": version,
    "latestBuild": int(build),
    "downloadURL": download_url,
    "notes": notes,
}
with open(path, "w", encoding="utf-8") as output:
    json.dump(metadata, output, ensure_ascii=False, indent=2)
    output.write("\n")
PY

mv "$staging_dir/"*.zip "$DIST_DIR/"
mv "$staging_dir/version.json" "$DIST_DIR/version.json"
printf '%s\n' "$DIST_DIR/$archive" "$DIST_DIR/version.json"
