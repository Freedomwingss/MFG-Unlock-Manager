# MFG Unlock Manager · v1.1.8

给 Steam 游戏一键安装 / 卸载 **MFGAdaUnlock-RenoDx**（RTX 40 系解锁 DLSS 3×–6× 多帧生成）的本地工具，Web 界面。

## 功能

- **全盘扫描 Steam 库**：先读注册表（HKLM/HKCU）、再读 `libraryfolders.vdf`，最后扫所有盘符的常见位置与任意顶层目录，不依赖固定盘符
- **只在首次启动扫一次盘**：结果存成快照，之后每次打开直接读快照（1.8 秒出界面），不再读硬盘。装了新游戏或想刷新时点「扫描」
- **环境体检**：检查系统、显卡驱动、窗口环境、网络、Steam 库、磁盘空间，缺什么直接给下载入口
- 游戏名**中文**显示，每行带从 exe 提取的**游戏图标**
- 按图形组件判定**能否解锁**，默认只列出能解锁的游戏（「可解锁 / 已安装」两个分类）
- **一键装全套**：DLSS-G 升级（需要时）+ ReShade 精简宿主（缺失时）+ 最新解锁插件
- **一键卸载**：插件和 ReShade 宿主一起清掉（移入备份，可恢复）
- 字体三档滑块：0.75× / 1.0× / 1.25×（带刻度，只能停三档），图标与布局一起缩放
- 扫不到的游戏可**手动添加**（选目录即可）
- **一键运行诊断**：只针对**当前选中的游戏**，输出 `桌面\MFG-诊断报告.txt`（每次覆盖，只留一份）。重点是运行状态——解析 ReShade.log 判断注入是否成功、插件是否被加载、有无报错行；再给出崩溃转储、Windows 应用错误日志、部署状态和针对性建议。**进游戏跑一次再生成**才有意义
- **悬停提示**：鼠标停在徽章、按钮、滑块、游戏行上会浮出小气泡，说明这个模块干什么、数据从哪来
- 卸载只把文件移入备份目录，可恢复

## 运行

双击 `MFGUnlockManager.exe` 即可，不需要装 Python 或 .NET。

窗口是**自己的原生窗口**（pywebview + WebView2）：标题栏和任务栏图标都是本程序的，不依赖浏览器。若原生窗口初始化失败，会自动退回 Edge `--app` 或默认浏览器。

关掉窗口后本地服务自动退出。程序数据都在 exe 旁边的 `data\` 目录（便携式，不写注册表和 AppData）。

## 环境要求

| 项目 | 要求 | 不满足会怎样 |
|---|---|---|
| Windows | 10 / 11 64 位 | 无法运行 |
| 显卡 | NVIDIA RTX 20 系及以上 | 插件无意义（驱动层面限制） |
| NVIDIA 驱动 | 建议最新版 | 旧驱动可能拿不到 3×–6× 选项 |
| 浏览器 | Edge 或 Chrome | 自动退回默认浏览器标签页 |
| 网络 | 能访问 GitHub / NVIDIA | 拿不到插件与 ReShade，需手动放置 |

左下角「体检」按钮会逐项检查这些，缺的项后面有下载按钮。

## 同步到 1.12.2 的部分

| 上游变化 | 管理器怎么处理 |
|---|---|
| release 现在有两个资产 | 解析时同时取 `*.addon64` 与 `*standalone*.dll`，各自记 size / sha256 |
| 单文件独立版（ReShade 核心 + 插件） | 右键「装成独立版（免 ReShade）」：按 `dxgi → winmm → dinput8 → version` 找空闲代理名，绝不覆盖已有 DLL，写进安装清单；卸载时按清单移除 |
| 悬浮面板（Ctrl+Home） | `[Panel] Window / WindowKey / WindowModifier` 纳入报告设置表 |
| DLSS-G 与 XeMFG DLSS-G 免重启切换 | `[DLSSG] LiveSwitch`、`StreamlineFolder`、`DlssFrameGenerationPreset` 纳入报告 |
| 面板会点名其它帧生成 mod | 扫描同目录 OptiScaler / dlssg-to-fsr3 / DLSS Enabler / Uniscaler，详情页与报告标黄 |
| 独立版日志 `MFGUnlock-Core.log` | 加入插件文件清单（卸载清扫 + 报告读取） |
| `MFGUnlock-Streamline` 可放在插件旁或上两级 | 安装仍写 exe 目录；上游会自己找 |

## 同步到 2.0–2.1.1 的部分

| 上游变化 | 管理器怎么处理 |
|---|---|
| 2.0：没有 DLSS 的游戏也能加帧生成 / DLAA（实验，走 FSR2/XeSS/画面估算） | 没有 DLSS/帧生成的 64 位游戏不再一律判「不支持」，新判定 `可试加帧生成（实验）`，归到「需额外设置」；理由写明步骤与限制 |
| 2.0：Streamline 目录新增两个文件（`sl.dlss.dll`、`nvngx_dlss.dll`，约 36 MB） | `STREAMLINE_FILES` 6 → 8；老用户 `n/8` 会提示补齐 |
| 2.1：32 位 DX9/DX11 游戏可跑（DXVK + `vulkan-1.dll` + `MFGUnlock-Helper64`） | 32 位游戏不再判「不支持」，新判定 `32 位 · 需 DXVK 方案`；右键或详情页「安装 32 位方案」自动下 `mfgunlock-32bit.zip`（8.4 MB）与 DXVK x32（18.7 MB），按导入表选 `d3d9.dll` 或 `d3d11.dll + dxgi.dll`；**同名文件已存在就中止不覆盖** |
| 2.1：`MFGUnlock32.log`、`MFGUnlock-Helper64` 目录 | 纳入卸载清单 |
| 2.1.1：更新后需与助手目录成套替换 | 管理器每次取最新 release，不存在混用 |

## 同步到 1.13 的部分（Reflex 2 Frame Warp）

- 上游 1.13 新增 Reflex 2 Frame Warp（D3D12 + Streamline，实验性、默认关），依赖 NVIDIA 签名的 `nvngx_latewarp.dll`。上游不提供该文件，我们也不提供：不能把 NVIDIA 的二进制打进 release 分发，且文件必须由 NVIDIA 签名。
- 管理器只做**本机状态检查**（`find_latewarp`）：按上游同样的顺序找 `[FrameWarp] RuntimePath` → exe 旁 → 各 Steam 库里的 THE FINALS；详情页与报告显示「开关 / 运行时是否找到」，报告给出获取途径。
- 新增读取的配置：`[FrameWarp] Enabled / RuntimePath / MaxDegrees / MaxLeadMs / KeepHud / Debug`、`[Panel] WindowScale`、`[MFGUNLOCK] EarlyLoad`。
- 文件清单补 `MFGUnlock-Core.ini`、`MFGUnlock-FrameWarp-trace.csv`，卸载时一并清理。

## 安装清单与卸载

`data\manifests\<hash>.json` 记录每次安装写了什么：

```json
{"path": "F:////...////Total War WARHAMMER III",
 "files": [{"p": "...\\renodx-mfgunlock.addon64", "b": ""},
           {"p": "...\\nvngx_dlssg.dll", "b": "...\\backup\\..._dlssg_...\\nvngx_dlssg.dll"}],
 "dirs": ["...\\MFGUnlock-Streamline"]}
```

卸载顺序：
1. ReShade 模块撤掉代理 dll 与 `ReShade.ini`。
2. 清单里**有备份**的文件：移走当前文件、把备份还原回去（游戏原本的 DLL 回来了）。
3. 清单里**没备份**的：直接移入本次备份目录（这些是本工具新增的）。
4. 清单里的目录（`MFGUnlock-Streamline`）整个移走。
5. Intel 两个 DLL：有 `.bak` 就还原 `.bak`，没有且插件还在（老版本安装）就移走。
6. 兜底清扫：`MFGAdaUnlock*`、`sl.log`、`MFGAdaUnlock-crash*.dmp`、`ReShade.log` / `ReShade64.log`、`ReShade.ini.bak`、`*.bak` 残留。

## 安装状态

列表里的状态分三种：`已安装最新版`、`已安装可更新`（都是蓝色标签，与其它状态同字号）、`未安装`（按判定显示）。

顶部三个徽章统一默认配色，版本号写成「当前版本 / 最新版本」，例如 。

## MFG 1.8–1.11 的三种帧生成方式

上游 1.10 把 **XMX 改名为 XeMFG DLSS-G**（XMX 是 Intel 矩阵单元的名字，不是生成器）。三种方式都在同一个 `renodx-mfgunlock.addon64` 里：

| 模式 | 生成帧 | 呈现与节拍 | 适用 |
|---|---|---|---|
| DLSS-G | NVIDIA 生成器 | NVIDIA DLSS-G | 40/50 系常规路线；20/30 系自 1.9 起实验性可用 |
| XeMFG | Intel XeFG 多帧模型 | XeFG 自己的呈现器 | 没有原生帧生成的游戏 |
| **XeMFG DLSS-G**（原 XMX） | Intel XeFG 多帧模型 | NVIDIA DLSS-G（Reflex / flip metering） | **有原生帧生成时官方推荐**，延迟最低、Alt+Tab 更稳 |

管理器检查 Intel 运行时（`libxess_fg >= 1.3.1.78`、`libxell >= 1.3.2.10`）是否在 **exe 目录**，详情页显示「XeMFG DLSS-G」状态。缺文件进游戏在插件面板点 **Install / update files** 补齐——游戏更新或 Steam 校验会覆盖这两个 DLL，**每次游戏更新后要重装一次**。

### 同步到 1.12 的部分

| 变化 | 管理器怎么处理 |
|---|---|
| DLSS 5 神经渲染（NR） | 只检测、不代下载：找 exe 目录的 `nvngx_dlssnr.dll`（或 `[DLSS5] RuntimePath`），详情页与报告给出运行时版本、面板开关状态、运行位置 |
| 需要重启才生效 | 详情页与建议里写明「开启后必须重启游戏」，D3D11 不支持 |
| 与其它 DLSS 5 插件互斥（`Coexist=0` 默认让位） | 扫描同目录 `*dlss5*` / `*dlssnr*` 的 addon64，标黄提示；报告单独一行 |
| `%LOCALAPPDATA%\MFGUnlock` 辅助文件 | 上游自己写，本工具不动、卸载也不删 |
| `[Diagnostics] ForceDRED=1`（设备丢失时记录未完成命令队列） | 报告检测到 device loss 后给出发给上游的步骤 |
| 面板键 `[DLSS5]` / `[Overlay]` / `[Adapters]` | INI 解析改成按段落取值（同名键 Enabled、Scale 等不会串段），报告按 `段落.键` 列出 |
| 1.12.1：`[DLSS5] Budget`（GPU 时间预算）、`Silhouettes`（轮廓让位） | 纳入报告设置表；`[Adapters] DlssSr` 一并显示，方便确认「无原生帧生成」的游戏有没有开 DLSS-SR 输入 |

### 同步到 1.11 的部分

| 变化 | 管理器怎么处理 |
|---|---|
| 20/30 系可跑 DLSS 帧生成（1.9，`PreAdaAdmission`） | 判定改为「支持 · 原生 3–6×」，并提示首次要启动游戏两次 |
| 插件需在游戏启动 Streamline 前加载（`LoadFromDllMain`） | 一键安装时直接写 `ReShade.ini` 的 `[ADDON] LoadFromDllMain=1`，省掉一次白跑 |
| 性能覆盖层（1.11，Shift+F10） | 报告最后一节「怎么看画面」给出开关与三档说明 |
| 自带 Streamline（1.10.1，`MFGUnlock-Streamline`） | 详情页与报告显示是否自带；卸载时连这个文件夹一起进备份 |
| 卡死 / 崩溃 / Streamline 日志（1.10–1.11） | 报告读取 `MFGAdaUnlock-hang.txt`、`MFGAdaUnlock-crash.txt`、`sl.log` 并给出对应建议 |
| 重复插件警告（1.9） | 扫描时列出同目录其它 `*mfgunlock*.addon64`，详情页标黄 |
| 「Add frame generation」（1.10） | 有 DLSS 超分/帧生成管线但缺帧生成的游戏，判定为「需强制帧生成」 |
| HAGS 必须开启 | 读注册表 `HwSchMode`，未开启在详情页与报告里标红 |

报告扫描的错误签名也跟着更新：FP16/scRGB HDR、Reflex not detected、GetCurrentBackBufferIndex、Streamline 1.x、「上次会话异常结束」误报等，各自给出一条处理建议。

## XeMFG DLSS-G 的一个坑

游戏内「超分输出分辨率」必须是 **100%**。自动 / 75% 这类非整档会让深度图与运动矢量的尺寸对不上，Intel 的模型每帧都拒绝，日志里是 `xmx execute failed: -4`、`xmx not generating: XeFG returned an error`（键名沿用旧名，1.11 也没改）。

## 判定含义

| 显示 | 含义 | 一键安装 |
|---|---|---|
| 支持 · 原生 3–6× | 有 310.x 的 `nvngx_dlssg.dll`，装完游戏里直接出 3×/4×/6×（20/30 系为实验性） | 可 |
| 需替换 DLSS-G | 有 DLSS 帧生成管线但 DLL 太旧/缺失 → 点「更新 DLSS-G」；1.10 起面板也能自带 Streamline | 可 |
| 仅 XeMFG 后端 | 只有 XeSS 帧生成，走 XeMFG 后端 | 可 |
| 需强制帧生成 | 有 DLSS 超分但没有帧生成 → 面板「Add frame generation」强制开启 | 可 |
| 不支持 / 50 系原生 | 不显示（已过滤） | — |

判定：找主程序（`platform\steam`、`Binaries\Win64` 优先，再按体积 + 名字相似度）→ 读 PE 版本 → 扫 `nvngx_dlssg.dll` / `sl.*.dll` / `libxess_fg.dll` / `nvngx_dlss.dll` → 结合显卡架构。

**OptiScaler**：`OptiScaler` 文件夹或名字带 optiscaler 的 DLL 存在 → 判定为「在用」，说明它与本插件互斥；只有 `OptiScaler.ini` / `OptiScaler.log` → 判定为「残留配置」，照常给判定结果，只在详情页提一句。

**列表标签**：原生支持（`full`，自带 DLSS-G）/ 需额外设置（`needdll`、`force`、`xemfg`）/ 手动添加（`config.json` 的 `manual` 里登记的目录，判定不限，不再重复出现在前两个标签）/ 已安装。手动添加与扫描结果按 `normcase(path)` 去重，同一目录不会出现两次。

**D3D11 提醒**：插件只支持 D3D12 / Vulkan。管理器解析 exe 的导入表，若只有 `d3d11.dll` 而没有 `d3d12.dll` / `vulkan-1.dll`，会在判定理由后附一句提醒。不做硬判定——UE5、RE Engine 这类引擎常把 `d3d12.dll` 延迟加载，静态导入里只看得见 d3d11。

## Streamline 2.14.16 运行库

上游 1.10.1 起提供「Install / update Streamline files」，但那是外部 CMD 助手：从 GitHub 拉 276 MB 的 SDK 包，国内常常几十分钟。

管理器自己实现了一份：
1. 并发试读 48 KB，挑最快的源（直连 / gh-proxy / ghfast / ghproxy）。
2. 读 zip 尾部 128 KB 定位中央目录，只解出 `bin/x64` 下需要的六个文件：`sl.interposer.dll`、`sl.common.dll`、`sl.dlss_g.dll`、`sl.reflex.dll`、`sl.pcl.dll`、`nvngx_dlssg.dll`，外加 `license.txt`。
3. 按 1 MB 切段、8 线程并发下载（实际传输约 5 MB），逐文件校验 CRC32 与解压后大小。
4. 写入 `<exe 目录>\MFGUnlock-Streamline`，同名旧文件先备份。

实测本机：4.8 MB / 33 秒（同样的网络拉完 276 MB 要半小时以上）。

## Intel XeSS 运行时

和 Streamline 同样的思路：从 [intel/xess](https://github.com/intel/xess) 最新 release 的 zip 里只取 `bin/libxess_fg.dll` 与 `bin/libxell.dll`（约 13 MB，整个包 73 MB），按 512 KB 分段、16 线程下载，解压后先校验 PE 版本（`libxess_fg >= 1.3.1.78`、`libxell >= 1.3.2.10`），再写入 exe 目录，同名旧文件改名 `.bak`。

一键安装时会先尝试「从游戏目录里找现成副本」，找不到才走下载。

## ReShade 精简宿主

不跑官方安装器，直接从 `ReShade_Setup_x.y.z_Addon.exe` 里解出内嵌的 `ReShade64.dll`（约 5 MB），改名为代理 dll（DX10/11/12 → `dxgi.dll`）放到 exe 目录，再写一份最小 `ReShade.ini`（效果搜索路径留空）。

**不装** shader / 预设 / 纹理 / 效果包 —— 画面零变化。同名 dll 被占用时自动换 `d3d12.dll`；纯 Vulkan 游戏无法这样部署，会明确提示。

## DLSS-G 更新

数据源是 DLSS Swapper 的公开 manifest（按官方 SDK 版本索引，带 md5）。下载单个 zip（约 3.7 MB）→ 解出 `nvngx_dlssg.dll` → md5 校验 → 备份原文件后替换到游戏原位置（找不到就放 exe 同级）。

## 下载加速

GitHub 直连在国内常只有十几 KB/s。1.1.6 起：

- 候选源：直连 + 8 个代理（`ghproxy.imciel.com`、`gh-proxy.com`、`ghfast.top`、`ghproxy.net`、`gh.llkk.cc`、`hub.gitmirror.com`、`github.moeyy.xyz`、`ghps.cc`），并发试读 128 KB 排序，结果缓存 3 分钟。
- `_segmented_fetch`：512 KB 一段、16 线程并发写同一文件的不同偏移；单段失败换源重试（最多 5 次）。
- **自适应换源**：整体速度低于 200 KB/s 且持续 4 秒，整个任务切到下一个源（已完成的分段作废重来，但不会卡死在慢源上）。
- 全部分段完成后校验大小与 sha256；分段路径失败退回单连接逐源兜底。

实测同一网络：12.7 MB 从 96 秒（0.12 MB/s）降到 27 秒（0.47 MB/s）。

## 文件位置

| 用途 | 路径 |
|---|---|
| 插件缓存 | `<程序目录>\data\cache\<版本>\` |
| ReShade 与 dll | `<程序目录>\data\reshade\` |
| DLSS-G 缓存 | `<程序目录>\data\dlssg\` |
| 图标缓存 | `<程序目录>\data\icons\` |
| 卸载备份 | `<程序目录>\data\backup\<时间>_<游戏>\` |
| 配置 | `<程序目录>\data\config.json` |

## 注意

- 只用于**单机**。改内存会被反作弊判定，联机前卸载。
- ReShade 的 add-on 版是未签名构建，SmartScreen / 杀软可能提示。
- DLSS OTA 更新后可能需要更新插件版本（工具每次安装都取最新 release）。
- 游戏内有倍率选项用游戏内的；只有开关时按 `Home` → MFG Unlock 面板设 `Force frame multiplier`。

## 主程序识别

按「名字匹配目录名 > UE 的 `-Shipping` > `Binaries/Win64` > 体积」打分，避免把画质模组的安装器误判成游戏主程序（例如 STALKER 2 目录里的 `PRZ_PHOTOREALISTIC ZONE.exe`）。

分析结果带 `CACHE_VERSION`，识别逻辑更新后旧缓存自动失效并重扫——升级版本后不用手动清缓存。

手动添加游戏用 Windows 原生的现代文件夹选择框（`IFileOpenDialog`）。

## 界面风格

深色 Fluent 设计（对齐 WinUI 3 应用观感）： 底、半透明圆角面板、4px 圆角控件、Segoe UI Variable、选中行左侧 accent 竖条、Win11 强调色 。

 下另有一个 WebView2 无边框宿主（C#，Mica + 自绘标题栏），已能编译运行，但高 DPI 下窗口尺寸被系统虚拟化（150%）导致布局异常，暂未启用。设环境变量  可试用（需先打包  目录）。

## 位置

整个程序和它的数据都在 ：exe、（插件缓存、ReShade、备份、图标、config.json）、源码。**不写 C 盘**。

唯一例外是 Edge 的窗口 profile（，纯英文路径，Edge 对中文目录不稳），也不需要可删。

## 界面承载方式

界面是 HTML/CSS/JS（Web UI），但**不需要用户开浏览器**：启动时用系统里的 Edge/Chrome 以 `--app=URL` 打开一个无地址栏、无标签栏的独立窗口，任务栏里就是一个应用窗口。关窗后靠心跳（45 秒无请求）自动退出，也可点「退出」立即结束。

之所以没用 pywebview：它依赖 `pythonnet`，而 `pythonnet` 目前没有 Python 3.14 的预编译 wheel，装不上。若要彻底不依赖系统浏览器，下一步是用 WebView2 + 一个 C# 宿主（约 100 行），把窗口换成自绘的；体积 +~10 MB。

## 源码结构

```
mfgunlocker_web.py  Web 版入口（当前发布形态）
mfg_web.py          HTTP 服务 + JSON API + 后台任务
web/index.html      单页界面（内联 CSS/JS）
mfg_core.py         扫描 / 判定 / GitHub / 下载 / 安装 / 卸载
mfg_reshade.py      ReShade 版本探测 / 解包 / 精简部署
mfg_dlssg.py        DLSS-G 清单 / 下载 / 替换
mfg_names.py        目录名 → 中文名
mfg_icons.py        exe 图标提取 + PNG 编码
mfgunlocker.py + mfg_ui.py   tkinter 版（旧，保留备用）
tools/              开发用：截屏、UI 冒烟测试
```

## 构建

图标由 `tools/make_icon.py` 生成（深色圆角底 + 三个递增三角，表示多帧倍增），输出 `tools/assets/icon.ico`（含 16/24/32/48/64/128/256 七种尺寸）。

版本号写在 `VERSION`，每次改动递增末位：

```bash
python tools/bump_version.py --bump     # 1.0.0 -> 1.0.1，同时刷新 version_info.txt

python -m PyInstaller --noconfirm --onefile --windowed ^
  --name MFGUnlockManager ^
  --add-data "web;web" --add-data "VERSION;." ^
  --icon tools/assets/icon.ico ^
  --version-file tools/version_info.txt ^
  --distpath "." --workpath build mfgunlocker_web.py
```

exe 会带上图标与文件属性版本；程序运行时页脚右下角显示同一个版本号。


## 体积控制

启动时自动清理（），让占用稳定在 50 MB 左右：

| 项 | 策略 |
|---|---|
| 插件包缓存 | 只留最新版本 |
| 备份 | 每个游戏留最近 2 份 |
| ReShade 安装包 | 解出 dll 后删除 exe |
| WebView2 数据 | 清 Crashpad / 组件缓存 / 着色器缓存 / Widevine 等，并限制磁盘缓存 32 MB |
