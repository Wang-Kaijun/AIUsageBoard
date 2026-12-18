#!/usr/bin/env bash
# 构建脚本共用的打包逻辑，由调用方 source。
# 调用方设置 PROJECT_DIR，可通过 UB_UPDATE_CHECK_URL 和 APP_BUILD 覆盖默认值。
APP_NAME="AIUsageBoard"
APP_ID="io.github.wang-kaijun.aiusageboard"
APP_REPOSITORY="Wang-Kaijun/AIUsageBoard"
DEFAULT_VERSION="2.0.7"
DEFAULT_UPDATE_CHECK_URL="https://github.com/$APP_REPOSITORY/releases/latest/download/version.json"

# 版本号必须是点分整数（2-3 段），否则在线更新的点分整数比较会失效。
validate_version() {
    local version="$1"
    if ! [[ "$version" =~ ^[0-9]+(\.[0-9]+){1,2}$ ]]; then
        echo "错误: 版本号 '$version' 不是点分整数（如 1.0.0）" >&2
        exit 1
    fi
}

# 首次创建 bundle 时生成基础 Info.plist；已存在时跳过（幂等）。
ensure_info_plist() {
    if [ ! -f "$PLIST" ]; then
        mkdir -p "$(dirname "$PLIST")"
        /usr/libexec/PlistBuddy -c "Add :CFBundleDevelopmentRegion string zh_CN" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleExecutable string $APP_NAME" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleIconFile string $APP_NAME" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string $APP_ID" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleInfoDictionaryVersion string 6.0" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleName string $APP_NAME" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleDisplayName string $APP_NAME" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundlePackageType string APPL" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string $DEFAULT_VERSION" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :CFBundleVersion string 1" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :LSApplicationCategoryType string 'public.app-category.productivity'" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :LSMinimumSystemVersion string 13.0" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :LSUIElement string true" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :NSHighResolutionCapable bool true" "$PLIST"
        /usr/libexec/PlistBuddy -c "Add :NSPrincipalClass string NSApplication" "$PLIST"
    fi
}

# 最多等待 10 秒；旧实例未退出时中止，避免覆盖仍在运行的 bundle。
wait_for_app_exit() {
    local waited=0
    while pgrep -x "$APP_NAME" >/dev/null 2>&1; do
        if [ "$waited" -ge 50 ]; then
            echo "等待 $APP_NAME 退出超时，停止构建" >&2
            return 1
        fi
        sleep 0.2
        waited=$((waited + 1))
    done
}

# swift build 成功后调用：复制二进制/插件/图标/帮助，注入更新 URL，签名并校验。
package_app_bundle() {
    local executable="$1"
    local extra_plugins_dir="$PROJECT_DIR/Plugins"
    local plugin_resources="$APP_BUNDLE/Contents/Resources/Plugins"

    echo "打包 app..."
    mkdir -p "$APP_BUNDLE/Contents/MacOS" "$plugin_resources"
    cp "$executable" "$APP_BUNDLE/Contents/MacOS/$APP_NAME"
    rm -f "$plugin_resources/"*.py
    rm -rf "$plugin_resources/__pycache__"
    cp "$PROJECT_DIR/Resources/$APP_NAME.icns" "$APP_BUNDLE/Contents/Resources/$APP_NAME.icns"
    cp "$PROJECT_DIR/Resources/PluginAuthoringGuide.html" "$APP_BUNDLE/Contents/Resources/PluginAuthoringGuide.html"
    if [ -f "$PROJECT_DIR/LICENSE" ]; then
        cp "$PROJECT_DIR/LICENSE" "$APP_BUNDLE/Contents/Resources/LICENSE"
    fi
    cp "$PROJECT_DIR/Resources/BundledPlugins/"*.py "$plugin_resources/"
    if [ -d "$PROJECT_DIR/Resources/BundledPlugins/_claude_support" ]; then
        mkdir -p "$plugin_resources/_claude_support"
        cp "$PROJECT_DIR/Resources/BundledPlugins/_claude_support/"*.py \
            "$PROJECT_DIR/Resources/BundledPlugins/_claude_support/LICENSE" \
            "$plugin_resources/_claude_support/"
    fi
    cp "$extra_plugins_dir/"*-usage-plugin.py "$extra_plugins_dir/登录 Gemini 账户.command" "$plugin_resources/"
    mkdir -p "$plugin_resources/usageboard_support"
    cp "$extra_plugins_dir/usageboard_support/"*.py "$extra_plugins_dir/usageboard_support/"*.js \
        "$plugin_resources/usageboard_support/"
    rm -rf "$APP_BUNDLE/Contents/Resources/icons"
    mkdir -p "$APP_BUNDLE/Contents/Resources/icons"
    cp -R "$PROJECT_DIR/Resources/icons/." "$APP_BUNDLE/Contents/Resources/icons/"

    if [ -n "${UB_UPDATE_CHECK_URL:-}" ]; then
        /usr/bin/plutil -replace UBUpdateCheckURL -string "$UB_UPDATE_CHECK_URL" "$PLIST"
    else
        /usr/libexec/PlistBuddy -c 'Delete :UBUpdateCheckURL' "$PLIST" 2>/dev/null || true
    fi

    /usr/bin/plutil -replace UBReleaseChannel -string "${RELEASE_CHANNEL:-stable}" "$PLIST"
    codesign --force --deep --sign - "$APP_BUNDLE"
    codesign --verify --deep --strict --verbose=2 "$APP_BUNDLE" 2>&1 | tail -1
}

build_app_bundle() {
    local version="$1"
    local bin_dir

    validate_version "$version"
    DIST_DIR="$PROJECT_DIR/dist"
    if [ "${UB_UNIVERSAL:-0}" = 1 ]; then
        local arch
        local -a slices=()
        for arch in arm64 x86_64; do
            swift build -c release --triple "$arch-apple-macosx13.0"
            bin_dir=$(swift build -c release --triple "$arch-apple-macosx13.0" --show-bin-path)
            slices+=("$bin_dir/$APP_NAME")
        done
        bin_dir="$DIST_DIR/universal"
        mkdir -p "$bin_dir"
        lipo -create "${slices[@]}" -output "$bin_dir/$APP_NAME"
        case "$(lipo -archs "$bin_dir/$APP_NAME")" in
            "arm64 x86_64"|"x86_64 arm64") ;;
            *) echo "Expected a universal macOS executable." >&2; return 1 ;;
        esac
    else
        swift build -c release
        bin_dir=$(swift build -c release --show-bin-path)
    fi
    APP_BUNDLE="$DIST_DIR/$APP_NAME.app"
    PLIST="$APP_BUNDLE/Contents/Info.plist"
    APP_BUILD="${APP_BUILD:-$(TZ=UTC date +%y%j%H%M)}"
    ensure_info_plist
    /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $version" "$PLIST"
    /usr/libexec/PlistBuddy -c "Set :CFBundleVersion $APP_BUILD" "$PLIST"
    package_app_bundle "$bin_dir/$APP_NAME"
}
