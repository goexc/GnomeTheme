# Aero7 Glass Suite v1.8.0 发行说明（Release Notes）

- **版本号**：`v1.8.0`（含 **Wave 12 质量加固、ADR-0002 方案 A 96-DPI 统一与架构模块化升级**）
- **发布日期**：2026-12-14
- **目标平台**：AlmaLinux 10（EL10：AlmaLinux 10 / Rocky Linux 10 / CentOS Stream 10）与 Fedora 41–43（GNOME Shell `47` / `48` / `49` / Mutter Wayland / GTK 4.16 / Libadwaita 1.6 / GTK 3.24 / GDM）
- **开源许可**：`GPL-3.0-or-later`（**100% 开源净室 Clean-Room 发行**，零版权二进制、字体、图标或音频素材）
- **发行产物**：
  - 字节级可复现离线净室归档：`aero7-glass-suite-1.8.0-almalinux10.tar.gz` + `SHA256SUMS`（支持 `SOURCE_DATE_EPOCH`）
  - 跨发行版 EL10 / Fedora `noarch` RPM Spec 与 COPR SRPM 构建器：`packaging/aero7-glass-suite.spec`、`packaging/build_rpm.sh`
- **架构决策记录**：[ADR-0001（核心架构与设计锁）](adr/0001-architecture-and-design-locks.md) ｜ [ADR-0002（DPI 方案 A 96-DPI 单一基准与 Wave 12 整改）](adr/0002-dpi-baseline-and-wave12-remediation.md)

---

## 一、v1.8.0 & Wave 12 核心升级亮点

### 1. ADR-0002 方案 A：全栈 100% Win7 96-DPI 逻辑像素统一与主线程异步化
- **彻底消除高分屏双重放大**：全套 521 项 Design Tokens、GTK4/GTK3/GNOME Shell/GDM 主题、Shell 扩展（`taskbar-height=40`、`ui-scale-factor=1.00`）、LogonUI 与全部 10 款原生 GTK4 应用统一回归 **100% Windows 7（96 DPI）逻辑像素基准**，由 Wayland/Mutter 合成器按每块显示器独立缩放（1080p@1× / 2K@1.25× / 4K@2×），彻底根治 2K@1.25× 下的 `1.5625×` 双重放大与 1080p/1366×768 裁切溢出。
- **全栈主线程去阻塞与安全止血**：
  - Shell 扩展接入原生事件驱动 `gi://Gvc`（音量）、`gi://UPowerGlib` / `PowerProfiles` D-Bus（电源）、NetworkManager D-Bus Wi-Fi 连接（根除 `/proc/cmdline` 明文密码）、异步 `Gio.File` 桌面图标及 120ms 防抖异步开始菜单索引；
  - 任务管理器抽离后台 `ThreadPoolExecutor` 采样线程，控制面板落地惰性建页消除冷启动风暴，资源管理器实现原子分块复制、链式 Tar Slip 防护、异步计数与双向 `Gdk.Clipboard` URI 剪贴板；
  - 照片查看器（256 MiB RGBA LRU 预算）、截图工具（Portal 30s 超时防护与离屏墨水缓存）、记事本（原子写入与编码降级保护）与小工具（1Hz 静态表盘缓存）全面加固。

### 2. 全仓模块化拆解与单一视觉真相源（Single-Source Tokens）
- **单源 Token 编译管道**：`tokens/aero7-tokens.json` 单源驱动 `GTK 4.16 / Libadwaita 1.6`、`GTK 3.24`、`GNOME Shell 47–49`、`GDM` 与原生应用共享样式；新增 `compile_gtk_tokens_css()` 输出 403 条 GTK4 `@define-color` 至 `apps/common/aero7_tokens.css`，抽取 `_logon-shared.css.tmpl`（`{{INCLUDE:...}}`）消除 Shell/GDM 模板 67.7% 重复代码，消除 `apps/common` 3× 冗余拷贝。
- **核心巨石全面模块化**：
  - **LogonUI / GDM 共享引擎（`src/logon/`）**：拆解为 6 个零循环 ESM 模块（`logonConstants` / `logonSprites` / `logonChrome` / `logonUserWall` / `logonAuthPrompt` / `logonCore`），统一服务 `unlock-dialog` 与零特权系统级 GDM 扩展 `aero7-logon@aero7-theme`（带异常自动熔断与 GResource CSS 双保险）；
  - **Shell 扩展公共层（`src/extension/modules/shared/`）**：抽离 `processUtils` / `glassFlyoutBase` / `traySniWatcher` / `trayPowerIme` / `taskbarClockFlyout` / `taskbarJumpList`，正式接线 `pinned-sni-ids` 置顶 SNI 托盘图标；
  - **控制面板与资源管理器**：控制面板拆解为 20 个清晰模块并清零 27.3 KB Python 内联 CSS；资源管理器抽离菜单/预览/视图子模块，并全部统一继承 `Aero7AppWindow` 与共享 `apps/common/` 底座。

### 3. 10 款原生 GTK4 桌面应用生态（零 pip 依赖 · 五语言实时热切换）
全部基于 **Python 3.12+ 标准库 + 系统 PyGObject / GTK 4.16 / Cairo**，复用 `Aero7AppWindow`、`Aero7DialogWindow`、`Aero7PropertySheetDialog`、`Win32MenuPopover`、`Win7NavBar` 与零 PNG 往返 `aero7_pixbuf.py`，全面支持 `en` / `zh-CN` / `zh-TW` / `ja` / `ko` 五语言热切换：

| 应用 | Desktop ID / 命令 | v1.8.0 核心特性与 parity 锁定 |
| :--- | :--- | :--- |
| **Aero7 文件资源管理器** | `org.aero7.Explorer`<br>`aero7-explorer` | 1:1 Win7 资源管理器：融合水滴导航球、面包屑同级弹窗、动态上下文冰蓝命令栏与 8 档垂直视图滑块、22px Alt 经典菜单栏、悬停浮现 `▷/◢` 导航树、计算机蓝色分组与磁盘条、66px 贴底详情窗格、原生 GTK4 拖放、3 标签属性页与 2 标签文件夹选项、原子异步毛玻璃传输进度与 ZIP/TAR 助手。 |
| **Aero7 任务管理器** | `org.aero7.TaskManager`<br>`aero7-taskmgr` | **永久设计锁定：Aero7 四边毛玻璃外框 + 1:1 Windows 10 六标签内部界面**（进程 / 性能 / 启动 / 用户 / 详细信息 / 服务）；4 级琥珀热力图、0.5px 像素对齐 Cairo 性能折线网格（CPU/内存/磁盘/网络/GPU）、后台采样线程、精简模式原位差量更新、`--tab` / `--compact` CLI、`Ctrl` 冻结与 `Ctrl+F` 过滤。 |
| **Aero7 控制面板** | `org.aero7.ControlPanel`<br>`aero7-control-panel` | 20 模块架构 + 0 内联 CSS；类别/大图标/小图标三视图与搜索；1:1 Win7 个性化中枢（全部 7 套 Aero 主题单行排布 + 我的主题 + 桌面背景/窗口颜色/声音，**永久不含屏保**）、系统极光竖带与 WEI 7.9、网络三节点拓扑、程序和功能 5 列列表、电源/显示/用户与更改图片向导/默认程序/字体，以及 4 套 `Aero7PropertySheetDialog` 经典 `.cpl` 模态窗（区域和语言 / 桌面图标 / 4 标签声音 / 4 标签鼠标属性）。 |
| **Aero7 照片查看器** | `org.aero7.PhotoViewer`<br>`aero7-photoviewer` | 纯净 `#EEF3FA` 无卡片画布、顶部冰蓝命令栏与 `Win32MenuPopover`、底部三段毛玻璃托盘与居中凸出蓝晶幻灯片播放球、10%–800% 光标中心缩放、EXIF 方向、原子 90° 旋转、裁剪另存为、`Gtk.PrintOperation` 打印与全屏暗色 HUD。 |
| **Aero7 计算器** | `org.aero7.Calculator`<br>`aero7-calc` | 标准型 / 科学型 / 程序员型（64 位交互二进制位格）与单位换算/日期计算侧板；三层 Win7 玻璃按键质感（雾冰蓝记忆键 / 雪白数字键 / 双段玻璃运算键 + 琥珀金悬停光晕）、高精度 `Decimal` 引擎与 `--mode` / `--panel` CLI。 |
| **Aero7 记事本** | `org.aero7.Notepad`<br>`aero7-notepad` | 统一共享底座与 `Win32MenuPopover`、极简 Win7 行列状态栏、经典查找/替换/转到行/字体/页面设置弹窗（支持 `--dialog` CLI）、多编码探测与降级确认、原子保存、`Gtk.PrintOperation` 打印与大文件分块加载。 |
| **Aero7 运行对话框** | `org.aero7.Run`<br>`aero7-run` | `Super+R` 经典白/灰二分无图标标题栏弹窗：空输入禁用「确定」、`Win32MenuPopover` MRU 历史、Tab 补全、安全 `pkexec env --` 提权与 Windows `.exe`/`shell:` 命令映射。 |
| **Aero7 截图工具** | `org.aero7.SnippingTool`<br>`aero7-snipping` | 紧凑零孤字捕获启动浮窗（4 模式 + 0–5s 延迟 + Wayland Portal 30s 超时防护）与离屏缓存批注编辑器（画笔/荧光笔/矩形/箭头/橡皮/完整撤销重做与 `--mode editor`）。 |
| **Aero7 桌面小工具** | `org.aero7.Gadgets`<br>`aero7-gadgets` | Win7 淡冰蓝玻璃分页/搜索小工具库与折叠详情底栏、登录自启恢复及 5 款浮动透明 Cairo 玻璃小工具（时钟 / CPU 仪表盘 / 日历 / 便笺 / 图片幻灯片，`--launch-gadget` CLI）。 |
| **Aero7 关闭 Windows** | `org.aero7.Shutdown`<br>`aero7-shutdown` | 第 10 款原生 GTK4 应用：1:1 Win7 经典关闭/注销确认弹窗（无标题控制按钮、无缝 `#F0F0F0` 语言感知横幅、0px 直角 `CBS_DROPDOWNLIST` 下拉与动态说明、异步电源执行、`--action` / `--dry-run`、桌面 `Alt+F4` 与开始菜单电源直通）。 |

### 4. 开源资产引擎与多区域合法 BYOA 工具链
- **100% 开源开箱即用 (`src/assets/`)**：模块化 4 子生成器输出 **95/95 `WINDOWS_ICON_MAP` + `aero7-cp-defaults`** 完整原创 Aero SVG 图标覆盖、三态 Start Orb、2560×1440 极光桌面/登录壁纸 + 7 套主题壁纸组、**多尺寸 `{24, 32, 48}px` 二进制 XCursor（15/15 组，含重绘经典白手套 `hand2`）**、29 个主音效 + 6 套主题立体声 WAV 音效、8 张程序化头像及 37 项开源 LogonUI 精灵。
- **合法本地 BYOA 增强 (`src/tools/`)**：纯 Python 标准库零依赖解析 PE 资源与 `.cur`/`.ani`；支持大小写无关文件检索、多区域 `basebrd.dll.mui`（`zh-CN`/`zh-TW`/`en-US`/`ja-JP`/`ko-KR` 及任意 `<locale>`）、泛化 `MCT-*` 与自定义主题壁纸发现、`--source` 模式解析 `cursor-schemes-hklm.reg` 与 `oobe` 背景，以及重新生成时自动清理 `ui/`、`tray/`、`logon/`、`fonts/` 过期残留。

### 5. 可复现净室归档、安全升级与无损回滚
- **字节级可复现发行归档 (`packaging/build_release.py`)**：显式 `gzip.GzipFile(filename="", mtime=SOURCE_DATE_EPOCH)` + 规范排序与标准化 `TarInfo`（`uid=0`/`gid=0`/`0755`/`0644`），连续构建输出 **100% 一致的 SHA-256 校验值**；内置全量净室审计（0 版权文件、0 凭据泄漏、0 CRLF）。
- **GDM 跨升级保护与用户固定栏保留 (`install.sh` / `uninstall.sh`)**：
  - `--with-gdm` 伴随写入 `gnome-shell-theme.gresource.aero7-backup.meta`（记录 `UPSTREAM_SHA256` 与 `GNOME_SHELL_VER`）；若 `dnf upgrade gnome-shell` 已替换上游 `gresource`，重跑 `--with-gdm` 将自动以新上游文件刷新备份再打补丁，`--restore-gdm` 检测到跨版本上游更新时自动跳过过期覆盖（支持 `--force` 强制恢复）；
  - `/etc/dconf/db/gdm.d/99-aero7-glass` 合并保留已有其他 GDM `enabled-extensions`，卸载时对称移除并刷新 `dconf update`；
  - 首次安装自动快照用户原有 `org.gnome.shell favorite-apps` 至 `~/.config/aero7-glass/pre-install-favorite-apps.txt`，卸载时无损还原用户原有固定项（无快照时回退 `gsettings reset`）。
- **RPM 打包加固**：`aero7-glass-suite.spec` 增补 `Recommends: glib2-devel`、写入 `/usr/share/aero7-glass-suite/.release-version` 升级版本标记，并支持 `aero7-glass-setup --uninstall` 与非破坏性 `%post`/`%preun`/`%postun` 升级与卸载指引。

### 6. 独立零反向耦合伴生子项目
- **`potplayer-linux/`**：独立 PySide6/Qt6 + `libmpv` OpenGL 零拷贝（含 GStreamer / QtMultimedia 回退）播放器，严守 0px 尖锐直角无边框深色 UI 与顶部全净规范，已完成主窗模块化拆解、OpenGL 重建与退出 UAF 修复、Wayland 进度条内嵌预览与 5 语言 100% 翻译齐平；可通过可选 `--with-potplayer-mime` / `--restore-potplayer-mime` 与 Aero7 联动。
- **`wgestures-linux/`**：面向原生 AlmaLinux 10（GNOME 47–49 Wayland）的 1:1 WGestures 1.8.5.0 鼠标手势套件，包含 Mode A 最小权限 C11 `evdev`/`uinput` 守护进程（`DevicePolicy=closed`、锁屏拒接与防卡键）、GNOME Shell Cairo 轨迹/触发角扩展、Python 3.12 识别器 + 12 类命令 + `liblua-5.4` 沙箱、浅色扁平中英双语 GTK4 设置界面及完整 EL10 RPM Spec（`%check` 覆盖 C11 + 顶层与 daemon 全量单测）。

---

## 二、快速安装、升级与无损回滚

### 方式 A：离线净室归档安装
```bash
sha256sum -c SHA256SUMS
tar -xzf aero7-glass-suite-1.8.0-almalinux10.tar.gz
cd aero7-glass-suite-1.8.0

# 1. 非破坏性用户态安装（无需 root）
bash ./install.sh

# 2.（可选）启用 GDM 登录界面与零特权系统扩展（自动创建 .aero7-backup 与 .aero7-backup.meta）
sudo bash ./install.sh --user "$USER" --with-gdm
```

### 方式 B：EL10 / Fedora `noarch` RPM 构建与安装
```bash
# 构建净室 RPM（本地）或 SRPM（Fedora COPR）
bash packaging/build_rpm.sh --rpm --version 1.8.0
# bash packaging/build_rpm.sh --srpm --version 1.8.0

# 安装 RPM（仅写入 /usr/share/aero7-glass-suite/ 与 /usr/bin/aero7-glass-{setup,rollback}）
sudo dnf install -y build/rpm/aero7-glass-suite-1.8.0-1*.noarch.rpm

# 激活或升级刷新当前桌面用户会话
aero7-glass-setup
# sudo aero7-glass-setup --user "$USER" --with-gdm
```

### 无损回滚与卸载
```bash
# 用户态对称回滚（还原原版 favorite-apps 快照、GSettings、MIME 与原版扩展）
aero7-glass-setup --uninstall
# 或：aero7-glass-rollback / bash ./uninstall.sh

# 若曾启用 GDM 叠加层：
sudo aero7-glass-rollback --user "$USER" --restore-gdm
```

---

## 三、高频快捷键速查

| 快捷键 | 功能说明 |
| :--- | :--- |
| `Super` | 打开 / 关闭 Aero7 经典双栏毛玻璃开始菜单 |
| `Super+Tab` / `Alt+Tab` | Flip 3D 立体级联切换器 / 2D Aero Glass 窗口切换器 |
| `Ctrl+Shift+Esc` | 打开 **Aero7 任务管理器**（Aero7 外框 + Win10 六标签） |
| `Super+E` / `Super+R` | 打开 **Aero7 文件资源管理器** / **Aero7 运行对话框** |
| `Alt+F4`（聚焦桌面） | 打开经典 **关闭 Windows** 对话框 |
| `Super+L` | 直达 1:1 Windows 7 锁屏密码界面 |
