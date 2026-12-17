# Aero7 Glass Suite v1.8.0（Wave 12 全面加固版）for AlmaLinux 10 / Fedora (GNOME 47–49)

面向 **AlmaLinux 10.3 / EL10 与 Fedora**（`GNOME Shell 47–49 / 49.5`、`Mutter 49.4`、Wayland 原生会话、`GTK 4.16`、`libadwaita 1.6`、`GTK 3.24`、`GDM 47`）的 **100% 开源净室（Clean-Room）Windows 7 Ultimate Aero Glass 完整桌面体验套件**——涵盖合成器级真毛玻璃 Shell 扩展（含多显示器、ADR-0003 100% 整数缩放 + Win7 125% UI 几何基准与独立 5 档清晰字号、任务栏三合并模式、原生 SNI 托盘聚合与置顶、2D 玻璃 `Alt+Tab` 与窗口玻璃 v2）、独立零特权 GDM & 锁屏 LogonUI 引擎（`aero7-logon@aero7-theme`）、原生可拖拽桌面图标引擎、单源 Design Tokens 驱动的 GTK4/GTK3/Shell/GDM 主题与清晰字体配置（`65-aero7-win7-fonts.conf`）、**10 大原生 GTK4 应用**（统一共享底座、实时动态玻璃框换色）、5 语言实时国际化、**Aero7-Sounds 7 方案音效主题**、合法本地 **BYOA（Bring-Your-Own-Assets）** 转换工具链、EL10/Fedora RPM/COPR 与确定性离线发行打包，以及两大完全独立的伴生子项目：媒体播放器 [**`potplayer-linux/`**](potplayer-linux/README.md) 与全局鼠标手势套件 [**`wgestures-linux/`**](wgestures-linux/README.md)。

> **规划、架构与发行文档**：交互式安装向导完整指南见 [**docs/SETUP_GUIDE.md**](docs/SETUP_GUIDE.md)；活跃路线图见 [**ROADMAP.md**](ROADMAP.md)（M0–M14 历史归档见 [**docs/ROADMAP_ARCHIVE.md**](docs/ROADMAP_ARCHIVE.md)）；总开发纲要与红线见 [**docs/DEVELOPMENT_CHARTER.md**](docs/DEVELOPMENT_CHARTER.md)；发行说明见 [**docs/RELEASE_NOTES_v1.8.md**](docs/RELEASE_NOTES_v1.8.md)（v1.0 见 [docs/RELEASE_NOTES_v1.0.md](docs/RELEASE_NOTES_v1.0.md)）；核心架构决策见 [**ADR-0001**](docs/adr/0001-architecture-and-design-locks.md)、[**ADR-0002（Wave 12 整改；历史 L6 方案 A 已由 ADR-0003 取代）**](docs/adr/0002-dpi-baseline-and-wave12-remediation.md) 与 [**ADR-0003（100% 整数缩放锁、Win7 125% UI 基准与独立清晰字号）**](docs/adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)；物理机性能台账与调优指南见 [**docs/PERFORMANCE_LOG.md**](docs/PERFORMANCE_LOG.md) 与 [**docs/PERFORMANCE_TUNING.md**](docs/PERFORMANCE_TUNING.md)；RPM 与离线打包见 [**packaging/README.md**](packaging/README.md)。

---

## 核心能力全景

### 1. GNOME Shell 47–49 合成器与桌面壳层扩展 (`aero7-glass@aero7-theme`)

基于 GNOME 45+ 原生 ESM 模块化架构（兼容 GNOME 47–49 / Clutter-17 / Cogl-17，内置 **48 个 GSettings 配置键** 与选择性信号热更新；`src/extension/` 含 17 个核心模块 + `modules/shared/` 6 个公共辅助模块，并与系统级零特权 GDM 扩展 `aero7-logon@aero7-theme` 共用 `src/logon/` 6 模块 Win7 LogonUI 引擎）：

- **Shell 级单通道真毛玻璃着色器 (`modules/glassShader.js`)**：组合 `Shell.BlurEffect(BACKGROUND)` 与自定义 Cogl/GLSL 片段着色器，实时渲染玻璃着色、上半高光折射分割、斜向玻璃反光带、1px 暗外框 + 1px 亮内高光及 SDF 圆角裁切，并内置应用图标主色提取（Hot-Track）。
- **窗口玻璃 v2 (`modules/windowGlass.js`)**：按显示器消费 `displayMetrics.js`（ADR-0003 默认 `ui-scale-factor=1.25` 对应经典应用 `36px` / 普通 GTK `53px` / 扩展导航栏 `80px` 模糊带匹配 `75px` 扩展标题栏、四边 `7px` 玻璃边 / `9px` 总外框），支持自定义黑白名单与第三方 Qt/Electron/浏览器/XWayland 兼容（硬排除无边框 `potplayer-linux`），拖拽/缩放自适应降载、最小化/跨工作区/全屏/Overview/锁屏自动卸载模糊省电；与 `src/apps/common/aero7_window.py` 联动，切换玻璃色时全部 **10 大原生 GTK4 应用**外框毫秒级同步换色，内容区始终 100% 实心高对比度不透明。
- **自适应多分辨率与多显示器毛玻璃 Superbar (`displayMetrics.js` / `taskbar.js` / 4 大托盘飞出模块 + `modules/shared/`)**：
  - ADR-0003 100% 整数缩放 + Win7 125% UI 几何基准（默认任务栏 `50px` / Start Orb `48px`，`1080p` 可按需切 `ui-scale-factor=1.00` + `40px`），支持 `primary-only` / `all-mirrors` / `per-monitor` 三种多屏任务栏模式、热插拔与任务栏按钮三合并模式（`always` / `when-full` / `never`）
  - 三态水晶 **Start Orb**、可选快速启动 **Flip 3D** 按钮、Hot-Track 辉光任务按钮、右键 **Jump Lists**（`shared/taskbarJumpList.js`）、双行时钟 + **Cairo 模拟时钟与月历**（`shared/taskbarClockFlyout.js`）
  - 全链路原生异步托盘：事件驱动 `gi://Gvc` **音量飞出与逐应用合成器**（`volumeFlyout.js`）、NetworkManager D-Bus 安全 **网络/Wi-Fi 飞出**（`networkFlyout.js`）、**操作中心与 GNOME 通知历史/勿扰**（`actionCenterFlyout.js`）、**原生 SNI 托盘置顶与隐藏图标气泡 + `UPowerGlib`/`PowerProfiles` 电池电源 + IBus 输入法**（`trayExtrasFlyout.js` + `shared/traySniWatcher.js` + `shared/trayPowerIme.js`）与最右 **Show Desktop** 玻璃条
- **经典双栏毛玻璃开始菜单 (`modules/startMenu.js`)**：自适应缩放与副屏就近弹出；实时监听 `~/.face` 用户头像（套用 Win7 玻璃相框）、持久化最近启动程序、120ms 防抖异步混合搜索（应用 + 全部控制面板子页 + 桌面/文档文件）、紧凑 20px「所有程序」+ Cairo 精绘 Aero 滚动条，以及 `Shut down | ▸` 分体电源飞出菜单。
- **经典 2D Aero Glass `Alt+Tab` 切换器 (`modules/altTabSwitcher.js`)**：居中毛玻璃实时 `Clutter.Clone` 缩略图面板、蓝晶选中框、桌面卡片与 Peek 实时预览，与 `Super+Tab` **Flip 3D** 清晰分工。
- **原生可拖拽 Win7 桌面图标引擎 (`modules/desktopIcons.js`)**：全异步 `Gio.File` 枚举 + `Gio.Cancellable`、60fps 单选/多选拖拽残影、网格对齐/自由像素定位/自动排列、`~/.config/aero7-glass/desktop-positions.json` 坐标持久化、蓝色半透明框选与 Ctrl 多选、5 大系统虚拟图标（计算机、用户文件、网络、动态回收站、控制面板，支持自定义图标路径覆盖）+ 真实 `~/Desktop` 文件、拖放投放至回收站/文件夹与 Win7 多级右键菜单。
- **动态窗口与锁屏/GDM 体验 (`desktopMode.js` / `flip3d.js` / `aeroPeek.js` / `aeroEffects.js` / `lockScreenStyle.js` / `src/logon/`)**：
  - 登录后跳过 GNOME Overview 直达桌面、隐藏多余原版 Dash、接管 `Super` 键开关开始菜单与全局快捷键
  - **Flip 3D (`Super+Tab`)**：GNOME 49 `Graphene.Point` 适配的 3D Y 轴级联实时 `Clutter.Clone` 窗口切换器
  - **Aero Peek / Aero Shake / Aero Snap**：任务栏悬停实时缩略图预览、Show Desktop 玻璃线框透视、晃动最小化与分屏水波纹预览
  - **1:1 Win7 LogonUI（`Super+L` 锁屏 + 独立零特权 GDM 扩展 `aero7-logon@aero7-theme`）**：直达纯净极光密码主屏（无大时钟幕布拦截）、水平水晶用户瓷砖墙、9-slice 密码框与闪烁光标、Win7 尖角 Caps Lock 气泡、红宝石电源拆分菜单及异常自动熔断降级

---

### 2. 10 大原生 GTK4 核心应用生态

全部基于 **Python 3 标准库 + GTK 4.16 / PyGObject / Cairo** 构建（**零第三方 pip 依赖**，ADR-0001 L4），统一继承单源 `src/apps/common/` 共享玻璃框底座（`Aero7AppWindow` / `Aero7DialogWindow` / `Aero7PropertySheetDialog` / `Win32MenuPopover` / `Win7NavBar` / `aero7_pixbuf.py` / `aero7_tokens.css` / `aero7_chrome.css`），采用 **`810 / 812 / 815` 三级 CSS 优先级** 与 **ADR-0003（100% 整数缩放 + Win7 125% UI 几何基准 + 纯净 `9pt` 解耦字号）**，原生支持 5 语言实时跟随 GSettings 切换：

| # | 应用 | Desktop ID / 命令 | 默认尺寸（Win7 125% @ 1.0×） | 核心亮点 |
| :-: | :--- | :--- | :--- | :--- |
| 1 | **Aero7 文件资源管理器** | `org.aero7.Explorer`<br>`aero7-explorer` | `1160 × 740` | 4 模块 UI 拆解（`aero7_explorer.py` + `explorer_views/menus/preview.py`）+ 独立弹窗与后端；原生 125% 融合式水滴导航球、面包屑地址栏 + 150ms 防抖搜索、动态上下文冰蓝命令栏与 8 档视图滑块、原生 GTK4 拖放与双向系统 `Gdk.Clipboard`、异步毛玻璃原子复制/移动进度窗、3 标签属性页、2 标签文件夹选项、ZIP/TAR 防穿越压缩解压与后台缩略图缓存。 |
| 2 | **Aero7 任务管理器** | `org.aero7.TaskManager`<br>`aero7-taskmgr` | `940 × 640`<br>（精简 `436 × 412`） | **ADR-0001 永久设计锁：Aero7 毛玻璃外框（统一继承 `Aero7AppWindow`）+ 1:1 Windows 10 六标签内部界面**（进程 / 性能 / 启动 / 用户 / 详细信息 / 服务）；后台 `ThreadPoolExecutor` 异步采样、精简模式原位差量更新零控件重建、4 级琥珀热力图、实时 Cairo 滚动网格、真实 `loginctl` 会话汇总、CPU 相关性与 `systemd` 异步启停。 |
| 3 | **Aero7 控制面板** | `org.aero7.ControlPanel`<br>`aero7-control-panel` | `1120 × 720` | **20 模块化拆包**（`cp_i18n.py`、`backend/`、`pages/`、`dialogs/`，外部 `controlpanel.css` + `controlpanel_dialogs.css`，**0 B 内联 CSS**）+ 惰性建页；8 分类主页、大/小图标与搜索；1:1 Win7「个性化」中枢（7 大 Aero 主题，**明确不含屏幕保护程序**）、桌面背景/窗口颜色（16 色块 + HSV）/更改账户图片/系统/程序/网络/电源/**显示（100% 整数锁定 + 5 档清晰字号）**/**字体（精选清晰档位 + ClearType/Hinting）**/默认程序真子页，以及 4 大 `.cpl` 多标签属性弹窗（声音 / 鼠标三套 Aero 指针方案 / 区域 / 桌面图标）。 |
| 4 | **Aero7 照片查看器** | `org.aero7.PhotoViewer`<br>`aero7-photoviewer` | `1040 × 700` | 冰蓝命令栏、共享 `aero7_pixbuf.py` 零 PNG 往返桥接与 256 MiB RGBA LRU 解码预算、±2 异步预加载、缩放显示缓存、交互式裁剪与原子旋转保存、`Gtk.PrintOperation` 打印、底部悬浮毛玻璃胶囊（`PhotoViewer.dll` 四态精灵 + Cairo 回退）与全屏暗色 HUD 幻灯片。 |
| 5 | **Aero7 计算器** | `org.aero7.Calculator`<br>`aero7-calc` | 标准 `278 × 376`<br>科学 `524 × 376`<br>程序员 `524 × 464` | 标准型 / 科学型 / 程序员型（64 位交互二进制位面板与进制/字长切换）、高精度 `Decimal` 引擎、8 大类双向单位换算与日期计算侧边扩展面板、三层 Win7 玻璃键质感与琥珀金悬停辉光。 |
| 6 | **Aero7 记事本** | `org.aero7.Notepad`<br>`aero7-notepad` | `860 × 580` | 经典单行菜单栏与极简状态栏、原子写入与编码降级保护、多编码自动检测（UTF-8 / UTF-8-BOM / UTF-16 / GBK / Shift-JIS / Latin-1）与 LF/CRLF 识别、非模态查找/替换/转到行/字体弹窗、`Gtk.PrintOperation` 分页打印与大文件低优先级分块加载。 |
| 7 | **Aero7 运行对话框** | `org.aero7.Run`<br>`aero7-run` | `504 × 252` | `Super+R` 经典白/灰二分“运行”弹窗：无图标标题栏（仅单红 `×`）、持久化 MRU 历史与 Tab 补全、浏览文件选择器、智能 Windows 7 `.exe` / `shell:` 命令映射执行器与 `pkexec env --` 提权保护。 |
| 8 | **Aero7 截图工具** | `org.aero7.SnippingTool`<br>`aero7-snipping` | `348 × 120`<br>（启动条） | 紧凑捕获启动条（矩形/任意形状/窗口/全屏 4 模式 + 0–5s 延迟）与批注编辑器（画笔、荧光笔、矩形/箭头、自定义笔色、离屏墨水缓存、撤销重做）双形态；基于 Wayland `org.freedesktop.portal.Screenshot` 真实截屏（含 30s 超时防护与多屏裁切映射）。 |
| 9 | **Aero7 桌面小工具** | `org.aero7.Gadgets`<br>`aero7-gadgets` | `636 × 348`<br>（小工具库） | 淡冰蓝玻璃分页小工具库（含登录自启恢复开关）与 **5 款浮动透明 Cairo 玻璃小工具**：时钟（4 种表盘 + 1Hz 静态表盘缓存）、CPU 仪表盘（3 种表壳双指针实时 `/proc` 监控）、日历、便笺（6 色自动持久化）与图片幻灯片（共享 `aero7_pixbuf.py` + 异步加载）。 |
| 10 | **Aero7 关闭 Windows** | `org.aero7.Shutdown`<br>`aero7-shutdown` | `628 × 310` | 1:1 复刻 Win7 经典「关闭 Windows / 注销确认」毛玻璃对话框：无标题控制按钮、无缝 `#F0F0F0` 原创/BYOA 品牌横幅（`90px`）、0px 尖锐直角 `CBS_DROPDOWNLIST` 下拉与动态说明、帮助弹窗、异步线程电源执行与失败回退链、桌面 `Alt+F4` 与开始菜单电源直通。 |

---

### 3. 核心架构基石（Wave 12 加固与 ADR-0003 清晰字体/缩放管线）

- **ADR-0003（L10–L12）100% 整数物理缩放锁 + Win7 125% UI 基准 + 5 档独立清晰字号**（正式取代历史 Wave 12 Phase 1 的 ADR-0002 L6 方案 A）：
  - **L10 整数缩放锁**：锁定 Wayland 显示器物理缩放为 **`100% (1.0×)` 整数直出**并关闭 `scale-monitor-framebuffer`，根除分数缩放下的合成器双线性模糊与超采样开销；
  - **L11 Win7 125% UI 几何基准**：全仓 Design Tokens（521 项）、GTK4/GTK3/Shell/GDM CSS、Shell 扩展（`taskbar-height=50`、`ui-scale-factor=1.25`、`9px` 总外框 / `7px` 玻璃边、`36px` 经典标题栏 / `75px` 扩展标题栏及 `80px` 模糊带、`34/34/56×24px` 三联键、锁屏大头像 `238px`）及全部 **10 大原生 GTK4 应用**均以 **Windows 7 125% Aero Glass 物理标尺**作为 `100%` 逻辑像素基准；
  - **L12 独立精选清晰字号与字体管线**：全仓 CSS `font-size` 严守纯净 **`9pt` 防双重缩放铁律**（绝不预乘 `1.25×`），独立通过 `org.gnome.desktop.interface text-scaling-factor` 仅提供 **5 档精确整数 DPI 与精确整数像素字高预设**（`100%/96 DPI/12px`、`117%/112 DPI/14px`、**`125%/120 DPI/15px` [2K 推荐]**、`133%/128 DPI/16px`、`150%/144 DPI/18px`），配合开源净室 Fontconfig 规则 `65-aero7-win7-fonts.conf`（BYOA `Segoe UI + Microsoft YaHei + Consolas` 走 `hintfull` + `FREETYPE_PROPERTIES="truetype:interpreter-version=40"`，纯开源回退字体 `Selawik`/`Noto Sans`/`Noto Sans CJK SC` 走 `hintslight`）确保像素级锐利。

> **ADR-0003 已知适配边界（用户提示）**
> - **`2560×1440 @ 100%` 第三方浏览器与应用**：由于 Wayland 锁定 `100%` 整数输出，建议将第三方浏览器（Firefox / Chromium 等）默认网页缩放设为 **`125%`**；Qt 桌面应用可按需配置 `QT_SCALE_FACTOR=1.25`。
> - **`1920×1080 @ 100%` 显示器**：如需更紧凑比例，可在扩展设置或 Aero7 控制面板将 `ui-scale-factor` 设为 **`1.00`**（并可选 `taskbar-height=40`），同时将文字显示大小切换为 **`100% (12px)`**。
- **单源 Token 编译与样式级联**：
  - `tokens/aero7-tokens.json` 驱动全部系统主题模板；`src/scripts/build.py` 内置 `{{INCLUDE:...}}` 模板指令，由 `src/themes/gnome-shell/_logon-shared.css.tmpl` 单源供给 `gnome-shell.css.tmpl` 与 `gdm-overlay.css.tmpl` 的 LogonUI 共享样式（消除 67.7% 重复代码）；
  - `compile_gtk_tokens_css()` 将 403 条有效 GTK 4.16 `@define-color` 编译至单源 `src/apps/common/aero7_tokens.css`；全部 10 大原生应用收敛至 **`810`（Tokens + `aero7_chrome.css`）→ `812`（应用外部 CSS）→ `815`（GSettings 实时动态玻璃换色）** 三级优先级。
- **模块化架构与单源分发**：
  - `src/logon/`（6 模块 `logon*.js`）、`src/extension/modules/shared/`（6 公共模块）、`src/apps/controlpanel/`（20 模块、0 B 内联 CSS）、`src/explorer/`（4 个 UI 模块 + 独立后端/弹窗）及 `src/assets/generators/`（4 模块资产引擎）全面消除巨石文件；
  - `build.py` 与 `install.sh` 统一以单源 `apps/common/` + 包装脚本 `PYTHONPATH` 注入服务全部 10 大应用（根除 3× 冗余拷贝，本地全量构建 `<2s`）。

---

### 4. 五语言全栈实时国际化（5-Language i18n）

全套 Shell 扩展（`src/extension/modules/i18n.js` & `prefs.js`）、LogonUI 引擎与全部 **10 大原生 GTK4 应用**同步支持 **5 种语言**：

- `en`（English）｜`zh-CN`（简体中文）｜`zh-TW`（繁體中文）｜`ja`（日本語）｜`ko`（한국어）
- 支持 **管理插件语言 (`plugin-language`)** 与 **桌面主题语言 (`theme-language`)** 独立设置，通过 GSettings 实时热切换，无需重启桌面会话。

---

### 5. 系统主题、GDM、开源资产引擎与 BYOA / Aero7-Sounds 工具链

- **系统级主题与 GDM (`tokens/`、`src/themes/`、`src/gdm/`、`src/logon/`)**：
  - `GTK4 + Libadwaita 1.6`（`~/.config/gtk-4.0/gtk.css`）、`GTK3`、`GNOME Shell` 主题与 `GDM` 双保险方案（零特权系统扩展 `aero7-logon@aero7-theme` + GResource 样式叠加层，`--with-gdm` 首次注入自动创建不可变 `.aero7-backup`，支持字节级无损回滚）。
- **100% 开源程序化资产引擎 (`src/assets/` & `src/assets/generators/`)**：开箱即用，零版权依赖——纯 Python 生成 **95/95 `WINDOWS_ICON_MAP` + `aero7-cp-defaults`** 全覆盖立体 Aero SVG 图标集、三态水晶 Start Orb、7 套主题 2560×1440 极光桌面/登录壁纸、37 项 LogonUI 矢量精灵、7 方案原创立体声 `Aero7-Sounds`，以及 `{24, 32, 48}px` 三尺寸 **15/15 二进制 XCursor** 主题（含重绘经典白手套 `hand2` 与 12 帧青蓝加载环）。
- **合法本地 BYOA（Bring-Your-Own-Assets）与 Aero7-Sounds 工具链 (`src/tools/`)**：
  - `src/tools/win7_collector/`：零依赖 Windows 7 采集打包脚本（`collect_win7_assets.bat` / `.ps1`），从个人合法拥有的 Windows 7 系统打包参考素材。
  - `src/tools/import_win7_pack.py`：解包至 gitignored `extracted/` 并无损生成离线可搜索 HTML 参考图库（`extracted/win7-reference/index.html`），支持 `--apply-byoa` 一键转换。
  - `src/tools/win_asset_converter.py`：纯 Python 零依赖跨平台 PE 资源解析器，支持无损提取多尺寸 PNG 图标、HiDPI 原版 `#6801/#6805/#6809` Start Orb、37 张用户头像、`ExplorerFrame.dll` 导航条精灵、`PhotoViewer.dll` 9 组四态工具栏精灵、`authui.dll` / `basebrd.dll` 锁屏与品牌精灵、7 套主题壁纸、**Segoe UI / Microsoft YaHei / Consolas 字体**、**Aero7-Sounds 7 方案音效**及标准/大/特大三套 Aero XCursor。
  - `src/tools/byoa_local_override.py`：将 gitignored `local-assets/` 中的个人本地素材叠加到 `dist/`，并自动重建图标 `index.theme` 消除 SVG 遮蔽。
  - **严格净室边界**：`dist/`、`local-assets/`、`extracted/`、`*.zip`、`AGENTS.md`、`deploy.local.*` 全部由 `.gitignore` 严格隔离，开源仓库 `src/` 始终保持 100% 原创开源。

---

### 6. 七域 Agent Skill、CI 与全仓 4 套自动化测试套件

项目在 `.agents/`、`tests/` 与 GitHub Actions CI（[`.github/workflows/ci.yml`](.github/workflows/ci.yml)）建立了多层次工程质量防线：

- **7 大域级 Skill (`.agents/skills/`)**：按技术栈隔离上下文，配合大纲检索工具（`py_outline.py` / `js_outline.py` / `css_section_map.py`）与 fail-closed 版权/大文件安全钩子（`.agents/hooks/`）：
  1. `aero7-shell-extension` — GNOME Shell 47–49 扩展、LogonUI/GDM 引擎、Clutter/Cogl GLSL 着色器与 GSettings
  2. `aero7-theme-tokens` — `tokens/aero7-tokens.json`、GTK4/GTK3/Shell CSS 模板、`_logon-shared.css.tmpl` 与 GDM 覆盖
  3. `aero7-gtk4-apps` — **10 大原生 GTK4 应用**与 `src/apps/common/` 单源底座
  4. `aero7-assets-byoa` — 开源程序化资产引擎、Win7 参考检索与 BYOA 转换叠加流水线
  5. `aero7-deploy-verify` — 本地快速预检 `preflight.py`（`<2s`）与远程热同步/部署/视觉抓图/日志/回滚脚本 `remote_ops.ps1`
  6. `potplayer-linux-dev` — 独立伴生播放器 `potplayer-linux/` 的开发与测试工作流
  7. `wgestures-linux-dev` — 独立伴生鼠标手势套件 `wgestures-linux/` 的开发与测试工作流

- **全仓 4 套自动化测试套件（持续集成于 `.github/workflows/ci.yml`）**：

| 测试套件 | 路径 / 命令 | 规模概览 | 核心覆盖范围 |
| :--- | :--- | :--- | :--- |
| **1. Aero7 主套件** | `tests/`<br>`python3 -m unittest discover -s tests -v` | **207+ 项**<br>（Python stdlib，零外部依赖，兼容 `pytest`） | `preflight.py --strict-i18n` 门禁、GNOME 47–49 兼容与启停对称、`install.sh`/`uninstall.sh` 双向对称、纯净室隔离构建与零 pip 红线、PE/文件系统/系统后端单测、LogonUI/Explorer/ControlPanel/附件/Wave 12 安全与模块化回归 |
| **2. `potplayer-linux`** | `potplayer-linux/tests/`<br>`python3 -m unittest discover -s potplayer-linux/tests -v` | **58 项**<br>（兼容 `pytest`） | `MediaBackend` SPI 契约、`.dpl`/`.cue`/`.m3u8` 播放列表与 CJK 编码、IPC 单实例、断点续播/书签、5 语言 i18n、无头窗口与控制器测试 |
| **3. `wgestures-linux` (Python)** | `wgestures-linux/tests/` & `daemon/tests/`<br>`python3 -m unittest discover -s ... -v` | **88 项**<br>（66 + 22） | 手势解析引擎、12 类内置命令、`liblua-5.4` 沙箱隔离、配置 `flock` 并发锁、守护进程状态与中英双语 i18n |
| **4. `wgestures-linux` (C11 `inputd`)** | `wgestures-linux/inputd/`<br>`make -C wgestures-linux/inputd test` | **14 项**<br>（Linux C11 原生单测） | `evdev/uinput` 协议握手、锁屏拒接、`EVIOCGKEY` 防卡键、设备热拔出复位与 JSON/Unicode 边界防护 |

---

### 7. 独立伴生项目：`potplayer-linux/`

根目录下的 [**`potplayer-linux/`**](potplayer-linux/README.md) 是一款独立可部署的 Linux 媒体播放器（v1.0.0），**不依赖 Aero7 主题套件即可单独安装运行**：

- **双内核音视频架构**：`PySide6`（`>=6.5.0`）/ Qt6 + `libmpv` ctypes OpenGL FBO 零拷贝主引擎（原生兼容 Wayland EGL / X11 GLX），自动回退 `GStreamer 1.0` / `QtMultimedia`。
- **极简 0px 尖锐直角无边框深色 UI**：顶部全净沉浸画面、底部 20% 高度三区自动隐藏悬浮控件栏、Wayland 安全内嵌进度条缩略图预览与 `Alt+N` 4×4 连拍概览图。
- **PotPlayer 经典机制**：模块化窗口与控制器（`shortcut_dispatcher` / `context_menu_builder` / `session_controller`）、`XDG_RUNTIME_DIR` 安全单/多实例 IPC、同目录剧集自然序自动载入、原生 `.dpl` / `.cue` / `.m3u8` / `.pls` 播放列表与竞争式 CJK 编码探测、断点续播与书签、5 语言 100% 翻译齐平、独立测试套件与专属安装/卸载脚本。

### 8. 独立伴生项目：`wgestures-linux/`

根目录下的 [**`wgestures-linux/`**](wgestures-linux/README.md) 是面向默认 AlmaLinux 10 GNOME（Wayland / SELinux Enforcing）的 **WGestures 1.8.5.0 1:1 开源净室复刻套件（v1.0.0）**，同样**零依赖 Aero7 主题套件**、可独立构建/安装/卸载/RPM 打包并与 Aero7 和平共存：

- **三层 Wayland 混合架构**：Mode A 最小权限 C11 `evdev/uinput` 代理服务（`inputd`，支持锁屏拒接、`EVIOCGKEY` 防卡键与 `DevicePolicy=closed` 加固）+ GNOME Shell 47–49 伴生轨迹/热区/选窗扩展（`wgestures-shell@wgestures-linux`，支持激活屏裁切与物理外角防误触）+ Python 3.12 识别引擎与 12 类内置命令（含沙箱加固 `liblua-5.4.so` 与 `flock` 配置并发锁）+ 原版浅色扁平 GTK4 4 标签设置界面。
- **独立工程闭环**：内置中英双语、支持自定义 `--prefix` 的独立 `install.sh` / `uninstall.sh`、EL10 RPM Spec，以及全栈 Python（88 项）+ C11（14 项）自动化单测与实机端到端烟测脚本。

---

## 快速构建、安装与回滚

### 0. 统一交互式安装与管理向导（推荐）

仓库根目录与离线发行包均提供零外部依赖的纯 Bash 终端交互向导 [`setup.sh`](setup.sh)（兼容本地终端、SSH 与原生 TTY，同时提供 1:1 等价非交互 CLI 参数、依赖预检与 `--dry-run`；完整模块联动规则、参数速查与排障见 [**docs/SETUP_GUIDE.md**](docs/SETUP_GUIDE.md)）：

```bash
# 进入交互式终端菜单（按需选择 GNOME / aero7-dwm / 双桌面 / 不改桌面，勾选主题、10 大原生应用、GDM、PotPlayer、WGestures）
bash ./setup.sh

# 等价非交互示例：仅安装自定义桌面 aero7-dwm + 主题 + 10 大原生应用 + PotPlayer + WGestures（不安装 GNOME 扩展）
bash ./setup.sh --desktop dwm --with-theme --with-apps \
  --with-potplayer --potplayer-default --with-wgestures --yes

# 查看本机各组件安装状态，或进入选择性卸载/无损回滚模式
bash ./setup.sh --status
bash ./setup.sh --uninstall
```

### 1. 纯开源构建与安装（开箱即用）

```bash
# 1. 编译单源 Design Tokens、主题模板、GSettings Schema、程序化 SVG 图标、壁纸与三尺寸二进制 XCursor 到 dist/
python3 src/scripts/build.py

# 2. （可选）若有个人合法 BYOA 本地素材，先转换再叠加进 dist/（全部位于 gitignored 目录）
# python3 src/tools/import_win7_pack.py win7-assets-XXXX.zip --apply-byoa
# python3 src/tools/byoa_local_override.py

# 3. 在 AlmaLinux 10 上安装桌面套件（含扩展、主题、音效、10 大原生 GTK4 应用与默认 MIME 关联）
bash dist/install.sh

# 4. 安装并启用 GDM 登录界面双保险引擎（零特权系统扩展 + GResource 叠加层，首次安装自动保留不可变 .aero7-backup）
sudo bash dist/install.sh --user <desktop-user> --with-gdm
```

### 2. 完整无损回滚

```bash
# 卸载并还原 AlmaLinux 10 默认主题、图标、指针、音效、MIME 关联、GSettings 与 GDM 登录界面
sudo bash dist/uninstall.sh --user <desktop-user> --restore-gdm
```

### 3. 本地预检与全仓 4 套回归测试

```bash
# 快速静态预检（<2s，严格校验 5 语言对齐）
python3 .agents/skills/aero7-deploy-verify/scripts/preflight.py --strict-i18n

# 1) Aero7 主套件自动化回归测试（Python stdlib unittest，兼容 pytest）
python3 -m unittest discover -s tests -v

# 2) 独立伴生项目 potplayer-linux 测试套件
python3 -m unittest discover -s potplayer-linux/tests -v

# 3) 独立伴生项目 wgestures-linux Python 测试套件
python3 -m unittest discover -s wgestures-linux/tests -v
python3 -m unittest discover -s wgestures-linux/daemon/tests -v

# 4) 独立伴生项目 wgestures-linux C11 inputd 单测（Linux）
make -C wgestures-linux/inputd test
```

---

## 常用默认快捷键

| 快捷键 | 功能 |
| :--- | :--- |
| `Super` | 打开 / 关闭 Aero7 经典双栏开始菜单 |
| `Super + Tab` | 启动 **Flip 3D** 立体窗口切换器 |
| `Alt + Tab` | 经典 2D Aero Glass 窗口切换 |
| `Ctrl + Shift + Esc` | 打开 **Aero7 任务管理器**（Aero7 玻璃框 + Win10 六标签） |
| `Super + E` | 打开 **Aero7 文件资源管理器**（计算机视图） |
| `Super + R` | 打开 **Aero7 运行对话框** |
| `Alt + F4`（桌面聚焦） | 打开 **Aero7 关闭 Windows** 对话框 |

---

## 仓库目录概览

```text
GnomeTheme/
├── tokens/                  # 单源全局 Design Tokens（aero7-tokens.json，521 项）
├── src/
│   ├── extension/           # GNOME Shell 47-49 扩展（17 核心模块 + shared/ 6 公共模块）
│   ├── logon/               # 系统级零特权 GDM 扩展（aero7-logon@aero7-theme）与 6 模块 LogonUI 引擎
│   ├── themes/ & gdm/       # GTK4/Libadwaita、GTK3、GNOME Shell（含 _logon-shared.css.tmpl）、GDM 样式模板
│   ├── apps/                # 单源底座 common/ + Control Panel (20 模块)、PhotoViewer、Calc、Notepad、Run、Snipping、Gadgets、Shutdown
│   ├── explorer/            # 1:1 Windows 7 原生 GTK4 文件资源管理器（4 模块 UI + 弹窗/后端）
│   ├── taskmgr/             # Aero7 玻璃框 + 1:1 Windows 10 六标签原生 GTK4 任务管理器
│   ├── assets/              # 纯 Python 开源程序化资产引擎（generators/ 4 模块：95/95 图标、壁纸、音效、三尺寸 XCursor）
│   ├── tools/               # BYOA 转换器、叠加器与 Win7 参考采集/图库导入工具链
│   └── scripts/             # build.py、install.sh、uninstall.sh
├── packaging/               # EL10 / Fedora RPM Spec、COPR SRPM 构建与纯开源确定性离线发行脚本
├── tests/                   # Aero7 主套件零依赖 Python stdlib unittest 回归与安全/兼容测试套件
├── .github/workflows/       # GitHub Actions CI（全仓 4 套测试 + preflight 门禁）
├── docs/                    # 总开发纲要、ADR（0001/0002/0003）、性能台账、性能调优指南、发行说明与 ROADMAP_ARCHIVE.md
├── .agents/                 # 7 大域级 Skill、大纲工具、预检/部署脚本与 fail-closed 安全钩子
├── potplayer-linux/         # 独立伴生 Linux 媒体播放器（PySide6 + libmpv / GStreamer）
├── wgestures-linux/         # 独立伴生鼠标手势套件（C11 inputd + GNOME Shell + Python/Lua + GTK4）
└── ROADMAP.md               # 精简活跃路线图（M0–M14 索引 + M15/Wave 12 + M16–M18）
```
