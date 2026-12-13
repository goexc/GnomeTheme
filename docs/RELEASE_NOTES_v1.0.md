# Aero7 Glass Suite v1.0.0 发行说明（Release Notes）

- **版本号**：`v1.0.0`
- **发布日期**：2026-12-13
- **目标平台**：AlmaLinux 10（EL10，实机验证基线 AlmaLinux 10.3 / GNOME Shell 49.5 / Mutter 49.4 / Wayland / GTK 4.16 / Libadwaita 1.6 / GTK 3.24 / GDM 47）
- **兼容范围**：GNOME Shell `47` / `48` / `49`
- **开源许可**：`GPL-3.0-or-later`（**100% 开源净室 Clean-Room 发行**，零版权二进制/素材）
- **发行产物**：
  - 离线净室归档：`aero7-glass-suite-1.0.0-almalinux10.tar.gz` + `SHA256SUMS`
  - EL10 RPM Spec：`packaging/aero7-glass-suite.spec`（`noarch`，安装至 `/usr/share/aero7-glass-suite/`）
- **架构决策记录**：核心不可变设计边界见 [docs/adr/0001-architecture-and-design-locks.md](adr/0001-architecture-and-design-locks.md)

---

## 一、v1.0 全量特性清单

### 1. GNOME Shell 47–49 合成器与桌面壳层扩展 (`aero7-glass@aero7-theme`)
- **单通道真毛玻璃光学引擎 (`modules/glassShader.js`)**：结合 `Shell.BlurEffect(BACKGROUND)` 与自定义 Cogl/GLSL 着色器，实时呈现玻璃着色、上半高光折射分割、斜向玻璃反光带、1px 暗外框 + 1px 亮内高光及 SDF 圆角裁切；内置 Hot-Track 应用图标主色提取与 `Cogl.ShaderType` 跨版本兼容守卫。
- **窗口标题栏实时模糊与动态联动 (`modules/windowGlass.js`)**：普通窗口 48px、Explorer / Control Panel 扩展 82px 实时背景模糊与屏幕空间视差斜纹，搭配非最大化 6px 四边玻璃框；应用主体工作区保持 100% 实心高对比度不透明，Overview / 全屏 / 最小化自动清理挂起。
- **经典毛玻璃 Superbar 与完整托盘飞出面板群 (`taskbar.js` / `volumeFlyout.js` / `networkFlyout.js` / `actionCenterFlyout.js` / `trayExtrasFlyout.js`)**：
  - 三态水晶 **Start Orb**、快速启动 **Flip 3D** 按钮、任务按钮多窗叠层与光标跟随 **Hot-Track** 径向辉光、右键玻璃 **Jump Lists** 与任务栏菜单；
  - 双行时钟 + **Cairo 实时模拟时钟与交互月历**飞出窗；
  - **音量毛玻璃飞出面板 + 逐应用音量合成器**（基于 `wpctl` / `pactl`，含音量提示音与直达控制面板声音页）；
  - **网络与 Wi-Fi 毛玻璃飞出面板**（异步 `nmcli`、5 格信号强度、WPA 密码连接）；
  - **操作中心（Action Center）与通知历史面板**（对接 GNOME `messageTray` 通知列表、单条/一键清除、勿扰模式 + 6 套玻璃配色/透明度/模糊快捷控制）；
  - **隐藏图标（`▲`）毛玻璃气泡 + 自动检测电池与电源计划飞出 + IBus 输入法短码切换器**；
  - 最右侧 **Show Desktop Aero Peek** 透明玻璃条。
- **经典双栏毛玻璃开始菜单 (`modules/startMenu.js`)**：左栏白色程序列表（持久化最近启动程序）、所有程序切换与 **应用 + 全部 12 个控制面板子页 + `~/Desktop`/`~/Documents` 混合搜索**；右栏深色毛玻璃 + Cairo 悬停高亮胶囊 + 74px 动态展示图标 + **实时监听 `~/.face` 用户头像（自动叠合 Win7 水晶玻璃框）** + `Shut down | ▸` 分体电源飞出菜单。
- **原生 60fps 可拖拽桌面图标引擎 (`modules/desktopIcons.js`)**：单选/多选拖拽残影、网格对齐/自由像素定位/自动排列、`~/.config/aero7-glass/desktop-positions.json` 坐标持久化、蓝色半透明框选 + Ctrl 多选、4 大虚拟图标（计算机、个人文件夹、动态回收站、控制面板）+ 真实 `~/Desktop` 文件、拖拽投放至回收站/文件夹、Win7 多级右键菜单与重命名对话框。
- **桌面工作流与视觉交互 (`desktopMode.js` / `flip3d.js` / `aeroPeek.js` / `aeroEffects.js` / `lockScreenStyle.js` / `prefs.js`)**：
  - 登录后跳过 Overview 直达桌面、隐藏多余原版 Dash、接管 `Super` 键开关开始菜单；
  - **Flip 3D (`Super+Tab`)**：完成 GNOME 49 `Graphene.Point` 适配的 3D 级联实时 `Clutter.Clone` 窗口切换器，支持实时桌面卡片、键盘与滚轮切换；
  - **Aero Peek**（任务栏悬停实时缩略图与 Show Desktop 玻璃线框透视）、**Aero Shake**（水平晃动最小化/还原背景窗）、**Aero Snap**（毛玻璃分屏预览与水波纹脉冲）、锁屏玻璃样式与 GTK4/Libadwaita 扩展首选项窗口。
- **全扩展静态零泄漏保障**：所有状态管理类均实现对称 `destroy()` / `disable()`，释放全部持久信号连接、`GLib.Source` 定时器、快捷键与模态抓取。

### 2. Design Tokens、系统主题与 GDM 登录叠加层
- **单一视觉真相源 (`tokens/aero7-tokens.json`)**：285 个唯一语义 Token（100% 保持历史 key 向后兼容），统一编译驱动全部 5 份模板共 916 处替换。
- **全栈系统主题 (`src/themes/` & `src/gdm/`)**：
  - `GTK 4.16 + Libadwaita 1.6` 深度主题（实机零 CSS 解析错误，含 `window.desktop-window` 全屏透明保护）；
  - `GTK 3.24` 完整玻璃框与全套控件主题；
  - `GNOME Shell 47–49` 主题（兼容 User Themes 扩展）；
  - `authui` 级 **GDM 登录界面叠加层**（首次启用自动保存不可变 `.aero7-backup`，支持字节级无损回滚）。

### 3. 九大原生 GTK4 Windows 7 核心应用生态（零 pip 依赖）
全部基于 **Python 3 标准库 + 系统 PyGObject / GTK 4.16 / Cairo**，统一复用 `src/apps/common/` 共享底座（`Aero7AppWindow` / `Aero7DialogWindow` / `Win7NavBar` / `BaseI18n` / `aero7_chrome.css`），原生支持 **5 语言实时热切换**：

| 应用 | Desktop ID / 命令 | v1.0 核心能力 |
| :--- | :--- | :--- |
| **Aero7 文件资源管理器** | `org.aero7.Explorer`<br>`aero7-explorer` | 1:1 Win7 资源管理器：融合式水滴后退/前进导航球与历史下拉、面包屑地址栏 + 实时搜索、冰蓝动态命令栏 + 视图缩放滑块、多视图画布 + Cairo 框选 + 计算机磁盘容量条、预览/详情窗格、异步毛玻璃复制/移动/删除进度窗与冲突处理、ZIP/TAR 压缩解压、常规/权限属性页、右键“新建 ▸”模板菜单、后台异步图片/视频两级缩略图缓存。 |
| **Aero7 任务管理器** | `org.aero7.TaskManager`<br>`aero7-taskmgr` | **永久锁定规范：Aero7 四边毛玻璃外框 + 1:1 Windows 10 六标签内部界面**——进程（三层折叠树 + 4 级琥珀热力图 + 双行热力表头）、性能（左侧 Cairo 折线边栏 + CPU/内存组成/磁盘/网络/GPU 4 引擎实时网格 + 双击摘要）、启动项（XDG）、用户（真实 `loginctl` 会话与热力汇总）、详细信息（PID/CPU 相关性弹窗/Nice 优先级）、服务（`systemd` + `pkexec`）；支持精简/详细切换、`Ctrl` 冻结、`Ctrl+F` 过滤与偏好持久化。 |
| **Aero7 控制面板** | `org.aero7.ControlPanel`<br>`aero7-control-panel` | 复用 Explorer 玻璃顶栏与导航条；支持 8 大分类主页、大/小图标视图与实时搜索；内置 **12 个真实可操作子页**：系统、个性化（6 套 Aero 主题卡片 + 壁纸幻灯片 + 自定义主题方案）、程序和功能（RPM + Flatpak）、网络和共享中心、电源选项、区域和语言、用户账户（45 张头像可视化切换写入 `~/.face`）、声音（含 `Aero7-Sounds` 试听）、显示、鼠标与指针、默认程序、字体管理（`fc-list` 异步枚举与多字号预览）。 |
| **Aero7 照片查看器** | `org.aero7.PhotoViewer`<br>`aero7-photoviewer` | Win7 冰蓝命令栏、Cairo 高质量画布（PNG/JPEG/WebP/GIF/BMP/SVG/TIFF/ICO、EXIF 方向、光标中心 10%–800% 缩放、拖拽平移、真实 90° 旋转、±2 相邻图片异步预加载、交互式裁剪另存为、`Gtk.PrintOperation` 打印）、底部悬浮毛玻璃控制胶囊（支持 `PhotoViewer.dll` 四态精灵 + 开源 Cairo 回退）与全屏 HUD 幻灯片。 |
| **Aero7 计算器** | `org.aero7.Calculator`<br>`aero7-calc` | 标准型 / 科学型 / 程序员型（64 位交互二进制位面板与进制/字长切换）、高精度 `Decimal` 引擎、8 大类双向单位换算与日期计算扩展面板、琥珀金悬停辉光按键。 |
| **Aero7 记事本** | `org.aero7.Notepad`<br>`aero7-notepad` | 经典单行菜单栏、撤销/重做与拖放打开、非模态查找/替换、转到行、字体选择器、多编码自动检测（UTF-8 / BOM / UTF-16 / GBK / Shift-JIS / Latin-1）、LF/CRLF 识别、`Gtk.PrintOperation` 分页打印与 >2MB 大文件后台解码。 |
| **Aero7 运行对话框** | `org.aero7.Run`<br>`aero7-run` | `Super+R` 424×204 经典弹窗：持久化 MRU 历史、Tab 补全、文件浏览与 Windows 7 `.exe` / `shell:` 命令智能映射到 AlmaLinux。 |
| **Aero7 截图工具** | `org.aero7.SnippingTool`<br>`aero7-snipping` | 捕获启动条（矩形/任意形状/窗口/全屏 4 模式 + 0–5s 延迟）与批注编辑器（画笔、荧光笔、矩形与箭头标注、自定义颜色、橡皮擦、完整 `Ctrl+Z`/`Ctrl+Y` 撤销重做栈）；基于 Wayland `org.freedesktop.portal.Screenshot` 真实截屏。 |
| **Aero7 桌面小工具** | `org.aero7.Gadgets`<br>`aero7-gadgets` | 小工具库（含登录自启恢复开关）与 **5 款浮动透明 Cairo 玻璃小工具**：时钟（4 种表盘）、CPU 仪表盘（3 种表壳双指针 `/proc` 实时监控）、日历（紧凑/展开月历）、便笺（6 色半透明持久化）、图片幻灯片（毛玻璃相框）。 |

### 4. 开源资产引擎、五语言国际化与双轨生态
- **100% 开源程序化资产引擎 (`src/assets/`)**：开箱即用，自动生成 256×256 Aero SVG 图标集、三态 Start Orb、2560×1440 极光桌面/登录壁纸、**15/15 组二进制 XCursor 指针**（含 12 帧加载环）、**29 个水晶立体声 WAV 音效 (`Aero7-Sounds`)** 与 **8 张 128×128 几何/极光玻璃头像**。
- **合法本地 BYOA 工具链 (`src/tools/`)**：提供零依赖采集器（`win7_collector/`）、图库导入器（`import_win7_pack.py`）、纯 Python PE 资源解析器（`win_asset_converter.py`）与本地叠加器（`byoa_local_override.py`），供个人用户在 gitignored 本地目录合法叠加 Windows 7 素材，绝不污染开源发行包。
- **五语言实时热切换**：全面支持 `en`、`zh-CN`、`zh-TW`、`ja`、`ko`，支持桌面主题语言（`theme-language`）与扩展首选项语言（`plugin-language`）独立设置。
- **独立伴生播放器 (`potplayer-linux/`)**：独立 PySide6 + `libmpv` / GStreamer 播放器，零主题耦合，可通过安装器可选标志 `--with-potplayer-mime` / `--restore-potplayer-mime` 联动默认视频打开方式。

---

## 二、系统与硬件要求

| 类别 | 最低 / 推荐要求 |
| :--- | :--- |
| **操作系统** | **AlmaLinux 10.x（EL10）**（主验证平台：AlmaLinux 10.3）及其他兼容 EL10 / GNOME 47–49 发行版 |
| **桌面环境** | GNOME Shell `47` / `48` / `49`（推荐 GNOME 49 + Mutter 49 Wayland 原生会话）、GTK 4.16、Libadwaita 1.6、GTK 3.24、GDM 47 |
| **必需系统包（零 pip 依赖）** | `gnome-shell >= 47`、`python3 >= 3.12`、`python3-gobject`、`gtk4`、`libadwaita`、`librsvg2-tools`、`glib2`、`NetworkManager`、`wireplumber` |
| **推荐增强包** | `gnome-shell-extension-user-theme`（Shell 主题支持）、`libcanberra-gtk3` / `pipewire-utils`（系统事件音效与登录和弦）、`xdg-desktop-portal-gnome`（Wayland 截图门户）、`fontconfig`、`desktop-file-utils`、`gtk-update-icon-cache` |
| **显卡与显示** | 支持 OpenGL / OpenGL ES 合成加速的 GPU（用于 Mutter 实时背景模糊与 GLSL 着色器；llvmpipe 软件渲染也可运行，建议在首选项中适度调低 `blur-radius`）；支持 1080p / 2K 1440p / 4K HiDPI 与多显示器 |

安装 EL10 依赖参考命令：

```bash
sudo dnf install -y \
  gnome-shell python3-gobject gtk4 libadwaita librsvg2-tools \
  glib2 NetworkManager wireplumber \
  gnome-shell-extension-user-theme libcanberra-gtk3 pipewire-utils \
  xdg-desktop-portal-gnome fontconfig desktop-file-utils gtk-update-icon-cache
```

---

## 三、安装、BYOA 增强、升级与无损回滚指南

### 方式 A：纯开源离线发行包安装（推荐）

```bash
# 1. 校验离线发行包完整性
sha256sum -c SHA256SUMS

# 2. 解压并进入发行目录
tar -xzf aero7-glass-suite-1.0.0-almalinux10.tar.gz
cd aero7-glass-suite-1.0.0

# 3. 用户态一键安装（不改动系统原始文件）
bash ./install.sh

# 4.（可选）同时启用 GDM 登录界面玻璃叠加层（首次注入自动创建不可变 .aero7-backup）
sudo bash ./install.sh --user "$USER" --with-gdm

# 5.（可选）若已安装独立伴生播放器 potplayer-linux，同步绑定常见视频 MIME 默认值
bash ./install.sh --with-potplayer-mime
```

### 方式 B：EL10 `noarch` RPM 安装

```bash
# 1. 构建纯开源源码归档并打 RPM 包（或直接使用已构建的 noarch RPM）
python3 packaging/build_release.py --version 1.0.0 --out ~/rpmbuild/SOURCES
rpmbuild -ba packaging/aero7-glass-suite.spec

# 2. 安装 RPM（仅写入 /usr/share/aero7-glass-suite/ 与 /usr/bin/aero7-glass-{setup,rollback}）
sudo dnf install -y ~/rpmbuild/RPMS/noarch/aero7-glass-suite-1.0.0-1.el10.noarch.rpm

# 3. 激活当前桌面用户（及可选 GDM 叠加层）
aero7-glass-setup
# sudo aero7-glass-setup --user "$USER" --with-gdm
```

### 方式 C：源码构建 + 合法本地 BYOA 增强（仅限本地，勿再分发）

```bash
# 1. 先执行纯开源基础构建
python3 src/scripts/build.py

# 2. 从个人合法拥有的 Windows 7 采集包解包并生成本地 gitignored local-assets/
python3 src/tools/import_win7_pack.py win7-assets-XXXX.zip --apply-byoa

# 3. 将个人本地 BYOA 素材叠加到 dist/（图标、指针、壁纸、Start Orb、头像、精灵、Segoe UI、音效）
python3 src/tools/byoa_local_override.py

# 4. 安装到桌面（可选 --with-gdm）
bash dist/install.sh
# sudo bash dist/install.sh --user "$USER" --with-gdm
```

### 升级说明
- 从早期预览版升级至 `v1.0.0` 时，直接运行新版本 `install.sh`（或升级 RPM 后重跑 `aero7-glass-setup`）即可幂等覆盖用户态文件并刷新 GSettings / 图标缓存 / 桌面数据库。
- 若启用了 `--with-gdm`，安装器检测到 `/usr/share/gnome-shell/gnome-shell-theme.gresource.aero7-backup` 已存在时**绝不会覆盖**原版首次备份，始终基于原始系统基线重新编译补丁。
- 升级后建议**注销并重新登录 Wayland 会话**以确保新版 GNOME Shell 扩展模块与 CSS 完整载入。

### 完整无损回滚与 GDM 恢复

```bash
# 纯用户态回滚（卸载扩展/主题/应用/音效/指针，对称还原 GSettings、MIME 与原版 GNOME 扩展）
bash ./uninstall.sh
# 若通过 RPM 安装：
aero7-glass-rollback

# 若曾启用 GDM 叠加层（和/或 PotPlayer 视频 MIME 联动），执行完整对称回滚：
sudo bash ./uninstall.sh --user "$USER" --restore-gdm
# 或 RPM 封装：
sudo aero7-glass-rollback --user "$USER" --restore-gdm --restore-potplayer-mime
```

> **GDM 应急手动恢复**：任何情况下均可通过保留的不可变原版备份直接恢复系统登录界面：
> `sudo install -m 0644 /usr/share/gnome-shell/gnome-shell-theme.gresource.aero7-backup /usr/share/gnome-shell/gnome-shell-theme.gresource`
> 切勿手动删除 `.aero7-backup` 文件；`--restore-potplayer-mime` 仅还原视频默认打开方式，绝不会卸载或触碰 `potplayer-linux/` 本体。

---

## 四、默认快捷键速查

### 桌面壳层全局快捷键

| 快捷键 | 功能说明 |
| :--- | :--- |
| `Super` | 打开 / 关闭 Aero7 经典双栏毛玻璃开始菜单 |
| `Super+Tab` | 启动 **Flip 3D** 立体窗口级联切换器（滚轮/方向键切换，`Enter` 激活，`Esc` 取消） |
| `Alt+Tab` / `Shift+Alt+Tab` | 正向 / 反向 2D 窗口切换 |
| `Ctrl+Shift+Esc` | 打开 **Aero7 任务管理器**（Aero7 玻璃框 + Win10 六标签界面） |
| `Super+E` | 打开 **Aero7 文件资源管理器**（计算机视图） |
| `Super+R` | 打开 **Aero7 运行对话框** |
| 窗口标题栏水平晃动 | **Aero Shake**：最小化 / 还原其余背景窗口 |
| 拖拽窗口至屏幕左右/顶部边缘 | **Aero Snap**：触发毛玻璃半屏/最大化预览与水波纹脉冲 |
| 悬停任务栏最右侧透明条 | **Aero Peek**：所有窗口化为毛玻璃线框，透视桌面；点击切换显示桌面 |

### 经典原生应用高频快捷键

| 应用 | 快捷键 | 功能说明 |
| :--- | :--- | :--- |
| **Task Manager** | `Ctrl`（按住） / `Ctrl+F` | 冻结实时刷新 / 聚焦进程搜索过滤框 |
| **Photo Viewer** | 滚轮 / `←` `→` / `F11` | 光标中心 10%–800% 缩放 / 切换上下张 / 全屏暗色 HUD 幻灯片 |
| **Notepad** | `Ctrl+F` / `Ctrl+H` / `Ctrl+G` / `Ctrl+P` | 查找 / 替换 / 转到行 / `Gtk.PrintOperation` 分页打印 |
| **Snipping Tool** | `Ctrl+Z` / `Ctrl+Y` / `Ctrl+C` / `Ctrl+S` | 批注撤销 / 重做 / 复制到剪贴板 / 保存图片 |
| **Desktop Icons** | `Ctrl+点击` / 框选 / `F2` / `Delete` | 多选图标 / 拖拽框选 / 重命名 / 移至回收站 |

---

## 五、测试与实机验证矩阵

| 验证维度 | 验证方式 / 套件 | 覆盖范围与状态 |
| :--- | :--- | :--- |
| **静态预检与 5 语言门禁** | `preflight.py --strict-i18n` & `tests/test_preflight_gate.py` | Python 语法编译、285 Token 与 5 套 CSS 模板括号校验、扩展 XML/JS ESM 语法、全部 5 语言 key 100% 对齐、`icon-manifest.json` 完整性 — **通过** |
| **GNOME 47 / 48 / 49 跨版本兼容审计** | `tests/test_release_and_compat.py` & `tests/test_shell_compat_and_symmetry.py` | 校验 `metadata.json` 覆盖 `["47", "48", "49"]`；全扩展 JS 静态阻断 `Clutter.Point`、`add_actor`/`remove_actor`、`vertical: true`、`imports.ui`/`imports.*`、`Tweener`、`Mainloop`、`Meta.Rectangle`；守卫 `glassShader.js` `Cogl.ShaderType` 兼容回退与 `i18n.js` 纯 `GLib` 隔离 — **通过** |
| **扩展启停零泄漏守卫** | `tests/test_release_and_compat.py` | 静态审计 `src/extension/modules/` 全部含 `enable()` 或 `.connect()` 的类均具备 `destroy()`/`disable()`（或 actor 绑定 `cleanup()`），并覆盖持久信号断开、`GLib.Source.remove`、快捷键与模态抓取对称释放 — **通过** |
| **净室隔离构建、离线归档与 RPM Spec 校验** | `tests/test_cleanroom_build.py` & `tests/test_release_and_compat.py` | 强制 `--no-local-cursors` 临时隔离构建、二次净室校验（0 版权文件、0 凭据、0 CRLF、15/15 XCursor、29/29 开源 WAV、8 开源头像）、`--dry-run` 与真实 `.tar.gz` + `SHA256SUMS` 校验、负向注入拦截测试、EL10 `noarch` RPM Spec 依赖与非破坏性路径校验 — **通过** |
| **安装 / 卸载双向对称性 & 纯后端单测** | `tests/test_shell_compat_and_symmetry.py` & `tests/test_backends_unit.py` | 全部目录、9 个 `.desktop` 与二进制封装器、字体/音效/头像、13+ MIME、GSettings、GDM 备份与 PotPlayer 可选关联 100% 双向对称；`fs_backend` / `sys_backend` / `win_asset_converter` 核心编解码单测 — **通过** |
| **AlmaLinux 10.3（GNOME 49.5 / Wayland）实机集成验收** | `remote_ops.ps1 -Action verify` & 实机桌面烟测 | Wave 2 基线已完成实机全量部署（含 `--with-gdm`）、GTK 4.16 CSS 零解析报错、`journalctl` 零扩展报错、9 大原生 GTK4 应用 Wayland 启动与 5 语言热切换验证（`failures=0`）；GNOME 47 / 48 通过静态 API 兼容门禁认证 |
