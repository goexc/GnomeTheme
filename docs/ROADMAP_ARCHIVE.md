# Aero7 Glass Suite 历史路线图归档（M0–M14 & Pre-Wave-12 Archive）

> **说明**：本文档完整、逐字归档自根目录 [ROADMAP.md](../ROADMAP.md)，完整保留已完结的 **M0–M14 里程碑（v1.0.0 – v1.8.0）**、早期 v1.0 北极星目标与 M0 基线盘点、历史多会话并行工作轨道以及全部 **Wave 12 之前的历史变更记录**（零信息丢失）。  
> **当前活跃路线图（M15 / Wave 12、M16 性能专项及永久架构锁）**：请查阅 [ROADMAP.md](../ROADMAP.md)。

## 快速导航

- [历史北极星目标、M0 基线与 v1.0/v1.1 阶段目标](#historical-baseline)
- 已完结里程碑逐字记录：[M0](#m0) ｜ [M1](#m1) ｜ [M2](#m2) ｜ [M3](#m3) ｜ [M4](#m4) ｜ [M5](#m5) ｜ [M6 (v1.0.0)](#m6) ｜ [M7 (v1.1.0)](#m7) ｜ [M8 (v1.2.0)](#m8) ｜ [M9 (v1.3.0)](#m9) ｜ [M10 (v1.4.0)](#m10) ｜ [M11 (v1.5.0/v1.5.1)](#m11) ｜ [M12 (v1.6.0)](#m12) ｜ [M13 (v1.7.0)](#m13) ｜ [M14 (v1.8.0)](#m14)
- [历史并行工作轨道（M11–M14）](#historical-tracks)
- [Wave 12 之前历史变更记录（v1.8.0 / M14 至首期提交 `9116b8e`）](#historical-changelog)

---

<a id="historical-baseline"></a>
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
| `extension.js` + `metadata.json` + `schemas/*.gschema.xml` | `[已实现]` | 扩展总协调器（v1.8.0 / `version=10`，兼容 GNOME 47–49），支持 `"session-modes": ["user", "unlock-dialog"]` 严格模式隔离，并协同系统级零特权 GDM 扩展 `aero7-logon@aero7-theme`（`src/logon/`，`version=5`）共用统一 Win7 LogonUI 渲染引擎。 |
| `modules/glassShader.js` | `[已实现]` | 单通道 `Shell.BlurEffect` + Cogl/GLSL 毛玻璃着色器（玻璃着色、上半高光分割、宽幅斜向反光带、1px 暗外框 + 1px 亮内高光、SDF 圆角裁切、多屏视差兼容）与 Hot-Track 应用图标主色提取。 |
| `modules/windowGlass.js` | `[已实现]` | **窗口玻璃 v2**：实时标题栏背景模糊与按所在显示器校准的屏幕空间视差斜纹、支持自定义包含/排除规则与第三方 Qt/Electron/浏览器/XWayland 兼容（默认硬排除无边框 `potplayer-linux`）、最小化/跨工作区/全屏/Overview/锁屏自动卸载省电与启停零泄漏守卫。 |
| `modules/displayMetrics.js` | `[已实现]` | **全分辨率与异构双屏自适应缩放引擎**：基于每块显示器独立逻辑尺寸与 `scale_factor` 统一计算 1080p / 2K / 4K 与混搭双屏标尺，提供 `clampRectToMonitor()` 跨屏边界钳制。 |
| `modules/altTabSwitcher.js` | `[已实现]` | **经典 2D Aero Glass `Alt+Tab` 切换器**：毛玻璃居中实时 `Clutter.Clone` 缩略图面板 + 蓝晶选中框 + 末尾“桌面”卡片 + Aero Peek 预览 + 异构多屏钳制定位。 |
| `modules/taskbar.js` + `volumeFlyout.js` + `networkFlyout.js` + `actionCenterFlyout.js` + `trayExtrasFlyout.js` | `[已实现]` | **多显示器自适应毛玻璃 Superbar**（支持 `primary-only` / `all-mirrors` / `per-monitor` 与 **任务栏按钮三合并模式 `always` / `when-full` / `never` 宽玻璃标签按钮**）：紧致 Win7 比例、Start Orb、Flip 3D、Hot-Track 辉光、右键 Jump List、模拟时钟月历、操作中心与通知历史、**原生 `StatusNotifierItem` (SNI) DBus 托盘发现/置顶与隐藏图标气泡**、电池/电源计划、IBus 输入法、音量合成器、网络/Wi-Fi 飞出、Show Desktop 条。 |
| `modules/startMenu.js` | `[已实现]` | 经典双栏毛玻璃开始菜单（自适应缩放 + 副屏就近弹出）：左栏白色程序列表（持久化最近启动程序）+ 所有程序 + 混合搜索（应用 + 全部 12 个控制面板子页 + 桌面/文档文件）；右栏深色毛玻璃 + 实时监控 `~/.face` 真实用户头像 + `Shut down \| ▸` 分体电源飞出菜单。 |
| `modules/desktopIcons.js` | `[已实现]` | 原生可拖拽 Win7 桌面图标引擎（含多屏工作区安全边距与自适应网格）：60fps 单选/多选拖拽残影、网格对齐/自由定位/自动排列、坐标持久化、框选、**5 大系统虚拟图标（含「网络」）与自定义图标路径实时覆盖** + 真实 `~/Desktop` 文件、拖放至回收站/文件夹与 Win7 右键菜单。 |
| `modules/desktopMode.js` | `[已实现]` | 登录后跳过 GNOME Overview 直达桌面、隐藏多余原版 Dash、接管 `Super` 键开关开始菜单，注册 Win7 全局快捷键（`Ctrl+Shift+Esc` 任务管理器、`Super+R` 运行、`Super+E` 资源管理器）。 |
| `modules/flip3d.js` | `[已实现]` | `Super+Tab` / 快速启动栏 3D 级联实时窗口切换器（GNOME 49 `Graphene.Point` 适配、当前焦点显示器多屏协同、实时桌面卡片、键盘与滚轮导航）。 |
| `modules/aeroPeek.js` | `[已实现]` | 任务栏悬停实时 `Clutter.Clone` 窗口缩略图预览 + 跨屏 Show Desktop 透明玻璃线框透视。 |
| `modules/aeroEffects.js` | `[已实现]` | Aero Shake 水平晃动最小化/还原背景窗口、Aero Snap 毛玻璃分屏预览与水波纹脉冲、窗口打开缩放淡入动画。 |
| `modules/lockScreenStyle.js` | `[已实现]` | **1:1 Windows 7 旗舰版 `authui.dll` 锁屏复刻**（`unlock-dialog` 会话严格隔离）：清澈全屏极光去顶栏、居中双层水晶头像相框、纯白密码框配蓝晶 `→` 提交键、「切换用户」毛玻璃胶囊、底栏轻松访问 / 白字品牌水印 / 输入法短码与红宝石 `⏻ \| ▴` 电源拆分按钮，解锁/`destroy()` 零残留完整复原。 |
| `modules/i18n.js` + `prefs.js` | `[已实现]` | 5 语言运行时（299 键 100% 严格对齐）及 GTK4/Libadwaita 扩展首选项界面（含 2D Alt+Tab、自适应缩放、多屏模式、任务栏 Flip 3D 按钮开关、窗口玻璃第三方兼容与黑白名单及双语独立切换）。 |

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
| **共享底座** | `src/apps/common/` | `[已实现]` | `Aero7AppWindow` / `Aero7DialogWindow`（四边 6px 玻璃框 + 30px 透明标题栏 + 贴顶零缝三键胶囊 + **进程级动态 `Gtk.CssProvider` 实时同步 `glass-tint-color`/`window-glass-opacity` 到全部 9 大原生应用外框，窗口销毁零信号泄漏**）、`Win7NavBar`（1x/1.25x/2x DPI 自适应精灵与 Cairo 高质量过滤 + 开源回退）、`BaseI18n`、`aero7_chrome.css`。 |
| **Aero7 资源管理器** | `org.aero7.Explorer`<br>`src/explorer/` | `[已实现]` | 1:1 Win7 文件资源管理器（2K 76px 顶栏 + 82px 模糊带）：融合式水滴后退/前进导航球与历史下拉、面包屑地址栏 + 实时搜索框、冰蓝动态命令栏 + 视图缩放滑块、彩色图标导航树、多视图画布 + Cairo 框选 + 计算机磁盘容量条、实时预览与底部详情窗格、异步毛玻璃复制/移动/删除进度窗与冲突处理、ZIP/TAR 压缩解压、常规/权限双标签属性页、**右键“新建 ▸”模板级联菜单（内置 5 模板 + XDG `~/Templates`）**、**后台异步图片/视频两级缩略图缓存（`thumbnailer.py`）**。 |
| **Aero7 任务管理器** | `org.aero7.TaskManager`<br>`src/taskmgr/` | `[已实现]` | **Aero7 四边毛玻璃外框 + 1:1 Windows 10 六标签任务管理器**（Wave 2 已回迁并升级验收）：进程（三层折叠树 + 4 级琥珀热力图 + 双行热力表头）、性能（左侧 Cairo 折线边栏 + CPU/内存组成/磁盘/网络/GPU 4 引擎实时滚动网格 + 双击摘要视图）、启动项（XDG 自启与影响徽章）、**用户（真实 `loginctl` 会话分组与资源热力汇总）**、详细信息（PID/线程/优先级 + **真实 CPU 相关性弹窗与 Nice 调节**）、服务（systemd `pkexec`）；支持精简/详细切换、Ctrl 冻结、`Ctrl+F` 过滤与 `~/.config/aero7-taskmgr/prefs.json` 持久化。 |
| **Aero7 控制面板** | `org.aero7.ControlPanel`<br>`src/apps/controlpanel/` | `[已实现]` | 复用 Explorer 玻璃顶栏与导航条；支持 8 大分类主页、大/小图标视图与实时搜索；完整落地 **1:1 Win7「个性化」中枢（7 大 Aero 主题 + 我的主题 + 底部桌面背景/窗口颜色/声音入口，不含屏保）**、独立 **「桌面背景」「窗口颜色和外观（16 色块/透明开关/颜色混合器 HSV）」「更改账户图片（9 列向导）」** 子页、**「桌面图标设置」**与 **4 标签「鼠标 属性（鼠标键/指针/指针选项/滑轮）」**经典弹窗，以及系统/程序/网络/电源/区域/用户/7 方案声音/显示/默认程序/字体管理全部真子页。 |
| **Aero7 照片查看器** | `org.aero7.PhotoViewer`<br>`src/apps/photoviewer/` | `[已实现]` | Win7 冰蓝命令栏、Cairo 高质量画布（PNG/JPEG/WebP/GIF/BMP/SVG/TIFF/ICO、EXIF 方向、光标中心缩放 10%–800%、拖拽平移、真实 90° 旋转、**±2 相邻图片异步预加载缓存**、**交互式裁剪另存为**、**`Gtk.PrintOperation` 打印**）、底部悬浮毛玻璃胶囊（`PhotoViewer.dll` 125% DPI 9 组四态原生精灵 + Cairo 回退）、全屏暗色 HUD 幻灯片。 |
| **Aero7 计算器** | `org.aero7.Calculator`<br>`src/apps/calc/` | `[已实现]` | 标准型 / 科学型 / 程序员型（含 64 位交互二进制位面板与进制/字长切换）、高精度 `Decimal` 引擎、单位换算（8 大类双向）与日期计算侧边扩展面板、琥珀金悬停辉光玻璃按键。 |
| **Aero7 记事本** | `org.aero7.Notepad`<br>`src/apps/notepad/` | `[已实现]` | 经典单行菜单栏、完整撤销/重做与拖放打开、非模态查找/替换、转到行、经典字体选择器、多编码自动检测与 LF/CRLF 识别、**`Gtk.PrintOperation` 分页打印**、**>2MB 大文件后台解码防卡死优化**。 |
| **Aero7 运行对话框** | `org.aero7.Run`<br>`src/apps/run/` | `[已实现]` | 424×204 经典“运行”弹窗（`Super+R`）：持久化 MRU 历史记录与 Tab 补全、浏览文件选择器、智能 Windows 7 命令/别名（含 `.exe` 与 `shell:` URI）→ AlmaLinux 映射执行器。 |
| **Aero7 截图工具** | `org.aero7.SnippingTool`<br>`src/apps/snipping/` | `[已实现]` | 精简捕获启动条（4 模式 + 0–5s 延迟）与批注编辑器（画笔、荧光笔、**矩形与箭头标注、自定义颜色选择器**、笔画橡皮、完整 `Ctrl+Z`/`Ctrl+Y` 撤销重做栈）；基于 Wayland `org.freedesktop.portal.Screenshot` 真实截屏。 |
| **Aero7 桌面小工具** | `org.aero7.Gadgets`<br>`src/apps/gadgets/` | `[已实现]` | 小工具库（含 **登录自启恢复开关 `~/.config/autostart/aero7-gadgets-restore.desktop`**）、侧边展示条与 **5 个浮动透明 Cairo 玻璃小工具**：时钟（4 种表盘）、CPU 仪表盘（3 种表壳双指针实时 `/proc` 监控）、日历（紧凑撕页/展开月历）、便笺（6 色半透明持久化）、**图片幻灯片（毛玻璃相框、淡入淡出、目录/间隔/随机配置）**。 |
| **Aero7 关闭 Windows** | `org.aero7.Shutdown`<br>`src/apps/shutdown/` | `[已实现]` | **第 10 个原生 GTK4 应用**：1:1 复刻 Win7 经典「关闭 Windows / 注销确认」毛玻璃对话框（2K@125% 628×310、无标题控制按钮、无缝 `#F0F0F0` 原创/BYOA `basebrd.dll` `#1121` 横幅、0px 尖锐直角 `CBS_DROPDOWNLIST` 下拉与动态描述、帮助弹窗、记住上次选择、`--action` / `--dry-run`、桌面 `Alt+F4` 与开始菜单电源直通）。 |

### 2.4 开源资产引擎、BYOA 流水线与本地 Win7 参考库（`src/assets/`、`src/tools/`）

| 组件 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| 开源程序化资产引擎 (`src/assets/`) | `[已实现]` | `aero7_icons_studio.py` + `generate_assets.py` + `icon-manifest.json`：纯 Python 生成 256×256 立体 Aero SVG 图标集、三态 Win7 风格 Start Orb SVG、2560×1440 极光桌面/登录壁纸、**15/15 全覆盖二进制 XCursor 指针包**、29 个原创立体声合成音效 `Aero7-Sounds`（纯开源回退）与 8 张原创 128×128 玻璃头像（全部文本产物严格 LF）。 |
| Windows 原生资产无损转换器 (`src/tools/win_asset_converter.py`) | `[已实现]` | 纯 Python 零依赖解析 PE 资源（兼容 Win7 与 Win10/11）：提取多尺寸 PNG 图标、HiDPI 原版 Win7 `#6801/#6805/#6809` Start Orb、默认玻璃框头像与 **全部 37 张 Win7 用户头像**、ExplorerFrame 1x/1.25x 导航球精灵、PhotoViewer.dll 9 组四态工具栏精灵、托盘白底图标、Win7 壁纸/登录背景、Segoe UI 字体、**Aero7-Sounds（29 个 `.wav` 含 `WAVE #5080` 开机和弦）** 与 `.cur/.ani` 大号 Aero XCursor。 |
| BYOA 本地叠加器 (`src/tools/byoa_local_override.py`) | `[已实现]` | 自动将 gitignored `local-assets/`（图标、指针、壁纸、Start Orb、头像库、托盘、导航条、PhotoViewer 工具栏、字体、音效）合并进 `dist/` 并重建 `index.theme` 消除 SVG 遮蔽。 |
| Win7 采集器与可视化参考库 (`src/tools/win7_collector/` & `import_win7_pack.py`) | `[已实现]` | 完整采集脚本（4 种档位）与离线 HTML 参考图库生成器；本机已完成 Windows 7 Ultimate SP1 (64-bit, `zh-CN`) 全量素材 + Segoe UI 字体采集并生成 **6,791 项可视化参考索引**（`extracted/win7-reference/`，gitignored）。 |

### 2.5 构建、部署、预检、回归测试与回滚流水线（`src/scripts/`、`.agents/`、`tests/`）

| 脚本 / 工具 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| `src/scripts/build.py` | `[已实现]` | 编译模板、复制扩展并按需编译 GSettings Schema、生成程序化资产（含开源音效/头像）、自动叠加本地指针、分发共享 `apps/common` 文件至 Explorer/TaskMgr、支持 `--out` 隔离构建、全量 LF 换行规范化输出至 `dist/`。 |
| `src/scripts/install.sh` / `uninstall.sh` | `[已实现]` | 100% 双向对称安装/回滚主题、图标、指针、壁纸、BYOA Segoe UI 字体、Aero7-Sounds 音效与登录和弦自启项、45 张用户头像库、扩展、全部 9 个原生应用、MIME 默认关联（**含可选 `--with-potplayer-mime` / `--restore-potplayer-mime` 联动**）、Superbar 固定项、实时 GSettings 与可选 GDM 叠加层；统一采用 `runuser`。 |
| `.agents/` 域级 Skill 与预检工具链 | `[已实现]` | 6 大域级 Skill、安全/大文件 Hooks、`preflight.py`（<2s 本地全量预检）与 `remote_ops.ps1`（增量热同步 `sync`、全量部署 `deploy`、Base64 `smoke`、**一键实机综合回归 `verify`**、日志与回滚）。 |
| `tests/` 主套件自动化回归测试 | `[已实现]` | 5 组纯标准库 `unittest`（**90 项测试全绿**）：`preflight.py --strict-i18n` 门禁、GNOME 47–49 兼容与静态启停泄漏审计（含 `unlock-dialog` 隔离契约与 `startMenu.js` 守卫）、安装/卸载对称性（含 7 主题壁纸/7 音效方案/锁屏水印）、纯开源隔离构建、纯后端单测、`remote_ops.ps1` 视觉闭环守卫、BYOA 品牌横幅与水印、2K@125% 关闭框守卫及 EL10/Fedora RPM/COPR 打包校验。 |
| `packaging/` & `docs/` 发行工程 | `[已实现]` | 纯开源离线发行包构建器（`packaging/build_release.py` + `SHA256SUMS` + 净室审计）、EL10 & Fedora 条件兼容 `noarch` RPM Spec（`packaging/aero7-glass-suite.spec`）、一键 SRPM/RPM 构建脚本（`packaging/build_rpm.sh` + COPR 指引）、[发行说明](RELEASE_NOTES_v1.0.md) 与 [ADR 0001](adr/0001-architecture-and-design-locks.md)。 |

### 2.6 独立伴生项目（`potplayer-linux/`）

| 组件 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| `potplayer-linux/` (v1.0.0) | `[已实现]` | 独立 PySide6 + `libmpv` OpenGL 零拷贝主引擎 + GStreamer / QtMultimedia 回退播放器；0px 尖锐直角无边框深色 UI + 20% 自动隐藏悬浮底栏 + 进度条缩略图预览与 4×4 连拍图 + 单/多实例 IPC + `.dpl`/`.m3u8`/`.pls` 播放列表 + 断点续播/书签 + 5 语言 + **7 套 `pytest` 自动化测试** + 独立安装/卸载脚本。 |

---

## 三、v1.0 完结状态与 v1.1（M7）专项迭代目标

**v1.0.0（标签 `v1.0.0`）已达成全部 6 大北极星维度**（70/70 回归测试全绿、397 文件纯净室审计 0 违规 / 0 CRLF、AlmaLinux 10.3 + GNOME 49.5 Wayland + GDM 实机验收 `failures=0`）。

基于实机视觉对照（原生 Win7 资源管理器/任务栏比例与经典「关闭 Windows」弹窗）及生态工程演进，现正式开启 **v1.1 专项迭代（M7 里程碑）**，聚焦以下 5 大高价值专项：

1. **任务栏经典标签合并模式与紧凑比例精修（M7.1）**：补齐 Win7 任务栏「始终合并 / 任务栏占满时合并 / 从不合并（图标+窗口标题宽玻璃按钮）」三模式切换，精修 40–44px 紧凑视觉比例，并打通桌面 `Alt+F4` 与开始菜单电源项联动经典关闭对话框。
2. **原生 StatusNotifierItem (SNI/AppIndicator) 托盘协议深化与异构双屏 DPI 打磨（M7.2）**：在隐藏图标毛玻璃气泡中原生监听 `org.kde.StatusNotifierWatcher` / `StatusNotifierItem` DBus 托盘图标并支持置顶/收纳切换；打磨 1080p@1x + 2K@1.25x / 4K@2x 异构多屏缩放与边界钳制。
3. **经典「关闭 Windows / 注销确认」毛玻璃对话框（M7.3）**：新增第 10 个原生 GTK4 应用 `org.aero7.Shutdown`（`src/apps/shutdown/`），1:1 复刻 Win7 标志性「关闭 Windows」弹窗（品牌横幅 + 下拉动作选择 + 动态描述 + 确定/取消/帮助 + 5 语言 + 真实 GNOME Session/logind 电源动作）。
4. **文件资源管理器（Explorer）像素级 Win7 比例与密度精修（M7.4）**：对照原版 Win7 实机比例收紧顶栏/导航球/面包屑/命令栏高度、细化左侧导航树与详细列表悬停浅蓝玻璃条、精修底部 52px 双列详情窗格。
5. **跨发行版 RPM / COPR 构建工程与新应用全链闭环（M7.5）**：接入 `aero7-shutdown` 安装/卸载双向对称、可选 BYOA `basebrd.dll` 品牌横幅、`packaging/build_rpm.sh`（支持 AlmaLinux 10 / Rocky 10 / CentOS Stream 10 / Fedora SRPM 与 COPR 构建）及回归测试扩展。


---

## 四、分阶段总开发路线图（Phased Milestones — v1.0 全量完结）

<a id="m0"></a>
### M0：全架构原型与核心套件落地 — `已完成（2026-12-12）`
- 完成 Shell 49 扩展基础模块、GTK4/GTK3/Shell/GDM 基础主题、9 大原生 GTK4 核心应用、开源程序化资产引擎、Win7 采集器与 6,791 项本地参考库、独立 `potplayer-linux`。

<a id="m1"></a>
### M1：基线收敛、Token 统一与高保真视觉校准 — `已完成（2026-12-12 Wave 1）`
- [x] **M1.1 清理构建/安装/卸载技术债**：BYOA 字体/音效/头像安装与 `uninstall.sh` 对称清理（`runuser`、去重、`fc-cache`、GSettings 全重置）已落地。
- [x] **M1.2 收口 `tokens/aero7-tokens.json`**：285 个唯一 Token 覆盖全部 5 份模板共 916 处替换，95 个旧 key 100% 向后兼容。
- [x] **M1.3 对照 `extracted/win7-reference/` 校准视觉细节**：完成 GTK4/GTK3 滚动条/按钮/标签页/复选框/下拉框、标题栏胶囊、`PhotoViewer.dll` 四态精灵与 GDM `authui` 样式精修。
- [x] **M1.4 同步更新 `README.md`**：全面反映 v1.0 完整架构、9 大原生应用、5 语言、Aero7-Sounds、BYOA/Win7 工具链与 6 域 Skill。

<a id="m2"></a>
### M2：系统托盘原生玻璃飞出面板与 Shell 深度体验 — `已完成（6/6 完成）`
- [x] **M2.1 音量毛玻璃飞出面板 + 音量合成器**：`volumeFlyout.js` 已落地（`wpctl`/`pactl`、逐应用合成器、`Aero7-Sounds` 提示音、直达 `aero7-control-panel sound`）。
- [x] **M2.2 网络与 Wi-Fi 毛玻璃飞出面板**：`networkFlyout.js` 已落地（异步 `nmcli`、5 格信号条、WPA 密码连接、直达 `aero7-control-panel network`）。
- [x] **M2.3 操作中心（Action Center）与通知历史面板**：`actionCenterFlyout.js` 已落地（实时 GNOME `messageTray` 通知列表/单条与全部清除/勿扰开关 + 6 套玻璃快捷控制）。
- [x] **M2.4 隐藏图标玻璃气泡 + 电池/电源飞出 + IBus 输入法指示器**：`trayExtrasFlyout.js` 已落地（`▲` 隐藏图标网格气泡、`/sys/class/power_supply` 自动电池检测与电源计划切换、`InputSourceManager` 输入法短码与切换菜单）。
- [x] **M2.5 经典 2D Aero Glass `Alt+Tab` 切换器**：`altTabSwitcher.js` 已落地（居中毛玻璃实时 `Clutter.Clone` 缩略图面板 + 蓝晶高亮 + 桌面卡片 + Peek 预览，与 `Super+Tab` Flip 3D 清晰分工）。
- [x] **M2.6 开始菜单体验增强**：`startMenu.js` 已支持实时监听 `~/.face` 头像并叠合 Win7 玻璃相框、应用 + 全部 12 个控制面板子页 + 桌面/文档文件混合搜索、以及最近启动程序持久化。

<a id="m3"></a>
### M3：感官完整性与系统级深度整合 — `已完成（5/5 完成）`
- [x] **M3.1 Windows 7 风格系统事件音效方案**：BYOA `Aero7-Sounds`（29 个 Win7 WAV + `WAVE #5080` 开机和弦）与 100% 开源纯 Python 合成回退音效包均已落地。
- [x] **M3.2 用户头像库与账户联动**：8 张开源 + 37 张 Win7 头像通道与控制面板 45 张头像可视化切换器均已落地，写入 `~/.face` 并实时联动开始菜单与 AccountsService。
- [x] **M3.3 GDM & 锁屏 `authui` 级高保真登录体验**：原版登录背景 BYOA + Token 驱动 `gdm-overlay.css.tmpl` + `lockScreenStyle.js` 动态玻璃色同步全部落地。
- [x] **M3.4 字体与个性化主题包系统**：BYOA Segoe UI 字体自动切换、控制面板 6 套 Aero 主题卡片、壁纸幻灯片、自定义主题方案及“字体管理（`fonts`）”真子页全部落地。
- [x] **M3.5 控制面板真子页扩展**：共落地 12 个真实可操作子页（含声音、显示、鼠标指针、默认程序、字体管理），全部通过实机 Wayland 验证。

<a id="m4"></a>
### M4：多显示器、全分辨率自适应与窗口玻璃 v2 — `已完成（3/3 完成，Wave 3 收口）`
- [x] **M4.1 自适应缩放引擎**：`displayMetrics.js` 统一适配 1080p / 2K / 4K 与分数缩放，`Win7NavBar` 适配 1x / 1.25x / 2x 高分屏清晰度。
- [x] **M4.2 多显示器全协同**：`taskbar.js` 支持 `primary-only` / `all-mirrors` / `per-monitor` 多屏模式与热插拔，`startMenu` / `desktopIcons` / `aeroPeek` / `flip3d` / `altTabSwitcher` 全面协同多屏工作区。
- [x] **M4.3 窗口玻璃 v2 与全应用兼容**：`windowGlass.js` 支持自定义黑白名单、第三方 Qt/Electron/浏览器/XWayland 兼容（硬排除 `potplayer-linux`）、多屏视差校准与启停零泄漏；`src/apps/common/aero7_window.py` 实现进程级动态 CSS 提供器，毫秒级同步玻璃配色到全部 9 大原生应用外框。

<a id="m5"></a>
### M5：经典附件深度打磨与生态协同 — `已完成（3/3 完成）`
- [x] **M5.1 Explorer 进阶功能**：异步毛玻璃复制/移动/删除进度窗与冲突处理、ZIP/TAR 压缩解压、常规/权限双标签属性页与目录统计、右键“新建 ▸”模板级联菜单、后台异步图片/视频两级缩略图缓存均已落地。
- [x] **M5.2 其余核心应用深度完善**：
  - **Task Manager**：已正式回迁并升级为 **Aero7 玻璃框 + 1:1 Windows 10 六标签任务管理器**（Processes / Performance / Startup / Users / Details / Services + 偏好持久化 + CPU 相关性弹窗 + Nice 优先级 + Ctrl+F 过滤）；
  - **Photo Viewer**：`PhotoViewer.dll` 四态精灵 + ±2 异步预加载 + 裁剪另存为 + `Gtk.PrintOperation` 打印；
  - **Notepad**：`Gtk.PrintOperation` 分页打印 + >2MB 大文件后台解码优化；
  - **Snipping Tool**：矩形/箭头标注 + 自定义笔色 + 完整撤销重做与快捷键闭环；
  - **Gadgets**：登录自启恢复开关 + 第 5 款“图片幻灯片”毛玻璃小工具。
- [x] **M5.3 安装器与 `potplayer-linux` 可选桌面联动**：`install.sh` / `uninstall.sh` 已支持对称的 `--with-potplayer-mime` / `--restore-potplayer-mime` 可选视频关联，零反向依赖。

<a id="m6"></a>
### M6：自动化测试、跨版本稳定性与 v1.0 发行 — `已完成（3/3 完成，Wave 3 收口）`
- [x] **M6.1 `src/` 深度自动化回归测试套件**：根目录 `tests/` 5 组共 70 项纯标准库 `unittest` 全部落地通过。
- [x] **M6.2 目标机视觉与运行回归流水线**：修复 `remote_ops.ps1` 的 `-Action sync` / `-Action smoke`（PowerShell 5.1）并落地一键实机综合回归 `-Action verify`（实机 `failures=0` 通过）。
- [x] **M6.3 跨 GNOME 47–49 兼容认证与 v1.0 发行打包**：补齐 15/15 纯开源 XCursor 指针、落地跨版本/启停泄漏守卫测试（`test_release_and_compat.py`）、纯开源离线发行脚本（`packaging/build_release.py` + `SHA256SUMS`）、AlmaLinux 10 RPM Spec（`packaging/aero7-glass-suite.spec`）、[ADR 0001](adr/0001-architecture-and-design-locks.md) 与 [v1.0 发行说明](RELEASE_NOTES_v1.0.md)，正式达成 **Aero7 Glass Suite v1.0.0**。

<a id="m7"></a>
### M7：v1.1 专项迭代（细节像素校准、经典电源弹窗、原生 SNI 托盘与跨发行版打包） — `已完成（5/5 完成，v1.1.0 收口）`
- [x] **M7.1 任务栏合并模式（显示窗口标签）+ 紧凑比例 + Desktop `Alt+F4` 联动**：新增 `taskbar-combine-mode`（`always` / `when-full` / `never`）、`use-classic-shutdown-dialog` 与 `pinned-sni-ids` 配置，落地 Win7 宽玻璃标签按钮、紧致比例及桌面 `Alt+F4`/开始菜单电源直通 `aero7-shutdown`。
- [x] **M7.2 原生 StatusNotifierItem (SNI) 托盘聚合 + 异构双屏 DPI 打磨**：`trayExtrasFlyout.js` 落地非侵入式纯 GJS `SniTrayWatcher` DBus 发现/置顶与 ARGB32 图标渲染；`displayMetrics.js` / `altTabSwitcher.js` / `flip3d.js` / `aeroPeek.js` 落地异构双屏独立缩放与 `clampRectToMonitor()` 边界钳制。
- [x] **M7.3 经典「关闭 Windows / 注销确认」原生 GTK4 对话框（`org.aero7.Shutdown`）**：1:1 复刻 Win7 关闭/注销/重启/睡眠/切换用户弹窗（442×256、原创/BYOA 横幅、下拉与动态说明、帮助窗、`--action`/`--dry-run`、5 语言），通过 AlmaLinux 10.3 Wayland 实机验证。
- [x] **M7.4 文件资源管理器（Explorer）像素级 Win7 比例与密度精修**：收紧顶栏至 ~58–61px、命令栏至 ~31–33px、精修导航树与详情列表浅蓝玻璃高亮条及底部 52px 双列详情窗格（GTK 4.16 零 CSS 错误）。
- [x] **M7.5 `aero7-shutdown` 安装/BYOA/测试闭环 + Fedora/EL10 RPM/COPR 构建脚手架**：对称接入 `install.sh`/`uninstall.sh`、BYOA `basebrd.dll` `#1121` 品牌横幅、`packaging/build_rpm.sh`（支持 EL10 & Fedora SRPM/COPR）并将回归测试扩充至 77 项全绿。

<a id="m8"></a>
### M8：v1.2 专项迭代（2K@125% Windows 7 视觉保真校准、毛玻璃光学分级与经典关闭框精修） — `已完成（5/5 完成，v1.2.0 收口）`
> **视觉真源**：基于 5 份原生 **Windows 7 旗舰版 SP1（2560×1440 @ 125% DPI）** 实机截图逐像素测绘，针对 AlmaLinux 10.3 默认 2K@1x 物理桌面统一按 **125% 视觉比例** 重校，同时保持 1080p@1x 与开启 Wayland 1.25x 分数缩放时零双重放大。

- [x] **M8.0 P0 热修：修复开始按钮点击无响应崩溃**：清除 `startMenu.js:1036` 遗留未定义变量 `largeScale`（引发 `ReferenceError` 及 GC 回调警告），为 `open()` 增加 `_buildMenu()` 失败安全回滚清理，并已同步至 AlmaLinux 10.3。
- [x] **M8.1 2K@125% Shell 几何标尺、任务栏、开始菜单与桌面图标校准**：
  - 任务栏高 `50px`、Start Orb `48px`、显示桌面条 `15px`、托盘图标 `20px`、双行时钟紧凑纯白居中；新增可选 GSettings 控制任务栏 Flip 3D 图标显隐（默认隐藏以还原 Start Orb 紧邻固定应用图标的经典节奏）；
  - 任务栏宽标签按钮（`when-full`/`never`）：宽 `158–160px`、高 `46–48px`、大图标 `30–32px`，显著拉开**激活态强冰白玻璃高亮框**与**非激活态轻透低对比玻璃**的层次差异；
  - 开始菜单精确收紧为 `510 × 572px`（左白栏 `310px` / 右玻璃栏 `188px` / 边框 `10px` / 头像框 `68×68px` 向上探出 `30px`），关机拆分按钮校准为 **`86 + 24 = 110px` × `33px`** 并与左侧 `35px` 搜索框严格水平齐平；
  - 桌面图标“中等”网格垂直步距校准为 `125px`，文字带紧凑锐利黑色右下投影；
  - `displayMetrics.js` 严格区分 2K@1x 与 2K@1.25x 分数缩放，杜绝双重放大；音量/网络/操作中心飞出面板同步接入自适应任务栏高度。
- [x] **M8.2 毛玻璃着色器光学校准与激活/未激活窗口玻璃差分**：
  - `glassShader.js` 任务栏分支提亮为清澈微熏蓝通透玻璃（告别暗黑闷色，保留顶部 1px 暗线 + 1px 冰白亮边）；
  - 开始菜单毛玻璃调为低饱和深烟熏灰蓝折射玻璃（压白窗清晰可读、压蓝壁纸透出青绿）；
  - 窗口玻璃着色器与 `windowGlass.js` 拉大**激活窗口**（清晰斜向 Aero Streaks、饱满晶蓝高光、深广外投影）vs **未激活窗口**（斜纹降至 ~12%、轻透浅银冰膜、薄外投影）差异，并将四边 `BEZEL_THICKNESS` 升至 `10px`、`HEADER_BAND_HEIGHT` 升至 `54px`、`EXTENDED_HEADER_BAND_HEIGHT` 升至 `88px`。
- [x] **M8.3 全局 2K@125% Design Tokens、GTK4/GTK3 主题与共享窗口底座升级**：
  - 升级 `tokens/aero7-tokens.json`、`src/themes/` 与 `src/apps/common/aero7_chrome.css` / `aero7_window.py`（及 `controlpanel.css` / `taskmgr.css` 外玻璃框）：四边玻璃框 `9–10px`、标题栏 `36px`、三联按钮 **`34 / 34 / 56 × 25px`**、基础字号按 125% 提升至 `~10.6–10.8pt` 阶梯；
  - **核心保真项**：所有未激活窗口（`:backdrop`）的关闭按钮 `×` **彻底褪去红色**，变为与最小化/最大化一致的中性灰白透明玻璃（仅 `:backdrop:hover` 恢复红光）；
  - `Aero7DialogWindow` 增加 `show_close_button: bool = True` 选项并暴露 `self.caption_wrap`；全局 `dropdown > popover > contents` 对齐 Win7 0px 直角白底 1px 灰框 + `#3399FF` 选中蓝。
- [x] **M8.4 文件资源管理器（Explorer）与截图工具（Snipping Tool）2K@125% 布局精修**：
  - Explorer 顶部玻璃导航区恢复真机 `80px` 舒展比例（顶留白使 `25px` 标题按钮与 `27px` 地址栏彻底分层、搜索框 `240px`、四边 `10px` 框 + `:backdrop` 同步降对比）、命令栏 `38px`、导航栏 `200px`、详情行高 `27px`、底部详细信息窗格 `65px`（含 `48px` 大预览图标）；
  - Snipping Tool 紧凑捕获窗口校准为 `336 × 152px`（仅最小化 + 关闭、单行精简工具栏 + 两行提示语 + **右下角经典蓝色圆形 `?` 帮助按钮**）。
- [x] **M8.5 经典「关闭 Windows」二次确认框 & Win7 原生 ComboBox 下拉菜单 1:1 精修 + 回归测试护栏**：
  - `aero7_shutdown.py` / `shutdown.css` 升级为 2K@125% 实测 **`628 × 310px`**、横幅视觉高 `90px`、无缝统一 `#F0F0F0` 背景（消除白灰割裂与横线）、**标题栏零控制按钮（无 `×`）**；
  - 修正 5 项顺序为真机 **`切换用户 / 注销 / 重新启动 / 睡眠 / 关机`**；
  - 1:1 复刻 Win7 `CBS_DROPDOWNLIST`：宽 `~420px`（右缘与“取消”近似齐平）、高 `27px`、展开态切换为天蓝按压光泽渐变（`#2C628B` 框），下拉列表 0px 尖锐直角零间隙贴合、无气泡箭头、自定义 `SignalListItemFactory` 消除 GTK4 对勾占位、严格等宽 `1px solid #646464` 框 + `21px` 紧凑行 + 纯实心 `#3399FF` 白字高亮；底部三按钮 `98 × 27px`（“确定”带经典冰蓝默认焦点发光框）；
  - 扩充 `tests/` 回归守卫至 83 项全绿。

<a id="m9"></a>
### M9：v1.3 专项迭代（Win7 旗舰版「个性化」完整生态 + 桌面图标/鼠标/账户图片 + 开始按钮与开始菜单精修 + 1:1 锁屏 UI 复刻） — `已完成（8/8 完成，v1.3.0 收口）`
> **视觉与功能基准**：严格对齐 Windows 7 旗舰版 SP1 实机界面与双机 `2560×1440` 无损实抓视觉闭环（涵盖个性化主控、7 大 Aero 主题、桌面背景、窗口颜色、声音、更改桌面图标、鼠标属性 4 标签、更改账户图片、开始按钮/开始菜单及 `authui.dll` 锁屏）；**明确不包含「屏幕保护程序」功能**。

- [x] **M9.1 个性化主页面与 7 大 Windows 7 Aero 主题引擎（`控制面板\外观和个性化\个性化`）**：
  - 将现有单页堆叠式个性化重构为 1:1 Windows 7 旗舰版「个性化」中枢：
    - 顶部面包屑严格对齐 `控制面板 > 外观和个性化 > 个性化`；
    - 左侧任务栏 1:1 复刻 Win7 入口：`控制面板主页`、**`更改桌面图标`**（唤起 M9.7 弹窗）、**`更改鼠标指针`**（唤起 M9.8 鼠标属性并直达「指针」页）、**`更改账户图片`**（跳转 M9.7 `更改图片` 向导页），以及左下角「另请参阅」（显示 / 任务栏和「开始」菜单 / 轻松访问中心）；
  - 完整实现 **7 套 Windows 7 旗舰版 Aero 主题**（替换当前 6 套占位主题），采用实机叠层壁纸拼贴 + 左下角半透明主题色毛玻璃方块预览卡片，每套均联动壁纸/幻灯片组 + 窗口玻璃色/透明参数 + 对应声音方案：
    1. **`Windows 7`**（`#74B8FC` 天蓝玻璃 + 默认单张极光壁纸 + `Windows 默认` 音效）
    2. **`建筑` (Architecture)**（`#0046AD` 深蓝玻璃 + 6 张建筑幻灯片 + `城市风光` 音效）
    3. **`人物` (Characters)**（`#98844C` 暖金玻璃 + 6 张人物幻灯片 + `人物` 音效）
    4. **`风景` (Landscapes)**（`#555555` 石板灰玻璃 + 6 张风景幻灯片 + `风景` 音效）
    5. **`自然` (Nature)**（`#8D5A94` 丁香紫玻璃 + 6 张自然幻灯片 + `花园` 音效）
    6. **`场景` (Scenes)**（`#6E3BA1` 暮光紫玻璃 + 6 张场景幻灯片 + `午后` 音效）
    7. **`中国` (China)**（`#D6A172` 琥珀陶红玻璃 + 6 张中国主题幻灯片 + `书法` 音效）
  - 支持 **“我的主题”**（实时检测“未保存的主题”、保存主题弹窗、删除自定义主题）与 Win7 叠层预览主题卡片网格；
  - 底部固定呈现 **3 大真子页入口及实时摘要**：**「桌面背景」**、**「窗口颜色」**、**「声音」**（**明确不实现、不展示「屏幕保护程序」入口**）；
  - 资产与安装流水线同步升级：开源引擎程序化生成 7 套主题壁纸组与音效映射作为纯开源回退；BYOA（`win_asset_converter.py` / `byoa_local_override.py` / `win7_collector` / `install.sh` / `uninstall.sh`）扩展支持提取/安装全部 7 套 Win7 壁纸组（含 `MCT-CN` 中国主题）及对应音效子目录（`Media/<Scheme>`），严格保持版权隔离与卸载 100% 对称。
- [x] **M9.2 桌面背景子页（`控制面板\外观和个性化\个性化\桌面背景`）**：
  - 新增独立子页路由与面包屑 `控制面板 > 外观和个性化 > 个性化 > 桌面背景`，支持无损返回「个性化」主页面；
  - 顶部提供「图片位置」下拉菜单（Windows 桌面背景 / 各主题壁纸组 / 图片库 / 纯色 / 「浏览…」自选文件夹）以及「全选」「全部清除」按钮；
  - 按主题分组展示缩略图网格，支持点击单选或**复选框多选**（勾选 ≥2 张自动启用幻灯片轮换）；
  - 底部对齐 Win7 原版：图片位置/填充模式（填充 / 适应 / 拉伸 / 平铺 / 居中，同步 GNOME `picture-options`）、更改图片时间间隔（10 秒～1 天）、「无序播放」复选框（联动 `systemd --user` 后台轮换器），以及「保存修改」与「取消」（取消时无损恢复原壁纸与幻灯片状态）。
- [x] **M9.3 窗口颜色和外观子页（`控制面板\外观和个性化\个性化\窗口颜色和外观`）**：
  - 新增独立子页路由与面包屑 `控制面板 > 外观和个性化 > 个性化 > 窗口颜色和外观`；
  - 1:1 复刻 Win7 **16 块标准 Aero 玻璃色块矩阵**（天空/暮光/海洋/森林/酸橙/太阳/南瓜/红宝石/紫红/腮红/紫罗兰/熏衣草/灰褐/巧克力/石板/霜冻，带高光玻璃胶囊质感与选中框）；
  - 落地「**启用透明效果**」复选框、「**颜色浓度**」滑块，以及可折叠展开的「**显示颜色混合器**」（色调 / 饱和度 / 亮度三路 HSV 实时滑块）；
  - 全部操作实时预览至 Shell 任务栏、开始菜单及所有原生 GTK4 应用玻璃外框；底部「保存修改」与「取消」（取消时回滚进入页面前的完整 GSettings 快照）。
- [x] **M9.4 声音功能子页联动（`控制面板\外观和个性化\个性化\声音`）**：
  - 打通「个性化」底部「声音」入口与面包屑上下文（`控制面板 > 外观和个性化 > 个性化 > 声音`，同时兼容「硬件和声音」入口）；
  - 升级声音配置页支持完整 Win7 **声音方案**体系：下拉切换「无声」「Windows 默认」及 **7 套 Aero 主题对应音效方案（城市风光 / 人物 / 风景 / 花园 / 午后 / 书法等）**，支持「另存为…」「删除」自定义方案；
  - 完善「程序事件」事件列表试听（「测试」按钮）、单条事件「浏览…」自定义 `.wav`/`.oga` 绑定，以及「**播放 Windows 启动声音**」开关（联动登录和弦自启项）。
- [x] **M9.5 底部任务栏开始按钮（Start Orb）与开始菜单 UI 像素级精修**：
  - **开始按钮（Start Orb）像素校准**（基于双机 `2560×1440` 无损实抓 3x 对比）：
    - 修正透明画布边距与容器内边距叠加导致的球体缩水问题（现仅 ~30px 且偏低），将可视玻璃球直径校准至真机 **`45–46px`**（50px 任务栏内上下各留 1–2px 垂直居中，同步校准开源 SVG 与 BYOA PNG 渲染尺寸）；
    - 彻底消除开始按钮右侧与固定图标区之间的**竖直矩形背景色差/接缝**，确保任务栏毛玻璃底纹从 `x=0` 连续贯通；
    - 精修默认/悬停/开启三态双层金属玻璃环、顶部弧形高光、底部青蓝内发光及平滑径向溢出辉光，校准水平节奏（球心 `x ≈ 31px`）。
  - **开始菜单（Start Menu）UI 与交互像素精修**（基于双机 `2560×1440` 无损实抓对比）：
    - 移除左白栏多余的「最近使用」蓝字标题，消除默认视图右侧多余的**现代深灰滚动条**；收紧行高、字体与图标排布使默认 9–10 项清晰贴合无溢出（仅展开「所有程序」长列表时启用 Win7 风格细滚动条）；
    - 将开始菜单外框改为 **顶部圆角（`7–8px`）+ 底部直角（`0px`）**，消除底部左右两角的圆角空隙与蓝像素溢出，严丝合缝贴合任务栏顶边；
    - 补齐左白栏底部「▸ 所有程序」上方渐隐细线与 Win7 标志性**浅冰蓝银渐变搜索底栏**（`#EBF3FD` → `#DCE6F4`），精修内凹搜索输入框与蓝灰放大镜、去除粗黑焦点框；同步修复 `startMenu.js` 键盘捕获改用 `captured-event`，使搜索框聚焦状态下按 **`Esc`** 可立即关闭开始菜单；
    - 将右栏顶部 `68×68px` 用户头像玻璃相框严格**水平居中于右侧玻璃栏**（修复当前偏右停靠问题），强化双层玻璃相框斜切高光与投影；将右侧分组线升级为 Win7 双线蚀刻玻璃细线（上暗下亮、两端渐隐），微调右侧文字间距与晶透悬停胶囊；
    - 精修「关机 \| ▸」拆分按钮玻璃高光、中间蚀刻竖缝及底部齐平基线（与左侧搜索框严格对齐），并微调开始菜单外玻璃亮度与 1px 暗外框 + 1px 亮内描边层次。
- [x] **M9.6 Windows 7 旗舰版锁屏 UI（`authui.dll` / LogonUI）1:1 复刻与 GDM 视觉统一**：
  - **解锁 GNOME Shell 47–49 运行时锁屏生命周期（根治锁屏扩展失效）**：
    - 在 `src/extension/metadata.json` 中正式声明 `"session-modes": ["user", "unlock-dialog"]`；
    - 重构 `src/extension/extension.js` 为严格的 **Session-Mode 隔离架构**：进入 `unlock-dialog` 锁屏模式时**仅启用 `AeroLockScreenStyler`**，严禁在锁屏态运行任务栏/开始菜单/桌面图标/窗口玻璃/全局快捷键（零桌面信息泄露，解锁或禁用扩展时 100% 清理还原）。
  - **1:1 复刻 Windows 7 旗舰版锁屏视觉与交互布局（`lockScreenStyle.js` + `gnome-shell.css.tmpl`）**：
    - **全屏清澈极光背景与去顶栏**：消除 GNOME 默认重度暗色高斯模糊遮罩与锁屏顶栏黑条，全屏清晰呈现 Win7 极光登录壁纸（开源 `aero7-logon.png` / BYOA `backgroundDefault.jpg`），去除冗余大块黑灰外卡片，让核心认证单元直接通透悬浮于极光背景之上；
    - **中心认证单元 1:1 复刻**：
      - 圆角方形 **`authui.dll` 双层水晶玻璃头像相框**（2K@125% 约 `156×156px`，含顶弧白光反射与柔和投影，读取 `~/.face` 真实用户头像，取代 GNOME 扁平圆形小头像）；
      - 相框下方居中纯白带软阴影用户名（`Segoe UI` ~22–24px）与「已锁定」状态副标题；
      - 标志性**纯白内凹密码框 + 右侧贴合蓝色水晶箭头提交按钮（`→`）**并排组合（含青蓝焦点外光晕、Caps Lock 提示、密码错误反馈与登录旋转圈过渡）；
      - 下方居中经典通透毛玻璃**「切换用户」胶囊按钮**；
    - **底部三区标志性控件与品牌水印**：
      - **底部正中**：白色半透明品牌水印（开源程序化四色玻璃徽标 + `Aero7 Glass` 字标，BYOA 自动替换为 `basebrd.dll` `#1120` 125% 高清白字水印）；
      - **左下角**：蓝晶毛玻璃方形**「轻松访问」辅助功能图标按钮**（弹窗切换屏幕键盘 / 高对比度 / 大号文本 / 屏幕阅读器）；
      - **右下角**：经典**红宝石毛玻璃关机拆分按钮（`⏻ \| ▴`）**（弹出重启 / 睡眠 / 关机玻璃菜单）及相邻输入法语言短码指示胶囊；
    - **时钟幕布与直达解锁流**：同步美化 GNOME 锁屏待机时钟幕布（清澈极光底 + 轻盈毛玻璃时钟）并支持任意按键/点击无缝切入 Win7 密码解锁态（同时提供 GSettings 开关兼容偏好）。
  - **GDM 开机登录页同步对齐（`src/gdm/gdm-overlay.css.tmpl` + `tokens/aero7-tokens.json` + BYOA/安装闭环）**：
    - 将 GDM 冷启动登录界面同步校准至一致的 Win7 `authui.dll` 头像玻璃相框、密码框、蓝晶箭头提交按钮、红宝石关机按钮与底部白字品牌水印，确保「开机登录」与「`Super+L` 会话锁屏」视觉 100% 统一；
    - 同步补齐 `basebrd.dll` `#1120` 锁屏水印的开源生成、BYOA 提取、`install.sh`/`uninstall.sh` 对称安装回滚及 `unlock-dialog` 隔离安全单元测试。
- [x] **M9.7 更改桌面图标设置与更改账户图片向导页（`控制面板\用户帐户和家庭安全\用户帐户\更改图片`）**：
  - **「桌面图标设置」经典弹窗（由个性化左侧栏 `更改桌面图标` 唤起）**：
    - 1:1 复刻 Win7「桌面图标设置」独立 Aero7 模态窗（单标签 `桌面图标`、右上仅关闭按钮 `×`）；
    - 上半区 5 项桌面系统图标复选框：`计算机(M)`、`用户的文件(U)`、`网络(N)`、`回收站(R)`、`控制面板(O)`（同步在 `schemas/*.gschema.xml` 与 `desktopIcons.js` 补齐 `desktop-show-network` 第 5 枚「网络」虚拟图标、`desktop-allow-theme-icons` 与自定义图标路径覆盖键）；
    - 中间白色凹陷图标定制列表：水平展示 `计算机`、`<用户名>`、`网络`、`回收站(满)`、`回收站(空)` 当前图标，配备 **`更改图标(H)...`**（弹出内置图标库/本地图标浏览并持久化覆盖）与 **`还原默认值(R)`**，下方提供 **`允许主题更改桌面图标(L)`** 复选框；
    - 底部经典 **`确定` / `取消` / `应用(A)`** 三按钮（`应用` 不关窗即时刷新桌面图标，`取消` 无损放弃未应用修改）。
  - **「更改账户图片」1:1 独立向导页（`控制面板\用户帐户和家庭安全\用户帐户\更改图片`）**：
    - 支持从「个性化」左侧栏 `更改账户图片` 及「用户帐户」子页直达，顶栏面包屑严格显示 **`控制面板 > 用户帐户和家庭安全 > 用户帐户 > 更改图片`**，采用 1:1 实机**无左侧边栏全白居中向导布局**；
    - 顶部蓝字标题「为您的帐户选择一个新图片」+ 左侧 Win7 水晶玻璃头像相框实时预览与右侧用户名/账户类型/`密码保护`状态 + 提示语「您选择的图片将显示在欢迎屏幕和『开始』菜单上。」；
    - 中间细框头像网格（9 列紧凑矩阵，覆盖全部 37 张 BYOA Win7 头像 + 8 张开源玻璃头像，支持点选高亮预览而非立即落盘）+ 左下角 **`浏览更多图片...`**（`Gtk.FileDialog` 导入本地图自动 128×128 居中裁切预览）；
    - 水平分隔线下方右对齐 **`更改图片`**（未变更时置灰，点击落盘 `~/.face` 并异步同步 `AccountsService`、实时联动开始菜单与 M9.6 锁屏头像后返回来源页）与 **`取消`** 按钮。
- [x] **M9.8 经典「鼠标 属性」四标签配置（鼠标键 / 指针 / 指针选项 / 滑轮）**：
  - 支持从「个性化」左侧栏 **`更改鼠标指针`** 唤起独立 Aero7 模态弹窗并默认定位于「**指针**」标签页（同时兼容控制面板 `硬件和声音 > 鼠标` 入口），1:1 复刻 Win7 四标签布局（不含「硬件」标签）：
    - **「鼠标键」标签页**：`切换主要和次要的按钮(S)`（左利手真实联动 `left-handed`）+ 交互式鼠标按键高亮图示、双击速度滑块（慢↔快，联动 `double-click`）+ **可真实双击开合的文件夹测试动画图标**、单击锁定开关；
    - **「指针」标签页**：方案下拉框（已安装 XCursor 方案 + 用户自定义方案）+ `另存为(V)...` / `删除(D)` + 右侧大号实时指针预览窗；15 项完整 Win7 指针角色滚动列表（正常选择 / 帮助选择 / 后台运行 / 忙 / 精确选择 / 文本选择 / 手写 / 不可用 / 垂直/水平/对角线调整大小 / 移动 / 候选 / 链接选择）原生二进制 XCursor 预览；下方 `启用指针阴影(E)`、`允许主题更改鼠标指针(L)`、`使用默认值(F)` 与 `浏览(B)...`（支持为单个角色浏览替换自定义光标并自动生成用户覆盖 XCursor 主题）；
    - **「指针选项」标签页**：移动速度滑块（联动 `speed`）+ `提高指针精确度(E)`（联动 `accel-profile` 自适应/平坦）、自动移动到默认按钮选项、可见性区（显示指针轨迹、打字时隐藏指针、**`当按 CTRL 键时显示指针的位置(S)`** 真实联动 `locate-pointer`）；
    - **「滑轮」标签页**：垂直滚动行数微调框（默认 3 行）与「一次滚动一个屏幕(O)」单选、水平倾斜滚动字符数设置（联动滚轮方向/滚动配置）；
    - 底部统一 **`确定` / `取消`（无损回滚） / `应用(A)`（实时生效）** 三按钮。

<a id="m10"></a>
### M10：v1.4 专项迭代（任务栏图标与玻璃光学校准 + 全量功能性窗口 1:1 Win7 真机 UI 深度重构） — `已完成（5/5 完成，v1.4.0 收口）`
> **视觉保真铁律（Screenshot-First Parity）**：彻底解决各类功能窗口“功能已实现但 UI 偏离原版 Win7（残留现代 Web 卡片、大圆角徽章、过宽间距/扁平控件）”问题。每路轨道开工前**必须先从本地 Windows 7 旗舰版 SP1 虚拟机实时抓取对应窗口的 `2560×1440 @ 125%` 无损原图**作为唯一视觉真源，逐像素对齐窗体形态、控件密度、边框/分组框/标签页/按钮质感，并于改造后通过 `remote_ops.ps1 -Action visual-loop` 做双机 2K 同屏对比验收（任务管理器 `src/taskmgr/` 继续严守 **Aero7 毛玻璃外框 + 1:1 Win10 内部界面** 规范锁）。

- [x] **M10.1 P0 热修：底部任务栏图标尺寸校准与窗口标题栏清透磨砂光学调优（已实机 2K 验真）**：
  - `displayMetrics.js` / `taskbar.js`：2K@125%（`50px` 任务栏）固定与运行图标尺寸由 `32px` 校准至真机 **`40 × 40px`**（宽标签按钮图标 `38px`、槽宽 `75px`，1080p@1x 保持 `32px`）；
  - `schemas/*.gschema.xml` / `windowGlass.js` / `glassShader.js` / `pages_personalize.py`：将窗口标题栏默认 `window-blur-radius` 由 `22` 精校至 Win7 DWM 紧致清透 **`6`**（彻底避开 GNOME 49 `Shell.BlurEffect` 超阈值降采样发泥发糊）、任务栏/开始菜单 `blur-radius` 由 `26` 精校至 **`10`**、标题栏 `brightness` 升至 `0.98`，并接入 `windowGlass.js` 对 `enable-glass-transparency` 的同步响应。
- [x] **M10.2 全局 Win7 Win32 控件样式基线重塑（去现代 Web 卡片化）**：
  - 梳理并重构 `tokens/aero7-tokens.json`、`src/themes/gtk-4.0/gtk.css.tmpl`、`src/themes/gtk-3.0/gtk.css.tmpl`、`src/apps/common/aero7_chrome.css` 与 `src/apps/controlpanel/controlpanel.css` 中的高频控件基线（增量新增 47 个 Win32 Token）；
  - 统一落地原生 Win32 级共享控件规范：经典 `1px #D5DFE5` 带嵌入蓝字标题 **GroupBox 分组框**、经典盾形金属滑块与底刻度线、紧致 `23–25px` 3D 边框下拉框（含全局 `dropdown > button arrow` `pan-down-symbolic` 箭头）与微调框、经典凹陷白色多列列表与浅银表头、紧致标准弹窗按钮（`75–88 × 25px`），全面清退现代圆角大白卡、彩色药丸徽章与过度留白；
  - 校准控制面板默认窗口尺寸（2K@125% `1180×740`）与顶部导航/面包屑/搜索栏精细像素质感。
- [x] **M10.3 「声音」4 标签 Win32 属性弹窗重构 & 「个性化」核心界面 1:1 像素对齐**：
  - **「声音」（`mmsys.cpl`）彻底重构**：由长滚动现代卡片页面重构为 1:1 Windows 7 经典 **4 标签模态属性弹窗（`播放` / `录制` / `声音` / `通信`，`478×556px`）**，底部固定 **`确定` / `取消` / `应用(A)`** 事务提交；从「个性化」底部「声音」入口点击时默认弹出并直达第 3 个「**声音**」标签页（保留 7 大 Aero 主题声音方案、`[-] Windows` 19 项程序事件树状列表、绿三角试听/浏览、启动声音开关，并在「播放/录制」页提供真实 `wpctl/pactl` 设备列表、10 段绿色电平条、默认勾选徽章与属性/配置入口）；
  - **「个性化」主页 1:1 对齐 Win7 实图**：取消未选中主题卡片的巨大白框边框，收紧卡片宽度使 **全部 7 套 Aero 主题（Windows 7 / 建筑 / 人物 / 风景 / 自然 / 场景 / 中国）单行横排完整展示无需滚动**；底部 3 大入口改为经典 **`48×48` 图标居中在上 + 蓝字标题 + 灰字副标题居中在下** 垂直排布（明确继续不含屏保）；
  - **「桌面背景 / 窗口颜色和外观 / 更改图片 / 桌面图标设置 / 鼠标属性」细节像素精修**：对照 Win7 2K 原图细化缩略图边框/悬停勾框、16 色块内嵌高光与颜色混合器、鼠标属性 4 标签内边距与测试文件夹交互质感。
- [x] **M10.4 控制面板其余 9 大核心子页 1:1 Win7 真机 UI 去卡片化重构**：
  - 逐一对照 Windows 7 旗舰版 2K 真机截图，彻底消除现代卡片/仪表盘感：
    - **控制面板主页**：严格对齐 Win7 类别视图 `#006E12` 绿标题 + 蓝色任务子链双列节奏与大/小图标密度；
    - **系统（`sysdm.cpl`）**：还原左侧标志性 Win7 极光渐变装饰竖带 + 顶部大号版本徽标 + 无卡片分组信息排布 + 右下角经典正版标识区；
    - **网络和共享中心**：1:1 复刻顶部横向网络拓扑图（本机 ── 网络 ── Internet 实线连接，兼容 AlmaLinux `/usr/sbin/ip` 回退路径）+ 活动网络查看区 + 底部 3 项网络快捷操作；
    - **电源选项**（经典单选电源计划 + 右侧「更改计划设置」链 + 可折叠附加计划）、**程序和功能**（浅蓝命令条 + 5 列详情列表与深色文字选中态 + 底部详情栏）、**区域和语言**（紧凑 Win32 多标签属性布局）、**显示**（100%/125%/150% 单选大纲与预览）、**用户帐户**（经典左侧任务 + 右侧水晶头像与操作链）与 **默认程序 / 字体管理**（Win7 文件夹式大图标字体浏览画布）。
- [x] **M10.5 核心桌面附件应用 1:1 Win7 真机像素校准与双机视觉验收**：
  - 逐一对照 Win7 旗舰版 2K 原图精修全部核心独立应用的 UI 细节与默认比例：
    - **文件资源管理器（Explorer）**：顶栏导航球/面包屑/搜索框像素复校、冰蓝命令栏分隔与列表表头/滚动条/详情窗格精修；
    - **计算器（Calculator）**：精确对齐标准（`282×401`）/科学（`526×401`）/程序员（`526×483`）3 模式窗体比例、LCD 渐变屏数字排版、三层灰白/浅蓝玻璃按键光泽与经典 22px 菜单栏；
    - **记事本（Notepad）** & **运行（Run）**：精确校准 22px 菜单栏 / `#F0F0F0` 状态栏密度、「运行」弹窗 2K@125% 尺寸（`486×236`）、组合框与底部三按钮；
    - **照片查看器（Photo Viewer）** & **截图工具（Snipping Tool）** & **桌面小工具（Gadgets）**：校准 33px 顶部冰蓝命令栏、底部悬浮毛玻璃三段控制胶囊与原生透明播放球精灵、批注工具栏与小工具库网格；
    - **任务管理器（Task Manager）**：严守设计锁（Aero7 毛玻璃外框 + 1:1 Win10 内部界面），同步适配新 `radius=6` 清透外框与 2K@125% 紧凑字号/表头细节；
    - **开始菜单右侧列表项按压态对齐**：实测确认 Win7 真机右侧 `PlacesList` 悬停与按下保持 100% 一致（`0 / 7,650` 像素差异），移除 `startMenu.js` 多余的深色凹陷按压态与 `1px` 文字下移。

<a id="m11"></a>
### M11：v1.5 专项迭代（开始菜单 P0 精修收口 + 锁屏与 GDM 开机登录界面 Win7 LogonUI / AuthUI 1:1 架构级重构） — `全部完成并发布 v1.5.1（M11.0–M11.5 全量收口）`
> **核心决策锁（2026-12-13 用户确认）**：
> 1. **锁屏直达密码主屏**：完全对齐 Windows 7，按 `Super+L` 直接显示头像与密码输入框，**取消 GNOME 现代大时钟幕布拦截**；
> 2. **GDM 突破纯 CSS 天花板**：采用 **「独立零特权系统级 GDM 扩展（`aero7-logon@aero7-theme`，带异常自动熔断与一键无损回滚）+ GResource CSS 双保险」**，让冷启动 GDM 登录与 `Super+L` 会话锁屏共享同一套 Win7 LogonUI 引擎，实现 1:1 视觉与交互统一；
> 3. **真源与双轨原则**：以本地 Windows 7 旗舰版 SP1 `authui.dll`（112 项原生位图）+ `zh-CN/basebrd.dll.mui` + 双机 `2560×1440 @ 125%` 无损实拍为唯一视觉真源；Track A 纯开源 1:1 Cairo/SVG 与 Track B 本地 BYOA 原生精灵同步演进，严守版权隔离与 GDM 零变砖红线。

- [x] **M11-P0 前置热修：开始菜单与开始按钮像素/动效收口（含扩展首选项 Win7 化）**：
  - 清理 `prefs.js` 全部 30 项改变主题/特效的自定义设置并重构为 1:1 Win7 Aero Glass 对话框窗体（含 GTK4 Libadwaita `dialog-host` 切口优先级修复）；
  - 修复开始按钮（Start Orb）点击时 `icon.translation_y = 0.8` 导致的下移问题（对齐 Win7 0px 垂直位移）；
  - 修复 Mutter 49 `Shell.BlurEffect` + `AeroGlassShaderEffect` 离屏 FBO `(-2, -2, +1, +1)` 外溢导致的任务栏上溢、开始菜单底边与任务栏重合及底部边框偏窄问题（`glassShader.js` 离屏目标矩形回映射 + `clip_to_allocation: true` + 恢复对称底部 1px 亮白内倒角/1px 暗外边线 + `displayMetrics.js` 8px@2K 对称边框 + `_menuRoot.set_clip` 底边硬裁切）；
  - 修复开始菜单在右侧菜单栏来回滑动或快速移出时，头像下方正方形 `box-shadow` 区域因未置 `visible = false` 与 70ms 重置抖动导致的反复闪烁问题（状态机瞬切 + `rightPane` 跨分隔线防抖）。
- [x] **M11.0 双机 2K 实机取证与 GNOME 49.5 GDM/UnlockDialog 契约建档**：
  - 已完成 Windows 7 旗舰版 SP1 `authui.dll`（112 项原生位图逐像素框体切口与五态精灵图谱）与 `zh-CN/basebrd.dll.mui`（中文 `Windows 7 旗舰版` 438×63 白字水印）精确测绘；
  - 已冻结 GNOME Shell 49.5（`unlock-dialog` + `gdm` 系统级扩展 `/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme` + `gdm.d` dconf）架构与三路并行文件边界，落盘至 [docs/M11_LOGONUI_CONTRACT.md](M11_LOGONUI_CONTRACT.md)。
- [x] **M11.1 `authui.dll` & 本地化品牌水印双轨资产管线（开源 1:1 + BYOA 原生精灵）**：
  - `win_asset_converter.py` / `byoa_local_override.py` 提取 `authui.dll` 全部 30 项核心精灵（`#12238` 238×238 / `#12223` 190×190 枕形水晶大头像框、`#12233..12237` 100×100 用户瓷砖框、`#12259..12273` & `#12277..12291` 蓝晶提交按钮、`#12213` 轻松访问蓝底分段圆轮、`#12292..12318` 红宝石电源拆分五态）及优先适配 `zh-CN/basebrd.dll.mui`（中文 `Windows 7 旗舰版` 白字水印），同步输出至系统全局可读目录 `/usr/share/aero7-glass/logon/`（`0644`）；
  - 开源轨道（`generate_assets.py`）1:1 重绘 30 项微外鼓枕形水晶框、分段无障碍圆轮与红宝石电源拆分矢量，并补齐控制面板「更改图片」同步至 `AccountsService` 使 GDM 冷启动可见真实头像。
- [x] **M11.2 共享 Win7 LogonUI 渲染引擎与锁屏（`unlock-dialog`）1:1 深度重构**：
  - 抽离零桌面依赖共享引擎 `src/logon/logonCore.js`（`Win7LogonEngine`）同时服务 `unlock-dialog` 与 `gdm`，`lockScreenStyle.js` 瘦身为薄委托器，5 语言 `i18n.js` 达 `330/330` 键齐平；
  - **取消 GNOME 锁屏前置大时钟幕布**：按 `Super+L` 直达纯净全屏极光底图 + 居中 Win7 认证主屏（多屏无暗化无模糊）；
  - 1:1 校准居中认证单元：`238×238` 枕形水晶大头像框（垂直黄金位 ~44%）、纯白细体用户名与 `已锁定` 副标题、隐藏原生 `PasswordEntry` 眼睛图标与按钮、紧凑纯白内凹密码框 + 紧邻 4px 蓝晶 `→` 按钮、下方半透玻璃「切换用户」胶囊、**Win7 青蓝旋转环 +「欢迎 / 正在解锁」过渡态** 与经典错误提示 + 单枚「确定」按钮；
  - 校准四角与底部三区：左上角浅蓝语言栏（仅多布局显示）、左下角蓝晶「轻松访问」+ 经典浅灰弹窗、底中高清白字水印、右下角红宝石电源拆分（主段触发默认动作、右翼 `▴` 向上弹出 **经典 Win32 浅银灰 `#F0F0F0` 菜单**）；联调清零 8 处 St CSS 逗号多值阴影与补齐 GDM 异步用户加载防白屏保护（`_unhideStockActor`）。
- [x] **M11.3 GDM 开机登录界面架构级升级（零特权系统扩展 + GResource CSS 双保险）**：
  - 构建极简、零桌面特权的系统级 GDM 扩展 **`aero7-logon@aero7-theme`**（`src/logon/`，安装至 `/usr/share/gnome-shell/extensions/`，经 `/etc/dconf/db/gdm.d/99-aero7-glass` 启用，内建异常自动熔断降级至原生 GDM）；
  - 1:1 复刻 Win7 GDM 交互：彻底隐藏顶部登录黑条、将竖排深灰用户列表重构为 **Win7 水平居中水晶方框用户墙**（`100×100` 枕形玻璃框 + 悬停青蓝辉光 + 下方白字用户名 + 底部「其他用户」）、点击用户平滑展开为与锁屏 100% 同构的 `238×238` 单用户密码视图、保留低干扰桌面会话切换入口；
  - 同步精修 `tokens/aero7-tokens.json`、`src/gdm/gdm-overlay.css.tmpl`、`src/themes/gnome-shell/gnome-shell.css.tmpl` 与 `gnome-shell-theme.gresource` 兜底纹理，消除冷启动深灰闪烁。
- [x] **M11.4 GDM 安装/回滚对称、安全测试与双机 2K 实机双场景验收**（*已于 `v1.5.0` 收口：111/111 单测、纯净室归档、EL10 RPM 及 GDM 4 态实机 2560×1440 闭环验看全绿通过*）：
  - `install.sh --with-gdm` / `uninstall.sh --restore-gdm` 与 RPM/纯净室打包 100% 对称管理新系统扩展、`/usr/share/aero7-glass/logon/`、`gdm.d` dconf 及 `.aero7-backup`；
  - 扩充 `tests/test_m11_logonui_gdm.py` 覆盖 `authui.dll` 资产解码（含 `UIFILE #12400` 电源/玻璃按钮 ID 校验）、`aero7-logon` 隔离与熔断守卫、St CSS 单阴影与禁负 margin/禁百分比 `background-size` 规范、GDM 异步加载安全与安装回滚对称性（全量 **111/111 单元测试** 通过）；
  - 已在 AlmaLinux 10.3 完成 `--with-gdm` 全量部署与 GDM 四态交互实机 2560×1440 闭环验看。
- [x] **M11.5 登录与锁屏（GDM + `Super+L`）UI 细节 1:1 像素级深度精修**（*已于 `v1.5.1` 收口：扩展 37 项 `authui.dll`/`imageres.dll` 精灵与纯开源 SVG/Cairo 双轨，落地 1:1 无模糊 9-slice 编辑框、1×21px 530ms 闪烁光标叠加层、Win7 125% 锁屏大尺寸密码框 `281×32px` 与「切换用户」`145×36px`、圆形蓝晶提交球 `#12291`、Win7 尖角 Caps Lock 气泡与黄色感叹号错误页 PAM 复位守卫，并同步将 Explorer 及全套 Aero7 窗口玻璃边框由 `12px` 校准至 Win7 真机 `9px`*）：
  - **密码输入窗口 & 用户名输入框 1:1 细节精修（核心重点）**：
    - 复刻原版 `authui.dll` 多层文本框边框质感：非聚焦态深灰蓝外框 + 顶部/内侧 1px 柔和凹陷阴影 + 纯白内底；聚焦态精确 Win7 外层青蓝柔光描边 + 内侧锐利蓝灰框线（告别单层平直框感），圆角收紧至 Win7 经典 `2px` 锐利微圆角；
    - 精校输入框宽高、左右/上下内边距、光标高度与垂直基线居中；校准占位提示语（`密码` / `用户名`）字号、字重与浅灰色阶；校准密码圆点掩码（`●` 尺寸、字重、间距与高对比纯黑质感）及 VIEW C（其他用户）双输入框垂直间距、等宽对齐与右侧 `→` 按钮基线 0px 齐平；
    - **Caps Lock 大写锁定提示气泡升级**：将当前纯红色条块重构为 1:1 Win7 经典**带顶部三角尖角的浅白渐变圆角提示气泡**（黄色感叹号警告图标 + 粗体「Caps Lock 已打开」+ 两行说明文字），锚定在密码框正下方；
  - **蓝晶提交箭头（`→`）与玻璃胶囊按钮（`切换用户` / `确定`）微质感对齐**：
    - 精确校准 `→` 提交按钮与密码框严格等高、4px 紧邻、垂直中线零偏差、上半弧形玻璃高光与悬停/按下/禁用四态过渡；
    - 校准「切换用户」与错误页「确定」玻璃胶囊的宽高比例、文字字号/锐利软阴影（防止透明背景下发虚）及键盘焦点态；
  - **大头像水晶框、用户瓷砖墙与文字排版精修**：
    - 逐像素核查 `238×238` 大头像框（`#12238`）与 `100×100` 瓷砖框（`#12237/#12233/#12235`）的内切口贴合度（消除头像与内倒角间 1px 缝隙或溢边），提升「其他用户」100% 透明空头像玻璃框的内外折射边缘清晰度；
    - 校准用户名纯白字重/柔和双层阴影可读性、「已锁定 / 已登录」副标题字号与间距、以及用户瓷砖墙悬停青蓝光环、选中银环与文字截断；
  - **四角控件、Win32 关机菜单与过渡/错误态收口**：
    - 精修左下角「轻松访问」与右下角红宝石「关机 \| ▴」拆分按钮的四态外发光、边线锐度与贴边距离；
    - 精修 Win32 `#F0F0F0` 弹出菜单行高、悬停淡蓝双边框胶囊内边距、图标/勾选列对齐与菜单投阴影；
    - 精修「欢迎 / 正在解锁」青蓝旋转环光斑质感与文字基线、密码错误提示页（经典警告图标 + 居中文案 + 聚焦「确定」按钮），确保 **GDM 开机登录态与 `Super+L` 锁屏态**、**纯开源模式与 BYOA 模式** 100% 像素级一致并通过 1:1 局部放大双机对照验收。

---

### Post-v1.5 专项计划：原生桌面工具 1:1 Windows 7 像素级与交互深度复刻（M12–M14 / v1.6–v1.8）

> **立项背景（2026-12-13）**：M0–M3 期早先复刻的文件资源管理器、控制面板及经典附件工具虽已在 M10 完成首轮“去现代卡片化”改造，但受限于单轮覆盖面过大，在窗体比例、融合导航栏、Win32 控件切片、菜单/弹窗质感与亚像素细节上仍与原版 Windows 7 旗舰版存在明显偏差。现将全套原生工具拆分为 **3 个专项深度迭代里程碑（M12 → M13 → M14）**，禁止“一锅烩”浅改，全面推行已在 M11 跑通的 **「四步 1:1 复刻铁律（Evidence-First 1:1 Parity Protocol）」**：
> 1. **双源取证与契约冻结**：每路轨道开工前，必须从本地 Windows 7 旗舰版 SP1 参考虚拟机（`2560×1440 @ 125%`）实抓目标工具的全状态无损原图（默认 / 悬停 / 按下 / 展开 / 失焦 / 二级弹窗），并结合 `extracted/win7-ultimate/` 对应原版二进制（`ExplorerFrame.dll`、`shell32.dll`、`aero.msstyles`、`PhotoViewer.dll`、`calc.exe`、`SnippingTool.exe`、`sidebar.exe`、`notepad.exe` 等）测绘精确尺寸、9-slice 切片与色彩，先落盘差距契约文档再改代码；
> 2. **共享原语下沉复用**：凡跨工具通用的毛玻璃边框/三联按钮、融合导航栏（`Win7NavBar`）、Win32 右键菜单/下拉框/分组框/列头/滚动条/多标签属性弹窗基类，一律沉淀至 `src/apps/common/` 与 `tokens/aero7-tokens.json`，从源头根除现代 GTK4 扁平残影；
> 3. **永久设计边界锁**：所有 Windows 7 经典工具严格按 1:1 Win7 旗舰版复刻（个性化明确**不含屏幕保护程序**）；**唯一永久例外为任务管理器（`src/taskmgr/`），固定采用「Aero7 四边毛玻璃外框 + 1:1 Windows 10 六标签内部界面」，严禁改回 Win7 六标签**；
> 4. **双机 1:1 局部放大验收**：每项交付必须经 `remote_ops.ps1 -Action visual-loop` 在 AlmaLinux 10.3 实抓 `2560×1440` 原图，并与 Win7 原图执行关键区域 **1:1 局部裁切对比** + GTK4 CSS 零解析错误 + 5 语言对齐 + 单元测试护栏。

<a id="m12"></a>
### M12：v1.6 专项迭代（公共窗口底座 + 文件资源管理器 Explorer 1:1 像素与交互深度复刻） — `已完成（5/5 完成，v1.6.0 收口）`
- [x] **M12.0 双机 2K@125% 取证与 Explorer/Common 差距契约冻结**：
  - 已完成 Win7 旗舰版 SP1（`2560×1440 @ 125%`）与 AlmaLinux 10.3 基线逐像素测绘（边框 `9px`、顶栏 `77px`、命令栏 `39px`、导航窗格 `198px`、详细信息窗格 `66px` 贴底无冗余状态栏、`ExplorerFrame.dll` 56 项与 `aero.msstyles` 标尺），冻结三路零冲突跨轨 API 与文件边界至 [docs/M12_EXPLORER_PARITY_CONTRACT.md](M12_EXPLORER_PARITY_CONTRACT.md)。
- [x] **M12.1 共享窗口底座与 Win7 导航条（`src/apps/common/` + `tokens/`）1:1 精修**：
  - 统一精校 `Aero7AppWindow` / `Aero7DialogWindow` 四边毛玻璃边框宽度、斜向玻璃反光、顶部贴边零缝三联按钮及 `:backdrop` 失焦褪红光学层次，同时提供可复用的 **Win32 菜单带左 28px 图标凹槽竖线**（`Win32MenuPopover`）与 **Win32 多标签属性弹窗（`确定 / 取消 / 应用(A)`）**（`Aero7PropertySheetDialog`）公共基类；
  - 1:1 精修 `Win7NavBar`：融合式后退/前进水滴球与历史下拉小三角（真 9-slice / 125% 原生精灵五态零形变）、`set_backdrop()` 失焦联动、面包屑地址栏（内嵌目录图标、段间 `▸` 弹出同级子目录菜单、右侧独立刷新/停止分段按钮、点击空白无缝切换路径编辑态）、实时搜索框（右置斜体占位词、放大镜与清除 `×` 切换）。
- [x] **M12.2 文件资源管理器主界面 1:1 像素与交互重塑（`src/explorer/`）**：
  - **动态上下文冰蓝命令栏**：按当前位置（`计算机` / `回收站` / `图片` / `普通文件夹`）动态切换真实 Win7 上下文命令，右侧精确对齐「更改视图」8 档垂直滑块弹窗 + 预览窗格按钮 + 蓝色圆形 `?` 帮助按钮；完整打通 `组织 → 布局` 与 `Alt` 实时显隐经典 22px 菜单栏 / 详细信息窗格 / 预览窗格 / 导航窗格；
  - **左侧导航窗格**：严格对齐纯白底色、`收藏夹 / 库 / 计算机 / 网络` 分组与悬停浮现空心/实心折叠小三角（`▷/◢`），选中与悬停采用 Win7 冰蓝渐变细框胶囊；
  - **中央内容画布全视图校准**：「计算机」蓝字折叠分组头（右侧渐隐细蓝线）+ 立体绿/红磁盘容量条（含 `computer:///` CLI 直达与 `Gio.FileInfo.has_attribute` 零告警防护）；「详细信息」3D 银灰表头、8 档视图排版密度与 5 语言 288 词条对齐；
  - **底部详细信息窗格 & 预览窗格**：`66px` 贴底浅冰蓝渐变底纹与顶部细蓝亮线（默认不显示冗余底部状态栏）、左侧立体缩略图/图标与右侧双列动态元数据。
- [x] **M12.3 资源管理器二级弹窗与右键菜单 1:1 精修**：
  - 对齐 Win32 右键上下文菜单（左 28px 图标槽 + `#E2E3E3`/`#FFFFFF` 蚀刻竖线 + 级联「查看 / 排序方式 / 新建」）；
  - 升级「属性」3 标签弹窗（常规 / 权限 / 详细信息，内置纯 stdlib 图像尺寸解析）、新增 2 标签「文件夹选项」弹窗（`src/explorer/folder_options_dialog.py`，持久化隐藏文件/扩展名/导航树选项），并精修毛玻璃异步进度与压缩/解压辅助模块。
- [x] **M12.4 Explorer 双机 2K@125% 局部放大验收与回归护栏**：
  - 新增 22 项用例的 [tests/test_m12_explorer_parity.py](../tests/test_m12_explorer_parity.py)，完成 AlmaLinux 10.3 全 6 场景实机 Wayland 抓图验真（0 运行时告警）、GTK4 CSS 零报错、5 语言全量对齐与 134/134 单元测试全绿。

<a id="m13"></a>
### M13：v1.7 专项迭代（控制面板 Control Panel 全量主页、子页与 Win32 属性弹窗 1:1 深度复刻） — `已完成（6/6 完成，v1.7.0 收口）`
- [x] **M13.0 双机 2K@125% 取证与控制面板逐页契约冻结**：
  - 已完成 Windows 7 旗舰版 SP1（`2560×1440 @ 125%`，`win7_ref_b*.png` 全页参考库）与 AlmaLinux 10.3（12 屏基线实拍）逐像素对比及 `src/apps/controlpanel/` 源码架构盘点，冻结三路零冲突文件边界与跨轨 API 契约至 [docs/M13_CONTROLPANEL_PARITY_CONTRACT.md](M13_CONTROLPANEL_PARITY_CONTRACT.md)。
- [x] **M13.1 控制面板外壳、主页三视图与搜索页 1:1 复刻（`aero7_control_panel.py` + `controlpanel.css`）**：
  - 全面继承 M12 精修版 `Win7NavBar` 融合玻璃顶栏、`Win32MenuPopover` 与 `nav_bar.set_backdrop()` 失焦同步，新增 `PAGE_ALIASES` / `resolve_page_alias()` 及 `--dialog region|sound|sounds|mouse|deskicons` 直达入口；
  - 1:1 校准主页「类别」双列 48px 分类图标与 `#167806` 绿标题、纯白多列「大图标 / 小图标」视图及分组高亮搜索结果页。
- [x] **M13.2 「外观和个性化」完整链路 1:1 像素深修（`pages_personalize.py`）**：
  - 逐像素精修「个性化」主页（7 大 Aero 主题叠层预览卡片单行排布 + 「我的主题」保存/删除 + 左侧任务栏 + 底部「桌面背景 / 窗口颜色 / 声音」三入口，**严格落实不含屏幕保护程序永久锁**）；
  - 逐像素精修「桌面背景」（分组折叠头、悬停/已选显隐复选框、底部 44px 带图填充下拉 + 间隔 + 无序播放）、「窗口颜色和外观」（16 块立体折射玻璃色块、透明复选框、颜色浓度滑块、颜色混合器 HSV 实时联动与取消回滚）、「用户帐户」（精简 2 列 Win7 玻璃名片）、「更改账户图片」（全白向导 + 水晶框预览 + 9×4 精确齐底网格）与「字体管理」。
- [x] **M13.3 系统、程序、网络、电源、显示与默认程序真子页 1:1 复刻（`pages_hardware.py` + `aero7_control_panel.py`）**：
  - **系统**：左侧标志性 Win7 极光渐变装饰竖带 + 4 项蓝色操作链、右侧四色徽标 + `7.9` 体验指数框与 `VERIFIED·GENUINE` 徽章；
  - **程序和功能**：动态浅冰蓝命令条 + 5 列白底 `ColumnView` 明细列表 + 底部浅蓝详情窗格；
  - **网络和共享中心**：顶部三节点横向拓扑图（本机 ── 网络 ── Internet）+ 活动网络列表 + 底部 4 项操作链；
  - **电源选项**（经典去卡片单选电源计划 + 右侧「更改计划设置」+ 可折叠附加计划）、**显示**（修复 Wayland 会话误判 `tty` + Win7 迷你缩放预览图）与 **默认程序**（4 项入口 + 6 类紧凑关联表）。
- [x] **M13.4 经典 Win32 多标签属性模态弹窗群 1:1 复刻（`.cpl` 对齐）**：
  - 全部四大弹窗统一基于 M12.1 `Aero7PropertySheetDialog`（仅 `×` 关闭键、`#F0F0F0` 灰底、顶排贴合白面标签、蓝字 GroupBox、底部右对齐 `确定 / 取消 / 应用(A)`），完成 **区域和语言（`intl.cpl` 4 标签）**、**桌面图标设置（`desk.cpl` 单标签）**、**声音（`mmsys.cpl` 4 标签）** 与 **鼠标 属性（`main.cpl` 4 标签 / 15 角色实时光标）** 1:1 复刻。
- [x] **M13.5 Control Panel 双机 2K@125% 全页验收与回归护栏**：
  - 新增 15 项用例的 [tests/test_m13_controlpanel_parity.py](../tests/test_m13_controlpanel_parity.py)，完成 AlmaLinux 10.3 全 17 屏实机 Wayland 无损抓图验收（12 份外部 CSS + 5 段 27KB 内联 CSS 均 0 错误 0 警告）、5 语言严格对齐与 149/149 单元测试全绿。

<a id="m14"></a>
### M14：v1.8 专项迭代（经典桌面附件工具群 1:1 深度复刻 & 任务管理器像素收口） — `已完成（6/6 完成，v1.8.0 收口）`
- [x] **M14.0 双机 2K@125% 取证与附件群像素契约冻结**：
  - 已完成 Windows 7 旗舰版 SP1（`2560×1440 @ 125%`，`win7_ref_c_*.png` 及截图工具/关闭 Windows 真机原图）与 AlmaLinux 10.3（9 屏实机基线 `build/captures/m14_ref/alma_*.png`）逐应用像素对比与源码架构盘点，冻结四路零冲突文件边界与既有回归守卫至 [docs/M14_ACCESSORIES_PARITY_CONTRACT.md](M14_ACCESSORIES_PARITY_CONTRACT.md)。
- [x] **M14.1 照片查看器（`src/apps/photoviewer/`）& 截图工具（`src/apps/snipping/`）1:1 复刻**：
  - **照片查看器**：顶部冰蓝命令栏补齐 Win7 助记符与 `Win32MenuPopover`、恢复纯净 `#EEF3FA` 无卡片画布、精修底部浅冰蓝 Aero 玻璃托盘与居中对称凸出蓝晶幻灯片播放球银翼胶囊、全屏暗色 HUD 与图片信息弹窗；
  - **截图工具**：紧凑启动浮窗消除单字折行与冗余状态行、补齐彩色 Win7 图标与 `Win32MenuPopover`，完善经典批注编辑器（22px 菜单栏 + 冰蓝工具栏 + `--mode editor` CLI 预览）与 `#F0F0F0` 选项弹窗。
- [x] **M14.2 计算器（`src/apps/calc/`）& 记事本（`src/apps/notepad/`）1:1 复刻**：
  - **计算器**：全面迁移 `Win32MenuPopover`、1:1 分层三套 Win7 玻璃键质感（雾冰蓝记忆键 / 雪白高光数字键 / 双段切面运算键 + 琥珀金悬停光晕）、垂直渐变 LCD、标准/科学/程序员（64 位可点二进制位格）与换算/日期侧板（支持 `--mode`/`--panel` CLI）；
  - **记事本**：移除本地重复 `Aero7DialogWindow` 影子类统一复用公共底座与 `Win32MenuPopover`、补齐 5 项经典助记符、回归 Win7 极简 `第 1 行，第 1 列` 22px `#F0F0F0` 状态栏与经典查找/替换/转到行/字体/页面设置弹窗（支持 `--dialog` CLI）。
- [x] **M14.3 运行（`src/apps/run/`）、桌面小工具（`src/apps/gadgets/`）& 关闭 Windows（`src/apps/shutdown/`）精修**：
  - **运行**：1:1 落地无图标标题栏（仅单红 `×`）+ 纯白 `#FFFFFF` 上半区 / `1px #DFDFDF` 分隔 / `#F0F0F0` 页脚二分结构、空输入自动禁用「确定」与 `Win32MenuPopover` 历史下拉；
  - **桌面小工具**：小工具库 1:1 对齐 Win7 淡冰蓝玻璃分页（`◀ 第 1 页，共 1 页 ▶`）+ 右侧搜索框 + 折叠「⌄ 显示详细信息」底栏，精修 5 款透明浮动小工具与 `Win32MenuPopover` 右键菜单（支持 `--launch-gadget` CLI）；
  - **关闭 Windows**：在严守 `TestShutdownDialogVisualParityGuards` 全量常量的前提下落地语言感知中文横幅（`Windows® 7 旗舰版`）、5 语言文案防溢出与键盘焦点无障碍收口。
- [x] **M14.4 任务管理器（`src/taskmgr/`）像素收口（严守 Win10 内部永久设计锁）**：
  - **严格恪守永久产品锁**：保持 **Aero7 四边毛玻璃外框 + 1:1 Windows 10 六标签内部界面**（`进程 / 性能 / 启动 / 用户 / 详细信息 / 服务`）；
  - 修复并完善 `--tab` / `--compact` / `--perf-card` CLI 路由、全量菜单迁移至 `Win32MenuPopover`、像素校准进程汇总表头排序箭头留白与 4 级琥珀热力图（`#FFF4C4/#FFE793/#FFD666/#FFC04D`）、性能页 `charts.py` 0.5px 像素对齐网格与抗锯齿曲线、及 `is-active` 失焦外框同步。
- [x] **M14.5 全附件双机 2K@125% 逐图验收与回归护栏**：
  - 新增 18 项用例的 [tests/test_m14_accessories_parity.py](../tests/test_m14_accessories_parity.py) 并全部收紧为无条件硬断言，完成 AlmaLinux 10.3 全 8 款应用 15 屏实机 Wayland 无损验真（8 份外部 CSS 0 错误 0 警告）、5 语言严格一致与 167/167 单元测试全绿。

---

<a id="historical-tracks"></a>
## 五、多会话并行工作轨道（Parallel Workstreams — v1.5 / M11 三路零冲突分轨）

| 轨道 | 负责域 | 独占修改文件边界 | v1.5（M11）并行任务（M11.0 契约冻结后并行启动） |
| :--- | :--- | :--- | :--- |
| **Track L1（会话 1）** | `authui.dll` & 本地化水印双轨资产与头像跨会话同步 | `src/tools/win_asset_converter.py`、`src/tools/byoa_local_override.py`、`src/assets/**`、`src/apps/controlpanel/pages_personalize.py`（仅头像同步钩子） | **M11.1**：提取 `authui.dll` 枕形框/用户瓷砖/蓝晶箭头/轻松访问/红宝石电源拆分五态精灵与 `zh-CN/basebrd.dll.mui` 水印，完善开源 1:1 矢量资产与 `AccountsService` 头像同步 |
| **Track L2（会话 2）** | 共享 Win7 LogonUI 引擎 + 锁屏重构 + 独立 GDM 系统扩展 | `src/logon/**`（新建共享引擎与 `aero7-logon@aero7-theme`）、`src/extension/modules/lockScreenStyle.js`、`src/extension/extension.js`、`src/extension/modules/i18n.js` | **M11.2 + M11.3（JS）**：抽离共享引擎、取消锁屏时钟幕布直达密码主屏、1:1 重构居中认证单元/旋转环/四角三区与 Win32 浅灰菜单，并落地零特权 `aero7-logon@aero7-theme` 水平用户墙与异常熔断 |
| **Track L3（会话 3）** | GDM GResource CSS 双保险 + Tokens + 安装/回滚/打包/回归测试 | `tokens/aero7-tokens.json`、`src/gdm/gdm-overlay.css.tmpl`、`src/themes/gnome-shell/gnome-shell.css.tmpl`、`src/scripts/build.py`、`src/scripts/install.sh`、`src/scripts/uninstall.sh`、`packaging/**`、`tests/**` | **M11.3（CSS/GResource）+ M11.4**：同步精修 GDM/Shell CSS 兜底层、补齐系统级扩展与 `/usr/share/aero7-glass/logon/` 对称安装回滚、更新打包脚本与全量回归测试守卫 |
| **Track E（独立）** | 独立伴生媒体播放器 | `potplayer-linux/` | 按需独立演进，零反向依赖 |

> 注：历史 Wave 1–7（M1–M10）并行轨道均已归档收口。

### 后续排期并行工作轨道规划（M12–M14 原生工具 1:1 复刻零冲突分轨）

| 阶段 | 并行轨道 | 独占修改文件边界 | 对应任务与验收要点 |
| :--- | :--- | :--- | :--- |
| **M11.5 (v1.5.1) ✅** | **Track L-Polish（登录/锁屏 UI 细节精修）** | `src/logon/**`、`src/gdm/gdm-overlay.css.tmpl`、`src/themes/gnome-shell/gnome-shell.css.tmpl`、`tokens/aero7-tokens.json`、`tests/test_m11_logonui_gdm.py` | **M11.5（已完成）**：密码/用户名输入框 1:1 9-slice 边框、1×21px 530ms 闪烁光标叠加层、Win7 锁屏大尺寸标尺、Caps Lock 尖角气泡、蓝晶提交球、错误页警告图标及全套窗口 `9px` 边框校准 |
| **M12 (v1.6) ✅** | **Track E1（公共底座与导航条）** | `src/apps/common/**`、`tokens/aero7-tokens.json`、`src/themes/gtk-4.0/gtk.css.tmpl` | **M12.1（已完成）**：窗口四边/标题栏光学、Win32 共享弹窗/菜单基类、`Win7NavBar` 融合导航球/面包屑/搜索框 1:1 精修 |
| **M12 (v1.6) ✅** | **Track E2（Explorer 主界面）** | `src/explorer/aero7_explorer.py`、`src/explorer/explorer.css`、`src/explorer/fs_backend.py`、`src/explorer/thumbnailer.py`、`src/explorer/i18n.py` | **M12.2（已完成）**：动态上下文冰蓝命令栏、左侧纯白导航树、全视图/计算机磁盘分组画布、底部详细信息与预览窗格 |
| **M12 (v1.6) ✅** | **Track E3（Explorer 二级弹窗与测试）** | `src/explorer/properties_dialog.py`、`src/explorer/folder_options_dialog.py`、`src/explorer/progress_dialog.py`、`src/explorer/archive_helper.py`、`tests/test_m12_explorer_parity.py` | **M12.3 + M12.4（已完成）**：Win32 右键菜单、3 标签属性弹窗、2 标签文件夹选项、毛玻璃复制进度及 2K 双机对比回归 |
| **M13 (v1.7) ✅** | **Track C1（控制面板壳层、主页、搜索与系统/程序/网络/电源/区域）** | `src/apps/controlpanel/aero7_control_panel.py`、`src/apps/controlpanel/controlpanel.css` | **M13.1 + M13.3/4（已完成）**：继承 M12 `Win32MenuPopover`/`Aero7PropertySheetDialog`/`set_backdrop()`、主页三视图、搜索页、系统/程序/网络/电源与 4 标签区域弹窗 1:1 复刻 |
| **M13 (v1.7) ✅** | **Track C2（外观与个性化子链路、用户帐户、字体与桌面图标弹窗）** | `src/apps/controlpanel/pages_personalize.py` | **M13.2 + M13.3/4（已完成）**：个性化 7 主题单行排布（不含屏保）、桌面背景（去常驻白框+44px 预览位置下拉）、窗口颜色（16 色块/盾牌滑块/HSV）、简洁双栏用户帐户 + 9×4 齐底更改图片向导、字体及 `Aero7PropertySheetDialog` 版桌面图标设置弹窗 |
| **M13 (v1.7) ✅** | **Track C3（声音/鼠标 `.cpl` 属性弹窗、显示/默认程序与 M13 测试）** | `src/apps/controlpanel/pages_hardware.py`、`tests/test_m13_controlpanel_parity.py` | **M13.3/4/5（已完成）**：`Aero7PropertySheetDialog` 版 4 标签声音/鼠标属性弹窗、显示（修复 Wayland 检测+Win7 迷你预览）、默认程序全彩入口与 15 项 M13 回归护栏 |
| **M14 (v1.8) ✅** | **Track A1（媒体与捕获类）** | `src/apps/photoviewer/**`、`src/apps/snipping/**` | **M14.1（已完成）**：照片查看器三段玻璃胶囊/无卡片画布/凸出播放球与截图工具无孤字启动条/批注编辑器 1:1 复刻 |
| **M14 (v1.8) ✅** | **Track A2（办公计算类）** | `src/apps/calc/**`、`src/apps/notepad/**` | **M14.2（已完成）**：计算器三模式+侧板三层玻璃键/琥珀悬停/渐变 LCD 与记事本公共底座复用/Win32 弹窗/极简状态栏 1:1 复刻 |
| **M14 (v1.8) ✅** | **Track A3（系统工具与小工具类）** | `src/apps/run/**`、`src/apps/gadgets/**`、`src/apps/shutdown/**` | **M14.3（已完成）**：运行白/灰二分对话框、玻璃分页小工具库与 5 款浮动小工具、关闭 Windows 中文横幅与无障碍收口 |
| **M14 (v1.8) ✅** | **Track A4（任务管理器收口与测试）** | `src/taskmgr/**`、`tests/test_m14_accessories_parity.py` | **M14.4 + M14.5（已完成）**：严守 Aero7 外框 + 1:1 Win10 六标签永久锁像素收口、`--tab` 修复、0.5px Cairo 网格与 18 项 M14 回归护栏 |

---

<a id="historical-changelog"></a>
## 历史变更记录（Wave 12 之前：v1.8.0 / M14 — 首期基线 `9116b8e`）

- **历史记录**：
  - `2026-12-14 (v1.8.0 / M14 经典桌面附件群 1:1 复刻 & 任务管理器像素收口发布收官)`：完成 **M14（Track A1/A2/A3/A4）** 全部四路零冲突并行开发、合并后硬断言收紧与 AlmaLinux 10.3 全 8 款应用 15 屏 Wayland 2K@125% 实机验真（照片查看器冰蓝命令栏/无卡片画布/居中凸出蓝晶播放球胶囊；截图工具无孤字启动条与 `--mode editor` 批注编辑器；计算器三层 Win7 质感玻璃键/琥珀金悬停/渐变 LCD 与标准/科学/程序员 64 位二进制格；记事本移除重复本地 Dialog 影子类复用公共底座与极简 `第 1 行，第 1 列` 状态栏；运行白/灰二分无图标标题栏弹窗；桌面小工具淡冰蓝玻璃分页搜索库/折叠详情与透明无框浮动时钟；关闭 Windows 语言感知 `Windows® 7 旗舰版` 中文横幅；任务管理器在严守 Aero7 外框 + Win10 六标签永久锁下修复 `--tab` 路由、精修 4 级琥珀热力图与 0.5px Cairo 性能网格；8 款应用全量迁移 `Win32MenuPopover` 零原版 `Gtk.Popover()` 残留、8 份外部 CSS 实机 GTK 4.16.7 校验 0 错 0 警告）。版本号统一升级至 **`1.8.0`**（主扩展 `version=10`，系统 GDM 扩展 `version=5`），通过预检、167/167 单元测试、677 文件纯净室离线发行包校验与 EL10 `.src.rpm`/`.noarch.rpm` 构建验收，正式发布 **`v1.8.0`**，标志着 **M12 → M13 → M14** 全套原生桌面工具 1:1 深度复刻三部曲圆满收官。
  - `2026-12-14 (M14 / v1.8 启动 + M14.0 差距契约冻结)`：在 `v1.7.0` 基线上正式开启 **M14（经典桌面附件工具群 1:1 深度复刻 & 任务管理器 Win10 内部锁像素收口）**，完成 Win7 旗舰版 SP1（`2K@125%`）与 AlmaLinux 10.3 全 8 款应用 9 屏基线逐像素对比及源码架构审计，落盘冻结契约 [docs/M14_ACCESSORIES_PARITY_CONTRACT.md](M14_ACCESSORIES_PARITY_CONTRACT.md) 并拆解四路零冲突并行轨道（`Track A1 / A2 / A3 / A4`）。
  - `2026-12-14 (v1.7.0 / M13 Control Panel 全页与四大 .cpl 弹窗 1:1 复刻发布收口)`：完成 **M13（Track C1/C2/C3）** 全部三路零冲突并行开发、联调收口与 AlmaLinux 10.3 全 17 屏 Wayland 实机 2K@125% 无损验收（统一接入 M12 `Win32MenuPopover`/`Aero7PropertySheetDialog`/`nav_bar.set_backdrop()` 与 `PAGE_ALIASES`、`--dialog region|sound|sounds|mouse|deskicons` 直达入口；校准控制面板主页三视图、系统极光边栏 + 四色球/WEI `7.9`、网络无卡片 3 节点拓扑、程序和功能动态命令栏 + 5 列 `ColumnView` + 底部详情栏、去卡片单选电源计划；精修个性化 7 大 Aero 主题单行排布（严守永久无屏保红线）、桌面背景悬停/勾选显隐复选框与 44px 预览位置下拉、窗口颜色 16 块玻璃色块与 HSV 混合器、精简 2 列用户帐户名片与 9×4 精确齐底更改图片向导；统一四大经典 `.cpl` 模态属性表——`intl.cpl` 区域和语言、`desk.cpl` 桌面图标、`mmsys.cpl` 4 标签声音与 `main.cpl` 4 标签鼠标属性；修复显示页 Wayland 会话检测并精修默认程序入口；新增 15 项 `test_m13_controlpanel_parity.py` 回归护栏，实机 12 份外部 CSS + 5 段 27KB 内联 CSS 均 0 错误 0 警告）。版本号统一升级至 **`1.7.0`**（主扩展 `version=9`，系统 GDM 扩展 `version=4`），通过预检、149/149 单元测试、677 文件纯净室离线发行包校验与 EL10 `.src.rpm`/`.noarch.rpm` 构建验收，正式发布 `v1.7.0`。
  - `2026-12-14 (M13 / v1.7 启动 + M13.0 差距契约冻结)`：在 `v1.6.0` 基线上正式开启 **M13（控制面板 Control Panel 全量主页、子页与 Win32 属性弹窗 1:1 深度复刻）**，完成 Win7 旗舰版 SP1（`2K@125%`）与 AlmaLinux 10.3 12 屏基线逐像素对比及三文件架构盘点，落盘冻结契约 [docs/M13_CONTROLPANEL_PARITY_CONTRACT.md](M13_CONTROLPANEL_PARITY_CONTRACT.md) 并按真实文件边界拆解三路零冲突并行轨道（`Track C1 / C2 / C3`）。
  - `2026-12-14 (v1.6.0 / M12 Explorer & 公共底座 1:1 复刻 + 开始菜单/GDM 专项修复发布收口)`：完成 **M12（Track E1/E2/E3）** 全部三路零冲突并行开发、联调集成与 AlmaLinux 10.3 六场景 Wayland 实机验真（公共 `Win32MenuPopover` 与 `Aero7PropertySheetDialog` 基类、`Win7NavBar.set_backdrop()`、Explorer `66px` 贴底详细信息窗格、22px 经典菜单栏、8 档视图滑块、动态上下文命令栏、悬停浮现 `▷/◢` 导航树、计算机蓝色分组头与磁盘条、`computer:///` CLI 映射与 `Gio.FileInfo.has_attribute` 防护、3 标签属性窗 + 2 标签文件夹选项弹窗与 22 项 M12 回归单测）；同期 1:1 重构开始菜单「所有程序」为 Win7 紧凑 `20px` 列表与 Cairo 精绘 `21px` 经典 Aero 滚动条（`▲/▼` 步进按钮、4 段银灰/冰蓝高光滑块、`4px` 节距 3 道防滑刻线 `≡`、`Clutter-17` 舞台嵌套抓取拖拽与模态滚轮/键盘翻页），并将 `Aero7-Cursors` 对称纳入 `/usr/share/icons/Aero7-Cursors` 与 GDM `dconf` 彻底修复锁屏/登录页黑色光标及 `logonCore.js` `notify::allocation` 告警。版本号统一升级至 **`1.6.0`**（主扩展 `version=8`，系统 GDM 扩展 `version=3`），通过预检、134/134 单元测试、洁净离线发版包校验与 EL10 `.src.rpm`/`.noarch.rpm` 构建验收，正式发布 `v1.6.0`。
  - `2026-12-14 (M12 / v1.6 启动 + M12.0 差距契约冻结)`：在 `v1.5.1` 基线上正式开启 **M12（公共窗口底座 + 文件资源管理器 Explorer 1:1 像素与交互深度复刻）**，完成 Win7 旗舰版 `2K@125%` vs AlmaLinux 10.3 逐像素测绘与源码盘点，落盘冻结契约 [docs/M12_EXPLORER_PARITY_CONTRACT.md](M12_EXPLORER_PARITY_CONTRACT.md) 并拆解三路零冲突并行轨道（`Track E1 / E2 / E3`）。
  - `2026-12-14 (v1.5.1 / M11.5 登录锁屏像素精修 + 全窗口 9px 边框校准发布收口)`：对照 Windows 7 旗舰版 SP1 真机 `125%` 锁屏与文件资源管理器无损实拍，完成 **M11.5** 全项视觉精修与窗口边框统一校准——扩充 `authui.dll`/`imageres.dll` 精灵管线至 **37 项**（`#11000..#11003` 编辑框、`#12291/#12289/#12290/#12283` 圆形蓝晶提交球、`#12234` 选中瓷砖、`#12261` 焦点悬停胶囊、`#84` 警告图标 + 100% 开源 SVG/Cairo 兜底）；修复 `AuthPrompt._entryArea` 横向过宽拉伸（`354px → 281×32px`，纯白内区 `277×28px`）与 9-slice 缩放发虚（`scaleSlices: false` + `NEAREST`）；落地基于 `Clutter.Text.get_cursor_rect()` 的 **`1×21px` / `530ms` Win7 闪烁光标叠加层**、正体紧凑提示语与 Win7 锁屏大尺寸「切换用户」按钮（`145×36px`，间距 `74–80px`）、窗口化 2K 屏 `1.25×` DPI 锁定、Win7 尖角 Caps Lock 提示气泡及错误页 PAM 复位防覆盖守卫；同步将文件资源管理器及全套 Aero7 窗口玻璃边框由 `12px` 精准收敛至 Win7 原版 **`9px`**（`7px` 玻璃 + `1px` 外框 + `1px` 客户区框线）并将资源管理器/控制面板顶栏玻璃带收紧至 `78–79px`（同步 `windowGlass.js` `BEZEL_THICKNESS=8` / `EXTENDED_HEADER_BAND_HEIGHT=80`）。版本号统一升级至 **`1.5.1`**（主扩展 `version=7`，系统 GDM 扩展 `version=2`），通过预检、111/111 单元测试、676 文件洁净离线发版包校验与 AlmaLinux 10 EL10 RPM 构建验收，正式发布 `v1.5.1`。
  - `2026-12-13 (v1.5.0 / M11 交互基线发布收口)`：完成 M11 三路并行会话全量集成及 3 项实测问题根治（修复 `StThemeNode` 负 margin uint32 下溢致无密码框与 31% CPU 空转、校准 `authui.dll UIFILE #12400` 红宝石电源拆分 ID 与 Cairo 真 9-slice 渲染 + Win32 凹槽竖线菜单、落地「切换用户」双瓷砖墙与「其他用户」100% 透明空头像 + 用户名/密码双表单及按钮按下态复位）；版本号统一升级至 **`1.5.0`**（主扩展 `version=6`，系统 GDM 扩展 `aero7-logon@aero7-theme` `version=1`），通过预检、111/111 单元测试、纯净室离线发行包校验与 AlmaLinux 10.3 实机 4 态 2K 抓图验收，正式发布 `v1.5.0`；后续视觉微精修与早先原生工具 1:1 复刻按 **M11.5 → M12 → M13 → M14** 专项推进。
  - `2026-12-13 (新增 M11.5 登录/锁屏 UI 细节精修专项)`：基于用户实测反馈（当前 v1.5 登录/锁屏已基本满足交互需求，但在密码输入窗口边框/内凹/圆点/聚焦光晕、Caps Lock 尖角提示气泡、提交箭头与胶囊按钮、头像切口/文字排版、Win32 菜单与过渡/错误态等 UI 细节上仍需进一步逼近原版 Win7），在路线图中正式增补 **M11.5（登录与锁屏 UI 细节 1:1 像素级深度精修）** 与对应 `Track L-Polish` 轨道。
  - `2026-12-13 (Post-v1.5 规划：新增 M12–M14 原生工具 1:1 深度复刻路线)`：结合早先复刻的文件资源管理器、控制面板及经典附件在细节上与 Win7 真机仍存差距的现状，沉淀 M11 跑通的「四步 1:1 复刻铁律（双机 2K 实拍 + 二进制测绘契约 + 公共原语复用 + 1:1 局部放大验收）」，在路线图中正式新增 **M12（v1.6 公共底座与 Explorer 1:1 复刻）**、**M13（v1.7 控制面板主页/子页/Win32 属性弹窗 1:1 复刻）** 与 **M14（v1.8 经典附件群 1:1 复刻 & 任务管理器 Win10 内部锁收口）** 三期分阶段里程碑及零冲突并行分轨；同步更新 M11.4 四态实机验看进展（111/111 单测全绿，待用户实测登录与 `Super+L` 锁屏后收口 `v1.5.0`）。
  - `2026-12-13 (v1.5 / M11 启动 + M11-P0 收口)`：完成开始按钮零下移、Mutter 49 FBO 外溢回映射（消除开始菜单与任务栏重合及底边偏窄）、开始菜单头像下方正方形阴影闪烁（状态机瞬切 + 右栏防抖）等 P0 精修并同步 AlmaLinux 10.3 验证；正式确立并写入 **v1.5 / M11 锁屏与 GDM 开机登录 1:1 架构级重构路线（M11.0–M11.4，三路零冲突分轨）**，锁定「取消锁屏前置大时钟幕布直达密码框」与「独立零特权系统级 GDM 扩展 `aero7-logon@aero7-theme` + GResource CSS 双保险」两大核心决策。
  - `2026-12-13 (v1.4.0 / M10 收口)`：完成 v1.4 五路并行会话全量集成、AlmaLinux 10.3（`2560×1440`）23 屏全窗口实机视觉验收与 5 项跨轨细节精修（全局恢复 `Gtk.DropDown` 右侧 Win7 `▾` 箭头、修复「程序和功能」选中行 `#09203a` 文字对比度、补齐 AlmaLinux `/usr/sbin/ip` 回退路径与单行右侧操作链、修复照片查看器原生播放球精灵与 CSS 兜底圆重叠、对齐开始菜单右侧列表项与 Win7 真机 0 差异悬停/按压一致性）；收口 **M10.1–M10.5** 全部目标，版本号升级至 **`1.4.0`**（扩展 `version=5`），92/92 单元测试、纯净室离线归档与 EL10 `.src.rpm`/`.noarch.rpm` 全绿通过。
  - `2026-12-13 (v1.4 / M10 开启 + M10.1 热修落盘)`：基于双机 `2560×1440` 实图对比，立刻完成 **M10.1 P0 热修**（2K@125% 任务栏图标 `32px → 40×40px`、窗口标题栏模糊默认 `22 → 6` 与任务栏模糊 `26 → 10` 避开 `Shell.BlurEffect` 降采样发糊、提升标题栏透亮并联动 `enable-glass-transparency`，已同步 AlmaLinux 10.3 并实图验真）；同步正式规划 **M10.2–M10.5（五路零冲突分轨）**，以 Win7 虚拟机 2K 真机抓图为唯一视觉真源，系统推进「声音」4 标签属性弹窗重构、「个性化」7 主题单行紧致布局、控制面板各子页去现代卡片化与全部核心附件应用 1:1 UI 深度精修。
  - `2026-12-13 (v1.3.0 / M9 收口)`：完成 v1.3 五路并行会话全量集成验收、补齐本机 `MCT-CN` 中国主题 BYOA 资产与 7/7 主题壁纸/音效/锁屏 `#1120` 白字水印叠加、通过 AlmaLinux 10.3 全量部署（含 `--with-gdm`）与全套 `2560×1440` 实机视觉闭环抓图验收（修复只读文件清理、锁屏底部三区锚定与 `→` 按钮防重叠、GDM 原生 dconf Logo 与白底密码框、GTK4 `cairo.ImageSurface` 转换、控制面板面包屑/弹窗宽度与多值阴影清理）；收口 **M9.1–M9.8** 全部目标，版本号升级至 **`1.3.0`**，90/90 单元测试、纯净室离线归档与 EL10 `.src.rpm`/`.noarch.rpm` 全绿通过。
  - `2026-12-13 (v1.3 / M9 规划)`：基于双机 `2560×1440` 无损实抓闭环与 Windows 7 旗舰版实机截图对照，正式规划 **v1.3 专项迭代（M9.1–M9.8，五路零冲突分轨）**：纳入完整 Win7「个性化」中枢与 **7 大 Aero 主题**（Windows 7 / 建筑 / 人物 / 风景 / 自然 / 场景 / 中国）、独立「桌面背景」「窗口颜色和外观」子页及「声音」方案联动（**明确排除屏幕保护程序**）、**「更改桌面图标」设置弹窗（含 5 枚系统图标与自定义图标覆盖）**、**「更改账户图片」独立向导页（`控制面板\用户帐户和家庭安全\用户帐户\更改图片`）**、**经典「鼠标 属性」四标签（鼠标键/指针/指针选项/滑轮）弹窗**、底部任务栏开始按钮（Start Orb）与开始菜单像素级 UI 精修（M9.5），以及 **Windows 7 旗舰版锁屏 UI（`authui.dll` / LogonUI）1:1 复刻与 GDM 统一对齐（M9.6）**。
  - `2026-12-13 (v1.2.0 / M8 收口)`：完成 v1.2 五路并行会话全量集成验收、补齐控制面板/任务管理器 2K@125% 外玻璃框与三大托盘飞出自适应任务栏高度、通过 AlmaLinux 10.3 全量同步与 5 大原生 GTK4 应用 Wayland 实机烟测及 12/12 CSS 零报错校验；收口 **M8.0–M8.5** 全部目标，版本号升级至 **`1.2.0`**，83/83 单元测试与 400 文件纯净室发行校验全绿通过，构建并验收 `v1.2.0` 离线归档与 EL10 `.src.rpm`/`.noarch.rpm`。
  - `2026-12-13 (v1.2 / M8 开启 + P0 热修)`：定位并热修 `startMenu.js:1036` 未定义 `largeScale` 导致的开始按钮点击崩溃与 GC 回调残留（已增量同步至 AlmaLinux 10.3）；基于 5 张 Windows 7 旗舰版 2K@125% 实机截图（桌面/任务栏/资源管理器/开始菜单/画图与截图工具/经典关闭确认框及下拉列表）完成逐像素测绘，正式开启 **v1.2（M8.1–M8.5）五路零冲突并行视觉精修**。
  - `2026-12-13 (v1.1.0 / M7 收口)`：完成 v1.1 五路并行会话全量集成验收、BYOA `basebrd.dll` `#1121` 品牌横幅提取、AlmaLinux 10.3 全量部署与实机 Wayland 烟测；收口 **M7.1–M7.5** 全部目标，版本号升级至 **`1.1.0`**，77/77 单元测试、400 文件纯净室发布预演与 `remote_ops.ps1 -Action verify` 全绿通过。
  - `2026-12-13 (v1.1 / M7 开启)`：在 `v1.0.0` 基线之上正式开启 **v1.1 专项迭代（M7.1–M7.5）**，涵盖任务栏经典标签合并模式与比例精修、原生 SNI 托盘与异构双屏打磨、1:1「关闭 Windows」毛玻璃对话框、Explorer 像素级比例精修及 Fedora/EL10 RPM/COPR 打包工程。
  - `2026-12-13 (Wave 3 / v1.0.0 达成)`：完成 Wave 3 四路并行会话集成验收、AlmaLinux 10.3（含 `--with-gdm`）全量部署与实机验证；收口 **M2.5**、**M4 全量（M4.1–M4.3）** 与 **M6.3**，版本号统一升级至 **`1.0.0`**；联调修正 `test_release_and_compat.py` 可选链清理匹配与 `extension.js` 对 `_lockStyler.updateSettings()` 转发；70/70 单元测试、v1.0 纯净室发布预演（397 文件 / 0 CRLF / 0 违规）与 `remote_ops.ps1 -Action verify` 全绿通过。
  - `2026-12-13 (Wave 2 收口)`：完成全部 7 路并行会话集成验收与 AlmaLinux 10.3 全量部署及 7 大应用实机 Wayland 烟测；收口 **M2.3/M2.4/M2.6**、**M3 全量（M3.1–M3.5）**、**M5 全量（M5.1–M5.3，含 Win10 六标签任务管理器回迁升级）**、**M6.2** 与 15/15 纯开源指针；联调补充开始菜单搜索直达新 `fonts` 控制面板子页（5 语言），58/58 单元测试与 `remote_ops.ps1 -Action verify` 全绿通过。
  - `2026-12-12 (TaskMgr 规范锁定)`：明确固化任务管理器产品设计规范为 **Aero7 四边毛玻璃外框 + 1:1 Windows 10 内部界面**（同步更新 `DEVELOPMENT_CHARTER.md`、`ROADMAP.md`、`README.md`、`AGENTS.md` 及 `aero7-gtk4-apps` Skill），并将 Win10 回迁与六标签增强纳入 Wave 2 专项会话。
  - `2026-12-12 (Wave 1 收口)`：完成全部 6 路并行会话集成验收与 AlmaLinux 10.3 实机部署（含 `--with-gdm`），收口 **M1 全部（M1.1–M1.4）**、**M2.1/M2.2**、**M3.1/M3.3/M3.5**、**M5.1 核心**、**M6.1**；联调修复 `volumeFlyout.js` 直连 `aero7-control-panel sound`、`generate_assets.py` 16 处纯 LF 写出与 `pages_hardware.py` 遍历 `XDG_DATA_DIRS` 的 `PermissionError` 防护。
  - `2026-12-12 (760d9eb)`：同步其他会话已落地的重大进展（6 域 Skill + `preflight.py`/`remote_ops.ps1`、BYOA Segoe UI 字体与 Win7 图标/HiDPI Orb/壁纸/雏菊头像、`PhotoViewer.dll` 四态精灵、`Aero7-Sounds` 音效主题与开机和弦、1:1 Win7 六标签任务管理器重写），并刷新差距清单与 M1/M3/M5/M6 剩余项。
  - `2026-12-12 (9116b8e)`：首期发布总开发路线图（M0 现状基线盘点 + M1–M6 终局规划 + Track A–F 并行分轨）与总开发纲要 [docs/DEVELOPMENT_CHARTER.md](DEVELOPMENT_CHARTER.md)。
