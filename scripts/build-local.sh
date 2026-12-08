#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
PROJECT_DIR="$PWD"

source "$PROJECT_DIR/scripts/_package_common.sh"
build_app_bundle "${1:-$DEFAULT_VERSION}"
echo "$APP_BUNDLE"
