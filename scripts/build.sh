#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT_DIR="$PWD"

source "$PROJECT_DIR/scripts/_package_common.sh"
VERSION="${1:-$DEFAULT_VERSION}"
validate_version "$VERSION"

pkill -x "$APP_NAME" 2>/dev/null && echo "已关闭运行中的 $APP_NAME" || true
wait_for_app_exit
build_app_bundle "$VERSION"
echo "启动 $APP_NAME..."
open "$APP_BUNDLE"
