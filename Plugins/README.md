# AIUsageBoard 用量插件

| 卡片 | 用量来源 | 显示内容 |
| --- | --- | --- |
| Gemini | 专用资料中登录的 Gemini App 官方用量页与 Google One 套餐页 | 套餐、5 小时和每周已用百分比，以及重置时间 |
| Antigravity | 当前登录的官方 AGY CLI | 读取已登录账号的套餐、各模型组的 5 小时和每周用量与重置时间 |
| Grok Build | 原 Cursor 月度套餐默认使用本机已登录的 `cursor-agent`。统一订阅使用专用网页。 | 月度两个模型池及有上限的按量支出，或统一订阅的共享周用量 |
| Grok Bot | 已登录的 Grok Bot 桌面端记录，或专用 Cursor 网页会话 | 已用周额度、下次重置时间、网页提供的可用重置卡 |

Grok Build 卡片从 Cursor CLI 的用量面板读取套餐名称和月度重置日期。两个原 Cursor 模型池用黄色显示本月用量，共享周额度用蓝色。所有用量条的实色段都表示已用。灰条按已用预算填充，右侧数字显示剩余金额。DeepSeek 按插件设置中的参考额度计算实色段，余额取自账户接口。

## 重置卡

点击 Claude 卡片的「联网更新」可读取账户提供的额度重置卡。读取到的卡会显示名称和到期时间，本地刷新沿用同一账号上次读到的可用记录。

智谱卡片使用已配置的个人编程套餐密钥读取 5 小时和周重置卡。ZCode 使用同一个智谱个人编程套餐时，可在这张卡片查看对应的库存。

点开卡片里的「重置卡」可看每张卡的名称和到期时间。MiniMax 优先使用你在设置中选择的清单，也能读取本机 MiniMax Code 上次缓存的官方卡片列表。摘要中的记录时间对应这份清单。在 MiniMax Code 的用量设置里查看重置卡后，本地版会在插件下次刷新时读取新的缓存。

## Gemini 首次登录

在 Finder 中双击 **登录 Gemini 账户.command**。工具会先用已保存的专用 Chrome 会话验证额度，需要登录时会打开 Gemini。也可以从终端运行已安装的入口。

```sh
"$HOME/Library/Application Support/UsageBoard/plugins/登录 Gemini 账户.command"
```

1. 用需要查询额度的 Google 账号登录。看到 Gemini 用量后，关掉专用 Chrome 的最后一个窗口即可。工具会让这个 Chrome 进程正常退出并保存登录状态。
2. 看到「Gemini 后台读取成功」后，可以点 Gemini 卡片的刷新按钮，或等下一次自动刷新。上次关窗后如果操作中断，再次双击同一个命令便会接续验证。

Gemini 沿用 `~/Library/Application Support/UsageBoard/quota-profiles/gemini/` 下的专用资料。多 Google 账号时，Gemini 设置中的序号对应这份资料中的账号顺序，留空即使用默认账号。

## 日常使用

网页来源在查询时短暂运行无界面的 Chrome 进程。可以完全退出平时使用的 Chrome。登录过期时，卡片会保留上次成功的数字和采样时间，并显示「待登录」。网络暂时不可用时显示「上次记录」。首次设置前还没有历史记录的卡片会显示相应提示。

Antigravity 使用 `agy -p /usage --output-format json`。插件为查询和套餐探测单独设置非交互环境，拦截后台调用浏览器的请求，不影响终端中的手动登录。断网时保留上次记录。若显示“待登录”，请先检查网络，必要时在终端运行 `agy` 完成登录，再手动刷新。插件会查找单独安装的 CLI 和 Gemini.app 自带的 agy。若两者登录了不同账号，在插件设置中选择所需的 agy 可执行文件。

套餐名也可以从 `agy` 状态栏的结构化数据读取。Gemini 和 Antigravity 在核对登录账号后，可以采用 Antigravity IDE 最近保存的当前套餐。Gemini 还会从官方用量页和 Google One 尝试读取套餐。

Grok Build 默认使用「原 Cursor 月度（本机 CLI）」。可以用 `~/.local/bin/cursor-agent status` 检查账号，用 `~/.local/bin/cursor-agent login` 登录。每次刷新在无窗口终端中选择 `cursor-agent` 内置的 `/usage` 命令。卡片沿用 CLI 显示的百分比精度，Auto 对应 Grok Build 模型，API 对应其他模型。CLI 给出重置日期时，卡片显示月和日。它在 AIUsageBoard 缓存下的专用空目录中运行。

如需网页提供的小数百分比和精确重置时间，可以选择「原 Cursor 月度（专用网页）」。使用 The X Subscription 时选择「统一订阅（共享周额度）」。如果旧版设置页仍显示两个选项，点击插件脚本路径旁的「重新加载元数据」，再保存。保存网页来源后，可在终端单独设置 Grok Build 的网页登录。

```sh
cd "$HOME/Library/Application Support/UsageBoard/plugins"
/usr/bin/python3 -B -m usageboard_support.login grok-build
```

## Grok Bot

Grok Bot 可以直接使用桌面端上次保存的周用量。先在 Grok Bot 打开账号菜单，看到周用量后，回到 AIUsageBoard 刷新 Grok Bot 卡片即可。插件保留桌面端采样时间。若有多个有效账号缓存，可在插件设置指定对应文件。

查询重置卡时，在插件目录运行下面的命令，用 Grok Bot 使用的账号完成 Cursor 网页登录，然后在专用窗口按 ⌘Q。后续刷新会读取这个网页登录账号的周用量和可用重置卡。网页提供到期时间时，卡片也会显示到期时间。

```sh
cd "$HOME/Library/Application Support/UsageBoard/plugins"
/usr/bin/python3 -B -m usageboard_support.login grok-bot
```

## 从终端读取

读取 AIUsageBoard 最近一次成功刷新的快照只需要本地文件。JSON 中的 `updatedAt` 保留采样时间。每张卡片的刷新间隔可在 AIUsageBoard 的插件设置中调整。

```sh
cd "$HOME/Library/Application Support/UsageBoard/plugins"
./gemini-usage-plugin.py --cached
./grok-build-usage-plugin.py --cached
./grok-bot-usage-plugin.py --cached
./antigravity-usage-plugin.py --cached
```

去掉 `--cached` 会尝试后台查询。使用 `--live` 可以要求本次必须读到新数据，失败时返回 JSON 错误。Grok Build 默认通过本机 Cursor CLI 查询月度额度。月度网页来源传 `--usageboard-param PLAN_VIEW=legacy-web`，统一订阅周额度传 `--usageboard-param PLAN_VIEW=weekly`。多 Google 账号可传 `--usageboard-param ACCOUNT_INDEX=1`。

## 在另一台 Mac 上安装

1. 打开 AIUsageBoard 后，四个扩展插件脚本、`usageboard_support` 文件夹和 `登录 Gemini 账户.command` 会出现在「打开插件文件夹」指向的目录。手动安装时，将对应脚本和 `usageboard_support` 一起复制到 `~/Library/Application Support/UsageBoard/plugins/`。
2. 在 AIUsageBoard「设置 → 插件」中添加需要的 Python 文件，启用后刷新。插件使用 macOS 的 Python 3 标准库。
3. Grok Build 月度 CLI 来源需要支持内置 `/usage` 的 Cursor Agent。选择 Grok Build 网页来源时，使用上面的终端命令设置专用 Chrome。Antigravity 使用已登录的 agy 1.1.11 或以上版本。

## 官方参考

- 插件协议与设置见 [AIUsageBoard 插件编写说明](../Resources/PluginAuthoringGuide.html)。
- Gemini App 的额度规则和用量入口见 [Google 帮助](https://support.google.com/gemini/answer/16275805)。
- Antigravity 的模型组与周期见 [Google Antigravity 用量命令](https://antigravity.google/docs/cli/commands/usage/)。
- 新旧 Grok Build 套餐的计量方式见 [Grok 用量与限额](https://grok.com/help/models-and-usage/usage-limits)。
- Grok Bot 的周额度和重置卡见 [Grok Bot 使用量与账单](https://docs.grok.com/grok-bot/settings-and-notifications#usage-and-billing)。
- Chrome 的后台运行方式见 [Chrome Headless 文档](https://developer.chrome.com/docs/automation-and-testing/headless)。
