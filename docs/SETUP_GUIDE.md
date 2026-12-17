# Aero7 Glass Suite 交互式安装与管理向导使用指南（`setup.sh`）

> 适用入口：仓库根目录 [`setup.sh`](../setup.sh)、构建目录 `dist/setup.sh`、离线发行包根目录 `setup.sh` 及 RPM 安装路径 `/usr/share/aero7-glass-suite/setup.sh`。
> 目标平台：**AlmaLinux 10 / Rocky Linux 10 / CentOS Stream 10（EL10）与 Fedora 41–43**（Wayland 原生会话）。

[`setup.sh`](../setup.sh) 是纯 Bash 实现的零外部 UI 依赖终端向导（不依赖 `whiptail` / `dialog` / 图形库），可在本地桌面终端、SSH 远程会话及纯 TTY 虚拟控制台下稳定运行，并提供 **1:1 等价非交互命令行参数**、前置依赖预检、最小化 `sudo` 提权与对称选择性卸载/回滚能力。

---

## 一、快速上手

建议直接以**普通桌面用户**运行（脚本仅在勾选需要系统级写入的模块时按需触发 `sudo`，不会污染家目录文件属主）：

```bash
# 1. 启动交互式终端菜单（支持编号勾选、预设切换与实时状态展示）
bash ./setup.sh

# 2. 仅查看当前机器各组件安装状态
bash ./setup.sh --status

# 3. 预演执行计划、依赖预检与实际命令（不修改任何文件）
bash ./setup.sh --desktop both --with-gdm --with-potplayer --with-wgestures --dry-run

# 4. 进入选择性卸载 / 无损回滚模式
bash ./setup.sh --uninstall
```

---

## 二、运行环境与前置依赖

### 1. 两种运行上下文（自动自适应）

| 运行位置 | 自动行为 | 可选模块范围 |
| :--- | :--- | :--- |
| **源码仓库根目录** | 按需自动执行 `python3 src/scripts/build.py`（若本地存在 gitignored `local-assets/` 则默认融合 Win7 原件，也可切 `--no-byoa`） | 全部模块：GNOME 47–49、自定义桌面 `aero7-dwm`、Aero7 主题与资产、10 大原生 GTK4 应用、GDM、`potplayer-linux`、`wgestures-linux` |
| **离线发行包 / `dist/` / RPM** | 识别为预构建包，自动跳过 `build.py` | 自动显示已随包分发的 Aero7 核心模块（GNOME 扩展、主题资产、10 大原生应用、GDM）；若同级目录未包含 `aero7-dwm/`、`potplayer-linux/` 或 `wgestures-linux/`，对应选项自动隐藏 |

> **TTY 语言自适应**：图形终端与 SSH 会话下根据系统 locale 自动显示中文或英文（可用 `--lang zh|en` 或菜单键 `l` 切换）；在不支持中文字体的原生 Linux 虚拟控制台（`TERM=linux`）下自动降级为英文界面，避免方块乱码。

### 2. 按需安装系统依赖（EL10 / Fedora）

`setup.sh` 会在执行前自动对**已勾选模块**做依赖预检，并在缺失时给出对应安装命令。也可预先按需安装：

```bash
# 基础运行时（Aero7 主题、GNOME 扩展、10 大原生 GTK4 应用，零 pip 依赖）
sudo dnf install -y \
  gnome-shell python3-gobject python3-cairo gtk4 libadwaita librsvg2-tools \
  glib2 NetworkManager wireplumber gnome-shell-extension-user-theme \
  libcanberra-gtk3 pipewire-utils

# 如勾选 GDM Win7 登录界面叠加层（提供 gresource / glib-compile-resources）
sudo dnf install -y glib2-devel

# 如从源码编译自定义桌面 aero7-dwm（若已有预编译 target/release/aero7-dwm 则可跳过）
sudo dnf install -y \
  cargo rust gcc pam-devel 'pkgconfig(wayland-server)' 'pkgconfig(wayland-client)' \
  'pkgconfig(wayland-protocols)' 'pkgconfig(libudev)' 'pkgconfig(libinput)' \
  'pkgconfig(libseat)' 'pkgconfig(gbm)' 'pkgconfig(egl)' 'pkgconfig(glesv2)' \
  'pkgconfig(xkbcommon)' 'pkgconfig(pixman-1)' 'pkgconfig(libdrm)'

# 如勾选 WGestures for Linux（编译 C11 wgestures-inputd 与运行 Lua/ACL 支持）
sudo dnf install -y gcc make lua-libs acl

# 如勾选 PotPlayer for Linux（可选原生解码库；PySide6 可交由 --potplayer-venv 自动装入隔离环境）
# 需启用 EPEL + RPM Fusion：
# sudo dnf install -y mpv-libs ffmpeg gstreamer1-plugins-good gstreamer1-plugins-bad-free
```

---

## 三、交互式菜单导览与模块联动规则

### 1. 快捷预设（`p1`–`p4`）

进入交互菜单后，可先输入预设编号再按需微调单个条目：

| 预设 | 目标桌面 | 主题资产 | 10 大原生应用 | GDM | PotPlayer | WGestures | 适用场景 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `p1` | `gnome` | 开 | 开 | 关 | 关 | 关 | 在现有 GNOME 47–49 上体验完整 Aero7 桌面 |
| `p2` | `dwm` | 开 | 开 | 关 | 关 | 关 | 仅安装自研 `aero7-dwm` 合成器，保留原版 GNOME 壳层 |
| `p3` | `both` | 开 | 开 | 关 | 开（若存在） | 开（若存在） | GNOME + `aero7-dwm` 双会话全家桶 |
| `p4` | `none` | 关 | 关 | 关 | 开（若存在） | 开（若存在） | 不改动任何桌面与主题，仅装伴生应用 |

### 2. 菜单按键与模块说明

| 按键 | 功能 / 模块 | 权限 | 说明 |
| :---: | :--- | :---: | :--- |
| `1` | **目标桌面环境** | 视模式 | 循环切换 `gnome` → `dwm` → `both` → `none` |
| `2` | **Aero7 主题与基础资产** | 用户态 | 安装 GTK4/GTK3 主题、Aero7 图标、三套 XCursor 指针、壁纸、音效、字体/Fontconfig、`atlas`/`msstyles`/`byoa-dwm` 原件与共享 GSettings Schema |
| `3` | **Aero7 10 大原生 GTK4 应用** | 用户态 | 整体安装文件资源管理器、任务管理器（Win10 内部）、控制面板、照片查看器、计算器、记事本、运行、截图工具、桌面小工具、关闭 Windows（+ 字体查看器） |
| `4` | └─ **默认打开方式 (MIME) 与任务栏固定** | 用户态 | 仅在开启 `[3]` 时有效；关闭则仅安装应用与菜单项，不替换默认文件管理器/图片查看器/记事本 |
| `5` | **GDM Win7 登录界面叠加层** | `sudo` | 安装零特权系统扩展 `aero7-logon@aero7-theme` 与 GResource 覆盖层，首次注入自动保留不可变 `.aero7-backup` |
| `6` | **PotPlayer for Linux** | 用户态 | 安装独立 Qt6/`libmpv` 媒体播放器（同时兼容 GNOME 与 `aero7-dwm`） |
| `7` | ├─ **隔离 Python venv 安装 PySide6** | 用户态 | 若系统 Python 未检测到 `PySide6`，脚本会自动默认预选开启 |
| `8` | └─ **设为默认视频播放器** | 用户态 | 注册常见视频格式默认 MIME 关联 |
| `9` | **WGestures for Linux** | `sudo` | Mode A 最小权限安装 `wgestures-inputd` + udev 规则 + 用户守护进程 + GTK4 设置界面 |
| `b` | **资产构建模式**（仅源码仓库） | 用户态 | 循环切换「本地 Win7 原件融合」→「纯开源净室 `--no-byoa`」→「复用现有 `dist/`」 |
| `m` / `l` | 切换「安装 / 卸载」模式 / 切换中英文 | — | 卸载模式支持逐项取消或按 `a` 一键选中全部已安装模块 |
| `c` / `q` | 查看执行摘要与等价 CLI 并确认执行 / 退出 | — | 确认页会完整展示依赖检查结果与可复现命令行 |

### 3. 三条核心联动规则

1. **「仅自定义桌面 `aero7-dwm`」下的全局 GTK 主题策略（方案 B）**
   - 当目标桌面设为 `dwm` 时，**不会**安装或启用 `aero7-glass@aero7-theme` GNOME Shell 扩展，也**不会**修改 GNOME 的 `enabled-extensions`、`favorite-apps`、热角或 `Alt+Tab` 快捷键。
   - 若同时勾选「Aero7 主题与基础资产」（默认开启），脚本会写入全局 `~/.config/gtk-4.0/gtk.css`、`org.gnome.desktop.interface` 主题键并编译 `~/.local/share/glib-2.0/schemas` 共享 Schema，使 `aero7-dwm` 下的第三方 GTK 应用与 10 大原生应用同步获得完整 Aero7 外观与实时换色能力（回切原版 GNOME 时 GTK 应用也会保持该主题样式；如不希望影响 GNOME 下 GTK 外观，可取消勾选 `[2]` 或传 `--no-theme`）。
2. **WGestures 桌面自动联动**
   - 当目标桌面为 `gnome` 或 `both`：正常安装并启用 `wgestures-shell@wgestures-linux` GNOME Shell 轨迹扩展；
   - 当目标桌面为 `dwm`：自动向 `wgestures-linux/install.sh` 传入 `--no-gnome-ext`，跳过 GNOME Shell 扩展部署，直接通过 `aero7-dwm` 内置的 `$XDG_RUNTIME_DIR/aero7-dwm-wgestures.sock` IPC 渲染手势轨迹。
3. **最小权限提权边界**
   - 若勾选的全部模块均为用户态（例如 `gnome` + 主题 + 应用 + PotPlayer），全程**零 `sudo`**；
   - 仅当包含 `dwm`（系统默认路径）、`GDM` 或 `WGestures` 时，在确认后做一次 `sudo -v` 校验并仅对系统级步骤提权，源码构建（`build.py`）与 PotPlayer 安装始终严格在目标普通用户下执行。

---

## 四、高频场景命令行速查

所有交互选项均可直接通过非交互命令行参数复现（加 `-y` / `--yes` 跳过确认，加 `--dry-run` 仅预演）：

```bash
# 场景 1：在 GNOME 47-49 上安装完整 Aero7 桌面（零 sudo）
bash ./setup.sh --preset gnome --yes

# 场景 2：仅安装自定义桌面 aero7-dwm + 全局 GTK 主题 + 10 大应用 + PotPlayer + WGestures（不动 GNOME 扩展）
bash ./setup.sh --desktop dwm --with-theme --with-apps \
  --with-potplayer --potplayer-default --with-wgestures --yes

# 场景 3：GNOME + aero7-dwm 双会话全家桶 + GDM Win7 登录界面
bash ./setup.sh --preset both --with-gdm --yes

# 场景 4：仅在现有 GNOME 上应用 Aero7 主题与扩展，不安装 10 大原生应用
bash ./setup.sh --desktop gnome --with-theme --no-apps --yes

# 场景 5：不改动桌面与主题，仅安装 PotPlayer（带独立 venv 与默认视频关联）和 WGestures
bash ./setup.sh --desktop none --no-theme --no-apps \
  --with-potplayer --potplayer-venv --potplayer-default \
  --with-wgestures --yes

# 场景 6：纯开源净室模式构建并安装（跳过本地 local-assets/）
bash ./setup.sh --desktop gnome --with-theme --with-apps --no-byoa --yes
```

> **提示**：执行完桌面壳层、GDM 或 `aero7-dwm` 安装后，**注销并重新登录**即可生效；若同时安装了双桌面，可在 GDM 登录页面右下角齿轮菜单切换 `GNOME` 与 `Aero7 DWM (Win7 Glass)`。

---

## 五、选择性卸载与无损回滚

支持**交互式按项勾选卸载**（`bash ./setup.sh --uninstall`）与**精确命令行定向卸载**，不会误伤未选中的组件或系统既有配置：

```bash
# 仅卸载自定义桌面 aero7-dwm 与 WGestures（完整保留 GNOME 扩展、主题与 10 大原生应用）
bash ./setup.sh --uninstall --remove-aero7-dwm --remove-wgestures --yes

# 仅卸载 10 大原生应用并恢复系统默认 MIME（保留主题与 GNOME 扩展）
bash ./setup.sh --uninstall --remove-apps --yes

# 仅还原 GDM 原始登录界面
bash ./setup.sh --uninstall --restore-gdm --yes

# 卸载 PotPlayer 与 WGestures，并彻底清理两者的用户配置文件
bash ./setup.sh --uninstall --purge-potplayer --purge-wgestures --yes

# 一键完整回滚本机全部已安装的 Aero7 与伴生组件
bash ./setup.sh --uninstall --all --yes
```

- **配置默认保留**：`--remove-potplayer` 与 `--remove-wgestures` 默认保留 `~/.config/potplayer-linux` 与 `~/.config/wgestures-linux`；只有显式传入 `--purge-potplayer` / `--purge-wgestures` 才会删除个人配置。
- **GDM 跨版本安全保护**：如果上游 `dnf upgrade gnome-shell` 已替换原始 `gnome-shell-theme.gresource`，默认跳过过期备份覆写以防破坏新版 GNOME Shell；仅在确需强制覆盖时使用 `--force-gdm`。

---

## 六、完整命令行参数表

### 1. 通用选项

| 参数 | 说明 |
| :--- | :--- |
| `--install` | 安装或更新所选组件（默认模式） |
| `--uninstall` | 选择性卸载 / 无损回滚模式 |
| `--status` | 检测并输出本机 7 个组件的当前安装状态后退出 |
| `--preset <name>` | 应用预设：`gnome` \| `dwm` \| `both` \| `companions`（可与后续单模块参数叠加覆盖） |
| `--user <username>` | 指定目标桌面用户（默认自动识别 `SUDO_USER` 或当前用户） |
| `--lang <zh\|en\|auto>` | 界面语言（默认 `auto`，原生 TTY 自动切 `en`） |
| `-y`, `--yes` | 非交互模式，跳过确认提示直接执行 |
| `--dry-run` | 仅打印执行摘要、依赖预检与实际命令，不修改系统 |
| `-h`, `--help` | 显示帮助信息 |

### 2. 安装模块选项

| 参数 | 说明 |
| :--- | :--- |
| `--desktop <mode>` | 目标桌面：`gnome`（默认）\| `dwm` \| `both` \| `none` |
| `--with-theme` / `--no-theme` | 安装 / 跳过 Aero7 主题、字体、图标、指针、壁纸、音效与共享 Schema |
| `--with-apps` / `--no-apps` | 安装 / 跳过 Aero7 10 大原生 GTK4 应用（整体模块） |
| `--with-default-mime` / `--no-default-mime` | 注册 / 跳过 10 大原生应用默认 MIME 关联与任务栏固定 |
| `--with-gdm` / `--no-gdm` | 安装 / 跳过 GDM Win7 登录界面叠加层（需 `sudo`） |
| `--with-potplayer` / `--no-potplayer` | 安装 / 跳过 PotPlayer for Linux |
| `--potplayer-venv` / `--no-potplayer-venv` | 为 PotPlayer 创建 / 跳过隔离 Python venv 并安装 PySide6 |
| `--potplayer-default` / `--no-potplayer-default` | 将 PotPlayer 设为 / 不设为默认视频播放器 |
| `--with-wgestures` / `--no-wgestures` | 安装 / 跳过 WGestures for Linux（需 `sudo`） |
| `--wgestures-no-gnome-ext` | 强制 WGestures 跳过 GNOME Shell 扩展（`--desktop dwm` 自动启用） |

### 3. 构建与自定义路径选项

| 参数 | 说明 |
| :--- | :--- |
| `--no-byoa` | 使用纯开源净室模式构建 `dist/`（忽略 `local-assets/`） |
| `--skip-build` | 跳过 `src/scripts/build.py`，直接复用已有 `dist/` |
| `--aero7-dwm-src <dir>` | 指定 `aero7-dwm` 源码目录 |
| `--aero7-dwm-prefix <dir>` | `aero7-dwm` 二进制安装前缀（默认 `/usr/local`） |
| `--aero7-dwm-sysdir <dir>` | `aero7-dwm` 会话与 XDG Portal 描述符前缀（默认 `/usr`） |
| `--wgestures-prefix <dir>` | WGestures 安装前缀（默认 `/usr/local`） |

### 4. 卸载选项（配合 `--uninstall`）

| 参数 | 说明 |
| :--- | :--- |
| `--all` | 自动选中本机全部已安装的 Aero7 与伴生组件执行完整回滚 |
| `--remove-gnome-ext` | 卸载 Aero7 GNOME Shell 扩展并恢复系统默认扩展/快捷键 |
| `--remove-theme` | 卸载 Aero7 主题与基础资产，还原原始 GTK CSS 备份并重置界面 GSettings |
| `--remove-apps` | 卸载 10 大原生 GTK4 应用并还原默认 MIME 关联 |
| `--restore-gdm` | 还原 GDM 原始登录界面并清理系统级 LogonUI 资源（需 `sudo`） |
| `--force-gdm` | 跨 GNOME Shell 版本强制还原 GDM 备份 |
| `--remove-aero7-dwm` | 卸载 `aero7-dwm` 二进制、会话入口与隔离 Portal 描述符 |
| `--remove-potplayer` / `--purge-potplayer` | 卸载 PotPlayer（`--purge-potplayer` 同时删除用户配置与缓存） |
| `--remove-wgestures` / `--purge-wgestures` | 卸载 WGestures（需 `sudo`；`--purge-wgestures` 同时删除用户配置） |

---

## 七、常见问题排查（FAQ）

1. **安装完成后桌面样式或任务栏没有立刻变化？**
   - GNOME 47–49 Wayland 会话加载新的 Shell ESM 扩展模块或切换至 `aero7-dwm` 均需要**注销并重新登录**；如果同时启用了 `aero7-dwm`，请在 GDM 登录界面右下角齿轮菜单选择 `Aero7 DWM (Win7 Glass)`。
2. **依赖预检提示缺少 `PySide6`（勾选 PotPlayer 时）？**
   - 无需污染系统 Python：在交互菜单勾选 `[7]` 或命令行追加 `--potplayer-venv`，脚本会自动在 `~/.local/share/potplayer-linux/venv` 创建隔离虚拟环境并安装 `PySide6`。
3. **依赖预检提示缺少 `cargo` / `gcc` / `glib-compile-resources`？**
   - 脚本会按所选模块直接输出对应的 `sudo dnf install -y ...` 命令；安装完缺失工具包后重新执行同一条命令即可（若机器上已有编译好的 `aero7-dwm/target/release/aero7-dwm`，则无需安装 `cargo`）。
4. **在离线发行包里运行 `setup.sh` 看不到 `aero7-dwm` / `PotPlayer` / `WGestures`？**
   - `aero7-glass-suite-<ver>-almalinux10.tar.gz` 仅包含 Aero7 主套件核心产物，因此会自动隐藏未打包的独立子项目；如需一站式安装全部伴生项目，请在完整源码仓库根目录执行 `./setup.sh`（或单独运行各子项目的 RPM / 安装脚本）。
5. **通过 SSH 无交互终端运行 `./setup.sh` 报错退出？**
   - 在无 TTY 的自动化脚本或 CI 管道中，请显式传入命令行参数与 `--yes`（或 `--dry-run`），不要省略参数直接调用交互菜单。
