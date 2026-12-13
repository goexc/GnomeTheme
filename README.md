# Aero7 Glass Suite v1.1 for AlmaLinux 10 / Fedora (GNOME 47–49)

面向 **AlmaLinux 10.3 / EL10 与 Fedora**（`GNOME Shell 47–49 / 49.5`、`Mutter 49.4`、Wayland 原生会话、`GTK 4.16`、`libadwaita 1.6`、`GTK 3.24`、`GDM 47`）的 **100% 开源净室（Clean-Room）Windows 7 Ultimate Aero Glass 完整桌面体验套件**——涵盖合成器级真毛玻璃 Shell 扩展（含多显示器、异构 DPI 自适应缩放、任务栏三合并模式、原生 SNI 托盘聚合、2D 玻璃 `Alt+Tab` 与窗口玻璃 v2）、原生可拖拽桌面图标引擎、Token 驱动的 GTK4/GTK3/Shell/GDM 主题、**10 大原生 GTK4 核心应用**（新增经典「关闭 Windows」弹窗，全系支持实时动态玻璃框换色）、5 语言实时国际化、**Aero7-Sounds 音效主题**、合法本地 **BYOA（Bring-Your-Own-Assets）** 转换工具链、EL10/Fedora RPM/COPR 与离线发行打包，以及独立伴生媒体播放器 [`potplayer-linux/`](potplayer-linux/README.md)。

> **规划、架构与发行文档**：完整现状与 v1.0 完结路线图见 [**ROADMAP.md**](ROADMAP.md)；架构红线与多会话协作纲要见 [**docs/DEVELOPMENT_CHARTER.md**](docs/DEVELOPMENT_CHARTER.md)；v1.0 发行说明见 [**docs/RELEASE_NOTES_v1.0.md**](docs/RELEASE_NOTES_v1.0.md)；核心架构决策见 [**docs/adr/0001-architecture-and-design-locks.md**](docs/adr/0001-architecture-and-design-locks.md)；RPM 与离线打包见 [**packaging/README.md**](packaging/README.md)。

---

## 核心能力全景

### 1. GNOME Shell 47–49 合成器与桌面壳层扩展 (`aero7-glass@aero7-theme`)

基于 GNOME 45+ 原生 ESM 架构（兼容 GNOME 47–49 / Clutter-17 / Cogl-17，内置 **42 个 GSettings 配置键** 与信号热更新，17 个核心模块零泄漏启停）：

- **Shell 级单通道真毛玻璃着色器 (`modules/glassShader.js`)**：组合 `Shell.BlurEffect(BACKGROUND)` 与自定义 Cogl/GLSL 片段着色器，实时渲染玻璃着色、上半高光折射分割、斜向玻璃反光带、1px 暗外框 + 1px 亮内高光及 SDF 圆角裁切，并内置应用图标主色提取（Hot-Track）。
- **窗口玻璃 v2 (`modules/windowGlass.js`)**：支持自定义黑白名单与第三方 Qt/Electron/浏览器/XWayland 兼容（硬排除无边框 `potplayer-linux`），按窗口所在显示器校准屏幕空间视差斜纹，最小化/跨工作区/全屏/Overview/锁屏自动卸载模糊省电；与 `src/apps/common/aero7_window.py` 联动，切换玻璃色时全部 9 大原生应用外框毫秒级同步换色，内容区始终 100% 实心高对比度不透明。
- **自适应多分辨率与多显示器毛玻璃 Superbar (`displayMetrics.js` / `taskbar.js` / 4 大托盘飞出模块)**：
  - 自适应 1080p / 2K / 4K 与分数缩放，支持 `primary-only` / `all-mirrors` / `per-monitor` 三种多屏任务栏模式与热插拔
  - 三态水晶 **Start Orb**、快速启动 **Flip 3D** 按钮、Hot-Track 辉光任务按钮、右键 **Jump Lists**、双行时钟 + **Cairo 模拟时钟与月历**
  - 原生毛玻璃 **音量飞出与逐应用合成器**（`volumeFlyout.js`）、**网络/Wi-Fi 飞出**（`networkFlyout.js`）、**操作中心与 GNOME 通知历史/勿扰 + 6 套玻璃控制**（`actionCenterFlyout.js`）、**隐藏图标气泡 + 电池/电源计划 + IBus 输入法指示器**（`trayExtrasFlyout.js`）与最右 **Show Desktop** 玻璃条
- **经典双栏毛玻璃开始菜单 (`modules/startMenu.js`)**：自适应缩放与副屏就近弹出；实时监听 `~/.face` 用户头像（套用 Win7 玻璃相框）、持久化最近启动程序、混合搜索（应用 + 全部 12 个控制面板子页 + 桌面/文档文件）与 `Shut down | ▸` 分体电源飞出菜单。
- **经典 2D Aero Glass `Alt+Tab` 切换器 (`modules/altTabSwitcher.js`)**：居中毛玻璃实时 `Clutter.Clone` 缩略图面板、蓝晶选中框、桌面卡片与 Peek 实时预览，与 `Super+Tab` **Flip 3D** 清晰分工。
- **原生可拖拽 Win7 桌面图标引擎 (`modules/desktopIcons.js`)**：60fps 单选/多选拖拽残影、网格对齐/自由像素定位/自动排列、`~/.config/aero7-glass/desktop-positions.json` 坐标持久化、蓝色半透明框选与 Ctrl 多选、4 大系统虚拟图标（计算机、个人文件夹、动态回收站、控制面板）+ 真实 `~/Desktop` 文件、拖拽投放至回收站/文件夹、Win7 多级右键菜单与重命名对话框。
- **动态窗口与桌面交互 (`desktopMode.js` / `flip3d.js` / `aeroPeek.js` / `aeroEffects.js` / `lockScreenStyle.js`)**：
  - 登录后跳过 GNOME Overview 直达桌面、隐藏多余原版 Dash、接管 `Super` 键开关开始菜单
  - **Flip 3D (`Super+Tab`)**：完成 GNOME 49 `Graphene.Point` 适配的 3D Y 轴级联实时 `Clutter.Clone` 窗口切换器，支持键盘、滚轮与实时桌面卡片
  - **Aero Peek**：任务栏悬停实时缩略图预览 + Show Desktop 透明玻璃线框透视
  - **Aero Shake**（水平晃动最小化/还原背景窗）、**Aero Snap**（毛玻璃分屏预览与水波纹脉冲）、窗口打开缩放淡入动画、锁屏玻璃样式
  - 完整 GTK4 / Libadwaita 扩展首选项窗口（`gnome-extensions prefs aero7-glass@aero7-theme`）

---

### 2. 十大原生 GTK4 核心应用生态

全部基于 **Python 3 标准库 + GTK 4.16 / PyGObject / Cairo** 构建（**零第三方 pip 依赖**），统一继承 `src/apps/common/` 共享玻璃框底座（`Aero7AppWindow` / `Aero7DialogWindow` / `Win7NavBar` / `BaseI18n` / `aero7_chrome.css`），四边 6px 透明玻璃框 + 贴顶零缝三键发光胶囊，原生支持 5 语言实时跟随 GSettings 切换：

| 应用 | Desktop ID / 命令 | 核心亮点 |
| :--- | :--- | :--- |
| **Aero7 任务管理器** | `org.aero7.TaskManager`<br>`aero7-taskmgr` | **Aero7 四边毛玻璃外框 + 1:1 Windows 10 任务管理器设计规范**（Wave 2 回迁并融合 `Users` 会话页）：进程（三层折叠树 + 4 级琥珀热力图 + 双行全局热力表头）、性能（左侧实时 Cairo 折线边栏 + CPU/内存组成/磁盘/网络/GPU 4 引擎滚动网格）、启动项（XDG 自启管理）、用户（`loginctl` 会话管理）、详细信息（PID/优先级/CPU 相关性）、服务（真实 `systemd` + `pkexec` 异步启停/重启）；支持精简/详细模式切换、双击摘要视图、Ctrl 冻结与 Ctrl+F 过滤。 |
| **Aero7 照片查看器** | `org.aero7.PhotoViewer`<br>`aero7-photoviewer` | Win7 冰蓝命令栏、Cairo 高质量画布（PNG/JPEG/WebP/GIF/BMP/SVG/TIFF/ICO、EXIF 自动旋转、光标中心 10%–800% 缩放、平移、真实 90° 旋转、同目录自然序浏览）；底部悬浮毛玻璃控制胶囊支持 **`PhotoViewer.dll` 125% DPI 9 组四态原生工具栏精灵**（无 BYOA 时自动回退开源 Cairo 矢量）与突出圆形水晶幻灯片按钮、全屏暗色自动隐藏 HUD 幻灯片。 |
| **Aero7 控制面板** | `org.aero7.ControlPanel`<br>`aero7-control-panel` | 像素级复用 Explorer 玻璃顶栏与 `Win7NavBar`；支持 8 大分类主页、大/小图标视图与实时搜索；落地 **11 个真实可操作子页**：系统、个性化（实时驱动 Aero7 GSettings）、程序和功能（异步 RPM + Flatpak 列表）、网络和共享中心、电源选项、区域和语言、用户账户，以及 **声音（含 `Aero7-Sounds` 试听）、显示、鼠标与指针、默认程序**。 |
| **Aero7 文件资源管理器** | `org.aero7.Explorer`<br>`aero7-explorer` | 1:1 Win7 文件资源管理器：融合式水滴后退/前进导航球（支持 `ExplorerFrame.dll` 1x/1.25x 精灵 + Cairo 回退）与历史下拉、面包屑地址栏 + 实时搜索框、冰蓝动态命令栏 + 垂直视图滑块、彩色图标导航树、多视图画布 + Cairo 框选 + 计算机磁盘容量条、实时预览窗格与底部详情窗格，原生支持 Gio 本地、`trash:///`、最近文件与网络挂载。 |
| **Aero7 计算器** | `org.aero7.Calculator`<br>`aero7-calc` | 标准型 / 科学型 / 程序员型（64 位交互二进制位面板与进制/字长切换）、高精度 `Decimal` 计算引擎、8 大类双向单位换算与日期计算侧边扩展面板、琥珀金悬停辉光按键。 |
| **Aero7 记事本** | `org.aero7.Notepad`<br>`aero7-notepad` | 经典单行菜单栏、完整撤销/重做与拖放打开、非模态查找/替换、转到行、字体选择器、多编码自动检测（UTF-8 / UTF-8-BOM / UTF-16 / GBK / Shift-JIS / Latin-1）与 LF/CRLF 识别。 |
| **Aero7 运行对话框** | `org.aero7.Run`<br>`aero7-run` | `Super+R` 424×204 经典“运行”弹窗：持久化 MRU 历史与 Tab 补全、浏览文件选择器、智能 Windows 7 `.exe` / `shell:` 命令到 AlmaLinux 的映射执行器。 |
| **Aero7 截图工具** | `org.aero7.SnippingTool`<br>`aero7-snipping` | 精简捕获启动条（矩形/任意形状/窗口/全屏 4 模式 + 0–5s 延迟）与批注编辑器（红/蓝/黑画笔、半透明荧光笔、笔画橡皮、撤销、复制/保存）双形态；基于 Wayland `org.freedesktop.portal.Screenshot` 真实截屏。 |
| **Aero7 桌面小工具** | `org.aero7.Gadgets`<br>`aero7-gadgets` | 小工具库（含登录自启恢复开关）、侧边展示条与 **5 个浮动透明 Cairo 玻璃小工具**：时钟（4 种表盘）、CPU 仪表盘（3 种表壳双指针实时 `/proc` 监控）、日历（紧凑/展开月历）、便笺（6 色半透明自动持久化）、**图片幻灯片**。 |
| **Aero7 关闭 Windows** | `org.aero7.Shutdown`<br>`aero7-shutdown` | 1:1 复刻 Win7 经典「关闭 Windows / 注销确认」毛玻璃对话框（442×256、原创/BYOA 品牌横幅、切换用户/注销/睡眠/重启/关机下拉与动态说明、帮助窗、桌面 `Alt+F4` 与开始菜单电源直通）。 |

---

### 3. 五语言全栈实时国际化（5-Language i18n）

全套 Shell 扩展（`src/extension/modules/i18n.js` & `prefs.js`）与全部 9 大原生 GTK4 应用同步支持 **5 种语言**：

- `en`（English）｜`zh-CN`（简体中文）｜`zh-TW`（繁體中文）｜`ja`（日本語）｜`ko`（한국어）
- 支持 **管理插件语言 (`plugin-language`)** 与 **桌面主题语言 (`theme-language`)** 独立设置，通过 GSettings 实时热切换，无需重启桌面会话。

---

### 4. 系统主题、GDM、开源资产引擎与 BYOA / Aero7-Sounds 工具链

- **系统级主题与 Design Tokens (`tokens/`、`src/themes/`、`src/gdm/`)**：
  - `GTK4 + Libadwaita 1.6`（`~/.config/gtk-4.0/gtk.css`）、`GTK3`、`GNOME Shell` 主题与 `GDM` 登录叠加层（`--with-gdm` 首次注入时自动创建不可变 `.aero7-backup`，支持字节级无损回滚）。
  - `tokens/aero7-tokens.json` 定义全局色板、玻璃指标与 `Segoe UI` / `Consolas` 优先字体栈。
- **100% 开源程序化资产引擎 (`src/assets/`)**：开箱即用，零版权依赖——纯 Python 生成立体 Aero SVG 图标集、三态水晶 Start Orb、2560×1440 极光桌面/登录壁纸，以及包含 12 帧动画青蓝加载环的二进制 **XCursor** 主题（`Aero7-Cursors`）。
- **合法本地 BYOA（Bring-Your-Own-Assets）与 Aero7-Sounds 工具链 (`src/tools/`)**：
  - `src/tools/win7_collector/`：零依赖 Windows 7 采集打包脚本（`collect_win7_assets.bat` / `.ps1`，5 档采集模式），从个人合法拥有的 Windows 7 系统打包参考素材。
  - `src/tools/import_win7_pack.py`：解包至 gitignored `extracted/` 并无损生成离线可搜索 HTML 参考图库（`extracted/win7-reference/index.html`），支持 `--apply-byoa` 一键转换。
  - `src/tools/win_asset_converter.py`：纯 Python 零依赖跨平台 PE 资源解析器，支持无损提取多尺寸 PNG 图标、HiDPI 原版 `#6801/#6805/#6809` Start Orb、默认玻璃框头像、`ExplorerFrame.dll` 1x/1.25x 导航条精灵、`PhotoViewer.dll` 9 组四态工具栏精灵、托盘图标、Win7 壁纸/登录背景、**Segoe UI 字体**、**Aero7-Sounds 音效主题（29 个 `.wav` 含 `WAVE #5080` 开机和弦与登录自启项）** 及 `.cur/.ani` 大号 Aero XCursor。
  - `src/tools/byoa_local_override.py`：将 gitignored `local-assets/` 中的个人本地素材叠加到 `dist/`，并自动重建图标 `index.theme` 消除 SVG 遮蔽。
  - **严格净室边界**：`dist/`、`local-assets/`、`extracted/`、`*.zip`、`AGENTS.md`、`deploy.local.*` 全部由 `.gitignore` 严格隔离，开源仓库 `src/` 始终保持 100% 原创开源。

---

### 5. 六域 Agent Skill 开发体系与质量保障

项目在 `.agents/` 与 `tests/` 建立了完整的工程化协作与回归防线：

- **6 大域级 Skill (`.agents/skills/`)**：按技术栈隔离上下文，配合大纲检索工具（`py_outline.py` / `js_outline.py` / `css_section_map.py`）与版权/大文件安全钩子（`.agents/hooks/`）：
  1. `aero7-shell-extension` — GNOME Shell 47–49 扩展、Clutter/Cogl GLSL 着色器与 GSettings
  2. `aero7-theme-tokens` — `tokens/aero7-tokens.json`、GTK4/GTK3/Shell CSS 模板与 GDM 覆盖
  3. `aero7-gtk4-apps` — 9 大原生 PyGObject GTK4 应用与 `src/apps/common/` 底座
  4. `aero7-assets-byoa` — 开源程序化资产引擎、Win7 参考检索与 BYOA 转换叠加流水线
  5. `aero7-deploy-verify` — 本地快速预检 `preflight.py`（`<2s` 覆盖语法/模板/CSS 括号/5 语言对齐/APP_ID）与远程热同步/部署/日志/回滚脚本 `remote_ops.ps1`
  6. `potplayer-linux-dev` — 独立伴生播放器 `potplayer-linux/` 的开发与测试工作流
- **根目录深度自动化回归测试 (`tests/`)**：基于 Python 标准库 `unittest`（兼容 `pytest`、零外部依赖、可在 Windows 与 Linux 无头环境直接运行），与 `preflight.py` 互补：
  - `tests/test_preflight_gate.py`：直接门禁断言 `preflight.py --strict-i18n` 通过
  - `tests/test_shell_compat_and_symmetry.py`：GNOME 47–49 废弃 API 静态守卫（如 `Clutter.Point`、`add_actor`、`imports.`）、`i18n.js` 纯 GLib 隔离检查、`extension.js` 销毁对称性，以及 `install.sh` 与 `uninstall.sh` 的安装目录、`.desktop`、二进制封装器、字体/音效、MIME、GDM 与 GSettings 双向对称性校验
  - `tests/test_cleanroom_build.py`：在临时隔离目录执行纯开源构建（无 `local-assets/`、不触碰工作区 `dist/`），校验模板渲染、图标清单、二进制 XCursor、Unix LF 换行规范、无版权二进制混入 `src/` 及零第三方 pip 依赖红线
  - `tests/test_backends_unit.py`：纯 Python 后端单元测试（`win_asset_converter.py` 的 PNG/DIB/RT_BITMAP/BMP/XCursor/`.cur`/`.ani` 编解码与图像合成、`fs_backend.py` 文件分类与路径操作、`sys_backend.py` 内核 `/proc` 解析与指标格式化）

---

### 6. 独立伴生项目：`potplayer-linux/`

根目录下的 [**`potplayer-linux/`**](potplayer-linux/README.md) 是一款独立可部署的 Linux 媒体播放器（v1.0.0），**不依赖 Aero7 主题套件即可单独安装运行**：

- **双内核音视频架构**：`PySide6` / Qt6 + `libmpv` ctypes OpenGL FBO 零拷贝主引擎（原生兼容 Wayland EGL / X11 GLX），自动回退 `GStreamer 1.0` / `QtMultimedia`。
- **极简 0px 尖锐直角无边框深色 UI**：顶部全净沉浸画面、底部 20% 高度三区自动隐藏悬浮控件栏、进度条悬停缩略图预览与 `Alt+N` 4×4 连拍概览图。
- **PotPlayer 经典机制**：单/多实例 IPC、同目录剧集自然序自动载入、原生 `.dpl` / `.m3u8` / `.pls` 播放列表、断点续播与书签、5 语言实时切换、内置 7 套独立 `pytest` 自动化测试与专属安装/卸载脚本。

---

## 快速构建、安装与回滚

### 1. 纯开源构建与安装（开箱即用）

```bash
# 1. 编译主题模板、GSettings Schema、程序化 SVG 图标、壁纸与二进制 XCursor 到 dist/
python3 src/scripts/build.py

# 2. （可选）若有个人合法 BYOA 本地素材，先转换再叠加进 dist/（全部位于 gitignored 目录）
# python3 src/tools/import_win7_pack.py win7-assets-XXXX.zip --apply-byoa
# python3 src/tools/byoa_local_override.py

# 3. 在 AlmaLinux 10 上安装桌面套件（含扩展、主题、音效、9 大原生应用与默认 MIME 关联）
bash dist/install.sh

# 4. 安装并启用 GDM 登录界面玻璃叠加层（首次安装自动保留不可变 .aero7-backup）
sudo bash dist/install.sh --user <desktop-user> --with-gdm
```

### 2. 完整无损回滚

```bash
# 卸载并还原 AlmaLinux 10 默认主题、图标、指针、音效、MIME 关联、GSettings 与 GDM 登录界面
sudo bash dist/uninstall.sh --user <desktop-user> --restore-gdm
```

### 3. 本地预检与深度回归测试

```bash
# 快速静态预检（<2s，严格校验 5 语言对齐）
python3 .agents/skills/aero7-deploy-verify/scripts/preflight.py --strict-i18n

# 运行 Aero7 深度自动化回归测试套件（Python 标准库 unittest，同时兼容 pytest）
python3 -m unittest discover -s tests -v

# 运行独立伴生项目 potplayer-linux 测试套件
pytest potplayer-linux/tests -v
```

---

## 常用默认快捷键

| 快捷键 | 功能 |
| :--- | :--- |
| `Super` | 打开 / 关闭 Aero7 经典双栏开始菜单 |
| `Super + Tab` | 启动 **Flip 3D** 立体窗口切换器 |
| `Alt + Tab` | 经典 2D 窗口切换 |
| `Ctrl + Shift + Esc` | 打开 **Aero7 任务管理器**（Aero7 玻璃框 + Win10 风格） |
| `Super + E` | 打开 **Aero7 文件资源管理器**（计算机视图） |
| `Super + R` | 打开 **Aero7 运行对话框** |

---

## 仓库目录概览

```text
GnomeTheme/
├── tokens/                  # 全局 Design Tokens（aero7-tokens.json）
├── src/
│   ├── extension/           # GNOME Shell 47-49 扩展（Shader、任务栏、开始菜单、桌面图标、Flip 3D 等）
│   ├── themes/ & gdm/       # GTK4/Libadwaita、GTK3、GNOME Shell、GDM 样式模板
│   ├── apps/                # 共享底座 common/ + Control Panel、PhotoViewer、Calc、Notepad、Run、Snipping、Gadgets
│   ├── explorer/            # 1:1 Windows 7 原生 GTK4 文件资源管理器
│   ├── taskmgr/             # Aero7 玻璃框 + 1:1 Windows 10 风格原生 GTK4 任务管理器
│   ├── assets/              # 纯 Python 开源程序化图标、Start Orb、壁纸与 XCursor 引擎
│   ├── tools/               # BYOA 转换器、叠加器与 Win7 参考采集/图库导入工具链
│   └── scripts/             # build.py、install.sh、uninstall.sh
├── packaging/               # EL10 / Fedora RPM Spec、COPR SRPM 构建与纯开源离线发行脚本
├── tests/                   # 零依赖 77 项 unittest 深度回归与兼容/泄漏测试套件
├── docs/                    # 总开发纲要、ADR 决策记录与 v1.0 发行说明
├── .agents/                 # 6 大域级 Skill、大纲工具、预检/部署脚本与安全钩子
├── potplayer-linux/         # 独立伴生 Linux 媒体播放器（PySide6 + libmpv / GStreamer）
└── ROADMAP.md               # 基线盘点、技术债分析与 M1-M6 分阶段开发路线图
```
