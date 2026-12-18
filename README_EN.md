# AIUsageBoard

[中文](README.md) · [Upstream UsageBoard v1.0.13](https://github.com/marsmay/UsageBoard/tree/v1.0.13) · [Project repository](https://github.com/Wang-Kaijun/AIUsageBoard)

AIUsageBoard 2.0.7 builds on UsageBoard to show AI subscription quotas, balances, and reset times in the macOS menu bar.

## Update channels

Choose Stable or Beta under Settings → General → Update Channel. New and existing installations default to Stable. Beta receives both newer previews and stable releases. Changing the channel checks immediately in the background. Switching back to Stable does not downgrade the app. Check manually under Settings → About.

## Interface

<table>
  <tr>
    <td><img src="website/assets/dashboard-light.png" alt="AIUsageBoard grouped dashboard in light mode" width="420" /></td>
    <td><img src="website/assets/dashboard-dark.png" alt="AIUsageBoard grouped dashboard in dark mode" width="420" /></td>
  </tr>
  <tr>
    <td align="center">Light mode</td>
    <td align="center">Dark mode</td>
  </tr>
</table>

The preview uses sample data. Compact cards use equal-width bars and pair quota meters when the panel is wide enough. Green denotes five-hour quotas, blue weekly quotas, yellow monthly quotas and gray pay-as-you-go balances. Bright fill shows consumption. Balance labels show the amount remaining. Card headers show the service mark and plan, and supported services let you expand reset cards to see their expiry dates.

| Service | Quota source |
| --- | --- |
| Claude | Automatic refresh reads the last local sample and its timestamp. Use the card’s **Refresh online** button to query current quotas and reset credits. |
| Gemini | Reads the official usage page through a dedicated Chrome profile. Close the last sign-in window to finish setup. Subsequent refreshes run in the background. |
| Antigravity | Reads the signed-in agy usage report and shows five-hour and weekly usage for the Gemini and Claude/GPT groups. |
| Grok Build | Uses the local Cursor Agent monthly report by default. The plugin also supports monthly web data and shared weekly subscriptions. |
| Grok Bot | Reads weekly usage and the next reset from the desktop app. Dedicated web sign-in also enables available reset cards. |
| Zhipu (ZCode) | Shows the plan, quotas and available five-hour and weekly reset credits. |
| Codex, Kimi, MiniMax and others | Show quotas and plan details from the available sources. Codex can report reset credits and MiniMax supports locally saved reset cards. |

The Claude, Codex and Zhipu cards no longer request a chart history range. Their quota windows retain the reset times reported by the service.

## Build and install

Use macOS 13 or later, a Swift 6.2 or newer toolchain, and Python 3 for plugins.

```sh
bash scripts/build-local.sh
```

Copy `dist/AIUsageBoard.app` to Applications and open it. This build uses the existing configuration under `~/Library/Application Support/UsageBoard/`. The script builds and ad-hoc signs the app locally. Use `UB_UPDATE_CHECK_URL` to configure an update feed.

The local app includes Gemini, Antigravity, Grok Build and Grok Bot. After launching it, go to Settings → Plugins and choose Open Plugins Folder to find the scripts and the Gemini sign-in launcher. Use the plus button to add the plugins you want. [Plugin guide](Plugins/README.md)

```sh
python3 -B -m unittest discover -s Tests/PluginTests
swift test
```

<details>
<summary>Usage and development guide</summary>

## Features

- Lives in the menu bar; click the icon to open the panel. Grouped or tabbed layouts; drag plugins in Settings → Plugins to change their display order in the panel.
- Progress bars change color with usage; supports percentage or ratio display, reset times, and subscription plan badges.
- Token usage charts switch between line and stacked bar modes.
- Manual, scheduled (per-plugin interval), and per-card refresh; scheduled refresh pauses during system sleep and resumes on wake.
- Plugin data is cached to disk by `stateID`; the last successful data is shown on launch. A plugin can report failure as `{"error": "…"}`, shown directly in the card body.
- Settings forms are generated from script metadata, including segmented controls and directory/file pickers; new plugins are disabled by default and required parameters are validated before enabling. Plugin drafts survive settings tab changes; closing settings offers Save, Discard, or Cancel, and removing a plugin requires confirmation.
- Light, dark, or system theme applied immediately; bundled plugin icons work offline and follow the theme.
- Chinese and English UI; settings fields support standard editing shortcuts (⌘Z / ⇧⌘Z / ⌘X / ⌘C / ⌘V / ⌘A).
- Optional launch at login. A configured update feed is checked every 6 hours, with an update icon at the top of the popover for new versions and a non-modal panel for download and installation.
- Quitting waits for pending configuration saves; if saving takes longer than 5 seconds, the quit is cancelled and can be retried once saving completes.

## Installation

Download the archive from [GitHub Releases](https://github.com/Wang-Kaijun/AIUsageBoard/releases), then move `AIUsageBoard.app` to Applications. You can also run `bash scripts/build-local.sh` to build from source.

Add and enable the plugins you need in **Settings → Plugins**.

## Bundled Plugins

| Plugin | Script | Purpose |
| --- | --- | --- |
| Zhipu | `glm-usage-plugin.py` | Query Zhipu / ZAI Coding Plan usage and stats |
| Claude | `claude-usage-plugin.py` | Query Claude subscription usage and stats |
| Codex | `codex-usage-plugin.py` | Query OpenAI Codex CLI usage and stats |
| MiniMax | `minimax-usage-plugin.py` | Query MiniMax Coding Plan usage |
| DeepSeek | `deepseek-usage-plugin.py` | Query DeepSeek account balance |
| Kimi | `kimi-usage-plugin.py` | Check Kimi Code usage and shared monthly membership usage |
| Tavily | `tavily-usage-plugin.py` | Query Tavily Search monthly usage |
| Command Code | `commandcode-usage-plugin.py` | Query subscription 5-hour, weekly, and monthly usage |

Plugin sources live in [Resources/BundledPlugins](Resources/BundledPlugins) with the shared `_common.py` module; after packaging they reside at `Contents/Resources/Plugins/`. Bundled icons live in [Resources/icons](Resources/icons) — light/dark sets that work offline and follow the theme; the `icon` field uses resource-relative paths such as `icons/light/kimi.png`.

Per-plugin notes:

- **Zhipu**: uses the domestic API endpoint and accepts both Zhipu and ZAI Coding Plan keys. `STAT_PERIOD` supports `none` / `7d` / `15d` / `30d`; `none` disables statistics queries and charts.
- **Claude**: fetches subscription usage via the OAuth API. Setting `PLAN` to `none` skips the API call and returns only local JSONL stats; when both plan and stats period are `none`, the card shows a "No usage data" placeholder. Local token totals sum actual input, output, cache creation, and cache read usage. Session records are deduplicated by message ID and request ID; without a request ID, message ID and session group streaming content blocks, whose different timestamps do not indicate separate requests. Sidechain replays count once, preferring the main record; otherwise the complete usage with the larger token total is used. `CLAUDE_ONLY` filters out third-party models; `DATA_DIR` points at the data directory (default `~/.claude`); `STAT_PERIOD` as above.
- **Codex**: `AUTH_FILE` (default `~/.codex/auth.json`) and `DATA_DIR` (default `~/.codex`) are independent — changing the stats directory does not change the authentication path. Lists the account's currently usable rate-limit reset cards, fetched alongside usage to reduce missing cards caused by network latency; query failures never affect quota display. `STAT_PERIOD` as above.
- **DeepSeek**: `LIMIT` sets the displayed balance cap; the progress bar is colored by the balance-to-limit ratio.
- **Command Code**: 5-hour and weekly usage come from subscription windows. The monthly cap is estimated as twice the weekly cap; monthly usage is that cap minus the subscription balance, excluding top-ups. The monthly item is omitted without a valid weekly cap.
- **Kimi** shows 5-hour, weekly and shared monthly usage when available. Monthly usage includes Kimi Code and other membership features and resets with the subscription cycle. If the Code key only reports shorter windows, choose **Settings → Plugins → Kimi → Sign in to Kimi**. Sign in with the account for that key in the dedicated Chrome window, then close it when you see your usage. The plugin waits for Kimi to renew the session in the background. If the membership check temporarily fails, the plugin labels the last monthly reading for the same key and billing cycle as cached. Sign in again if the card says “Sign in for monthly usage”.

### Local Statistics and Claude Classifiers

Claude and Codex aggregate local logs; Zhipu chart data comes from its API. Each maintains a versioned statistics cache, rebuilding the last 30 days when upgrading an old cache and then updating incrementally. Failed cache writes preserve the previous file.

Claude classifier stats require no receiving service: launch Claude Code with `AUTOMODE_DECISION_LOG=1 claude`, or add `"AUTOMODE_DECISION_LOG": "1"` to `env` in the user-level `~/.claude/settings.json` and start a new session. Claude appends `.automode_decisions.jsonl` in its working directory when logging first starts. The plugin discovers these files from session `cwd` fields under `DATA_DIR/projects`, reads the four actual token categories for local classifiers, and merges them into the same model names without a chart suffix. No separate log directory is needed; discovery depends on persisted transcripts, so directories used only with `--no-session-persistence` may not be discovered. Keep decision logs out of commits, for example through a local Git exclude rule.

This internal switch was verified with Claude Code 2.1.280 and may change in future versions. Only records written after enabling it are available. Server-side classifier records and records without actual usage are not added, avoiding overlap with main requests. Decision totals already include both stages and some retries; they are not added again. Model fallback may attribute combined usage to the final model. Logs have no request ID: identical records are retained, while paths referring to the same file are deduplicated. Do not keep copied logs in discovered directories. Malformed lines and an unfinished final line are skipped. Classifier usage for the last 30 days is aggregated afresh on each run; deleting a log removes its contribution.

Local statistics can differ from the provider's account total: background requests such as prompt suggestions may be absent from ordinary message records, and other devices or clients may share the account. The plugin recovers attributable background usage from JSONL `cost-state` snapshots only when the session start, all messages, and file modification time fall on one local day. It subtracts already counted main and subagent usage and requires configured model names to match logged models. Models with classifier logs on that day retain the original calculation to avoid duplication. Cross-day, stale, and undatable snapshots are skipped, as are transcripts with undated messages, malformed records, or unreadable subagent logs. Adjustments are recalculated independently of the session cache and do not require the app to stay running.

Parsing draws on [ccusage](https://github.com/ccusage/ccusage) and [CodexBar](https://github.com/steipete/CodexBar). See the [architecture guide](docs/architecture.md#33-token-统计与缓存) for deduplication, cumulative deltas, cache behavior, and adjustment boundaries.

Codex counter resets without explicit boundaries, copied history across files, and unlogged background calls can still cause differences; account totals are not filled in with estimates.

## Plugin Development

Python scripts are recommended. The app executes `.py` plugins with:

```text
/usr/bin/env python3 /path/to/plugin.py --usageboard-param KEY=value --usageboard-param USAGEBOARD_LANGUAGE=en
```

Constraints and behavior:

- Default timeout is 15 seconds; stdout is capped at 8 MiB and stderr retains at most 64 KiB. Timeout, cancellation, or excessive stdout terminates the plugin process group (SIGTERM first, then SIGKILL after at most 1 second) — plugins must not depend on descendants outliving a run.
- Python bytecode caching is disabled to keep the app bundle unchanged.
- A non-zero exit code, forced termination by SIGKILL, or invalid stdout JSON shows as a plugin error. After reaching the time limit, a process that exits during the SIGTERM grace period is handled according to its actual exit code; cancellation always fails the run. Alternatively, output `{"error": "message"}` with exit code 0 to report a failure; the message is shown in the card body.
- `USAGEBOARD_LANGUAGE` is a reserved parameter (`zh-Hans` / `en`); scripts should read it and return display text in the corresponding language.

See the [Plugin Authoring Guide](Resources/PluginAuthoringGuide.html) (bundled with the app) for the full protocol.

### Parameter Metadata

Place the complete `UsageBoardPlugin` JSON comment block, including its closing marker, within the first 80 lines of the script. AIUsageBoard reads it and generates a settings form:

```python
#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "name": "Example",
#   "icon": "https://example.com/icon.png",
#   "description": "Example plugin",
#   "description@zh-Hans": "示例插件",
#   "parameters": [
#     {
#       "name": "API_KEY",
#       "label": "API Key",
#       "type": "secret",
#       "required": true,
#       "placeholder": "Service API Key"
#     }
#   ]
# }
# /UsageBoardPlugin
```

- Parameter types: `string`, `secret`, `integer`, `boolean`, `choice`, `directory`, `file`. `choice` renders as a segmented control when space permits (menu otherwise); `directory` / `file` render as a path field with the corresponding picker.
- Display fields support `@zh-Hans` / `@en` locale variants (e.g. `name@en`, `label@zh-Hans`, `placeholder@en`); when the current language's field is missing or empty, the base field is used.

### Reading Parameters

Bundled plugins reuse `_common.py` (standalone user plugins need `_common.py` alongside the script, or the standalone implementation in the authoring guide):

```python
import sys
from _common import parse_usageboard_params, app_language, make_translator, success, failure

def main():
    params = parse_usageboard_params(sys.argv[1:])
    language = app_language(params)
    translate = make_translator({
        "my_plugin_name": {"zh-Hans": "我的插件", "en": "My Plugin"},
    })

    api_key = params.get("API_KEY")
    if not api_key:
        return failure(translate(language, "missing_api_key"))

    items = []  # Call your API here and build usage items
    return success(items)

if __name__ == "__main__":
    sys.exit(main())
```

`_common.py` provides parameter parsing (`parse_usageboard_params`), language detection (`app_language`), a translation factory (`make_translator`), output helpers (`success` / `failure`), color and status helpers (`color_for` / `status_for` / `numeric`), redirect-free JSON fetches (`fetch_json`), unified error classification (`run_query` / `handle_http_error` / `handle_url_error`), and API key cleanup (`require_api_key`). See its source for the full list.

### Response Data Format

```json
{
  "updatedAt": "2026-04-29T00:00:00Z",
  "items": [
    {
      "id": "requests",
      "name": "Requests",
      "used": 1200,
      "limit": 1500,
      "displayStyle": "ratio",
      "resetAt": "2026-04-29T05:00:00Z",
      "status": "normal",
      "color": "blue"
    }
  ],
  "badge": "PRO",
  "chart": {
    "kind": "line",
    "period": "30d",
    "bucketUnit": "day",
    "buckets": [
      {
        "id": "2026-05-01",
        "label": "05-01",
        "segments": [
          {"model": "glm-4.5", "tokens": 1200},
          {"model": "glm-4.6", "tokens": 800}
        ]
      }
    ],
    "message": null
  }
}
```

On failure:

```json
{ "error": "Invalid API Key. Check your settings." }
```

Field summary (see the authoring guide for full field details):

- `updatedAt` and `items[]`: required. `used` / `limit` / `displayStyle` (`percent` or `ratio`) / `resetAt` / `status` / `color` control each usage row; without a color, the bar follows the usage ratio (blue below 60%, yellow from 60% to below 80%, orange from 80% to below 100%, red at 100%).
- Bundled `_common.color_for` / `color_for_pct` helpers explicitly return blue below 60%, yellow from 60% to below 80%, orange from 80% to below 90%, and red at or above 90%, overriding the app default. DeepSeek has separate rules based on remaining balance.
- `badge` / `badgeColor`: optional title badge. `badgeColor` supports `blue`, `orange`, `gray` (or `grey`), `indigo`, `purple`, `teal`, `green`, `red`, `yellow`; absent values fall back to a text-based preset.
- `credits`: optional array of quota reset cards; include only currently usable cards and omit the field entirely when the query fails.
- `chart`: optional token usage chart using the `kind: "line"` structure with per-bucket model segments; the global `chartMode` selects line or bar rendering, and `chart.message` can carry a hint when stats are empty.
- `error`: optional top-level error; when present and non-empty, the run is treated as failed and the text is shown in the card body.

## Runtime Directory

```text
~/Library/Application Support/UsageBoard/
```

- `config.json`: main configuration (including plugin parameters), saved with owner-only permissions (0600). The `secret` type masks form input only; values are still stored as plain text and passed as command-line arguments.
- `plugins/`: user plugin directory; the file picker defaults here when adding plugins.
- `states/`: successful plugin snapshots saved by the app.
- `plugin-caches/`: Zhipu stats cache, separated by API key hash prefix; Claude/Codex incremental stats caches live at `DATA_DIR/.usageboard-chart-cache.json` instead.

On launch, the app creates symlinks in `plugins/` for bundled plugins (excluding internal modules starting with `_`), pointing at `Contents/Resources/Plugins/` inside the app bundle (or the project's `Resources/BundledPlugins/` during development). Existing regular files with matching names are preserved; existing symlinks are refreshed when the app moves. Replace a symlink with a standalone script to customize a bundled plugin.

`icon` accepts HTTP(S) URLs, absolute file paths, `file://` URLs, and resource-relative paths. Relative paths resolve against the app bundle's `Contents/Resources/` (or the current directory's `Resources/` during development); for `icons/light/` paths, dark mode prefers a same-name `icons/dark/` file and falls back to light, and load failures show the name's initial. Remote icons are limited to 2 MiB with a 10-second inactivity timeout and a 20-second total timeout (transfer bytes only — not decoded pixel memory); oversized or failed loads keep the placeholder.

Update replacement and language-restart scripts write errors to `~/Library/Logs/AIUsageBoard/relauncher.log`, which can help diagnose failures to reopen after quitting.

## Configuration

Configuration is read at startup; file changes are not watched. Quit the app before editing the file so pending saves do not overwrite your changes, then relaunch. Prefer the settings UI for configuration changes.

Main configuration JSON structure:

```json
{
  "schemaVersion": 1,
  "language": "zh-Hans",
  "theme": "system",
  "overviewDisplayMode": "tabs",
  "chartMode": "line",
  "launchAtLogin": false,
  "showUpdateBadge": true,
  "plugins": [
    {
      "stateID": "stable-cache-id",
      "name": "Example",
      "enabled": false,
      "executablePath": "/absolute/path/to/example-plugin.py",
      "refreshIntervalSeconds": 300,
      "metadata": {
        "name": "Example",
        "description": "Example plugin",
        "parameters": [
          {
            "name": "API_KEY",
            "label": "API Key",
            "type": "secret",
            "required": true
          }
        ]
      },
      "parameterValues": {
        "API_KEY": ""
      }
    }
  ]
}
```

- `overviewDisplayMode`: `grouped` / `tabs`; `chartMode`: `line` / `bar` (older configurations default to `line`); `theme`: `light` / `dark` / `system` (missing values default to `system`) — theme changes apply immediately and persist.
- `language`: `zh-Hans` / `en`, takes effect after restart; `launchAtLogin` controls launch at login; `updateChannel` is `stable` (default) or `beta`. `showUpdateBadge` controls whether the popover shows the update icon for new versions (defaults to `true` when absent).
- `plugins[].stateID` is a persistent cache ID; saving script-path, parameter, or metadata changes through settings generates a new one. Startup metadata reloads and direct JSON edits do not rotate it.
- `plugins[].executablePath` must be an actual file path; `~` and shell expressions are not expanded — use the file picker.
- `plugins[].enabled`: when `false`, the plugin is not executed. Plugins added through settings start disabled, but JSON decoding defaults a missing field to `true`; set it explicitly in handwritten configurations.
- `plugins[].refreshIntervalSeconds`: defaults to 300 seconds when absent; settings saves and runtime scheduling enforce a minimum of 5 seconds.
- `plugins[].metadata` is typically parsed from the script header comment block; `plugins[].parameterValues` stores values from the settings UI.

## Build & Test

Development requires Xcode and the Swift 6.3 toolchain:

```bash
swift build                                 # Debug build
swift test                                  # Swift tests
python3 -m unittest discover -s Tests/PluginTests -q      # Plugin tests (uses temporary data and network doubles — no real credentials)
swift build -c release                      # Release build
bash scripts/build.sh                       # Build, sign, and launch dist/AIUsageBoard.app locally
```

`scripts/build-local.sh` builds and signs `dist/AIUsageBoard.app`. `scripts/build.sh` waits for the running app to exit, then builds and launches the new bundle. Both scripts default to `2.0.7` and accept a version as the first argument. Set `UB_UPDATE_CHECK_URL` to configure an update feed.

## Release

Publish small fixes to Beta first. Use an authenticated GitHub CLI from a clean checkout matching GitHub main. Only pass `stable` when ready for general release.

```bash
bash scripts/publish.sh 2.0.8 "Fix notes"
# Run this only after testing and approving the stable release
bash scripts/publish.sh 2.0.8 "Release notes" stable
```

Publishing includes Apple silicon, Intel and universal archives plus an update manifest. Previews use `v<version>-beta.<build>` prerelease tags and leave the latest stable release unchanged. To package locally without publishing, run the following command.

```sh
bash scripts/release.sh 2.0.7 "<release notes>"
```

The default version is `2.0.7`. The script creates `dist/AIUsageBoard-2.0.7.zip` and `dist/version.json`. The download link targets [AIUsageBoard on GitHub Releases](https://github.com/Wang-Kaijun/AIUsageBoard/releases). Pass release notes as the second argument or use the commits since the nearest Git tag.

## Project Structure

```text
Sources/
  AIUsageBoardCore/       Config, models, plugin execution, cache, updates, and core logic
  AIUsageBoardApp/        SwiftUI + AppKit macOS app
Tests/
  AIUsageBoardTests/      Core XCTest
  AIUsageBoardAppTests/   Store, theme, language, icon, and layout XCTest
  PluginTests/          Python plugin tests
  ScriptTests/          Isolated release-script tests
Resources/
  BundledPlugins/       Bundled Python plugins
  icons/                Local light/dark plugin icons
  PluginAuthoringGuide.html
  AIUsageBoard.icns
scripts/
  build-local.sh        Local package and signature
  build.sh              Local build, sign, and launch
  release.sh            Local release archive and update manifest
  _package_common.sh    Shared packaging logic for build/release
website/                Project homepage static files
dist/
  AIUsageBoard.app        Local test app bundle
```

See the [architecture guide](docs/architecture.md) for layering, data flow, and validation.

## License

[MIT](LICENSE)

</details>
