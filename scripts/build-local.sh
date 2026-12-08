#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT_DIR="$PWD"
DIST_DIR="$PROJECT_DIR/dist"
APP_BUNDLE="$DIST_DIR/UsageBoard Local.app"
PLIST="$APP_BUNDLE/Contents/Info.plist"
APP_BUILD="${APP_BUILD:-$(TZ=UTC date +%y%j%H%M)}"
UPDATE_CHECK_URL="${UB_UPDATE_CHECK_URL:-}"
VERSION="${1:-1.0.14}"

source "$PROJECT_DIR/scripts/_package_common.sh"
validate_version "$VERSION"
swift build -c release
ensure_info_plist
/usr/bin/plutil -replace CFBundleDisplayName -string 'UsageBoard Local' "$PLIST"
/usr/bin/plutil -replace CFBundleShortVersionString -string "$VERSION" "$PLIST"
/usr/bin/plutil -replace CFBundleVersion -string "$APP_BUILD" "$PLIST"
package_app_bundle "$PROJECT_DIR/Plugins"
/usr/bin/codesign --verify --deep --strict "$APP_BUNDLE"
echo "$APP_BUNDLE"
