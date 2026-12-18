# AIUsageBoard

[English](README_EN.md) · [原版 UsageBoard v1.0.13](https://github.com/marsmay/UsageBoard/tree/v1.0.13) · [项目仓库](https://github.com/Wang-Kaijun/AIUsageBoard)

AIUsageBoard 2.0.7 是基于 UsageBoard 开发的 macOS 菜单栏应用，用于集中查看 AI 服务的订阅额度、余额和重置时间。

## 更新频道

在「设置 → 通用 → 更新频道」选择稳定版或测试版。新安装和从旧版升级的用户默认使用稳定版。测试版频道同时接收较新的预发布版本和正式版本。切换频道会立即在后台检查更新，切回稳定版不会降级。也可以在「设置 → 关于」手动检查更新。

## 界面预览

<table>
  <tr>
    <td><img src="website/assets/dashboard-light.png" alt="AIUsageBoard 浅色分组面板" width="420" /></td>
    <td><img src="website/assets/dashboard-dark.png" alt="AIUsageBoard 深色分组面板" width="420" /></td>
  </tr>
  <tr>
    <td align="center">浅色模式</td>
    <td align="center">深色模式</td>
  </tr>
</table>

预览使用示例额度。卡片采用紧凑布局和等长用量条，窗口足够宽时将额度成对排列。绿色代表 5 小时额度，蓝色代表周额度，黄色代表月额度，灰色代表按量预算或余额。亮段表示已用，余额数字显示实际剩余金额。卡片顶部显示服务标志和套餐，支持重置卡的服务可展开查看到期时间。

| 服务 | 本版的读取方式 |
| --- | --- |
| Claude | 自动刷新只读本机已有的额度和采样时间。点击卡片的「联网更新」可查询最新额度和重置卡。 |
| Gemini | 专用 Chrome 会话读取官方用量页。登录后关掉最后一个专用窗口即可，后续刷新在后台运行。 |
| Antigravity | 读取已登录的 agy 用量报告。Gemini 和 Claude/GPT 两组模型分别展示 5 小时和每周已用额度。 |
| Grok Build | 默认使用本机 Cursor Agent 的月度用量。插件设置也支持月度网页数据及统一订阅共享周额度。 |
| Grok Bot | 读取桌面端周用量和重置时间。专用网页登录后也可查询可用重置卡。 |
| 智谱（ZCode） | 显示套餐、用量，以及账户可用的 5 小时重置卡和周重置卡。 |
| Codex、Kimi、MiniMax 等 | 显示数据源提供的额度和套餐信息。Codex 可显示可用重置卡，MiniMax 支持本地重置卡清单。 |

Claude、Codex 和智谱的设置中已移除走势图统计周期。各额度窗口的重置时间随服务数据刷新。

## 构建与使用

需要 macOS 13 或更新版本、Swift 6.2 或更新工具链，以及用于运行插件的 Python 3。

```sh
bash scripts/build-local.sh
```

构建产物是 `dist/AIUsageBoard.app`。将它复制到「应用程序」后打开即可。本地版沿用 `~/Library/Application Support/UsageBoard/` 的配置。此脚本在本地打包和签名。更新源可通过 `UB_UPDATE_CHECK_URL` 配置。

Gemini、Antigravity、Grok Build 和 Grok Bot 随本地版提供。启动应用后，在「设置 → 插件」中点「打开插件文件夹」即可找到这些脚本和 Gemini 登录工具，然后用「＋」添加需要的插件。各数据源和登录步骤见[扩展插件说明](Plugins/README.md)。

```sh
python3 -B -m unittest discover -s Tests/PluginTests
swift test
```

<details>
<summary>详细使用与开发说明</summary>

## 功能特性

- 菜单栏常驻，点击图标打开面板；分组 / 标签页两种布局；在“设置 → 插件”列表中拖拽排序，面板按该顺序展示。
- 进度条按用量自动切色；支持百分比或数字占比、重置时间和订阅套餐徽章。
- Token 统计图支持折线 / 堆叠直方图切换。
- 手动刷新、定时刷新（每个插件独立间隔）和单卡片刷新；系统休眠时暂停定时刷新，唤醒后继续。
- 插件数据按 `stateID` 缓存到磁盘，启动即展示上次成功数据；插件返回 `{"error": "…"}` 时错误直接显示在卡片内容区。
- 插件参数表单由脚本元数据自动生成，支持分段控件、目录和文件选择器；新插件默认不启用，启用前校验必填参数；切换设置栏目保留插件草稿，关闭设置窗口时询问保存、放弃或取消，移除插件需确认。
- 浅色 / 深色 / 跟随系统主题，切换即时生效；内置插件图标离线可用并随主题切换。
- 中英文界面；设置输入框支持标准编辑快捷键（⌘Z / ⇧⌘Z / ⌘X / ⌘C / ⌘V / ⌘A）。
- 支持开机启动。配置更新源后，后台每 6 小时检查更新，新版本在弹层顶部以更新图标提示，在非模态面板中下载安装。
- 退出时等待配置保存，超过 5 秒取消本次退出，保存完成后可再次退出。

## 安装

从 [GitHub Releases](https://github.com/Wang-Kaijun/AIUsageBoard/releases) 下载发行包，解压后将 `AIUsageBoard.app` 放入「应用程序」。也可以运行 `bash scripts/build-local.sh` 从源码构建。

安装后，在「设置 → 插件」中添加并启用需要的插件。

## 内置插件

| 插件 | 脚本 | 用途 |
| --- | --- | --- |
| 智谱 | `glm-usage-plugin.py` | 查询智谱 / ZAI Coding Plan 用量和统计 |
| Claude | `claude-usage-plugin.py` | 查询 Claude 订阅用量和统计 |
| Codex | `codex-usage-plugin.py` | 查询 OpenAI Codex CLI 用量和统计 |
| MiniMax | `minimax-usage-plugin.py` | 查询 MiniMax Coding Plan 用量 |
| DeepSeek | `deepseek-usage-plugin.py` | 查询 DeepSeek 账户余额 |
| Kimi | `kimi-usage-plugin.py` | 查询 Kimi Code 用量和会员共享月额度 |
| Tavily | `tavily-usage-plugin.py` | 查询 Tavily Search 月度用量 |
| Command Code | `commandcode-usage-plugin.py` | 查询订阅的 5 小时、周和月度用量 |

插件源码见 [Resources/BundledPlugins](Resources/BundledPlugins)，共享公共模块 `_common.py`，打包后位于 `Contents/Resources/Plugins/`。内置图标见 [Resources/icons](Resources/icons)，light/dark 两套离线可用并随主题切换，配置中的 `icon` 使用资源相对路径（如 `icons/light/kimi.png`）。

各插件说明：

- **智谱**：使用国内站 API，兼容智谱和 ZAI 的 Coding Plan Key；`STAT_PERIOD` 支持 `none` / `7d` / `15d` / `30d`，选 `none` 关闭统计查询和图表。
- **Claude**：通过 OAuth API 查询订阅用量；`PLAN` 选 `none` 时跳过 API 仅返回本地 JSONL 统计，与统计周期均选 `none` 时卡片显示"暂无用量数据"；本地 token 统计按 input、output、cache creation、cache read 实际消耗求和。会话记录按消息 ID 与请求 ID 去重；缺少请求 ID 时，按消息 ID 与会话合并流式内容块，时间戳不同不代表独立请求；同一 sidechain 重放只计一次，优先保留主记录，否则采用 token 总量较大的完整 usage。`CLAUDE_ONLY` 过滤第三方模型；`DATA_DIR` 指定数据目录（默认 `~/.claude`）；`STAT_PERIOD` 同上。
- **Codex**：`AUTH_FILE`（默认 `~/.codex/auth.json`）与 `DATA_DIR`（默认 `~/.codex`）相互独立，修改统计目录不影响认证路径；列出账号当前可用的额度重置卡，与用量并行查询，减轻网络延迟导致的卡片缺失，查询失败不影响用量显示；`STAT_PERIOD` 同上。
- **DeepSeek**：`LIMIT` 设置余额展示上限，进度条按余额占上限比例着色。
- **Command Code**：5 小时和周用量来自订阅窗口；月上限按周上限的两倍估算，月已用按上限减订阅余额计算，充值余额不参与。缺少有效周上限时省略月项。
- **Kimi** 根据接口返回的项目显示 5 小时用量、周用量和共享月用量。月用量已包含 Kimi Code 及其他会员功能的消耗，重置时间按订阅周期显示。若 Code Key 只返回短期用量，在「设置 → 插件 → Kimi」点「登录 Kimi」。在专用 Chrome 窗口登录与 Key 相同的账号，看到会员用量后关闭窗口。此后插件会等待 Kimi 网页自动续期，再查询月用量。会员查询暂时失败时，插件显示同一 Key 在本订阅周期的上次记录，并标注「缓存」。若卡片提示「月额度需登录」，请再次登录。

### 本地统计与 Claude classifier

Claude / Codex 从本地日志统计，智谱图表数据来自 API。三者使用独立版本的统计缓存；旧缓存升级时重建近 30 天数据，随后增量更新。统计缓存写入失败时保留旧文件。

Claude classifier 统计无需接收服务：使用 `AUTOMODE_DECISION_LOG=1 claude` 启动 Claude Code，或在用户级 `~/.claude/settings.json` 的 `env` 中加入 `"AUTOMODE_DECISION_LOG": "1"` 后启动新会话。Claude 会向首次写日志时的工作目录追加 `.automode_decisions.jsonl`；插件从 `DATA_DIR/projects` 会话记录的 `cwd` 自动发现这些文件，读取本地 classifier 的实际四类 token，并合并到同名模型，不增加图表后缀。无需单独指定日志目录；依赖正常保存的会话记录，`--no-session-persistence` 会话的目录可能无法自动发现。不要提交决策日志，可加入项目的本地 Git 排除规则。

该开关已在 Claude Code 2.1.280 实测，但属于内部接口，升级后可能变化。只能统计启用后的记录；服务端 classifier、缺少实际 usage 的记录不追加，避免与主请求重复计数。两阶段及部分重试已包含在决策总量中，不再重复相加；模型回退时总量可能归到最终模型。日志无请求 ID，不按相同内容去重，只对指向同一文件的路径去重；不要在扫描范围保留日志副本。读取时跳过损坏行及尚未追加完成的末行。classifier 每次独立汇总近 30 天，删除日志后对应统计会消失。

本地统计不等于提供商账户总量：提示建议等后台请求可能不写入普通消息记录，其他设备或客户端也可能使用同一账户。插件会用 JSONL 的 `cost-state` 会话累计快照补齐可确认的后台用量：会话起点、所有消息及文件修改时间必须在同一天，扣除主会话和子代理已计入的 token，配置模型名需能对应到日志模型。若存在同模型同日 classifier 日志，则保留原统计以避免重复；跨日、过期、日期不明，或消息缺时间、记录损坏、子代理不可读的快照不补入。快照补差每次独立计算，不写入会话缓存，也不要求 app 常驻。

统计解析参考 [ccusage](https://github.com/ccusage/ccusage) 和 [CodexBar](https://github.com/steipete/CodexBar)。去重、累计增量、缓存与补差边界见[架构说明](docs/architecture.md#33-token-统计与缓存)。

没有明确边界的 Codex 累计重置、跨文件复制历史，以及未落盘的后台调用仍可能造成差异，不通过估算补齐账户总量。

## 插件开发

推荐使用 Python 脚本。主程序执行 `.py` 插件时使用：

```text
/usr/bin/env python3 /path/to/plugin.py --usageboard-param KEY=value --usageboard-param USAGEBOARD_LANGUAGE=zh-Hans
```

约束与行为：

- 默认超时 15 秒；stdout 上限 8 MiB，stderr 保留前 64 KiB；超时、取消或超限终止插件进程组（先 SIGTERM，最多 1 秒清理后 SIGKILL），插件不能依赖后代在运行结束后存活。
- 禁用 Python 字节码缓存，避免修改 app 包。
- 退出码非 0、被 SIGKILL 强制终止或 stdout 非法 JSON 显示为插件错误；触发执行时限后在 SIGTERM 宽限期内自行退出的进程仍按实际退出码处理，取消始终视为失败；也可以退出码 0 输出 `{"error": "错误信息"}` 报告失败，错误显示在卡片内容区。
- `USAGEBOARD_LANGUAGE` 为保留参数（`zh-Hans` / `en`），插件应按它直接返回对应语言的展示文本。

完整协议见随 app 打包的 [插件编写说明](Resources/PluginAuthoringGuide.html)。

### 参数元数据

在脚本前 80 行内放入完整的 `UsageBoardPlugin` JSON 注释块（含结束标记），AIUsageBoard 据此生成设置表单：

```python
#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "name": "Example",
#   "icon": "https://example.com/icon.png",
#   "description": "示例插件",
#   "description@en": "Example plugin",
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

- 参数类型：`string`、`secret`、`integer`、`boolean`、`choice`、`directory`、`file`。`choice` 优先显示为分段控件（宽度不足回退菜单）；`directory` / `file` 显示路径输入框和对应选择器。
- 展示字段支持 `@zh-Hans` / `@en` 多语言后缀（如 `name@en`、`label@zh-Hans`、`placeholder@en`），当前语言对应字段缺失或为空时回退基础字段。

### 读取参数

内置插件复用 `_common.py`（独立用户插件需在脚本同目录提供该模块，或参考编写说明中的独立实现）：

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

    items = []  # 在此调用 API 并构造实际用量项目
    return success(items)

if __name__ == "__main__":
    sys.exit(main())
```

`_common.py` 提供参数解析（`parse_usageboard_params`）、语言检测（`app_language`）、翻译工厂（`make_translator`）、输出函数（`success` / `failure`）、颜色与状态计算（`color_for` / `status_for` / `numeric`）、不跟随重定向的 JSON 请求（`fetch_json`）、统一错误分类（`run_query` / `handle_http_error` / `handle_url_error`）与 API Key 清洗（`require_api_key`），完整函数列表见源码。

### 返回数据格式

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

失败时：

```json
{ "error": "API Key 无效，请检查配置" }
```

字段摘要（完整字段细节见插件编写说明）：

- `updatedAt` 与 `items[]`：必填；`used` / `limit` / `displayStyle`（`percent` 或 `ratio`）/ `resetAt` / `status` / `color` 控制用量行展示，未指定颜色时按进度切色（<60% 蓝、60%–<80% 黄、80%–<100% 橙、100% 红）。
- 内置 `_common.color_for` / `color_for_pct` 显式返回颜色，阈值为 <60% 蓝、60%–<80% 黄、80%–<90% 橙、≥90% 红，覆盖 App 的默认切色；DeepSeek 按剩余余额使用独立规则。
- `badge` / `badgeColor`：可选标题徽章；`badgeColor` 支持 `blue`、`orange`、`gray`（或 `grey`）、`indigo`、`purple`、`teal`、`green`、`red`、`yellow`，缺省时按徽章文字匹配预设档位。
- `credits`：可选配额重置卡数组，只应包含当前可用的卡，查询失败时省略该字段。
- `chart`：可选 token 统计图，`kind: "line"` 按时间桶给出模型分段；折线 / 直方图展示由全局 `chartMode` 决定，数据为空时可用 `chart.message` 提示。
- `error`：可选顶层错误；存在且非空时本次运行视为失败，错误文本显示在卡片内容区。

## 运行时目录

```text
~/Library/Application Support/UsageBoard/
```

- `config.json`：主配置文件（含插件参数），以仅当前用户可读写权限（0600）保存；`secret` 参数仅隐藏表单输入，仍以明文保存并通过命令行传递。
- `plugins/`：用户插件目录，添加插件时文件选择器默认打开这里。
- `states/`：主程序保存的插件成功快照缓存。
- `plugin-caches/`：智谱统计缓存，按 API key 的哈希前缀区分；Claude / Codex 的增量统计缓存另存于各自 `DATA_DIR/.usageboard-chart-cache.json`。

启动时向 `plugins/` 创建内置插件的同名符号链接（`_` 开头的内部模块除外），来源为 app 包内 `Contents/Resources/Plugins/`（开发时回退项目 `Resources/BundledPlugins/`）；同名普通文件保留，已有链接随 app 位置更新。将链接替换为独立脚本即可自定义内置插件。

`icon` 兼容 HTTP(S) URL、绝对路径、`file://` URL 和资源相对路径；相对路径以 app 的 `Contents/Resources/` 为根（开发时以当前目录 `Resources/` 为根），`icons/light/` 路径在深色主题下优先加载同名 `icons/dark/` 文件，缺失回退 light，加载失败显示名称首字母占位。远程图标限制为 2 MiB、10 秒无进展超时和 20 秒总时限（仅传输字节，不含解码后像素内存），超量或失败保留占位图。

更新替换和语言重启脚本的错误日志位于 `~/Library/Logs/AIUsageBoard/relauncher.log`，可用于排查退出后未重新打开等问题。

## 配置文件

主配置在启动时读取，不监视文件变化。手动编辑前先退出应用，避免运行中的配置保存覆盖修改，编辑后重新启动。优先通过设置界面修改配置。

主配置 JSON 结构：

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
        "description": "示例插件",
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

- `overviewDisplayMode`：`grouped` / `tabs`；`chartMode`：`line` / `bar`（旧配置缺失回退 `line`）；`theme`：`light` / `dark` / `system`（缺失按 `system`），切换立即生效并持久保存。
- `language`：`zh-Hans` / `en`，重启后生效；`launchAtLogin` 控制开机启动；`updateChannel` 为 `stable`（默认）或 `beta`，`showUpdateBadge` 控制主界面是否显示新版本更新图标（缺失按 `true`）。
- `plugins[].stateID` 是持久化缓存 ID；在设置中保存脚本路径、参数或 metadata 变更时重新生成，启动重载 metadata 或直接编辑 JSON 不触发轮换。
- `plugins[].executablePath` 使用实际文件路径，不展开 `~` 或 shell 表达式，建议通过文件选择器填写。
- `plugins[].enabled` 为 `false` 时不执行插件。设置中新增插件默认禁用，但 JSON 缺失该字段时按 `true` 解析，手写配置应显式填写。
- `plugins[].refreshIntervalSeconds` 缺失时为 300 秒；设置保存和运行时调度的下限均为 5 秒。
- `plugins[].metadata` 通常由脚本头部注释块解析生成；`plugins[].parameterValues` 保存设置页填写的参数。

## 构建与测试

开发需要 Xcode 和 Swift 6.3 toolchain：

```bash
swift build                                 # Debug 构建
swift test                                  # Swift 测试
python3 -m unittest discover -s Tests/PluginTests -q      # 插件测试（使用临时数据与网络替身，不需要真实凭据）
swift build -c release                      # Release 构建
bash scripts/build.sh                       # 本地构建、签名并启动 dist/AIUsageBoard.app
```

`scripts/build-local.sh` 只构建并签名 `dist/AIUsageBoard.app`。`scripts/build.sh` 先等待正在运行的新应用退出，打包后启动。两个脚本默认使用版本 `2.0.7`，并支持通过第一个参数指定版本。可用 `UB_UPDATE_CHECK_URL` 配置更新源。

## 发布

小修复默认先发测试版。推送代码后，在与 GitHub 主分支一致的干净工作区中使用已登录的 GitHub 命令行工具发布。仅在准备正式发布时显式传入 `stable`。

```bash
bash scripts/publish.sh 2.0.8 "修复说明"
# 测试通过，确认发布稳定版后再执行下一行
bash scripts/publish.sh 2.0.8 "正式发行说明" stable
```

发布脚本会创建 Apple 芯片、Intel 和通用版三个安装包及更新清单。测试版使用 `v版本号-beta.构建号` 标签并标记为预发布，不会替换旧客户端使用的最新稳定版。需要仅在本地打包时使用以下命令。

```sh
bash scripts/release.sh 2.0.7 "<更新说明>"
```

省略版本参数时，脚本使用项目的默认版本 `2.0.7`。产物为 `dist/AIUsageBoard-2.0.7.zip` 和 `dist/version.json`。发行包对应 [AIUsageBoard 的 GitHub Releases](https://github.com/Wang-Kaijun/AIUsageBoard/releases)。发行说明可以作为第二个参数传入，省略时取最近的 Git 标签之后的提交记录。

## 项目结构

```text
Sources/
  AIUsageBoardCore/       配置、模型、插件执行、缓存、更新等核心逻辑
  AIUsageBoardApp/        SwiftUI + AppKit macOS app
Tests/
  AIUsageBoardTests/      Core XCTest
  AIUsageBoardAppTests/   Store、主题、语言、图标与布局 XCTest
  PluginTests/          Python 插件测试
  ScriptTests/          隔离的发布脚本测试
Resources/
  BundledPlugins/       内置 Python 插件
  icons/                插件 light/dark 本地图标
  PluginAuthoringGuide.html
  AIUsageBoard.icns
scripts/
  build-local.sh        本地构建和签名
  build.sh              本地构建、签名、启动
  release.sh            本地发行包和更新清单
  _package_common.sh    build/release 共用打包逻辑
website/                项目主页静态文件
dist/
  AIUsageBoard.app        本地测试 app bundle
```

开发分层、数据流与验证规范见 [架构说明](docs/architecture.md)。

## 许可证

[MIT](LICENSE)

</details>
