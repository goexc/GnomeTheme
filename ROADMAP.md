# Aero7 Glass Suite 总开发路线图（Master Roadmap）

> **基线日期**：2026-12-13（Wave 2 七路并行收口验收完成，基线于 `c8eca22` 之上）  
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
| `modules/taskbar.js` + `volumeFlyout.js` + `networkFlyout.js` + `actionCenterFlyout.js` + `trayExtrasFlyout.js` | `[已实现]` | 底部毛玻璃 Superbar（默认 48px 适配 2K，支持 34–60px）：三态水晶 Start Orb、快速启动 Flip 3D 按钮、任务按钮多窗叠层与 Hot-Track 鼠标跟随辉光、右键玻璃 Jump List 与任务栏菜单、双行时钟 + Cairo 模拟时钟与交互月历飞出窗、**操作中心与 GNOME 通知历史/勿扰 + 6 套玻璃控制飞出窗**、**隐藏图标毛玻璃气泡 + 自动检测电池/电源计划飞出 + IBus 输入法指示器**、**原生毛玻璃音量飞出与逐应用合成器**、**原生毛玻璃网络/Wi-Fi 飞出**、最右 Show Desktop Aero Peek 条。 |
| `modules/startMenu.js` | `[已实现]` | 经典双栏毛玻璃开始菜单（2K 560×692）：左栏白色程序列表（**持久化最近启动程序**）+ 所有程序切换 + **混合搜索（应用 + 全部 12 个控制面板子页 + `~/Desktop`/`~/Documents` 文件）**；右栏深色毛玻璃 + Cairo 悬停高亮胶囊 + 74px 动态悬浮变形展示图标 + **实时监控 `~/.face` 真实用户头像（自动叠合 Win7 水晶玻璃框，无则回退雏菊）** + `Shut down \| ▸` 分体电源飞出菜单。 |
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
| **Aero7 资源管理器** | `org.aero7.Explorer`<br>`src/explorer/` | `[已实现]` | 1:1 Win7 文件资源管理器（2K 76px 顶栏 + 82px 模糊带）：融合式水滴后退/前进导航球与历史下拉、面包屑地址栏 + 实时搜索框、冰蓝动态命令栏 + 视图缩放滑块、彩色图标导航树、多视图画布 + Cairo 框选 + 计算机磁盘容量条、实时预览与底部详情窗格、异步毛玻璃复制/移动/删除进度窗与冲突处理、ZIP/TAR 压缩解压、常规/权限双标签属性页、**右键“新建 ▸”模板级联菜单（内置 5 模板 + XDG `~/Templates`）**、**后台异步图片/视频两级缩略图缓存（`thumbnailer.py`）**。 |
| **Aero7 任务管理器** | `org.aero7.TaskManager`<br>`src/taskmgr/` | `[已实现]` | **Aero7 四边毛玻璃外框 + 1:1 Windows 10 六标签任务管理器**（Wave 2 已回迁并升级验收）：进程（三层折叠树 + 4 级琥珀热力图 + 双行热力表头）、性能（左侧 Cairo 折线边栏 + CPU/内存组成/磁盘/网络/GPU 4 引擎实时滚动网格 + 双击摘要视图）、启动项（XDG 自启与影响徽章）、**用户（真实 `loginctl` 会话分组与资源热力汇总）**、详细信息（PID/线程/优先级 + **真实 CPU 相关性弹窗与 Nice 调节**）、服务（systemd `pkexec`）；支持精简/详细切换、Ctrl 冻结、`Ctrl+F` 过滤与 `~/.config/aero7-taskmgr/prefs.json` 持久化。 |
| **Aero7 控制面板** | `org.aero7.ControlPanel`<br>`src/apps/controlpanel/` | `[已实现]` | 复用 Explorer 玻璃顶栏与导航条；支持 8 大分类主页、大/小图标视图与实时搜索；已落地 **12 个真实可操作子页**：系统、**个性化（6 套 Aero 主题卡片 + 壁纸幻灯片 + 自定义 `.json` 主题方案）**、程序和功能、网络和共享中心、电源选项、区域和语言、**用户账户（45 张头像可视化切换器，写入 `~/.face` 联动开始菜单与 AccountsService）**、声音（含 `Aero7-Sounds` 试听）、显示、鼠标与指针、默认程序、**字体管理（`fc-list` 异步枚举 + 多字号实时预览 + 字体/抗锯齿/微调控制）**。 |
| **Aero7 照片查看器** | `org.aero7.PhotoViewer`<br>`src/apps/photoviewer/` | `[已实现]` | Win7 冰蓝命令栏、Cairo 高质量画布（PNG/JPEG/WebP/GIF/BMP/SVG/TIFF/ICO、EXIF 方向、光标中心缩放 10%–800%、拖拽平移、真实 90° 旋转、**±2 相邻图片异步预加载缓存**、**交互式裁剪另存为**、**`Gtk.PrintOperation` 打印**）、底部悬浮毛玻璃胶囊（`PhotoViewer.dll` 125% DPI 9 组四态原生精灵 + Cairo 回退）、全屏暗色 HUD 幻灯片。 |
| **Aero7 计算器** | `org.aero7.Calculator`<br>`src/apps/calc/` | `[已实现]` | 标准型 / 科学型 / 程序员型（含 64 位交互二进制位面板与进制/字长切换）、高精度 `Decimal` 引擎、单位换算（8 大类双向）与日期计算侧边扩展面板、琥珀金悬停辉光玻璃按键。 |
| **Aero7 记事本** | `org.aero7.Notepad`<br>`src/apps/notepad/` | `[已实现]` | 经典单行菜单栏、完整撤销/重做与拖放打开、非模态查找/替换、转到行、经典字体选择器、多编码自动检测与 LF/CRLF 识别、**`Gtk.PrintOperation` 分页打印**、**>2MB 大文件后台解码防卡死优化**。 |
| **Aero7 运行对话框** | `org.aero7.Run`<br>`src/apps/run/` | `[已实现]` | 424×204 经典“运行”弹窗（`Super+R`）：持久化 MRU 历史记录与 Tab 补全、浏览文件选择器、智能 Windows 7 命令/别名（含 `.exe` 与 `shell:` URI）→ AlmaLinux 映射执行器。 |
| **Aero7 截图工具** | `org.aero7.SnippingTool`<br>`src/apps/snipping/` | `[已实现]` | 精简捕获启动条（4 模式 + 0–5s 延迟）与批注编辑器（画笔、荧光笔、**矩形与箭头标注、自定义颜色选择器**、笔画橡皮、完整 `Ctrl+Z`/`Ctrl+Y` 撤销重做栈）；基于 Wayland `org.freedesktop.portal.Screenshot` 真实截屏。 |
| **Aero7 桌面小工具** | `org.aero7.Gadgets`<br>`src/apps/gadgets/` | `[已实现]` | 小工具库（含 **登录自启恢复开关 `~/.config/autostart/aero7-gadgets-restore.desktop`**）、侧边展示条与 **5 个浮动透明 Cairo 玻璃小工具**：时钟（4 种表盘）、CPU 仪表盘（3 种表壳双指针实时 `/proc` 监控）、日历（紧凑撕页/展开月历）、便笺（6 色半透明持久化）、**图片幻灯片（毛玻璃相框、淡入淡出、目录/间隔/随机配置）**。 |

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
| `tests/` 主套件自动化回归测试 | `[已实现]` | 4 组纯标准库 `unittest`（**58 项测试全绿**）：`preflight.py --strict-i18n` 门禁、GNOME 49 兼容、安装/卸载与 PotPlayer 可选关联对称性、纯开源 15/15 指针与零 CRLF 隔离构建、Explorer/TaskMgr/WinAssetConverter 纯后端单测及 `remote_ops.ps1` 守卫。 |

### 2.6 独立伴生项目（`potplayer-linux/`）

| 组件 | 状态 | 当前已实现能力 |
| :--- | :---: | :--- |
| `potplayer-linux/` (v1.0.0) | `[已实现]` | 独立 PySide6 + `libmpv` OpenGL 零拷贝主引擎 + GStreamer / QtMultimedia 回退播放器；0px 尖锐直角无边框深色 UI + 20% 自动隐藏悬浮底栏 + 进度条缩略图预览与 4×4 连拍图 + 单/多实例 IPC + `.dpl`/`.m3u8`/`.pls` 播放列表 + 断点续播/书签 + 5 语言 + **7 套 `pytest` 自动化测试** + 独立安装/卸载脚本。 |

---

## 三、当前剩余差距与 v1.0 冲刺项（Gap Analysis — Wave 2 之后）

Wave 2 已全面闭环托盘操作中心/隐藏图标/电池/IBus、开始菜单头像与混合搜索、控制面板头像/主题包/幻灯片/字体页、Explorer 新建模板与异步缩略图、Win10 六标签任务管理器回迁与增强、PhotoViewer/Notepad/Snipping/Gadgets 收尾、纯开源 15/15 指针及 `remote_ops.ps1 -Action verify`；距离 **v1.0 终局目标** 仅剩以下 4 项核心冲刺工作：

1. **经典 2D Aero Glass `Alt+Tab` 切换器（M2.5）**：为 `Alt+Tab` 提供与任务栏风格一致的毛玻璃实时缩略图切换面板，与 `Super+Tab` Flip 3D 形成完整双轨。
2. **全分辨率自适应缩放与多显示器全协同（M4.1–M4.2）**：将 1080p / 2K / 4K 与分数缩放统一抽象为自适应缩放引擎，并补齐多显示器任务栏模式（仅主屏 / 全屏复制 / 按屏过滤）、副屏桌面工作区保护与跨屏 Peek / Flip 3D / Snap。
3. **窗口玻璃 v2 与广泛第三方应用兼容（M4.3）**：升级 `windowGlass.js`（用户自定义包含/排除规则、自适应标题栏高度、兼容常见 Qt/Electron/XWayland 应用、任务栏玻璃调色与原生 GTK4 应用边框动态联动）及 GPU 帧率/内存基准保护。
4. **跨版本认证与 v1.0 工程化发行（M6.3）**：完成 GNOME 47 / 48 / 49 兼容与长时启停零泄漏验收、构建一键离线发布包 / RPM Spec 打包脚本与最终文档同步，正式发布 **v1.0**。

---

## 四、分阶段总开发路线图（Phased Milestones）

### M0：全架构原型与核心套件落地 — `已完成（2026-12-12）`
- 完成 Shell 49 扩展 11 模块、GTK4/GTK3/Shell/GDM 基础主题、9 大原生 GTK4 核心应用、开源程序化资产引擎、Win7 采集器与 6,791 项本地参考库、独立 `potplayer-linux`。

### M1：基线收敛、Token 统一与高保真视觉校准 — `已完成（2026-12-12 Wave 1）`
- [x] **M1.1 清理构建/安装/卸载技术债**：BYOA 字体/音效/头像安装与 `uninstall.sh` 对称清理（`runuser`、去重、`fc-cache`、GSettings 全重置）已落地。
- [x] **M1.2 收口 `tokens/aero7-tokens.json`**：285 个唯一 Token 覆盖全部 5 份模板共 916 处替换，95 个旧 key 100% 向后兼容。
- [x] **M1.3 对照 `extracted/win7-reference/` 校准视觉细节**：完成 GTK4/GTK3 滚动条/按钮/标签页/复选框/下拉框、标题栏胶囊、`PhotoViewer.dll` 四态精灵与 GDM `authui` 样式精修。
- [x] **M1.4 同步更新 `README.md`**：全面反映当前架构、9 大原生应用、5 语言、Aero7-Sounds、BYOA/Win7 工具链与 6 域 Skill。

### M2：系统托盘原生玻璃飞出面板与 Shell 深度体验 — `接近完成（5/6 完成）`
- [x] **M2.1 音量毛玻璃飞出面板 + 音量合成器**：`volumeFlyout.js` 已落地（`wpctl`/`pactl`、逐应用合成器、`Aero7-Sounds` 提示音、直达 `aero7-control-panel sound`）。
- [x] **M2.2 网络与 Wi-Fi 毛玻璃飞出面板**：`networkFlyout.js` 已落地（异步 `nmcli`、5 格信号条、WPA 密码连接、直达 `aero7-control-panel network`）。
- [x] **M2.3 操作中心（Action Center）与通知历史面板**：`actionCenterFlyout.js` 已落地（实时 GNOME `messageTray` 通知列表/单条与全部清除/勿扰开关 + 6 套玻璃快捷控制）。
- [x] **M2.4 隐藏图标玻璃气泡 + 电池/电源飞出 + IBus 输入法指示器**：`trayExtrasFlyout.js` 已落地（`▲` 隐藏图标网格气泡、`/sys/class/power_supply` 自动电池检测与电源计划切换、`InputSourceManager` 输入法短码与切换菜单）。
- [ ] **M2.5 经典 2D Aero Glass `Alt+Tab` 切换器**：为 `Alt+Tab` 提供与任务栏一致的毛玻璃缩略图切换面板（与 `Super+Tab` Flip 3D 清晰分工）。
- [x] **M2.6 开始菜单体验增强**：`startMenu.js` 已支持实时监听 `~/.face` 头像并叠合 Win7 玻璃相框、应用 + 全部 12 个控制面板子页 + 桌面/文档文件混合搜索、以及最近启动程序持久化。

### M3：感官完整性与系统级深度整合 — `已完成（5/5 完成，Wave 2 收口）`
- [x] **M3.1 Windows 7 风格系统事件音效方案**：BYOA `Aero7-Sounds`（29 个 Win7 WAV + `WAVE #5080` 开机和弦）与 100% 开源纯 Python 合成回退音效包均已落地。
- [x] **M3.2 用户头像库与账户联动**：8 张开源 + 37 张 Win7 头像通道与控制面板 45 张头像可视化切换器均已落地，写入 `~/.face` 并实时联动开始菜单与 AccountsService。
- [x] **M3.3 GDM & 锁屏 `authui` 级高保真登录体验**：原版登录背景 BYOA + Token 驱动 `gdm-overlay.css.tmpl` 已落地并实机部署。
- [x] **M3.4 字体与个性化主题包系统**：BYOA Segoe UI 字体自动切换、控制面板 6 套 Aero 主题卡片、壁纸幻灯片、自定义主题方案及“字体管理（`fonts`）”真子页全部落地。
- [x] **M3.5 控制面板真子页扩展**：共落地 12 个真实可操作子页（含声音、显示、鼠标指针、默认程序、字体管理），全部通过实机 Wayland 验证。

### M4：多显示器、全分辨率自适应与窗口玻璃 v2 — `下一优先（Wave 3 核心）`
- [ ] **M4.1 自适应缩放引擎**：基于显示器逻辑分辨率与 scale factor 统一计算任务栏、开始菜单、桌面图标网格、Explorer 顶栏与字号，确保 1080p / 2K / 4K 与分数缩放开箱即美。
- [ ] **M4.2 多显示器全协同**：支持主/副屏任务栏模式选项（仅主屏 / 全屏复制 / 按屏过滤任务）、副屏桌面图标工作区保护、跨屏 Aero Peek / Flip 3D / Aero Snap 无缝体验。
- [ ] **M4.3 窗口玻璃 v2 与全应用兼容**：升级 `windowGlass.js` 匹配策略（支持用户自定义包含/排除规则、自适应标题栏高度、兼容常见 Qt/Electron/XWayland 应用）、实现任务栏玻璃调色与原生 GTK4 应用玻璃外框的实时联动，并建立 GPU 帧率/内存基准保护。

### M5：经典附件深度打磨与生态协同 — `已完成（Wave 2 收口）`
- [x] **M5.1 Explorer 进阶功能**：异步毛玻璃复制/移动/删除进度窗与冲突处理、ZIP/TAR 压缩解压、常规/权限双标签属性页与目录统计、右键“新建 ▸”模板级联菜单、后台异步图片/视频两级缩略图缓存均已落地。
- [x] **M5.2 其余核心应用深度完善**：
  - **Task Manager**：已正式回迁并升级为 **Aero7 玻璃框 + 1:1 Windows 10 六标签任务管理器**（Processes / Performance / Startup / Users / Details / Services + 偏好持久化 + CPU 相关性弹窗 + Nice 优先级 + Ctrl+F 过滤）；
  - **Photo Viewer**：`PhotoViewer.dll` 四态精灵 + ±2 异步预加载 + 裁剪另存为 + `Gtk.PrintOperation` 打印；
  - **Notepad**：`Gtk.PrintOperation` 分页打印 + >2MB 大文件后台解码优化；
  - **Snipping Tool**：矩形/箭头标注 + 自定义笔色 + 完整撤销重做与快捷键闭环；
  - **Gadgets**：登录自启恢复开关 + 第 5 款“图片幻灯片”毛玻璃小工具。
- [x] **M5.3 安装器与 `potplayer-linux` 可选桌面联动**：`install.sh` / `uninstall.sh` 已支持对称的 `--with-potplayer-mime` / `--restore-potplayer-mime` 可选视频关联，零反向依赖。

### M6：自动化测试、跨版本稳定性与 v1.0 发行 — `进行中（2/3 完成）`
- [x] **M6.1 `src/` 深度自动化回归测试套件**：根目录 `tests/` 4 组共 58 项纯标准库 `unittest` 全部落地通过。
- [x] **M6.2 目标机视觉与运行回归流水线**：已修复 `remote_ops.ps1` 的 `-Action sync` / `-Action smoke`（PowerShell 5.1）并落地一键实机综合回归 `-Action verify`（实机 `failures=0` 通过）。
- [ ] **M6.3 性能与跨 GNOME 版本认证及 v1.0 打包**：*（15/15 纯开源 XCursor 指针已在 Wave 2 补齐）* 剩余：GNOME 47 / 48 / 49 跨版本兼容检查、长时运行内存/启停零泄漏基准、一键离线发布包与 RPM Spec 打包脚本，正式发布 **Aero7 Glass Suite v1.0**。

---

## 五、多会话并行工作轨道（Parallel Workstreams — Wave 3 / v1.0 冲刺预告）

| 轨道 | 负责域 | 核心代码目录 | Wave 3（v1.0 冲刺）并行任务 |
| :--- | :--- | :--- | :--- |
| **Track A：Shell 扩展线** | 合成器、任务栏、Alt+Tab、多屏与窗口玻璃 | `src/extension/` | M2.5 2D Aero Glass `Alt+Tab` 切换器、M4.1–M4.2 自适应缩放与多显示器协同、M4.3 窗口玻璃 v2（黑白名单 + 非 GTK 兼容） |
| **Track B+C：视觉联动线** | 动态玻璃色同步到原生 GTK4 外框 + 锁屏交互微调 | `src/apps/common/`、`src/themes/` | M4.3 任务栏玻璃调色与 `Aero7AppWindow` 实时联动、高分屏 DPI 统一核对 |
| **Track D+F：打包认证与文档线** | RPM / 离线发行打包、长时稳定性压测、v1.0 发布文档 | `packaging/`（新建）、`tests/`、`docs/`、`README.md` | M6.3 一键离线发布脚本 / RPM Spec、扩展启停内存零泄漏验证、v1.0 Release Notes 与完整文档收官 |
| **Track E：PotPlayer 独立线** | 独立跨平台风格 Linux 媒体播放器 | `potplayer-linux/` | 按需独立演进，保持零反向依赖 |

---

## 六、路线图维护与变更记录

- **更新时机**：任何里程碑条目完成、拆分或新增重大需求时，执行会话必须在收尾阶段同步勾选状态并简要记录于下表。
- **变更历史**：
  - `2026-12-13 (Wave 2 收口)`：完成全部 7 路并行会话集成验收与 AlmaLinux 10.3 全量部署及 7 大应用实机 Wayland 烟测；收口 **M2.3/M2.4/M2.6**、**M3 全量（M3.1–M3.5）**、**M5 全量（M5.1–M5.3，含 Win10 六标签任务管理器回迁升级）**、**M6.2** 与 15/15 纯开源指针；联调补充开始菜单搜索直达新 `fonts` 控制面板子页（5 语言），58/58 单元测试与 `remote_ops.ps1 -Action verify` 全绿通过。
  - `2026-12-12 (TaskMgr 规范锁定)`：明确固化任务管理器产品设计规范为 **Aero7 四边毛玻璃外框 + 1:1 Windows 10 内部界面**（同步更新 `DEVELOPMENT_CHARTER.md`、`ROADMAP.md`、`README.md`、`AGENTS.md` 及 `aero7-gtk4-apps` Skill），并将 Win10 回迁与六标签增强纳入 Wave 2 专项会话。
  - `2026-12-12 (Wave 1 收口)`：完成全部 6 路并行会话集成验收与 AlmaLinux 10.3 实机部署（含 `--with-gdm`），收口 **M1 全部（M1.1–M1.4）**、**M2.1/M2.2**、**M3.1/M3.3/M3.5**、**M5.1 核心**、**M6.1**；联调修复 `volumeFlyout.js` 直连 `aero7-control-panel sound`、`generate_assets.py` 16 处纯 LF 写出与 `pages_hardware.py` 遍历 `XDG_DATA_DIRS` 的 `PermissionError` 防护。
  - `2026-12-12 (760d9eb)`：同步其他会话已落地的重大进展（6 域 Skill + `preflight.py`/`remote_ops.ps1`、BYOA Segoe UI 字体与 Win7 图标/HiDPI Orb/壁纸/雏菊头像、`PhotoViewer.dll` 四态精灵、`Aero7-Sounds` 音效主题与开机和弦、1:1 Win7 六标签任务管理器重写），并刷新差距清单与 M1/M3/M5/M6 剩余项。
  - `2026-12-12 (9116b8e)`：首期发布总开发路线图（M0 现状基线盘点 + M1–M6 终局规划 + Track A–F 并行分轨）与总开发纲要 [docs/DEVELOPMENT_CHARTER.md](docs/DEVELOPMENT_CHARTER.md)。
