# Aero7 Glass Suite 总开发纲要（Development Charter）

> **生效日期**：2026-12-12（最近修订：2026-12-17，正式批准 **[ADR-0005](adr/0005-win7-original-ui-asset-reuse-and-git-isolation.md)（L17–L18：放弃原 L3 强制程序化 UI 净室红线，全面复用本地 gitignored 原版 Windows 7 UI 原件，并升级三重 Git 零泄漏强隔离）**；同步保留 ADR-0001 L1/L2/L4/L5、ADR-0002 L7–L9、ADR-0003 L10–L12 与 ADR-0004 L13–L16）  
> **适用范围**：本仓库内所有开发者与多会话并行开发的 AI Agent。  
> **配套文档**：[ROADMAP.md](../ROADMAP.md)（总开发路线图）、[aero7-dwm/ROADMAP.md](../aero7-dwm/ROADMAP.md)（精简 2A 四阶段执行路线图）、[EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)（机制 × 现实双维度评判标准与 P0 一票否决门禁）、[README.md](../README.md)（项目概览与安装说明）、[ADR-0001](adr/0001-architecture-and-design-locks.md)、[ADR-0002](adr/0002-dpi-baseline-and-wave12-remediation.md)、[ADR-0003](adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)、[ADR-0004](adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md)、[ADR-0005](adr/0005-win7-original-ui-asset-reuse-and-git-isolation.md)。

---

## 一、项目定位与最终北极星（North Star）

**Aero7 Glass Suite** 是一个面向 **AlmaLinux 10.3（GNOME Shell 47–49 / Mutter 49 / Wayland / GTK 4.16 / Libadwaita 1.6 / GTK 3.24 / GDM 47 与自研 `aero7-dwm` Wayland 合成器）** 的 **Windows 7 Ultimate Aero Glass 完整桌面体验套件**（自 [ADR-0005](adr/0005-win7-original-ui-asset-reuse-and-git-isolation.md) 起采用「独立开源代码 + 本地 gitignored 原版 Win7 UI 原件全量复用」架构）。

- **不止是换皮主题**：目标是在保留现代 Linux / Wayland 原生稳定性、安全性与性能的前提下，在**合成器级真毛玻璃光学、经典桌面壳层交互、原生核心附件生态、系统登录/音效/个性化感官与高分屏自适应**五个维度上，按 Windows 7 真实架构机制实现高保真还原（其中**任务管理器固定采用 Aero7 四边毛玻璃外框 + 1:1 Windows 10 内部界面设计**，兼顾 Aero7 视觉统一与现代信息密度）。
- **Win7 原版 UI 原件优先 + 严格 Git 零提交隔离（ADR-0005 L17–L18）**：所有运行期 UI 视觉原件（`aero.msstyles` 9-Slice 图集与 `STREAM/971` DWM 主图集、`explorer.exe` 125% Start Orb、`authui.dll`、`ExplorerFrame.dll`、`shellstyle.dll`、`PhotoViewer.dll`、`SnippingTool.exe`、`calc.exe`、`sidebar.exe`/`.Gadget`、托盘全状态图标、字体、指针与 13 套音效）优先从用户本地 gitignored `extracted/win7-ultimate/` 编译至 `local-assets/` 并默认合入 `dist/`；**严禁任何原版原件进入 Git 仓库**，代码仓仅保留安全降级与轻量 `--no-byoa` 骨架模式供 CI 沙箱测试。
- **双桌面会话并行架构（ADR-0004）**：在长期维护 **GNOME 49 Aero7 主线**（`96.19%` Win7 功能覆盖率）零破坏运行的同时，正式并行推进独立自研 Rust/Smithay Windows 7 DWM Wayland 合成器 **`aero7-dwm/`**（精简 2A 路线），两者在 GDM Win7 LogonUI 并列共存，共享 ADR-0003 标尺、Win7 SP1 光学真值与 10 大原生 GTK4 应用（经授权的零侵入 `aero_dwm_v1` 桥接在 `aero7-dwm` 下激活真双 Pass 导航栏玻璃延展，在 GNOME 49 下静默无操作）。
- **独立伴生项目边界**：根目录下托管两大独立可部署子项目——媒体播放器 `potplayer-linux/`（PySide6 + libmpv/GStreamer，0px 尖锐直角无边框深色 UI）与全局鼠标手势套件 `wgestures-linux/`（C11 `evdev/uinput` 代理 + GNOME Shell 伴生扩展 + Python 3.12/Lua 5.4 + 浅色扁平 GTK4 设置界面）。两者均**不依赖 Aero7 主题套件运行**；与主套件共享仓库托管，但在运行时、依赖栈与设计语言上严格零反向耦合，仅在可选桌面集成（如 PotPlayer MIME 关联）与共存兼容性层面协同。

---

## 二、仓库目录边界与所有权分层

| 目录 / 文件 | 归属域 | 是否入 Git | 核心职责 |
| :--- | :--- | :---: | :--- |
| `tokens/aero7-tokens.json` | 共享设计规范 | 是 | 全局色彩、尺寸、圆角、毛玻璃与字体 Design Tokens（单一真相源） |
| `src/extension/` | Shell 扩展层 | 是 | GNOME Shell 47–49 合成器扩展（Shader、任务栏、开始菜单、桌面图标、Flip 3D、Peek、窗口玻璃、多语言、设置） |
| `src/logon/` | 系统级 LogonUI/GDM 层 | 是 | 零特权系统级 GDM 扩展 `aero7-logon@aero7-theme` 与共享 Win7 LogonUI 渲染引擎（`logonCore.js`） |
| `src/themes/` & `src/gdm/` | 系统主题层 | 是 | GTK4/Libadwaita、GTK3、GNOME Shell、GDM 登录叠加层样式模板 |
| `src/apps/common/` | 原生应用公共底座 | 是 | `Aero7AppWindow`、`Aero7DialogWindow`、`Aero7PropertySheetDialog`、`Win32MenuPopover`、`Win7NavBar`、`BaseI18n`、通用玻璃框 CSS 与（ADR-0004 L14 授权）可选零 pip `aero7_dwm_bridge.py` |
| `src/explorer/` | 原生文件管理器 | 是 | 1:1 Windows 7 文件资源管理器（独立运行，构建时复用 `apps/common`） |
| `src/taskmgr/` | 原生任务管理器 | 是 | **Aero7 四边毛玻璃外框 + 1:1 Windows 10 风格任务管理器**（永久产品规范，构建时复用 `apps/common`） |
| `src/apps/*` | 原生经典附件群（8 应用） | 是 | Control Panel、Photo Viewer、Calculator、Notepad、Run、Snipping Tool、Desktop Gadgets、Shutdown（共 10 大原生 GTK4 应用） |
| `src/assets/` | 开源程序化资产引擎 | 是 | 纯 Python 生成 256×256 Aero SVG 图标、Start Orb、2560×1440 壁纸、原创音效与二进制 XCursor |
| `src/tools/` | 本地 BYOA 与参考工具链 | 是 | `win_asset_converter.py`、`byoa_local_override.py`、`import_win7_pack.py`、`win7_collector/` |
| `src/scripts/` | 构建与部署流水线 | 是 | `build.py`、`install.sh`、`uninstall.sh` |
| `packaging/` & `tests/` | 发行打包与回归测试 | 是 | 纯开源离线发行包、EL10/Fedora RPM Spec 与标准库 `unittest` 回归套件 |
| `docs/` & `ROADMAP.md` | 顶层治理文档 | 是 | 开发纲要、总开发路线图、ADR 与协作规范 |
| `.agents/` | Agent 域级 Skill 与安全钩子 | 是 | **8 大域级 Skill**、大纲工具、`preflight.py`、`dwm_preflight.py`、`remote_ops.ps1`、`dwm_ops.ps1` 与版权/大文件守卫钩子 |
| `aero7-dwm/` | 自研 Win7 DWM 合成器（精简 2A） | 是 | Rust/Smithay 0.7+ 双后端 Wayland 合成器、Dual-Kawase FBO 光学引擎、方案 I 模块化壳层、`aero_dwm_v1` 协议、XWayland 与 `aero7-dwm/ROADMAP.md` |
| `potplayer-linux/` | 独立伴生播放器 | 是 | 独立 PySide6 播放器及 `tests/` 自动化测试套件 |
| `wgestures-linux/` | 独立伴生鼠标手势套件 | 是 | 独立 1:1 WGestures 1.8.5.0 复刻（C11 `inputd` + GNOME Shell + Python/Lua + GTK4 UI + RPM/测试） |
| `dist/`、`aero7-dwm/target/`、`extracted/`、`local-assets/`、`*.zip`、`AGENTS.md`、`deploy.local.*` | 本地构建/参考/凭据 | **否** | `.gitignore` 严格排除，严禁强行提交 |

---

## 三、不可违反的架构红线（Non-Negotiables）

任何会话在任何任务中均**不得**违反以下 6 条红线；如确需调整，必须先征得用户明确批准并同步修订本纲要。

### 1. 原版 UI 原件复用与 Git 零提交隔离红线（ADR-0005 L17–L18）
- **严禁原版素材与凭据入 Git**：**严禁**通过 `git add -f` 或任何手段将微软 Windows 原版二进制（`.dll` / `.exe` / `.msstyles` / `.cpl` / `.gadget` / `.themepack`）、提取出的 PNG/BMP/ICO/CUR/ANI/WAV/TTF/TTC/JPG 或 `AGENTS.md`（含测试机凭据）提交到 Git，由 `.gitignore` + `.agents/hooks/git_safety_guard.py` + `preflight.py`/CI `git ls-files` 三重强门禁保障。
- **原版 UI 原件优先 + 轻量安全降级**：全面通过 gitignored `local-assets/`（由 `msstyles_compiler.py` 与 `win_asset_converter.py` 编译）向 `aero7-dwm`、GNOME 扩展、`src/logon/`、GTK4/GTK3 主题与 10 大原生应用供给原版 Windows 7 UI 原件；不再要求在 `src/` 中手绘高保真程序化替代美术，但各组件在缺失本地原版资产（如 CI `--no-byoa` 沙箱）时须安全降级不崩溃。
- **代码独立实现**：项目全部代码须独立实现，严禁复制微软闭源源码。

### 2. 目标运行环境与零外部依赖契约
- **主目标平台**：AlmaLinux 10.3，GNOME Shell 49.5（兼容 47–49），Mutter 49.4，Wayland 原生会话，GTK 4.16 + Libadwaita 1.6，GTK 3.24，GDM 47。
- **GNOME 49 ESM & API 规范**：
  - 扩展必须遵循 GNOME 45+ 原生 ESM 导入规范。
  - **禁用** GNOME 49 已移除的旧 API（例如 `Clutter.Point` 必须统一使用 `Graphene.Point`）。
  - 扩展 `disable()` 必须彻底断开所有信号、清除所有 `GLib.Source` 定时器、销毁所有注入 Actor/Effect，并完整恢复被接管的 Shell 行为（Top Panel、Dash、Super 键、快捷键等），做到启停零泄漏。
- **Aero7 原生应用与构建脚本零第三方 pip 依赖**：`src/scripts/`、`src/assets/`、`src/tools/`、`src/explorer/`、`src/taskmgr/`、`src/apps/*` 仅允许使用 **Python 3 标准库 + 系统自带 PyGObject（GTK4 / Gio / Gdk / Pango / Cairo）**，不得要求用户 `pip install` 第三方库（`potplayer-linux/` 作为独立子项目除外）。

### 3. 视觉与交互宪法（Aero7 Aesthetic & Ergonomics）
- **真毛玻璃 + 实心内容区（激活/未激活光学分层）**：仅窗口边框（ADR-0003 Win7 125% 逻辑基准：`9px` 总外框，含 `7px` 玻璃边 + `1px` 外框 + `1px` 内框）、标题栏（`36px` 经典标题栏 / `53–54px` 标准 GTK 标题栏 / Explorer 与控制面板 `75px` 扩展玻璃顶栏，对应 `windowGlass.js` `80px` 模糊带）、任务栏（`50px`）、开始菜单及玻璃飞出面板使用透明/毛玻璃；应用主体工作区（列表、文档、输入框、表格）必须保持 **100% 实心高对比度不透明**，绝不让毛玻璃破坏文字可读性或造成全窗口 GPU 模糊填充浪费。激活窗口保留鲜明宝石红关闭按钮（`34/34/56×24px` 三联键）、清晰斜向玻璃反光与深广投影；**未激活窗口（`:backdrop`）关闭按钮必须彻底褪去红色变为中性透明玻璃（仅悬停复红）**，斜纹大幅减弱且玻璃退为清透浅银冰膜。
- **100% 整数物理缩放 + Win7 125% UI 基准 + 独立精选清晰字号契约（[ADR-0003](adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md) L10–L12，取代历史 Wave 12 Phase 1 的 ADR-0002 L6 方案 A）**：主主题锁定 Wayland **`100% (1.0×)` 整数物理缩放**（禁用 `scale-monitor-framebuffer` 分数缩放，消除合成器重采样模糊），全套 CSS / Token / Shell / LogonUI / 10 大原生应用几何尺寸以 **Windows 7 125% Aero Glass UI** 作为 `100%` 逻辑像素基准（`taskbar-height=50`、`ui-scale-factor=1.25`、`9px` 总外框 / `7px` 玻璃边、`36px` 经典 / `75px` 扩展标题栏、`34/34/56×24px` 三联键）；文字显示完全解耦并严守纯净 **`9pt` 防双重缩放 CSS 铁律**（绝不预乘 `1.25×`），通过 `org.gnome.desktop.interface text-scaling-factor` 仅提供 **5 档精确整数 DPI 与精确整数像素字高的精选档位**（`100%/12px`、`117%/14px`、**`125%/15px` [2K 推荐]**、`133%/16px`、`150%/18px`），禁用无级滑块与自由字号，搭配 BYOA `Segoe UI + Microsoft YaHei + Consolas`、`65-aero7-win7-fonts.conf` 分级 Hinting 与 `FREETYPE_PROPERTIES="truetype:interpreter-version=40"`。
- **本地 Win7 参考校准与「四步 1:1 复刻铁律」**：当调整或深度复刻图标、控件切片、配色、布局比例、对话框结构或原生应用（如 M12–M14 文件资源管理器、控制面板及附件工具 1:1 复刻）时，**严禁凭印象修改样式**，必须遵循四步法：(1) 先从本地 Windows 7 旗舰版 SP1 虚拟机（`2560×1440 @ 125%`）实抓全状态无损原图，并通过 `.agents/skills/aero7-assets-byoa/scripts/query_win7_catalog.py` 检索 `extracted/win7-reference/catalog.json`（6,791 项参考，严禁盲读整个 93k 行 JSON）及对应原生二进制测绘精确尺寸与切片；(2) 共用控件原语优先沉淀至 `src/apps/common/` 与 `tokens/aero7-tokens.json`；(3) 分工具逐项深耕并严守既有设计锁；(4) 改造后通过 `remote_ops.ps1 -Action visual-loop` 在 AlmaLinux 10.3 实抓原图做关键区域 **1:1 局部放大对照验收**。
- **响应式与多分辨率**：新增布局、控件尺寸与字号必须兼顾 **1080p（100% 整数缩放，按需切 `ui-scale-factor=1.00` + `100%/12px` 紧凑预设）、2K 1440p（100% 整数物理缩放 + Win7 125% UI 基准 + `125%/15px` 默认推荐）与 4K HiDPI（200% 整数缩放）**，避免写死只适合单一屏幕像素的魔数；所有尺寸与核心颜色逐步收口到 `tokens/aero7-tokens.json` 或 GSettings。
- **统一视觉底座**：所有新建或重构的 Aero7 原生 GTK4 应用必须继承 `src/apps/common/aero7_window.py`（`Aero7AppWindow` / `Aero7DialogWindow`）并复用 `aero7_chrome.css`（及按需复用 `aero7_nav_bar.py`），禁止各应用另起炉灶重写玻璃窗口框与标题栏胶囊按钮。

### 4. 五语言国际化统一规范（5-Language i18n）
- 所有面向用户的 Shell 扩展界面与 Aero7 原生应用必须同步支持 **5 种语言**：`en`、`zh-CN`、`zh-TW`、`ja`、`ko`，并通过 `org.gnome.shell.extensions.aero7-glass` 的 `theme-language`（及设置面板的 `plugin-language`）实时响应切换，不要求重启桌面。
- 禁止仅写死中文或仅写死英文的用户可见文案；新增 key 时必须一次补齐全部 5 种语言。

### 5. 系统安全与无损双向回滚铁律
- `install.sh` 写入的任何系统/用户配置、桌面项、MIME 关联、字体、音效、扩展启用项，都必须在 `uninstall.sh` 中存在**完全对称的清理与还原逻辑**。
- 修改 GDM `gnome-shell-theme.gresource` 前必须确保不可变原版备份 `.aero7-backup` 存在，绝不覆盖首次备份。
- 对桌面用户 `d` 执行实时 `gsettings` / `gio` / `gnome-extensions` 时，一律采用 `runuser -u <user> -- env XDG_RUNTIME_DIR=... DBUS_SESSION_BUS_ADDRESS=...` 方式，禁止用 `su -` 触发登录脚本污染环境。
- 构建产物 `dist/` 内所有脚本、CSS、JSON、XML、Python 文件必须统一规范为 **Unix LF（`\n`）换行**（因为开发机为 Windows，目标机为 AlmaLinux）。

### 6. 范围熔断与非目标（Anti-Goals / Out-of-Scope）
为防止多会话开发偏离方向，以下方向明确属于**非目标**，不得擅自引入：
- 不把项目改造成 X11-only 桌面，也不放弃既有 GNOME 49 / Wayland 原生套件维护；自研 `aero7-dwm`（精简 2A）严格遵循 [ADR-0004](adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md) 与 GNOME 49 在 GDM 双会话共存、零破坏并进。
- 不在 Aero7 套件内混入 Windows 11 圆角/Mica/Fluent 或现代扁平化极简风格；全套 Aero7 桌面壳层与附件遵循 Windows 7 Ultimate Aero Glass 拟物玻璃规范，**唯一明确例外的永久产品规范是：任务管理器（`src/taskmgr/`）采用「Aero7 四边毛玻璃外框 + 1:1 Windows 10 内部界面设计」**（进程三层折叠树与 4 级琥珀热力图、性能 Cairo 折线边栏与 CPU/内存组成/磁盘/网络/GPU 4 引擎实时网格、启动项、用户、详细信息、服务），**禁止后续会话擅自将任务管理器改回 Win7 六标签或黑底绿线示波器样式**。
- 不强行复刻重度现代生产力套件（如浏览器、完整 Office、复杂视频剪辑软件）；核心附件生态聚焦 Windows 7 原生自带高频工具。
- 不让 `potplayer-linux/` 或 `wgestures-linux/` 反向依赖 `aero7-glass` 扩展或 GTK4 主题；两者分别保持独立无边框深色播放器与独立浅色扁平鼠标手势套件身份。

---

## 四、多会话并行防偏移协议（Multi-Session Alignment Protocol）

当多个开发会话同时推进不同模块时，所有会话必须遵守以下协作协议：

### 1. 会话启动必读（Read-Before-Code Checklist）
每个新会话在修改任何代码前，必须先确认 4 件事：
1. 读取 [ROADMAP.md](../ROADMAP.md)，明确当前所处里程碑及自己负责的 **Workstream Track（并行轨道）**。
2. 对照本文档第 2、3 节，确认目标目录归属、不触发红线与非目标。
3. 检查自己将要修改的文件是否属于下方**高冲突共享枢纽文件**；若是，必须采用最小增量修改，不顺手格式化或重构无关段落。
4. 涉及构建/部署/Win7 参考素材时，遵循本地 `AGENTS.md` 中的标准命令与目标机约定。

### 2. 并行开发隔离矩阵与高冲突枢纽管控

| 类型 | 涉及路径 | 并行规则 |
| :--- | :--- | :--- |
| **高冲突共享枢纽文件**（需谨慎最小改动） | `tokens/aero7-tokens.json`<br>`src/extension/schemas/org.gnome.shell.extensions.aero7-glass.gschema.xml`<br>`src/extension/extension.js`<br>`src/extension/stylesheet.css`<br>`src/extension/modules/i18n.js`<br>`src/apps/common/aero7_window.py`<br>`src/apps/common/aero7_dwm_bridge.py`<br>`src/apps/common/aero7_chrome.css`<br>`src/scripts/build.py` / `install.sh` / `uninstall.sh`<br>`aero7-dwm/Cargo.toml` / `aero7-dwm/protocols/aero_dwm_v1.xml` | 仅做**向后兼容的增量追加**；不得随意重命名已有 GSettings key、CSS 类名、公共 Python 函数签名、token key 或 `aero_dwm_v1` v1 接口；修改后必须验证全局构建不受影响。 |
| **可独立并行模块**（低冲突） | `src/extension/modules/<单一模块>.js`<br>`src/apps/<单一应用>/`<br>`src/explorer/`<br>`src/taskmgr/`<br>`src/assets/`<br>`src/tools/`<br>`aero7-dwm/`（非枢纽模块）<br>`potplayer-linux/`<br>`wgestures-linux/` | 不同会话可按 [ROADMAP.md](../ROADMAP.md) 与 [aero7-dwm/ROADMAP.md](../aero7-dwm/ROADMAP.md) 中的并行轨道分配后并行开发，严禁跨轨道顺手大改其他模块。 |

### 3. 单次任务完成定义（Definition of Done, DoD）
任何实质性代码变更交付前，必须满足对应层级的验收要求：
1. **预检与语法静态完整**：运行 `python .agents/skills/aero7-deploy-verify/scripts/preflight.py`（建议加 `--strict-i18n`）零报错通过，覆盖 Python/JS 语法、Token 与模板、CSS 括号、`windowGlass` APP_ID 及 5 语言对齐。
2. **全量构建通过**：运行 `python src/scripts/build.py`（及按需 `python src/tools/byoa_local_override.py`）生成 `dist/` 无报错，全部文本产物为 LF。
3. **跨模式与对称检查**：确认本地原版资产模式（默认 `build.py` 合入 `local-assets/`）与 CI 轻量骨架模式（`build.py --no-byoa`）均构建零报错且运行时不崩溃；确认 `git ls-files` 零原版素材泄漏，且 `install.sh` 与 `uninstall.sh` 保持 100% 对称。
4. **局域网物理机实测验证、双维度评判与性能指标留痕（涉及 Shell / 主题 / 应用 UI、性能优化或安装流时）**：
   - 通过 `aero7-deploy-verify` Skill 的 `remote_ops.ps1`（高频微调优先 `-Action sync`，集成验收走全量部署，视觉对比经物理机 `kmsgrab` 无损抓图与 Win7 参考虚拟机对照，五场景像素门禁执行 `-Action optical-audit`）直接在 **AlmaLinux 10.3 / GNOME 49 局域网裸金属物理机**（连接配置仅保存于 gitignored `deploy.local.json`，严禁写入 Git 仓库；原 AlmaLinux 测试虚拟机已弃用）完成功能、日志（`journalctl` 无新增扩展报错）与视觉回归验收；
   - 严格遵循 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md) 对 **`GNOME 49` 与 `aero7-dwm` 双会话独立记账**，输出机制分 `M`、现实分 `R`、木桶有效分 `Effective = min(M, R)` 与 P0 否决项 `Veto`（`Veto > 0` 或落入高 `M` 低 `R` 陷阱象限禁止放行），并将脱敏指标与双维度记分卡记录至 [docs/PERFORMANCE_LOG.md](PERFORMANCE_LOG.md)；
   - 严格保证零干扰物理机既有在线生产业务（任何涉及内核或重启的系统级操作须先征得用户确认）；`potplayer-linux` 变更必须通过 `potplayer_check.ps1 -Action test`。
5. **路线图同步**：完成一项里程碑任务后，**必须在同一会话结尾更新 [ROADMAP.md](../ROADMAP.md) 中对应条目的状态**，保证下一个会话看到的永远是最新真相。

### 4. 架构决策记录（ADR）约定
当出现影响多个模块的重大技术抉择（例如：托盘 IPC 方案、多屏策略、字体/音效打包机制、非 GTK 窗口玻璃兼容方案、Token 编译改造），应在 `docs/adr/` 下新增简短记录（如 `docs/adr/0001-tray-flyouts-architecture.md`），写明：**背景 → 决策 → 备选与取舍 → 影响范围**，避免后续会话反复推翻既定架构。
