# `aero7-dwm v1.0.0`（GA）发行说明（Release Notes）

- **版本号**：`v1.0.0`（**Milestone GA — 精简 2A 自研 Windows 7 DWM Wayland 合成器日用生产级发布**）
- **发布日期**：2026-12-17
- **目标平台**：AlmaLinux 10.3 / EL10（AlmaLinux 10 / Rocky Linux 10 / CentOS Stream 10）与 Fedora 41–43（双会话共存：原生 GNOME Shell 47–49 + 独立 `aero7-dwm` Wayland 会话）
- **开源许可**：`GPL-3.0-or-later`（**100% 开源净室 Clean-Room 发行**，零微软二进制/字体/图标/音频素材、零测试凭据）
- **架构决策与规范**：[ADR-0004（双会话共存、方案 I 内置模块化壳层与授权跨仓协议桥接）](adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md) ｜ [ADR-0003（100% 整数物理缩放 + Win7 125% UI 标尺 + 5 档清晰字号）](adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md) ｜ [ADR-0001（核心视觉锁 L1–L5）](adr/0001-architecture-and-design-locks.md)
- **关联文档**：[aero7-dwm/ROADMAP.md](../aero7-dwm/ROADMAP.md) ｜ [WIN7_AERO_COVERAGE_MATRIX.md](WIN7_AERO_COVERAGE_MATRIX.md) ｜ [PERFORMANCE_LOG.md](PERFORMANCE_LOG.md) ｜ [packaging/README.md](../packaging/README.md)

---

## 一、`aero7-dwm v1.0.0` GA 里程碑核心能力总览

`aero7-dwm` 是基于 **Rust + Smithay 0.7** 构建的 Windows 7 DWM 风格原生 Wayland 合成器，与主线 GNOME 49 Aero7 套件在 GDM 登录屏并列共存，彻底突破 GNOME/Mutter 的平台限制，将 Windows 7 Aero Glass 有效保真度推升至 **`98.07%`**（GNOME 49 主线为 `96.19%`）。

### 1. 物理反演级真双 Pass FBO 毛玻璃与原生 `aero_dwm_v1` 协议
- **自底向上 3-Pass Dual-Kawase 离屏 FBO 金字塔**：每个玻璃窗口与 Superbar 均实时折射壁纸与所有下层动态窗口（含 3D OpenGL/XWayland 窗口），彻底消除自模糊回环与双框重叠。
- **Win7 SP1 逐通道光学物理校准**：采用实测反演公式 $I = B_{\text{frost}} \odot (1 - \alpha_{\text{rgb}}) + T \odot \alpha_{\text{rgb}}$，在裸金属 NVIDIA GTX 750 Ti（`2560×1440 @ 74.598Hz`）实机对标 Win7 SP1 光学标定真源，**激活态最大通道透射误差 `0.05%`（均 $\alpha$ 误差 `0.00%`）**、**失焦态最大透射误差 `0.09%`（均 $\alpha$ 误差 `0.08%`）**。
- **`aero_dwm_v1` 扩展玻璃协议 + 10 大原生 GTK4 应用贯通**：支持 `DwmExtendFrameIntoClientArea`（突破 GNOME `OOS-01` 边界，支持 `75px` 连续导航栏玻璃与 `(-1,-1,-1,-1)` Sheet-of-Glass）与 `<16ms` 实时调色广播；通过纯 stdlib 零 pip `src/apps/common/aero7_dwm_bridge.py` 自动为 10 大原生 GTK4 应用（资源管理器、控制面板、Win10 内部锁任务管理器等）开启真连续毛玻璃，而在 GNOME 49 下静默退避零回归。
- **零降载 5 窗同拖 & 硬件 3D 动效**：5 窗口并发持续移动且全开多 Pass FBO 毛玻璃实测 **`73.86 FPS`**（GPU `20%`、VRAM `326 MiB`）；原生 75fps GPU 窗口开闭/最大化/Snap 动效、225ms/1000ms 三联键余晖、64 窗 LRU 实时缩略图缓存与硬件 3D 透视 Flip 3D（`Super+Tab`）。

### 2. 方案 I 合成器内模块化 Win7 桌面壳层与系统服务闭环
- **完整 Win7 Superbar**：三合并模式、未运行 M17.3 微边框固定位与 Hot-Track 光晕、多窗 2/3 层叠片、按钮拖拽重排、进度条/提醒闪烁、悬停多窗实时 GPU **Aero Peek 缩略图栏**（含猩红 `×` 关闭、MPRIS 控制与 `Win+Space` 线框透视）、右键 Jump List（解析 `recently-used.xbel`）与任务栏右键菜单（层叠/堆叠/并排/自动隐藏/38px 小图标/底顶双边停靠）。
- **5 语言双栏开始菜单 & 经典切换器**：XDG `.desktop` 索引、实时交互搜索、折叠「所有程序」分类树、73px 水晶头像框（`~/.face`）、拆分关机菜单；内置经典 2D 毛玻璃 `Alt+Tab` 与 1:1 `882×186` 四卡 `Win+P` 投影切换。
- **真实壁纸管线、桌面图标与五大毛玻璃飞出**：`OnceLock` `libgdk_pixbuf-2.0.so.0` GPU 壁纸与幻灯片池、Win7 系统图标与 `~/Desktop` 网格吸附/框选/右键菜单；零 pip `aero7-dwm-dbus-bridge`（严格 `Gio.BusNameOwnerFlags.NONE` 绝不抢占 GNOME 总线名）驱动 SNI 系统托盘溢出、PipeWire `wpctl` 音量混音、NetworkManager `nmcli` 网络列表、模拟表盘时钟/月历、电源方案/操作中心与 Win7 淡黄圆角气泡通知。
- **原生安全锁屏与 WGestures 无缝联动**：独立 `ext-session-lock-v1` + `libpam.so.0` 客户端 `/usr/local/bin/aero7-dwm-lock`（零窗口泄漏解锁）；内置 WGestures Contract 2 Unix Socket 与 75Hz 原生手势轨迹渲染，与 `wgestures-linux` 保持零反向耦合。

### 3. 第三方生态协议完备、Portal 闭环与硬件 Direct Scanout
- **28 项 Wayland 全局协议实时在线 + Rootless XWayland `24.1.9`**：含 `zwp_input_method_manager_v2` + `zwp_text_input_manager_v3`（Fcitx5 / IBus 中文输入法候选框防超栏定位）、`zxdg_exporter_v2` / `zxdg_importer_v2`（`xdg-foreign-v2`）、双向 Wayland↔X11 剪贴板/主选区与 DnD 图标、`linux-drm-syncobj-v1` Explicit Sync、`ext-session-lock-v1`、`ext-idle-notify-v1`、`zwp-pointer-constraints-v1`、`zwp-relative-pointer-v1`、`wp-fractional-scale-v1`（锁定 `1.0×`）、`zwlr-layer-shell-v1` 与完整 X11 `_NET_WM_WINDOW_TYPE` / 全屏处理。
- **`xdg-desktop-portal-aero7` 零 pip 闭环**：合成器按需 GLES 3.2 `ExportMem::copy_texture` GPU 离屏回读（5 连拍 2K 实测 `+0 KiB` RSS / `+0 MiB` VRAM 零泄漏）+ 纯 Python 无损 PNG 编码器，提供 `Screenshot`、`PickColor`、`ScreenCast`、GTK4 `FileChooser` 与实时 `Settings`；EL10 描述符隔离于 `UseIn=Aero7DWM`（其余委托 `gtk`，**绝不触碰** `gnome-portals.conf`）。
- **硬件全屏 Direct Scanout & 烤机稳定性**：`Win+F11` / `Alt+Enter` / 客户端全屏走 `FrameFlags::ALLOW_PRIMARY_PLANE_SCANOUT` 主平面零拷贝直出（遇原子拒接自动安全回退）；事件驱动损伤跳过实现静态桌面 **`0% GPU / P8 / 233 MiB VRAM`**，6 路异构应用烤机稳态 RSS 漂移仅 **`0.236%`**、峰值显存 **`340.0 MiB`**、0 崩溃。

---

## 二、裸金属 GTX 750 Ti GA 实测验收摘要（`2560×1440 @ 74.598Hz`）

| 验收门禁 | 实测指标 | GA 标准 | 状态 |
| :--- | :--- | :--- | :---: |
| **Win7 SP1 光学误差（激活 / 失焦）** | **`0.05%`（均α `0.00%`） / `0.09%`（均α `0.08%`）** | `< 3.0%` | **PASS** |
| **Win7 Aero Glass 有效保真度** | **`98.07%`**（突破 `OOS-01`，GNOME 49 为 `96.19%`） | `≥ 98.0%` | **PASS** |
| **5 窗同时拖动零降载帧率** | **`73.86 FPS`**（全 FBO 模糊，`20% GPU` / `326 MiB VRAM`） | 满刷零降载 | **PASS** |
| **静态桌面空闲功耗** | **`0% GPU` / `P8` / `233 MiB VRAM`**（`98.9%` 损伤跳过） | `< 2% GPU` | **PASS** |
| **6 路异构烤机（`aero7-dwm-soak`）** | RSS 漂移 **`0.236%`** · 峰值 VRAM **`340.0 MiB`** · `0` 崩溃 | `< 5%` / `< 450 MiB` | **PASS** |
| **全屏 Direct Scanout** | `ALLOW_PRIMARY_PLANE_SCANOUT` 零原子拒接（`direct_scanout_frames=2`） | 硬件直出 | **PASS** |
| **全仓自动化测试与预检** | Rust `80/80` (0 警) · Linux Python `55/55` · GA POSIX 沙箱 `6/6` · WGestures `94/94` · EL10 `rpmspec` 0 错 | 100% 全绿 | **PASS** |

---

## 三、安装、升级与对称无损回滚

### 方式 A：通过主套件安装器对称启用双会话（推荐）
```bash
# 1. 构建主套件与 aero7-dwm Release 二进制
python3 src/scripts/build.py
cargo build --release --bins --manifest-path aero7-dwm/Cargo.toml

# 2. 对称安装 GNOME 主套件 + aero7-dwm 独立 Wayland 会话（GNOME 49 与 gnome-portals.conf 零影响）
sudo bash src/scripts/install.sh --user "$USER" --with-aero7-dwm
# 如同时需要 GDM 登录界面：加 --with-gdm

# 3. 注销至 GDM 登录屏，在右下角齿轮菜单即可自由切换「GNOME」与「Aero7 DWM (Win7 Glass)」

# 4. 对称完整回滚（仅清理 11 项 aero7-dwm 文件，绝不破坏 GNOME）
sudo bash src/scripts/uninstall.sh --user "$USER" --remove-aero7-dwm
```

### 方式 B：EL10 / Fedora 原生 RPM 打包（`packaging/aero7-dwm.spec`）
```bash
# 使用标准 rpmbuild 构建架构原生 RPM（含 %check 全量 Rust + Python 测试）
rpmbuild -ba \
  --define "dwm_version 1.0.0" \
  --define "dwm_release 1" \
  packaging/aero7-dwm.spec
```

### 方式 C：可选 4 小时完整维护窗烤机复核
```bash
sudo /usr/local/bin/aero7-dwm-soak --duration-secs 14400 --protect-services "<svc1>,<svc2>"
```
