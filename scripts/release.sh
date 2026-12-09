#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT_DIR="$PWD"
source "$PROJECT_DIR/scripts/_package_common.sh"
export UB_UPDATE_CHECK_URL="${UB_UPDATE_CHECK_URL-$DEFAULT_UPDATE_CHECK_URL}"

VERSION="${1:-$DEFAULT_VERSION}"
validate_version "$VERSION"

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
download_url="https://github.com/$APP_REPOSITORY/releases/download/v$VERSION/$archive"
staging_dir=$(mktemp -d "$DIST_DIR/.release.XXXXXX")
trap 'rm -rf "$staging_dir"' EXIT

ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$staging_dir/$archive"
python3 - "$staging_dir/version.json" "$VERSION" "$APP_BUILD" "$download_url" "$notes" <<'PY'
import json
import sys
from datetime import datetime, timezone

path, version, build, download_url, notes = sys.argv[1:]
metadata = {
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

mv "$staging_dir/$archive" "$DIST_DIR/$archive"
mv "$staging_dir/version.json" "$DIST_DIR/version.json"
printf '%s\n' "$DIST_DIR/$archive" "$DIST_DIR/version.json"
