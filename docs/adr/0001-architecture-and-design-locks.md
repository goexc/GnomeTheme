# ADR-0001：Aero7 Glass Suite 核心架构决策与永久设计锁定

- **状态**：已批准并永久锁定（Accepted & Locked）
- **决策日期**：2026-12-13
- **适用范围**：`src/extension/`、`src/themes/`、`src/gdm/`、`tokens/`、`src/apps/`、`src/explorer/`、`src/taskmgr/`、`src/assets/`、`src/tools/`、`src/scripts/`、`packaging/`、`potplayer-linux/`
- **关联治理文档**：[docs/DEVELOPMENT_CHARTER.md](../DEVELOPMENT_CHARTER.md)、[ROADMAP.md](../../ROADMAP.md)、[docs/RELEASE_NOTES_v1.0.md](../RELEASE_NOTES_v1.0.md)

---

## 决策总览

| 编号 | 决策主题 | 锁定结论 | 自动化守卫 |
| :--- | :--- | :--- | :--- |
| **L1** | 合成器光学与可读性边界 | 单通道 `Shell.BlurEffect` + Cogl/GLSL 真毛玻璃，主体工作区 **100% 实心不透明** | `preflight.py`、`tokens/aero7-tokens.json`、`window.desktop-window` 守卫 |
| **L2** | 视觉体系与任务管理器例外 | 全局严格遵循 **Windows 7 Ultimate Aero Glass**；**任务管理器永久锁定为「Aero7 毛玻璃外框 + 1:1 Windows 10 内部界面」** | `DEVELOPMENT_CHARTER.md` §3.6、`ROADMAP.md` |
| **L3** | ~~资产版权与分发边界~~（**已由 [ADR-0005](0005-win7-original-ui-asset-reuse-and-git-isolation.md) L17–L18 修订**） | 转向 **Win7 原版 UI 原件优先（本地 gitignored BYOA 全量复用）+ 三重 Git 零泄漏强隔离**；公开仓库与发行包严禁提交微软原版资产或凭据，仅保留轻量 `--no-byoa` 骨架供 CI 运行 | `.gitignore`、`.agents/hooks/`、`preflight.py`、`test_cleanroom_build.py`、CI |
| **L4** | 运行时依赖与多语言同步 | Aero7 全栈 **零第三方 pip 依赖**（Python stdlib + 系统 PyGObject），通过 GSettings 桥接 **5 语言实时热切换** | `test_cleanroom_build.py` AST 守卫、`test_shell_compat_and_symmetry.py`、`preflight.py --strict-i18n` |
| **L5** | 伴生媒体播放器边界 | `potplayer-linux/` 保持 **独立可部署、零主题耦合、0px 尖锐直角**，仅通过可选 MIME 标志低耦合联动 | `test_shell_compat_and_symmetry.py`（PotPlayer 对称性守卫） |

---

## L1：单通道真毛玻璃光学 + 100% 实心内容区

### 背景（Context）
在 GNOME 47–49（Mutter / Wayland / Clutter-17 / Cogl-17）下还原 Windows 7 Aero Glass 存在两大核心矛盾：
1. 仅用 GTK CSS 半透明背景无法获得真正的实时背景高斯模糊、玻璃折射分割线与屏幕空间视差斜纹；
2. 若对整个应用窗口开启合成器级全区域模糊，不仅会带来严重的 GPU 像素填充率浪费（尤其在 2K/4K 屏），还会导致列表、代码、表格与正文对比度下降、难以长时间办公阅读。

### 决策（Decision）
- **合成器单通道真毛玻璃**：在 GNOME Shell 扩展层（`src/extension/modules/glassShader.js`）组合 `Shell.BlurEffect(BACKGROUND)` 与自定义 Cogl/GLSL 片段着色器，在单通道内完成玻璃着色、上半高光折射分割、斜向玻璃反光带、1px 暗外框 + 1px 亮内高光及 SDF 圆角裁切；着色器严格保留 `Cogl.ShaderType ?? Clutter.ShaderType` 跨 GNOME 47–49 兼容守卫。
- **窗口玻璃精准裁剪**：`src/extension/modules/windowGlass.js` 仅对窗口标题栏（普通窗口 48px、Explorer / Control Panel 扩展 82px）叠加实时模糊与屏幕空间视差斜纹，并配合非最大化 6px 四边玻璃框；在 Overview、全屏与最小化状态下自动清理挂起。
- **100% 实心高对比度内容区**：GTK4/Libadwaita 主题（`src/themes/gtk-4.0/gtk.css.tmpl`）、GTK3 主题（`src/themes/gtk-3.0/gtk.css.tmpl`）及 9 大原生应用底座（`src/apps/common/aero7_chrome.css`）规定，所有应用主体工作区（文件画布、文本编辑区、进程表、属性页、表单输入框）必须保持 100% 实心不透明。
- **单一视觉真相源**：核心色彩、透明度、模糊半径、圆角与字体栈统一收敛于 `tokens/aero7-tokens.json`，驱动全部 5 份主题模板编译生成。

### 备选方案与取舍（Alternatives & Trade-offs）
- **备选 A：纯 CSS 半透明伪玻璃**：放弃——无真实背景模糊，移动窗口时缺少 Aero Glass 光学质感。
- **备选 B：全窗口毛玻璃（含工作区半透明）**：放弃——2K/4K GPU 帧时间飙升，且文字与列表在复杂壁纸上严重失读。
- **备选 C：重写独立 X11/Wayland 合成器**：放弃——违背 AlmaLinux 10 原生 GNOME 49 / Wayland 稳定性与安全目标。

### 影响范围（Consequences）
- 所有新建或重构的 Aero7 原生 GTK4 应用必须继承 `Aero7AppWindow` / `Aero7DialogWindow` 并复用 `aero7_chrome.css`。
- 所有主题模板中 `window.desktop-window` 全屏透明保护规则不可移除，避免破坏透明小工具或桌面层。

---

## L2：Windows 7 Ultimate 壳层美学 + 任务管理器 1:1 Windows 10 内部界面永久锁定

### 背景（Context）
Aero7 Glass Suite 的核心定位是日用级 Windows 7 Ultimate Aero Glass 桌面体验。早期演进中曾出现不同会话在「Win7 六标签黑底绿线任务管理器」与「Win10 高信息密度任务管理器」之间反复摇摆的风险，导致重复返工。

### 决策（Decision）
- **全局壳层与经典附件**：桌面任务栏、开始菜单、桌面图标、Flip 3D、Aero Peek/Shake/Snap、GDM 登录叠加层、文件资源管理器、控制面板、照片查看器、计算器、记事本、运行、截图工具与桌面小工具全部严格遵循 **Windows 7 Ultimate Aero Glass 拟物玻璃规范**，禁止混入 Windows 11 圆角/Mica/Fluent 或现代扁平极简样式。
- **唯一永久产品例外 — 任务管理器（`src/taskmgr/`）**：永久锁定为 **「Aero7 四边 6px 毛玻璃外框 + 1:1 Windows 10 六标签内部界面」**：
  - 进程页（三层折叠树 + 4 级琥珀热力图 + 双行全局热力表头）；
  - 性能页（左侧实时 Cairo 折线边栏 + CPU / 内存组成 / 磁盘 / 网络 / GPU 4 引擎实时滚动网格 + 双击摘要视图）；
  - 启动项页（XDG 自启管理）、用户页（真实 `loginctl` 会话分组与资源热力汇总）、详细信息页（PID/线程/CPU 相关性弹窗/Nice 优先级）、服务页（`systemd` + `pkexec`）。
- 禁止后续任何会话或贡献者擅自将任务管理器回退为 Win7 黑底绿线示波器样式。

### 备选方案与取舍（Alternatives & Trade-offs）
- **备选 A：严格 1:1 复刻 Win7 任务管理器**：放弃——缺少热力图、进程树分组、内存组成条、磁盘/网络/GPU 多引擎实时图与会话汇总，日用排障效率明显不足。
- **备选 B：直接使用 GNOME System Monitor**：放弃——与 Aero7 毛玻璃窗口体系及经典快捷键习惯割裂。

### 影响范围（Consequences）
- `src/taskmgr/` 外框继续复用 `src/apps/common/aero7_window.py` 与 `aero7_chrome.css`，实现与桌面壳层的零缝视觉融合；内部 UI 按 Windows 10 任务管理器规范独立维护。

---

## L3：资产隔离与原版 UI 原件复用边界（2026-12-17 由 [ADR-0005](0005-win7-original-ui-asset-reuse-and-git-isolation.md) L17–L18 修订）

> **修订说明（2026-12-17）**：经用户正式批准，自 [ADR-0005](0005-win7-original-ui-asset-reuse-and-git-isolation.md) 起放弃本节“必须为所有 UI 元件在 `src/` 内维护高保真程序化替代美术”的历史要求，全面转向 **Win7 原版 UI 原件优先（本地 gitignored `extracted/` → `local-assets/` → `dist/` BYOA 流水线）**；同时将**“严禁任何原版微软二进制、UI 精灵、字体、指针、壁纸、音效或主机凭据进入 Git 仓库或公开发行包”**升级为 `.gitignore` + `.agents/hooks/git_safety_guard.py` + `preflight.py` / CI `git ls-files` 三重硬门禁，并保留轻量 `--no-byoa` 骨架构建以保障 CI 与单元测试零资产可跑通。以下历史背景仅供追溯：

### 背景（Context）
Windows 7 原版二进制文件（`.dll` / `.exe` / `.msstyles`）、图标、指针（`.cur` / `.ani`）、位图精灵、Segoe UI 字体及系统音效（`.wav`）均受微软版权保护，绝不可提交到开源 Git 仓库或随公开 Tarball / RPM 分发；另一方面，部分已合法拥有 Windows 7 系统的用户希望在本地机器上获得像素级原生资产校准。

### 决策（Decision）
确立严格隔离的双轨架构：
1. **主轨 — 100% 开源净室（Open-Source Clean-Room）**：
   - `src/assets/` 内置纯 Python 零依赖程序化资产引擎，自动生成 256×256 Aero SVG 图标集、三态水晶 Start Orb、2560×1440 极光壁纸、**15/15 组二进制 XCursor 指针**（含 12 帧青蓝加载环）、**29 个原创水晶立体声 WAV 系统音效（`Aero7-Sounds`）** 以及 **8 张 128×128 几何/极光玻璃头像**。
   - 公开离线发行包（`packaging/build_release.py`）与 EL10 RPM（`packaging/aero7-glass-suite.spec`）**强制调用 `build.py --no-local-cursors`**，并在打包前执行二次净室审计，拦截任何版权扩展名、魔数头、BYOA 字体/精灵图、凭据文件及 CRLF 换行。
2. **副轨 — 合法本地 BYOA（Bring-Your-Own-Assets）**：
   - 源码仓库仅提供纯 Python 解析/转换脚本（`src/tools/win_asset_converter.py`、`byoa_local_override.py`、`import_win7_pack.py`、`win7_collector/`）；所有用户本地采集与转换产物被强制隔离在 `.gitignore` 排除目录（`extracted/`、`local-assets/`、`dist/`、`*.zip`）。
   - 任何支持 BYOA 增强的组件（Start Orb、ExplorerFrame 导航球、PhotoViewer 四态工具栏精灵、托盘图标、头像库、音效与字体）**必须**先具备完整的开源回退实现，确保脱离 BYOA 依然 100% 可用美观。

### 备选方案与取舍（Alternatives & Trade-offs）
- **备选 A：直接附带提取素材**：否决——严重版权侵权风险，无法公开发行或进入 RPM 仓库。
- **备选 B：完全不支持 BYOA**：放弃——丧失合法本地像素级校准能力与参考基准。

### 影响范围（Consequences）
- CI、本地测试与发行流水线通过 `tests/test_cleanroom_build.py` 与 `tests/test_release_and_compat.py` 强制执行净室红线，任何误将版权文件或凭据放入 `src/` 或发行归档的提交都会直接失败。

---

## L4：全栈零第三方 pip 依赖 + 五语言 GSettings 实时热桥接

### 背景（Context）
面向 AlmaLinux 10（EL10 企业级 Linux）桌面套件，若要求用户手动创建虚拟环境或执行 `pip install` 拉取 PyPI 第三方包，将极大破坏离线部署、RPM 依赖管理与系统安全更新；同时，桌面壳层（GJS）与 9 大原生应用（Python/GTK4）需要跨进程即时同步界面语言，避免切换语言后必须注销重启桌面。

### 决策（Decision）
- **零第三方 pip 依赖契约**：`src/scripts/`、`src/assets/`、`src/tools/`、`src/explorer/`、`src/taskmgr/`、`src/apps/*` 与 `packaging/build_release.py` 仅允许使用 **Python 3 标准库 + EL10 系统仓库原生提供的 PyGObject（`GTK4` / `Gio` / `Gdk` / `Pango` / `Cairo`）**（`win_asset_converter.py` 等工具脚本仅允许对可选 `PIL` 做 `try/except` 加速回退）。
- **五语言统一 GSettings 桥接**：
  - 统一支持 `en`、`zh-CN`、`zh-TW`、`ja`、`ko` 五种语言；
  - 扩展层 `src/extension/modules/i18n.js` 严格限定为**仅导入 `gi://GLib`**，确保同一份模块可在 GNOME Shell 合成器进程与独立 GTK4 首选项进程（`prefs.js`）无冲突复用；
  - `org.gnome.shell.extensions.aero7-glass` Schema 同时提供 `theme-language`（桌面主题与 9 大原生应用实时监听）与 `plugin-language`（首选项管理界面独立语言）；9 大原生应用通过 `src/apps/common/aero7_window.py` 中的 `BaseI18n` 监听 `changed::theme-language` 实现零重启热更新。

### 备选方案与取舍（Alternatives & Trade-offs）
- **备选 A：引入 PyPI 第三方库（如 Pillow / psutil / PyQt）构建 Aero7 附件**：放弃——与 EL10 RPM 系统包生态冲突，大幅增加依赖体积和升级风险。
- **备选 B：传统 `gettext` `.po/.mo` 编译流**：放弃——难以实现 `theme-language` 与 `plugin-language` 分离及运行中全栈 10 进程同步热刷新。

### 影响范围（Consequences）
- `tests/test_cleanroom_build.py` 通过 AST 静态审计阻断 `src/` 下任何未经批准的第三方 Python 导入；
- `tests/test_release_and_compat.py` 阻断 `packaging/build_release.py` 引入任何非标准库依赖；
- `preflight.py --strict-i18n` 与 `tests/test_preflight_gate.py` 强制校验全部 5 语言 key 100% 对齐。

---

## L5：`potplayer-linux/` 独立零耦合伴生边界

### 背景（Context）
仓库同时托管了原生 Linux 媒体播放器 `potplayer-linux/`（PySide6/Qt6 + `libmpv` ctypes OpenGL FBO 零拷贝主引擎 + GStreamer/QtMultimedia 回退）。其设计美学（**0px 尖锐直角 + 顶部全净无边框深色 UI**）与依赖栈（Qt6 / libmpv）均与 Aero7 Glass 的 GTK4 拟物毛玻璃体系截然不同。

### 决策（Decision）
- **运行时与构建完全解耦**：`potplayer-linux/` 不依赖 `aero7-glass@aero7-theme` 扩展、GTK4 主题或 `tokens/aero7-tokens.json`，可独立构建、测试（7 套 `pytest`）并部署到任何 Linux 桌面环境（GNOME / KDE / XFCE / Hyprland）。
- **受控单向可选联动**：Aero7 仅在 `src/scripts/install.sh` / `uninstall.sh` 中提供默认关闭的显式命令行开关 `--with-potplayer-mime` 与 `--restore-potplayer-mime`；仅当检测到用户已自行安装 `org.potplayer.Linux.desktop` 时才绑定常见视频 MIME（`mp4`/`mkv`/`webm`/`avi`），且卸载 Aero7 时**绝不删除或修改** `potplayer-linux` 本体文件与配置。

### 备选方案与取舍（Alternatives & Trade-offs）
- **备选 A：将 PotPlayer 强行改写为 GTK4 并套用 Aero7 毛玻璃边框**：放弃——GTK4 下 `libmpv` OpenGL FBO 零拷贝视频管线与 0px 沉浸式无边框播放器体验均受限，且违背 PotPlayer 经典极简设计语言。
- **备选 B：将 `potplayer-linux` 强绑进 Aero7 RPM 必选依赖**：放弃——会迫使不需要视频播放器的桌面用户引入整套 Qt6 + PySide6 + mpv 依赖栈。

### 影响范围（Consequences）
- `packaging/build_release.py` 与 `packaging/aero7-glass-suite.spec` 仅打包 Aero7 Glass Suite 主套件，不混入 `potplayer-linux`；
- `tests/test_shell_compat_and_symmetry.py` 永久守护 `--with-potplayer-mime` / `--restore-potplayer-mime` 的可选性、对称性以及「Aero7 卸载脚本绝不删除任何 `potplayer` 路径」红线。
