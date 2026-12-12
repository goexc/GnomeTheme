# Aero7 Glass Suite 总开发路线图（Master Roadmap）

> **基线日期**：2026-12-12（Wave 1 六路并行收口验收完成，基线于 `760d9eb` 之上）  
> **配套纲要**：任何会话开始编码前，请先阅读 [docs/DEVELOPMENT_CHARTER.md](docs/DEVELOPMENT_CHARTER.md)，严格遵守架构红线、目录边界与防偏移协议。

---

## 一、最终开发目标（v1.0 North Star）

将 **Aero7 Glass Suite** 打造成 **AlmaLinux 10（GNOME 47–49 / Wayland）** 上可直接用于长期日常办公与娱乐的 **完整、高保真、零破坏、工程化 Windows 7 Ultimate Aero Glass 桌面套件**。达到 **v1.0 最终目标** 需满足以下 6 大验收维度：

1. **桌面壳层完全体（Shell Parity）**：
   - 真毛玻璃任务栏、开始菜单、桌面图标、Flip 3D、Aero Peek / Shake / Snap 全部达到 Win7 Ultimate 级视觉与交互闭环；
   - 系统托盘全部核心入口（音量/合成器、网络/Wi-Fi、操作中心/通知、隐藏图标/AppIndicator、电源/电池、输入法、时钟日历）均拥有原汁原味的毛玻璃飞出面板，不再退化跳转至 GNOME 原生设置窗口；
   - 具备经典 2D Aero Glass `Alt+Tab` 窗口切换器。
2. **像素级视觉与感官统一（Visual & Sensory Fidelity）**：
   - `tokens/aero7-tokens.json` 成为所有主题与应用的单一视觉真相源；
   - 对照本地 Windows 7 Ultimate SP1 参考图库完成窗口帧、菜单、滚动条、进度条、按钮、对话框与 GDM/锁屏登录界面（`authui` 风格）的高保真对齐；
   - 补齐系统事件音效（开源原创 + BYOA Win7 `.wav` 映射）、用户头像系统、Segoe UI/Selawik 字体安装闭环与壁纸幻灯片/个性化主题保存。
3. **多分辨率、高分屏与多显示器原生适配（Multi-Monitor & Adaptive DPI）**：
   - 1080p（1x）、2K 1440p（1x / 1.25x）、4K（2x）与分数缩放全部自动适配，消除硬编码像素尺寸；
   - 多显示器环境下任务栏、桌面图标、Aero Peek、Flip 3D 与窗口玻璃协同无错位；
   - 窗口玻璃覆盖范围从内置 allowlist 演进为可配置、低 GPU 开销的广泛兼容方案（覆盖常见 GTK3/GTK4/Qt/Electron/XWayland 窗口）并实时同步动态玻璃色。
4. **经典核心应用日用级完备（Core Utility Ecosystem）**：
   - 现有 9 大原生 GTK4 应用（Explorer、Task Manager、Control Panel、Photo Viewer、Calculator、Notepad、Run、Snipping Tool、Desktop Gadgets）全部达到高稳定性、高还原度与 5 语言全覆盖；
   - 补齐高频系统级交互体验（文件复制/移动玻璃进度对话框、文件/文件夹属性页、右键“新建”菜单、Control Panel 关键真子页补全等）。
5. **独立伴生媒体体验无缝衔接（PotPlayer-Linux Integration）**：
   - `potplayer-linux/` 保持完全独立可部署、零主题耦合的定位，同时提供与 Aero7 桌面（MIME 默认视频关联、缩略图/右键菜单）的平滑集成。
6. **工程化质量保障与可发行形态（Engineering & Release Readiness）**：
   - `src/` 具备自动化静态检查、单元测试与远程测试机视觉回归校验流水线；
   - `install.sh` / `uninstall.sh` 100% 对称无损回滚，提供稳定可分发的发布归档 / RPM 方案与最新中英文文档。

---

## 二、当前已实现内容全量基线（M0 Baseline — 截至 2026-12-12）

> 状态图例：`[已实现]` 核心功能完整落地 ｜ `[部分实现]` 已可用但存在明确待补项 ｜ `[待启动]` 规划中

### 2.1 GNOME Shell 47–49 合成器与桌面壳层扩展（`src/extension/`）

| 模块 / 文件 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| `extension.js` + `metadata.json` + `schemas/*.gschema.xml` | `[已实现]` | 扩展总协调器（兼容 GNOME 47–49），内置 **33 个 GSettings 配置键** 与信号热更新机制。 |
| `modules/glassShader.js` | `[已实现]` | 单通道 `Shell.BlurEffect` + Cogl/GLSL 毛玻璃着色器（玻璃着色、上半高光分割、宽幅斜向反光带、1px 暗外框 + 1px 亮内高光、SDF 圆角裁切）与 Hot-Track 应用图标主色提取。 |
| `modules/windowGlass.js` | `[部分实现]` | Phase 2 窗口标题栏实时背景模糊与屏幕空间视差斜纹（普通窗口 48px、Explorer/Control Panel 扩展 82px），非最大化 6px 侧边/底边玻璃框，Overview/全屏/最小化自动清理；目前按正则白名单匹配主类窗口。 |
| `modules/taskbar.js` + `volumeFlyout.js` + `networkFlyout.js` | `[已实现]` | 底部毛玻璃 Superbar（默认 48px 适配 2K，支持 34–60px）：三态水晶 Start Orb、快速启动 Flip 3D 按钮、任务按钮多窗叠层与 Hot-Track 鼠标跟随辉光、右键玻璃 Jump List 与任务栏菜单、双行时钟 + Cairo 模拟时钟与交互月历飞出窗、Action Center 旗帜（6 套玻璃配色/透明度/模糊预设）、**原生毛玻璃音量飞出面板与逐应用合成器（`wpctl`/`pactl` + `Aero7-Sounds` 提示音 + 联动控制面板声音页）**、**原生毛玻璃网络/Wi-Fi 飞出面板（`nmcli` + 5 格信号条 + WPA 密码连接 + 联动网络和共享中心）**、最右 Show Desktop Aero Peek 条。 |
| `modules/startMenu.js` | `[已实现]` | 经典双栏毛玻璃开始菜单（已做 2K 560×692 缩放）：左栏白色程序列表 + 所有程序切换 + 实时应用搜索；右栏深色毛玻璃 + Cairo 悬停高亮胶囊 + 74px 动态悬浮变形展示图标 + 原版 Win7 橙雏菊玻璃框头像（`start-user-tile.png`，无 BYOA 时自动回退）+ `Shut down \| ▸` 分体电源飞出菜单。 |
| `modules/desktopIcons.js` | `[已实现]` | 原生可拖拽 Win7 桌面图标引擎：60fps 单选/多选拖拽残影、网格对齐/自由像素定位/自动排列、`~/.config/aero7-glass/desktop-positions.json` 坐标持久化、蓝色半透明框选 + Ctrl 多选、4 大虚拟图标（计算机、个人文件夹、动态回收站、控制面板）+ 真实 `~/Desktop` 文件、拖拽投放至回收站/文件夹、Win7 多级右键菜单与重命名对话框。 |
| `modules/desktopMode.js` | `[已实现]` | 登录后跳过 GNOME Overview 直达桌面、隐藏多余原版 Dash、接管 `Super` 键开关开始菜单，注册 Win7 全局快捷键（`Ctrl+Shift+Esc` 任务管理器、`Super+R` 运行、`Super+E` 资源管理器）。 |
| `modules/flip3d.js` | `[已实现]` | `Super+Tab` / 快速启动栏 3D 级联实时窗口切换器（已完成 GNOME 49 `Graphene.Point` 适配、实时桌面卡片、裁切壁纸背景、键盘与滚轮导航）。 |
| `modules/aeroPeek.js` | `[已实现]` | 任务栏悬停实时 `Clutter.Clone` 窗口缩略图预览 + Show Desktop 透明玻璃线框透视。 |
| `modules/aeroEffects.js` | `[已实现]` | Aero Shake 水平晃动最小化/还原背景窗口、Aero Snap 毛玻璃分屏预览与水波纹脉冲、窗口打开缩放淡入动画。 |
| `modules/lockScreenStyle.js` | `[部分实现]` | 锁屏 Shield 玻璃美学样式注入（基础版，待 M3 深化至 `authui` 级还原）。 |
| `modules/i18n.js` + `prefs.js` | `[已实现]` | 5 语言运行时（`en` / `zh-CN` / `zh-TW` / `ja` / `ko`）及 GTK4/Libadwaita 扩展首选项界面（支持**管理插件语言**与**桌面主题语言**独立实时切换）。 |

### 2.2 系统主题、Design Tokens 与 GDM（`tokens/`、`src/themes/`、`src/gdm/`）

| 组件 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| `tokens/aero7-tokens.json` | `[已实现]` | 单一视觉真相源（285 个唯一语义 Token，100% 保持 95 个历史 key 向后兼容，`Segoe UI`/`Consolas` 字体栈优先），已驱动全部 5 份主题模板共 916 处编译替换。 |
| `src/themes/gtk-4.0/gtk.css.tmpl` | `[已实现]` | Token 驱动的 GTK4 + Libadwaita 1.6 深度主题（实机 GTK 4.16 零解析错误）：5px 玻璃外框 + 47px 透明顶栏切口 + 实心不透明内容区、三键发光标题胶囊、精修 Win7 滚动条/按钮/标签页/复选框/下拉框、冰蓝侧栏与路径栏、动态绿色光带进度条、桌面全屏透明窗口保护。 |
| `src/themes/gtk-3.0/gtk.css.tmpl` | `[已实现]` | Token 驱动的 GTK3 完整 Aero7 玻璃框与全套控件主题（对照 `aero.msstyles` 精修）。 |
| `src/themes/gnome-shell/gnome-shell.css.tmpl` | `[已实现]` | Token 驱动且兼容 User Themes 扩展的 GNOME Shell 49 主题（弹窗、菜单、面板回退样式）。 |
| `src/gdm/gdm-overlay.css.tmpl` | `[已实现]` | Token 驱动的 `authui` 级 GDM 登录与锁屏样式叠加层（极光背景、圆角玻璃头像高光框、输入框焦点光晕、底部控制区），通过 `install.sh --with-gdm` 注入并自动保留不可变 `.aero7-backup`。 |

### 2.3 原生 GTK4 Win7 核心应用生态（`src/apps/`、`src/explorer/`、`src/taskmgr/`）

全部基于 **Python 3 标准库 + GTK 4.16 / PyGObject / Cairo**（零第三方 pip 依赖），原生支持 **5 语言实时跟随 GSettings**：

| 应用 / 底座 | Desktop ID / 路径 | 状态 | 当前已实现能力 |
| :--- | :--- | :---: | :--- |
| **共享底座** | `src/apps/common/` | `[已实现]` | `Aero7AppWindow` / `Aero7DialogWindow`（四边 6px 玻璃框 + 30px 透明标题栏 + 贴顶零缝三键胶囊）、`Win7NavBar`（支持原生 1x/1.25x ExplorerFrame 精灵 + 开源 Cairo 回退）、`BaseI18n`、`aero7_chrome.css`。 |
| **Aero7 资源管理器** | `org.aero7.Explorer`<br>`src/explorer/` | `[已实现]` | 1:1 Win7 文件资源管理器（2K 76px 顶栏 + 82px 模糊带）：融合式后退/前进水晶球与历史下拉、面包屑地址栏 + 实时搜索框、冰蓝动态命令栏 + 视图缩放滑块、彩色图标导航树、多视图文件画布 + Cairo 框选 + 计算机磁盘容量条、实时预览窗格、底部详情窗格、**异步毛玻璃文件操作进度窗（分块复制/移动/删除、暂停/取消、替换/跳过/保留冲突处理）**、**ZIP/TAR 压缩解压（含路径穿越防护）**、**常规/权限双标签属性页与异步目录统计**。 |
| **Aero7 任务管理器** | `org.aero7.TaskManager`<br>`src/taskmgr/` | `[待回迁 Win10]` | **固定产品规范：Aero7 四边毛玻璃外框 + 1:1 Windows 10 风格任务管理器**（三层进程树 + 4 级琥珀热力图 + 性能左侧折线边栏与 CPU/内存组成/磁盘/网络/GPU 4 引擎视图 + 启动项 + 用户 + 详细信息 + 服务 + 精简/详细切换 + 双击摘要视图）。*注：提交 `760d9eb` 曾临时改写为 Win7 六标签黑底绿线样式，已在 Wave 2 排期以 `9ddbbad:src/taskmgr/` 为蓝本正式回迁为 Win10 架构并融合 `Users` 标签、偏好持久化与 CPU 相关性/优先级能力。* |
| **Aero7 控制面板** | `org.aero7.ControlPanel`<br>`src/apps/controlpanel/` | `[已实现]` | 复用 Explorer 玻璃顶栏与导航条；支持 8 大分类主页、大/小图标视图与实时搜索；已落地 **11 个真实可操作子页**：系统、个性化（实时 GSettings）、程序和功能（RPM + Flatpak）、网络和共享中心、电源选项、区域和语言、用户账户，以及 **声音（`wpctl`/`pactl` + `Aero7-Sounds` 方案与试听）、显示（分辨率/文本缩放/夜灯）、鼠标与指针（速度/光标主题与实时预览）、默认程序（`gio mime` + Aero7/PotPlayer 一键关联）**。 |
| **Aero7 照片查看器** | `org.aero7.PhotoViewer`<br>`src/apps/photoviewer/` | `[已实现]` | Win7 冰蓝命令栏、Cairo 高质量画布（PNG/JPEG/WebP/GIF/BMP/SVG/TIFF/ICO、EXIF 方向、光标中心缩放 10%–800%、拖拽平移、真实 90° 旋转、同目录自然序浏览）、底部悬浮毛玻璃胶囊（`760d9eb` 已接入 `PhotoViewer.dll` 125% DPI 9 组四态原生精灵条 + 开源 Cairo 回退）与突出的圆形水晶幻灯片按钮、全屏暗色自动隐藏 HUD 幻灯片模式。 |
| **Aero7 计算器** | `org.aero7.Calculator`<br>`src/apps/calc/` | `[已实现]` | 标准型 / 科学型 / 程序员型（含 64 位交互二进制位面板与进制/字长切换）、高精度 `Decimal` 引擎、单位换算（8 大类双向）与日期计算侧边扩展面板、琥珀金悬停辉光玻璃按键。 |
| **Aero7 记事本** | `org.aero7.Notepad`<br>`src/apps/notepad/` | `[已实现]` | 经典单行菜单栏、完整撤销/重做与拖放打开、非模态查找/替换、转到行、经典字体选择器、多编码自动检测（UTF-8 / UTF-8-BOM / UTF-16 / GBK / Shift-JIS / Latin-1）与 LF/CRLF 识别。 |
| **Aero7 运行对话框** | `org.aero7.Run`<br>`src/apps/run/` | `[已实现]` | 424×204 经典“运行”弹窗（`Super+R`）：持久化 MRU 历史记录与 Tab 补全、浏览文件选择器、智能 Windows 7 命令/别名（含 `.exe` 与 `shell:` URI）→ AlmaLinux 映射执行器。 |
| **Aero7 截图工具** | `org.aero7.SnippingTool`<br>`src/apps/snipping/` | `[已实现]` | 精简捕获启动条（4 种模式 + 0–5s 延迟倒计时）与批注编辑器（红/蓝/黑画笔、半透明荧光笔、笔画橡皮、撤销、复制/保存）双形态；基于 Wayland `org.freedesktop.portal.Screenshot` 实现矩形/任意多边形/窗口/全屏真实截屏。 |
| **Aero7 桌面小工具** | `org.aero7.Gadgets`<br>`src/apps/gadgets/` | `[已实现]` | 小工具库、侧边展示条与 **4 个浮动透明 Cairo 玻璃小工具**：时钟（4 种表盘）、CPU 仪表盘（3 种表壳双指针实时 `/proc` 监控）、日历（紧凑撕页/展开月历）、便笺（6 色半透明自动持久化）。 |

### 2.4 开源资产引擎、BYOA 流水线与本地 Win7 参考库（`src/assets/`、`src/tools/`）

| 组件 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| 开源程序化资产引擎 (`src/assets/`) | `[已实现]` | `aero7_icons_studio.py` + `generate_assets.py` + `icon-manifest.json`：纯 Python 生成 256×256 立体 Aero SVG 图标集、三态 Win7 风格 Start Orb SVG、2560×1440 极光桌面/登录壁纸、二进制 XCursor 指针包、**29 个原创立体声合成音效 `Aero7-Sounds`（纯开源回退）** 与 **8 张原创 128×128 玻璃头像**（全部文本产物严格 LF）。 |
| Windows 原生资产无损转换器 (`src/tools/win_asset_converter.py`) | `[已实现]` | 纯 Python 零依赖解析 PE 资源（兼容 Win7 与 Win10/11）：提取多尺寸 PNG 图标、HiDPI 原版 Win7 `#6801/#6805/#6809` Start Orb、默认玻璃框头像与 **全部 37 张 Win7 用户头像**、ExplorerFrame 1x/1.25x 导航球精灵、PhotoViewer.dll 9 组四态工具栏精灵、托盘白底图标、Win7 壁纸/登录背景、Segoe UI 字体、**Aero7-Sounds（29 个 `.wav` 含 `WAVE #5080` 开机和弦）** 与 `.cur/.ani` 大号 Aero XCursor。 |
| BYOA 本地叠加器 (`src/tools/byoa_local_override.py`) | `[已实现]` | 自动将 gitignored `local-assets/`（图标、指针、壁纸、Start Orb、头像库、托盘、导航条、PhotoViewer 工具栏、字体、音效）合并进 `dist/` 并重建 `index.theme` 消除 SVG 遮蔽。 |
| Win7 采集器与可视化参考库 (`src/tools/win7_collector/` & `import_win7_pack.py`) | `[已实现]` | 完整采集脚本（4 种档位）与离线 HTML 参考图库生成器；本机已完成 Windows 7 Ultimate SP1 (64-bit, `zh-CN`) 全量素材 + Segoe UI 字体采集并生成 **6,791 项可视化参考索引**（`extracted/win7-reference/`，gitignored）。 |

### 2.5 构建、部署、预检、回归测试与回滚流水线（`src/scripts/`、`.agents/`、`tests/`）

| 脚本 / 工具 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| `src/scripts/build.py` | `[已实现]` | 编译模板、复制扩展并按需编译 GSettings Schema、生成程序化资产（含开源音效/头像）、自动叠加本地指针、分发共享 `apps/common` 文件至 Explorer/TaskMgr、支持 `--out` 隔离构建、全量 LF 换行规范化输出至 `dist/`。 |
| `src/scripts/install.sh` / `uninstall.sh` | `[已实现]` | 100% 双向对称安装/回滚主题、图标、指针、壁纸、BYOA Segoe UI 字体、**Aero7-Sounds 音效与登录和弦自启项**、**45 张用户头像库（`~/.local/share/aero7-avatars/`）**、扩展、全部 9 个原生应用、MIME 默认关联、Superbar 固定项、实时 GSettings 与可选 GDM 叠加层；统一采用 `runuser` 并通过全部 11 项对称性测试。 |
| `.agents/` 域级 Skill 与预检工具链 | `[已实现]` | 6 大域级 Skill、安全/大文件 Hooks、`preflight.py`（<2s 本地全量预检）与 `remote_ops.ps1`（增量热同步、全量部署、日志、冒烟与回滚）。 |
| `tests/` 主套件自动化回归测试 | `[已实现]` | 4 组纯标准库 `unittest`（54 项测试全绿）：`preflight.py --strict-i18n` 门禁、GNOME 49 兼容与安装/卸载 11 项对称性、纯开源无 BYOA 隔离构建与净室校验、Explorer/TaskMgr/WinAssetConverter 纯后端单测。 |

### 2.6 独立伴生项目（`potplayer-linux/`）

| 组件 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| `potplayer-linux/` (v1.0.0) | `[已实现]` | 独立 PySide6 + `libmpv` OpenGL 零拷贝主引擎 + GStreamer / QtMultimedia 回退播放器；0px 尖锐直角无边框深色 UI + 20% 自动隐藏悬浮底栏 + 进度条缩略图预览与 4×4 连拍图 + 单/多实例 IPC + `.dpl`/`.m3u8`/`.pls` 播放列表 + 断点续播/书签 + 5 语言 + **7 套 `pytest` 自动化测试** + 独立安装/卸载脚本。 |

---

## 三、当前剩余差距与待办技术债清单（Gap Analysis — Wave 1 之后）

Wave 1 已解决 Token 漂移、README 滞后、安装/卸载对称性、音量/网络飞出、纯开源回退音效、45 张头像分发、Explorer 异步进度窗/压缩包/属性页、Control Panel 4 大硬件子页与 54 项主套件自动化测试；当前聚焦以下剩余项：

1. **系统托盘其余入口与 2D Alt+Tab**：尚缺操作中心/通知历史飞出窗、AppIndicator/StatusNotifier 隐藏图标玻璃气泡、笔记本电池飞出窗、IBus 输入法指示器，以及经典 2D Aero Glass `Alt+Tab` 切换器（M2.3–M2.6）。
2. **用户头像切换 UI 与个性化主题包**：45 张头像已安装至 `~/.local/share/aero7-avatars/`，但尚缺在控制面板用户账户页可视化选换头像并同步至 `~/.face` / 开始菜单 / GDM，以及控制面板个性化页多主题包与壁纸幻灯片、字体管理子页（M3.2 UI、M3.4）。
3. **纯开源指针组缺口（轻度）**：`icon-manifest.json` 声明了 15 组指针，但纯开源 `generate_cursor_theme()` 目前生成 10 组，缺失 `nwse-resize`、`nesw-resize`、`help`、`up_arrow`、`pencil` 5 组（BYOA 模式下已完整覆盖）。
4. **多屏与全分辨率自适应不足**：任务栏、桌面图标与部分窗口尺寸仍以单屏（`primaryMonitor`）与 2K 为主，需抽象统一的 DPI/分辨率自适应缩放因子和多显示器布局策略（M4.1–M4.2）。
5. **窗口玻璃覆盖局限**：`windowGlass.js` 仍依赖正则白名单（`GTK_ALLOW_RE`），需支持自定义包含/排除规则、广泛第三方应用兼容与任务栏玻璃色向 GTK4 应用外框的实时联动（M4.3）。
6. **核心应用进阶与工程化发行**：Explorer 右键“新建”模板与异步图片/视频缩略图缓存、其余 5 款核心应用收尾增强、`remote_ops.ps1` 少量 PowerShell 5.1 小修（`-Action sync` 与 `-Action smoke`）、实机视觉回归与 RPM/离线包打包（M5.1 余项、M5.2–M5.3、M6.2–M6.3）。

---

## 四、分阶段总开发路线图（Phased Milestones）

### M0：全架构原型与核心套件落地 — `已完成（2026-12-12）`
- 完成 Shell 49 扩展 11 模块、GTK4/GTK3/Shell/GDM 基础主题、9 大原生 GTK4 Win7 核心应用、开源程序化资产引擎、Win7 采集器与 6,791 项本地参考库、独立 `potplayer-linux`。

### M1：基线收敛、Token 统一与高保真视觉校准 — `已完成（2026-12-12 Wave 1）`
- [x] **M1.1 清理构建/安装/卸载技术债**：BYOA 字体/音效/头像安装与 `uninstall.sh` 对称清理（`runuser`、去重、`fc-cache`、GSettings 全重置）已落地并通过 11 项对称性测试。
- [x] **M1.2 收口 `tokens/aero7-tokens.json`**：285 个唯一 Token 覆盖全部 5 份模板共 916 处替换，95 个旧 key 100% 向后兼容。
- [x] **M1.3 对照 `extracted/win7-reference/` 校准视觉细节**：完成 GTK4/GTK3 滚动条/按钮/标签页/复选框/下拉框、标题栏胶囊、`PhotoViewer.dll` 四态精灵与 GDM `authui` 样式精修（实机 GTK 4.16 零 CSS 错误）。
- [x] **M1.4 同步更新 `README.md`**：已全面反映最新架构、9 大原生应用（含 Win7 六标签任务管理器）、5 语言、Aero7-Sounds、BYOA/Win7 工具链、6 域 Skill 与 `potplayer-linux`。

### M2：系统托盘原生玻璃飞出面板与 Shell 深度体验 — `进行中（2/6 完成）`
- [x] **M2.1 音量毛玻璃飞出面板 + 音量合成器**：`volumeFlyout.js` 已落地（`wpctl`/`pactl` 垂直滑块、静音、逐应用合成器、`Aero7-Sounds` 提示音反馈、直达 `aero7-control-panel sound`）。
- [x] **M2.2 网络与 Wi-Fi 毛玻璃飞出面板**：`networkFlyout.js` 已落地（异步 `nmcli`、有线/Wi-Fi 列表、Cairo 5 格信号条、一键连接/断开与 WPA 密码输入、直达 `aero7-control-panel network`）。
- [ ] **M2.3 操作中心（Action Center）与通知历史面板**：整合 GNOME 通知列表与系统状态提示，与玻璃配色快捷切换有机融合。
- [ ] **M2.4 隐藏图标玻璃气泡 + AppIndicator/StatusNotifier 托盘承接 + 输入法/电池**：支持第三方后台应用托盘图标收纳到“▲”玻璃弹层；补充笔记本电池状态飞出窗与 IBus 输入法指示器。
- [ ] **M2.5 经典 2D Aero Glass `Alt+Tab` 切换器**：为 `Alt+Tab` 提供与任务栏一致的毛玻璃缩略图切换面板（与 `Super+Tab` Flip 3D 清晰分工）。
- [ ] **M2.6 开始菜单体验增强**：真实用户头像读取（AccountsService / `~/.face`）、文件与设置混合搜索、右栏菜单自定义开关与最近打开程序持久化。

### M3：感官完整性与系统级深度整合 — `进行中（3/5 完成）`
- [x] **M3.1 Windows 7 风格系统事件音效方案**：BYOA `Aero7-Sounds`（29 个 Win7 WAV + `WAVE #5080` 开机和弦）与 100% 开源纯 Python 合成回退音效包均已落地并对称接入安装/卸载流。
- [ ] **M3.2 用户头像库与账户联动**：*（8 张开源 + 37 张 Win7 头像生成/提取/安装通道与默认雏菊头像已落地）* 剩余：在控制面板用户页增加 45 张头像可视化切换器，联动写入 `~/.face`、开始菜单与 GDM。
- [x] **M3.3 GDM & 锁屏 `authui` 级高保真登录体验**：原版登录背景 BYOA + Token 驱动 `gdm-overlay.css.tmpl`（`authui` 风格头像高光框、密码光晕与底部控制区）已落地并实机部署。*（锁屏 Shield 交互细节可随 M4 进一步微调）*
- [ ] **M3.4 字体与个性化主题包系统**：*（BYOA Segoe UI 字体与 `font-name` 自动切换已完成）* 剩余：完善无 BYOA 时开源 Selawik/Noto Sans 指标对齐；在控制面板“个性化”页支持多套内置主题切换、壁纸定时幻灯片与自定义方案保存；补充“字体管理”子页。
- [x] **M3.5 控制面板真子页扩展**：已新增 **声音（含 `Aero7-Sounds` 方案与试听）、显示、鼠标与指针、默认程序** 4 大真实可操作子页并通过实机 Wayland 切换验证（共 11 个真子页）。

### M4：多显示器、全分辨率自适应与窗口玻璃 v2
- [ ] **M4.1 自适应缩放引擎**：基于显示器逻辑分辨率与 scale factor 统一计算任务栏、开始菜单、桌面图标网格、Explorer 顶栏与字号，确保 1080p / 2K / 4K 与分数缩放开箱即美。
- [ ] **M4.2 多显示器全协同**：支持主/副屏任务栏模式选项（仅主屏 / 全屏复制 / 按屏过滤任务）、副屏桌面图标工作区保护、跨屏 Aero Peek / Flip 3D / Aero Snap 无缝体验。
- [ ] **M4.3 窗口玻璃 v2 与全应用兼容**：升级 `windowGlass.js` 匹配策略（支持用户自定义包含/排除规则、自适应标题栏高度、兼容常见 Qt/Electron/XWayland 应用）、实现任务栏玻璃调色与原生 GTK4 应用玻璃外框的实时联动，并建立 GPU 帧率/内存基准保护。

### M5：经典附件深度打磨与生态协同 — `进行中`
- [ ] **M5.1 Explorer 进阶功能**：*（异步毛玻璃复制/移动/删除进度窗与冲突处理、ZIP/TAR 压缩解压、常规/权限双标签属性页与目录异步统计已在 Wave 1 落地）* 剩余：右键“新建”模板菜单、图片/视频异步缩略图缓存。
- [ ] **M5.2 其余核心应用深度完善**：
  - **Task Manager（设计规范锁定：Aero7 玻璃外框 + 1:1 Windows 10 风格）**：以提交 `9ddbbad:src/taskmgr/` 的 Win10 任务管理器实现为蓝本回迁并升级——恢复进程三层折叠树与 4 级琥珀热力图、性能左侧 Cairo 缩略折线边栏 + CPU（整体/逻辑处理器/内核时间）/内存（含组成条）/磁盘/网络/GPU（4 引擎 2×2 网格与 VRAM）实时滚动网格、启动项（XDG 自启与影响标签）、详细信息、服务（systemd `pkexec`）、精简/详细切换与双击摘要视图；同时融合 `760d9eb` 的真实 `loginctl` **用户（Users）** 标签（形成完整 Win10 六标签）、`Ctrl+F` 过滤、`~/.config/aero7-taskmgr/prefs.json` 尺寸/列宽持久化、CPU 相关性弹窗、Nice 优先级与“打开文件位置”；
  - Photo Viewer：*（`PhotoViewer.dll` 四态精灵工具栏已落地）* 补充打印对话框、基础裁剪/另存、大图预加载缓存；
  - Notepad：打印支持、大文件性能优化；
  - Snipping Tool：箭头/矩形标注、自定义笔色与快捷键全局呼出；
  - Gadgets：开机自启无缝恢复（`--restore`）、“图片幻灯片”玻璃小工具扩展。
- [ ] **M5.3 经典系统弹窗统一与 `potplayer-linux` 桌面联动**：提炼通用 Aero7 消息框/确认框规范；在 `install.sh` 中增加可选检测并在存在 `potplayer-linux` 时协同配置默认媒体关联（不破坏其独立性）。

### M6：自动化测试、跨版本稳定性与 v1.0 发行 — `进行中（1/3 完成）`
- [x] **M6.1 `src/` 深度自动化回归测试套件**：根目录 `tests/` 4 组共 54 项纯标准库 `unittest` 全部落地通过（`preflight.py --strict-i18n` 门禁、GNOME 49 兼容、安装/卸载 11 项对称性、纯开源隔离构建、后端单测）。
- [ ] **M6.2 目标机视觉与运行回归流水线**：修复 `remote_ops.ps1` 的 `-Action sync`/`-Action smoke` 在 PowerShell 5.1 下的边界问题，并建立一键部署后自动抓取 `journalctl` 错误日志、Wayland 应用冒烟与核心场景截图的回归脚本。
- [ ] **M6.3 性能与跨 GNOME 版本认证**：补齐纯开源 5 组缺失指针（`nwse-resize`/`nesw-resize`/`help`/`up_arrow`/`pencil`），完成 GNOME 47 / 48 / 49 兼容性验证、长时运行内存/启停零泄漏测试，输出一键离线包 / COPR / RPM 打包脚本，正式发布 **Aero7 Glass Suite v1.0**。

---

## 五、多会话并行工作轨道（Parallel Workstreams — Wave 2 预告）

开启多个并行开发会话时，**每个会话应明确认领一条独立 Track（轨道）**，尽量避免两个会话同时修改同一条 Track 或同时大改高冲突枢纽文件：

| 轨道 | 负责域 | 核心代码目录 | Wave 2 近期可并行任务 |
| :--- | :--- | :--- | :--- |
| **Track A：Shell 扩展线** | 合成器、任务栏、托盘、开始菜单、桌面图标、窗口玻璃 | `src/extension/` | M2.3 操作中心/通知、M2.4 隐藏图标气泡+电池/输入法、M2.5 2D Alt+Tab、M2.6 开始菜单增强 |
| **Track B：主题与资产线** | Tokens、GTK4/GTK3/Shell 主题、GDM、开源资产 | `tokens/`、`src/themes/`、`src/gdm/`、`src/assets/` | M6.3 补齐 5 组纯开源 XCursor 指针、M3.4 开源字体指标对齐与主题包预设 |
| **Track C：原生应用线** | Explorer、Task Manager、Control Panel 及 6 大附件 | `src/apps/`、`src/explorer/`、`src/taskmgr/` | M3.2 头像切换器 + M3.4 个性化主题/字体页、M5.1 Explorer 缩略图/新建菜单、M5.2 **Task Manager 回迁并升级 Win10 风格**及 Gadgets/PhotoViewer/Notepad/Snipping 增强 |
| **Track D：工具链与部署线** | BYOA 转换/叠加、Win7 采集/参考器、构建与部署脚本 | `src/tools/`、`src/scripts/`、`.agents/skills/aero7-deploy-verify/` | M6.2 修复 `remote_ops.ps1` sync/smoke + 实机回归流水线、M5.3 可选 PotPlayer 安装联动 |
| **Track E：PotPlayer 独立线** | 独立跨平台风格 Linux 媒体播放器 | `potplayer-linux/` | 独立版本演进、解码/UI 细节优化、M5.3 可选桌面联动 |
| **Track F：质量与文档线** | 自动化测试、CI/回归脚本、ADR 与文档维护 | `tests/`、`docs/`、`README.md`、`ROADMAP.md` | 随 Wave 2 扩展回归用例、编写关键 ADR 与用户/开发者文档 |

---

## 六、路线图维护与变更记录

- **更新时机**：任何里程碑条目完成、拆分或新增重大需求时，执行会话必须在收尾阶段同步勾选状态并简要记录于下表。
- **变更历史**：
  - `2026-12-12 (TaskMgr 规范锁定)`：明确固化任务管理器产品设计规范为 **Aero7 四边毛玻璃外框 + 1:1 Windows 10 内部界面**（同步更新 `DEVELOPMENT_CHARTER.md`、`ROADMAP.md`、`README.md`、`AGENTS.md` 及 `aero7-gtk4-apps` Skill），并将 Win10 回迁与六标签增强纳入 Wave 2 专项会话。
  - `2026-12-12 (Wave 1 收口)`：完成全部 6 路并行会话集成验收与 AlmaLinux 10.3 实机部署（含 `--with-gdm`），收口 **M1 全部（M1.1–M1.4）**、**M2.1/M2.2**、**M3.1/M3.3/M3.5**、**M5.1 核心**、**M6.1**；联调修复 `volumeFlyout.js` 直连 `aero7-control-panel sound`、`generate_assets.py` 16 处纯 LF 写出与 `pages_hardware.py` 遍历 `XDG_DATA_DIRS` 的 `PermissionError` 防护。
  - `2026-12-12 (760d9eb)`：同步其他会话已落地的重大进展（6 域 Skill + `preflight.py`/`remote_ops.ps1`、BYOA Segoe UI 字体与 Win7 图标/HiDPI Orb/壁纸/雏菊头像、`PhotoViewer.dll` 四态精灵、`Aero7-Sounds` 音效主题与开机和弦、1:1 Win7 六标签任务管理器重写），并刷新差距清单与 M1/M3/M5/M6 剩余项。
  - `2026-12-12 (9116b8e)`：首期发布总开发路线图（M0 现状基线盘点 + M1–M6 终局规划 + Track A–F 并行分轨）与总开发纲要 [docs/DEVELOPMENT_CHARTER.md](docs/DEVELOPMENT_CHARTER.md)。
