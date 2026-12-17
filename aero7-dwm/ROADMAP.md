# `aero7-dwm` 正式开发路线图（精简 2A — Master Roadmap）

> **当前基线**：**`v2.4.0`（M-DWM-4 GA + M-DWM-5 + M-99 + ADR-0005 + 第 4 轮攻坚：真零拷贝 75Hz `CThumbnailVisual` / 异构多屏分键 + 动态 8→16 槽模糊池 / 跨应用 Wayland `wl_data_device` 桌面双向拖放）** ｜ **更新日期**：2026-12-17  
> **架构锁依据**：[ADR-0004](../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md)（L13–L16 + **方案 I：合成器内模块化 Rust 壳层 + 共享 22 MiB FBO**）、[ADR-0003](../docs/adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)（L10–L12）、[ADR-0005](../docs/adr/0005-win7-original-ui-asset-reuse-and-git-isolation.md)（L17–L18）  
> **目标平台**：裸金属 **AlmaLinux 10.3**（`Rust 1.97.1` / `Smithay 0.7+` / `GLES 3.2` / `XWayland 24.1.9` / **NVIDIA GTX 750 Ti `580+`** @ `2560×1440 @ 74.6Hz` Scale `1.0`）  
> **关联文档**：[../ROADMAP.md](../ROADMAP.md) ｜ [../docs/DEVELOPMENT_CHARTER.md](../docs/DEVELOPMENT_CHARTER.md) ｜ [../docs/PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)

---

## 一、已完结 PoC 基线（PoC-0 → PoC-3，Go/No-Go：Strong Go）

| 阶段 | 状态 | 核心交付与裸金属实测基线（`2560×1440 @ 74.598Hz` / GTX 750 Ti） |
| :--- | :---: | :--- |
| **PoC-0** | `✅ 已完成 (3e2cec6)` | Smithay 0.7 双后端（Nested Winit + Bare-Metal DRM/KMS）、`nvidia-drm_gbm.so` + `Xrgb8888` + `linux-drm-syncobj-v1` Explicit Sync、GDM 共存会话；实测 **`74.625 FPS`**、`225 MiB` VRAM、`5%` GPU。 |
| **PoC-1** | `✅ 已完成 (3e2cec6)` | 自底向上 3-Pass Dual-Kawase FBO 真毛玻璃、Win7 SP1 非对称 RGB 透射光学、原生 SSD、`aero_dwm_v1` 协议 + `aero7-dwm-demo`（94px 无缝连续玻璃）、`OnceLock` Pango/Cairo 白光晕标题；实测 **`74.50 FPS`**、`235 MiB` VRAM、`13%` GPU。 |
| **PoC-2** | `✅ 已完成 (3e2cec6)` | 75fps GPU DWM 窗口动效（`175ms` 开 / `200ms` 最大化与 Snap / `210ms` 最小化 / `225ms+1000ms` 三联键余晖）、8 向 SSD 缩放、64 窗 LRU 缩略图缓存（`512×320`）、硬件 3D 透视 Flip 3D（`74.397 FPS`）、交互式玻璃 Superbar + 双栏开始菜单（`74.599 FPS`, `215 MiB` VRAM）。 |
| **PoC-3** | `✅ 已完成 (3e2cec6)` | Rootless XWayland `24.1.9` + `X11Wm` + 双向剪贴板、`text-input-v3`、`wlr-layer-shell`、`xdg-activation`、`primary-selection`、`viewporter`；6 路异构应用同屏压测 **`74.36 FPS`**、`glxgears 74.598 FPS`、整机显存 **`297 MiB / 2048 MiB`**、GPU **`12%`**、`9/9` 单元测试全绿。 |

---

## 二、目标架构与已锁定设计（ADR-0004）

- **壳层进程形态（方案 I 已锁定）**：Superbar、Jump List、Aero Peek 缩略图栏、开始菜单、桌面图标层、系统托盘 SNI、音量/网络/时钟/操作中心/`Win+P` 飞出面板与气泡通知均作为 `aero7-dwm` Workspace 内的模块化 Rust `shell/` 引擎运行，直读合成器内存 `GlesTexture` 与共享 `22 MiB` Dual-Kawase 模糊金字塔，实现零跨进程拷贝、零锚点抖动与 `< 16ms` 弹出响应（同时保留 `zwlr_layer_shell_v1` 兼容外部浮层）。
- **Workspace 演进拓扑**：
  - `crates/aero7-dwm-protocol/`：`protocols/aero_dwm_v1.xml` 共享协议与 `wayland-scanner` 生成绑定；
  - `crates/aero7-dwm/`：核心合成器（`backend/`、`wm/`、`protocols/`、`render/`、`shell/`、`input/`、`xwayland/`、`config/`）；
  - `scripts/xdg-desktop-portal-aero7.py` + `packaging/{aero7.portal,aero7dwm-portals.conf,org.freedesktop.impl.portal.desktop.aero7.service}`（Phase 3）：零 pip 依赖 `xdg-desktop-portal-aero7`（实时 GPU `ExportMem` 无损截屏/取色、ScreenCast、Win7 GTK4 文件框、Settings 联动，其余委托 `gtk` 且零触碰 `gnome-portals.conf`）；
  - `../src/apps/common/aero7_dwm_bridge.py`（Phase 1，L14 授权）：纯标准库零 pip 依赖 `ctypes` `libwayland-client.so.0` 探测桥接，在 `aero7-dwm` 下为全部 10 大原生 GTK4 应用开启真双 Pass 导航栏玻璃延展与原生窗口标志，在 GNOME 49 下静默无操作零回归。

---

## 三、正式四阶段里程碑（M-DWM-0 → M-DWM-4）

> **推进纪律**：每期严格执行 **Gate 0（契约冻结 + Win7 SP1 Oracle 基线取证）→ 文件互斥并行 Track → Gate 1（`dwm_preflight.py` + `cargo test` + 主线 `preflight.py --strict-i18n` + 裸金属 GTX 750 Ti `tty3` KMS 实测 + `docs/PERFORMANCE_LOG.md` 留痕）**。

### M-DWM-0：收口、立项治理与 Workspace 奠基 — `✅ 全部完成（2026-12-16）`

- [x] **M-DWM-0.1**：PoC-0～PoC-3 审阅加固（`Cargo.lock`、`.gitattributes` LF、0 `.unwrap()`、`dwm_ops.ps1` base64/PID-1 KMS）并独立提交（`3e2cec6`）。
- [x] **M-DWM-0.2**：正式落盘 [ADR-0004](../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md)（L13–L16 + 方案 I）、修订 [DEVELOPMENT_CHARTER.md](../docs/DEVELOPMENT_CHARTER.md) 与 [../ROADMAP.md](../ROADMAP.md)，并独立提交 GNOME 主线 M19–M24（`9d7d94b`）。
- [x] **M-DWM-0.3（Alpha 前置解耦）**：重构为 Cargo Workspace（`crates/aero7-dwm-protocol` + `crates/aero7-dwm`），将原 `state.rs`（`1,314L`）拆解为 `wm/`、`protocols/`、`shell/`、`render/`、`backend/`（`state.rs` 降至 `573L`，全 Workspace 28 文件均 `< 950L`），并同步更新 `dwm_preflight.py`、`rs_outline.py` 与 `dwm_ops.ps1`。

---

### M-DWM-1（Milestone Alpha）：渲染引擎产品化、10 大原生应用贯通与壳层骨架 — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通过（2026-12-16）`

> **实测验收摘要**：`cargo test --workspace --offline` **`42/42` 全绿（0 警告）**、`cargo build --release --bins` **0 警告**；裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`）空闲态 **`0% GPU / P8 / 202–230 MiB VRAM`**（`idle_skipped=517–608`）；10 大原生 GTK4 应用经纯 stdlib `ctypes` `aero7_dwm_bridge.py` 实机贯通 `aero_dwm_v1`（Explorer/Control Panel `75px` 无缝真毛玻璃导航栏实时折射背后真实 BYOA 壁纸与 74.6Hz `glxgears`），GNOME 49 实机验证 `is_dwm_available() == False` 零回归且 `verify` `failures=0`，详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **Track A1（合成器加固与损伤追踪）**：
  - 落地事件驱动 `DamageController` 空闲跳过（实测空闲 GPU **`0% / P8`**，动态期满刷 `74.6Hz`）；
  - 落地 **`ext-session-lock-v1`**（独占锁屏渲染与输入隔离）、`ext-idle-notify-v1`、`zwp_pointer_constraints_v1`、`zwp_relative_pointer_v1`、`wp_fractional_scale_v1`（锁定 `1.0x`）、`unconstrain_popup` 级联菜单防裁切与多显示器水平拓扑/热插拔重排。
- [x] **Track A2（10 大原生 GTK4 应用 `aero_dwm_v1` 全面贯通 — L14）**：
  - 新建纯 stdlib 零 pip 依赖的 `src/apps/common/aero7_dwm_bridge.py`（`ctypes` `libwayland-client.so.0` + 隔离注册表队列 + `PyCapsule` 类型校验 + `MockDwmBackend` SPI），并在 `Aero7AppWindow` / `Aero7DialogWindow` / `aero7_chrome.css` 接入自动探测与无双染覆盖；
  - 裸金属实测 Explorer / Control Panel `75px` 连续导航栏真双 Pass 毛玻璃、TaskMgr（严守 Win10 六标签锁）及全部附件 `36px` 玻璃框、Gadgets 透明模糊标志；GNOME 49 实机 `is_dwm_available() == False`、`preflight.py --strict-i18n` `0 err / 0 warn`、`verify` `failures=0`。
- [x] **Track A3（真实壁纸管线、桌面图标与 5 语言/配置互通）**：
  - 新建 `render/wallpaper.rs`（`OnceLock` `libgdk_pixbuf-2.0.so.0` 解码真实 PNG/JPG/BYOA 壁纸上传 GPU 纹理并直通 `blur.rs` 折射，发现 `38` 张主题壁纸幻灯片池，支持 Fill/Fit/Stretch/Tile/Center）；
  - 新建方案 I 模块 `shell/desktop.rs`（Win7 系统图标 + `~/Desktop` 扫描、ADR-0003 近正方形等粗边框、框选/拖拽网格吸附/双击启动/桌面右键菜单）、`shell/i18n.rs`（5 语言完整字典）与 `shell/settings.rs`（GSettings + TOML 实时监听 + `<16ms` `colorization_changed` 广播与着色器实时着色）。
- [x] **Track A4（自动化单测金字塔与实机验收）**：
  - Rust Workspace 单元测试扩充至 **`42/42`**（`36` + `6` protocol）+ 新增 `tests/test_m_dwm1_alpha_bridge.py`（9/9）与 124/124 原生应用回归全绿；完成 4 组裸金属 `2560×1440` 无损 KMS 抓图视觉终验。

---

### M-DWM-2（Milestone Beta）：完整 Win7 日用桌面壳层与系统服务闭环 — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通过（2026-12-16）`

> **实测验收摘要**：`cargo test --workspace --offline` **`76/76` 全绿（0 警告）**、`cargo build --release --bins` **0 警告**、`aero7-dwm/tests`（Linux `AF_UNIX`）**`20/20` 全绿**、`wgestures-linux` **`66/66 + 28/28` 全绿**、`dwm_preflight.py` 与 `preflight.py --strict-i18n` 双双 **`0 err / 0 warn`**；裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`）六场景无损 KMS 实证全部 Beta 功能与 **`0% GPU / P8 / 233 MiB VRAM`**（`idle_skipped=603`），详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **Track B1（Superbar 完全体）**：新建 `shell/taskbar_state.rs` + 重构 `shell/superbar.rs`（复用 `shell/cairo_util.rs`），落地三合并模式（始终/满时/从不）、未运行固定图标 M17.3 左右微边框与 Hot-Track 悬停光晕、多窗 2/3 层叠片、按钮拖拽重排、任务栏进度条与橙色提醒、悬停真多窗 **Aero Peek 缩略图栏**（实时 GPU 纹理 + 最小化保活 + 猩红 `×` 关闭 + 全屏线框透视 + MPRIS 媒体控制）、右键 Jump List（解析 `recently-used.xbel` 最近文件 + 固定/新窗口/关闭）与任务栏右键菜单（层叠/堆叠/并排/锁栏/自动隐藏/38px 小图标/底顶双边停靠）。
- [x] **Track B2（开始菜单完全体 + 全量 Win7 快捷键 + `Alt+Tab` / `Win+P`）**：新建 `shell/start_menu.rs`（XDG `.desktop` 5 语言应用索引、交互式实时搜索框、折叠 `所有程序` 分类树、73px 双晶头像框加载 `~/.face`、拆分关机按钮与电源子菜单）与 `shell/switchers.rs`（经典 2D 毛玻璃实时缩略图 `Alt+Tab` + 1:1 `882×186` 四卡毛玻璃 `Win+P` 投影模式）；完整接线 `Win+1..9`、`Win+Home` Aero Shake、`Win+Space` 键盘 Aero Peek 线框、`Win+E/R/L/D/M/Shift+M/Pause` 与 `Win+Ctrl+Tab`。
- [x] **Track B3（系统托盘 SNI + 四大毛玻璃飞出面板 + 通知气泡）**：新建零 pip 依赖 `scripts/aero7-dwm-dbus-bridge.py`（`Gio.BusNameOwnerFlags.NONE` 严守不抢占 GNOME 49 总线名，实现 `org.kde.StatusNotifierWatcher`、`org.freedesktop.Notifications`、MPRIS、`/usr/bin/wpctl`、`/usr/bin/nmcli`、`upower`/sysfs 与 `canberra-gtk-play`）、`shell/dbus_bridge.rs` 与 `shell/flyouts.rs`（托盘溢出弹出、音量混音滑轨、网络列表、模拟表盘时钟+交互月历、操作中心/电源方案与 Win7 淡黄圆角气泡通知，5 语言 100% 齐平）。
- [x] **Track B4（Win7 锁屏、会话守护集成与 `wgestures-linux` 适配）**：新建原生 `ext-session-lock-v1` + `OnceLock` `libpam.so.0` 锁屏客户端 `bin/aero7_dwm_lock.rs`（`/usr/local/bin/aero7-dwm-lock`，实机加载 `aero7-logon.png` 与品牌水印，安全锁屏并零泄漏解锁）；落地 `packaging/aero7-dwm-session`（同步 `systemd --user` / D-Bus / Polkit / `Aero7-Sounds`）与更新 `aero7-dwm.desktop`；落地合成器端 `shell/wgestures_ipc.rs`（Contract 2 Unix Socket + 75Hz 原生手势轨迹渲染）并在 `wgestures-linux` 新增零反向耦合 `UnixShellBridgeClient` SPI 后端。

---

### M-DWM-3（Milestone RC）：第三方生态深度适配、Portal 闭环与全屏直出/烤机压测 — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通过（2026-12-16）`

> **实测验收摘要**：`cargo test --workspace --offline` **`80/80` 全绿（0 警告）**、`cargo build --release --bins` **0 警告**、`aero7-dwm/tests`（AlmaLinux 10.3 Python 3.12 真 `AF_UNIX` + `bash -n`）**`55/55` 全绿**、`wgestures-linux` **`94/94` 全绿**、`dwm_preflight.py` 与 `preflight.py --strict-i18n` 双双 **`0 err / 0 warn`**；裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`）线缆实测 28 项 Wayland 全局协议（含 `input-method-v2` / `text-input-v3` / `xdg-foreign-v2`）、`xdg-desktop-portal-aero7` 实时 GPU 回读 2K 正向无损截屏 + 5 连拍 `+0 KiB / +0 MiB` 零泄漏、全屏 `ALLOW_PRIMARY_PLANE_SCANOUT` 硬件直出（`direct_scanout_frames=2`）及 6 路异构应用烤机 PASS（稳态 RSS 漂移 **`0.236%`**、峰值 VRAM **`340.0 MiB`**、FD `128→124`、0 崩溃、5/5 受保护在线服务零波动），详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **Track C1（中文输入法全链路与剪贴板/拖放/X11 `NET_WM` 完备）**：在合成器内落地 `zwp_input_method_manager_v2` (`InputMethodHandler`) + `zwp_text_input_manager_v3` 双向焦点同步与 `zwp_input_popup_surface_v2` 候选框防超栏渲染、`zxdg_exporter_v2` / `zxdg_importer_v2`（`xdg-foreign-v2` 跨进程模态父子绑定）、Wayland↔X11 双向 `Clipboard` + `Primary` 剪贴板同步、`ClientDndGrabHandler` 拖放实时图标跟随、完整 X11 `_NET_WM_WINDOW_TYPE` / `_NET_WM_STATE_FULLSCREEN` 处理，以及 `aero7-dwm-session` 自动配置 Wayland IME 环境变量与 `fcitx5` / `ibus-daemon` 启动清理。
- [x] **Track C2（`xdg-desktop-portal-aero7` 录屏、截图、取色、文件框与 Settings 闭环）**：在合成器侧落地非阻塞 `PortalIpcServer`（`$XDG_RUNTIME_DIR/aero7-dwm-portal.sock`）与按需零空闲开销 GLES 3.2 `ExportMem::copy_texture` GPU 离屏回读（`render/capture.rs`）；落地零 pip 依赖 `/usr/local/bin/xdg-desktop-portal-aero7`（内置纯 stdlib 零依赖无损 PNG 编码器、`Screenshot` / `PickColor` / `ScreenCast` / GTK4 `FileChooser` / `Settings` 实时轮询变更通知，严守 `BusNameOwnerFlags.NONE`）及 3 份 EL10 隔离 Portal 描述符（`UseIn=Aero7DWM`，`default=gtk`，零修改 `gnome-portals.conf`）。
- [x] **Track C3（全屏 Direct Scanout & 裸金属烤机压测底座）**：落地真正无边框全屏切换（`Win+F11` / `Alt+Enter` / `xdg_toplevel::set_fullscreen` / X11 `_NET_WM_STATE_FULLSCREEN`）与 `DrmCompositor::FrameFlags::ALLOW_PRIMARY_PLANE_SCANOUT` 主平面直出快路径（带自动合成安全回退）；落地可复用 `/usr/local/bin/aero7-dwm-soak`（默认 4 小时 `14400s`，支持 CLI 加速与受保护服务只读巡检、自动 `chvt 2` 保护陷阱与内置 Python 门禁分析器 `samples.csv` / `summary.json`），完成 6 路异构应用加速烤机全项 PASS（`0.236%` RSS 漂移 / `340 MiB` VRAM / 0 崩溃；4 小时满时程可在维护窗口直接运行 `aero7-dwm-soak --duration-secs 14400` 复核）。

---

### M-DWM-4（Milestone GA）：`aero7-dwm v1.0.0` 日用生产级发布与视觉终验 — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通过（2026-12-17）`

> **实测验收摘要**：`aero7-dwm v1.0.0` GA 达成 **Win7 SP1 光学误差激活 `0.05%` / 失焦 `0.09%`**（`< 3%` 门禁）、**5 窗同拖全 FBO 模糊 `73.86 FPS`**（`20% GPU / 326 MiB VRAM`，零降载）、**有效覆盖率 `98.07%`**（突破 `OOS-01`，`≥ 98%` 门禁）；`cargo test --workspace --offline` **`80/80`（0 警）**、Linux Python `55/55`、GA POSIX 安装/回滚沙箱 **`6/6`（0 跳）**、EL10 `rpmspec -q packaging/aero7-dwm.spec` 0 错、`dwm_preflight.py` 与 `preflight.py --strict-i18n` 双双 **`0 err / 0 warn`**，详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md) 与 [RELEASE_NOTES_aero7_dwm_v1.0.md](../docs/RELEASE_NOTES_aero7_dwm_v1.0.md)。

- [x] **Track D1（Win7 SP1 双机全量光学 & 60fps 动效终验）**：升级 `AERO_GLASS_FRAME_TEX_SHADER` 落地 Win7 SP1 逐通道光学物理反演公式与 `aero7-dwm-demo --sheet-of-glass`；裸金属 GTX 750 Ti 实测激活态透射误差 **`0.05%`**（均 α 误差 `0.00%`）、失焦态透射误差 **`0.09%`**（均 α 误差 `0.08%`）；完成 `visual_diff.py` 静态与 60fps 最大化双机 Filmstrip 对比、5 窗同时拖动全开 FBO 毛玻璃 **`73.86 FPS`** 零降载实测，并升级 [WIN7_AERO_COVERAGE_MATRIX.md](../docs/WIN7_AERO_COVERAGE_MATRIX.md) & [win7_aero_matrix.json](../docs/win7_aero_matrix.json) 为双会话口径（GNOME 49 `96.19%` / `aero7-dwm v1.0.0` **`98.07%`**）。
- [x] **Track D2（无损安装器、EL10 RPM、CI 与发布收口）**：扩展 `src/scripts/install.sh` 与 `src/scripts/uninstall.sh` 支持 `--with-aero7-dwm` / `--remove-aero7-dwm`（含 `--aero7-dwm-src/prefix/sysdir` 非 root 沙箱覆盖，11 项产物完全对称安装/回滚，零触碰 `gnome-portals.conf`）；新增原生 Rust EL10 RPM Spec [packaging/aero7-dwm.spec](../packaging/aero7-dwm.spec)（实机 `rpmspec -q` 0 错）、更新 [packaging/README.md](../packaging/README.md)、在 [.github/workflows/ci.yml](../.github/workflows/ci.yml) 新增 `aero7-dwm` 全栈构建/单测/沙箱作业、新增 [tests/test_m_dwm4_ga_release.py](../tests/test_m_dwm4_ga_release.py) 并正式发布 [docs/RELEASE_NOTES_aero7_dwm_v1.0.md](../docs/RELEASE_NOTES_aero7_dwm_v1.0.md)。

---

### M-DWM-5（`v1.1` 真实日用加固期 / Daily-Driver Hardening） — `✅ P0/P1 代码与裸金属硬件验证全部通关（2026-12-17），GDM 会话已就绪待真人日用实测`

> **实测验收摘要**：`cargo test --workspace --offline` **`89/89` 全绿（0 警）**、`cargo build --release --bins` **0 错 0 警**、Linux `aero7-dwm/tests` **`56/56` 全绿（0 跳）**、GNOME 49 `verify` **`failures=0`**；裸金属 GTX 750 Ti 实证 **31 项 Wayland 全局协议**（新增 `wp_cursor_shape_manager_v1 v2` / `zwp_virtual_keyboard_manager_v1 v1` / `zwlr_output_manager_v1 v4`）、真实 `Aero7-Cursors` XCursor 渲染、XWayland OR 弹窗与 `72.8–74.2 FPS` (`259 MiB VRAM`)、RAM `/dev/shm` + 真实 PipeWire `Video/Source` 节点 ID `67` (`real=True`) 与 `0` 进程/`0` 内存文件残留，详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **Track H1（P0 — 真光标系统：`render/cursor.rs` + `render/mod.rs`）**：落地零依赖二进制 XCursor 解析器（自动读取 `Aero7-Cursors` / `Large` / `XL` / `Adwaita` 并按 `64×64` 硬件光标平面填充）、`wp_cursor_shape_manager_v1 (v2)`、完整 `CursorImageStatus`（`Hidden` / 客户端 `Surface` 含 hotspot / `Named`）及 8 向 SSD 缩放边框光标覆盖，2K 裸金属抓图视觉核验通过。
- [x] **Track H2（P0 — Popup Grab、指针命中修复与快捷键/输入法防误杀：`protocols/handlers.rs` + `input.rs` + `backend/udev.rs`）**：落地真实 `XdgShellHandler::grab()` 点外关闭弹窗；修复 `client_surface_under()` 跳过最小化窗穿透底层窗、支持未裁切弹窗与 `wlr-layer-shell` 命中；移除 `Win+Q` / `Win+Esc` 误杀整会话与 `Alt+Enter` 抢占；新增 Superbar 中键开新窗及 libinput 鼠标加速/自然滚动/左右手/触控板轻触动态同步。
- [x] **Track H3（P0 — 中文输入法全链路与会话启动时序：`state.rs` + `input.rs` + `protocols/handlers.rs` + `packaging/aero7-dwm-session`）**：新增 `zwp_virtual_keyboard_manager_v1 (v1)`、在 `input.rs` 保护 `input_method().keyboard_grabbed()` 不劫持 `Super+Space`、`focus_changed` 防重复 `leave`；重构 `aero7-dwm-session` 智能区分 `fcitx5`/`ibus-wayland`（Wayland）与 stock EL10 `ibus`（D-Bus/portal），并改为在 `WAYLAND_DISPLAY` + `DISPLAY` 就绪后由 `launch_session_autostarts_once()` 拉起 Polkit 与 IME 守护进程。
- [x] **Track H4（P0 — XWayland 日用生态加固：`xwayland.rs`）**：落地 8 向 `resize_request`、Override-Redirect 弹窗恒定置顶且不抢焦点、ICCCM `transient_for` 模态居中与 `WM_NORMAL_HINTS` 最小/最大尺寸约束，以及 XWayland 异常退出指数退避自动重建（最多 5 次）；裸金属实测 X11 主窗 + OR 弹窗映射与 `74 FPS` 稳定通过。
- [x] **Track H5（P1 — 真 DRM 热插拔、CRTC 开关屏、DPMS 息屏、输出管理与动态 XKB：`protocols/output_mgmt.rs` + `backend/udev.rs` + `wm/layout.rs` + `state.rs`）**：新增完整 `zwlr_output_manager_v1 (v4)` 服务端、动态 `UdevEvent::Changed` 连接器扫描与 `DrmSurface` 增删 + 孤立窗口迁移、`Win+P` 真实 CRTC 启停与 DPMS 硬件息屏/按键唤醒、及 GSettings/TOML 动态 XKB 布局与重复率热重载。
- [x] **Track H6-A（P1 — PipeWire 真节点录屏流与死锁修复：`scripts/xdg-desktop-portal-aero7.py` + `tests/test_portal_aero7.py`）**：升级 ScreenCast 至 RAM `/dev/shm` 帧缓存（零磁盘落盘）+ `queue max-size-buffers=2 leaky=downstream` + `pw-dump`/`wpctl status -n` 真 PipeWire 节点发现，并修复裸金属实测发现的 `SessionManager.close()` `BufferedWriter` 管道死锁；实测返回真实 PipeWire 节点 `67 (real=True)` 且退出 `0` 残留。
- [ ] **Track H6-B（真人 GDM 登录主力日用回归 — 需用户现场操作）**：所有 v2.0 二进制、`/usr/local/bin/aero7-dwm-session` 与 `/usr/share/wayland-sessions/aero7-dwm.desktop` 已安装就绪，注销至 GDM 选 `Aero7 DWM (Win7 Glass)` 登录后按实际办公/输入法/浏览器/影音场景执行真人日用体验并记录反馈。

---

### M-99（`v2.0` 99.99% Win7 Aero Glass 极致复刻专项：`M-99-1 → M-99-5`） — `✅ 五阶段全线交付并在裸金属 GTX 750 Ti 验收通关（2026-12-17）`

> **实测验收摘要**：`cargo test --workspace --offline` **`104/104` 全绿（0 警）**、`cargo build --release --bins` **0 错 0 警**、根目录 Python **`373/373` 全绿**、`potplayer-linux` **`58/58`**、`wgestures-linux` **`94/94`**；150 项 [win7_aero_matrix_v2.json](../docs/win7_aero_matrix_v2.json) 达成 **`150/150 implemented`（0 partial / 0 missing，加权 `97.20%`）**；裸金属 GTX 750 Ti 2K 实测拖拽满载 **`73.68 FPS`**、空闲跳帧 `idle_skipped=371/405`，GNOME 49 `verify` **`failures=0`**，详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **M-99-1（计量 v2 + 双轨 `AeroThemeAtlas` + 真实图标/精灵/ClearType 120 DPI）**：升级 `visual_diff.py`（CIE ΔE2000 / MS-SSIM / Sobel Edge IoU / DTW / AFI）与 150 项 Matrix v2；新增 `src/assets/generators/atlas.py`、BYOA `--compile-atlas` 与 `packaging/build_release.py` 洁净室白名单；落地 `shell/icon_theme.rs`、`shell/atlas.rs` 与 ClearType 120 DPI `shell/cairo_util.rs`，清除全部合成器彩色字母方块。
- [x] **M-99-2（DWM 物理光学 2.0 & 窗口系统菜单）**：落地非对称 `24/12/0px` 外投影、最大化 `20px` 齐顶三联键、`u_btn_state` 四态（Normal/Hover/Pressed/Disabled）3D 凹面胶囊、标题栏左侧 `20×20` 真实应用图标、5 语言 Win7 窗口系统菜单（`shell/window_menu.rs`）、`<16ms` `dconf` 零子进程 `mtime` 监听、探出 4px Start Orb 与失焦标题清晰度精修。
- [x] **M-99-3（Scheme I 壳层微交互深度对齐）**：落地探出 28px 的 `73×73` 双晶用户头像 + 150ms 右栏悬停动态变身 + 左栏单行居中与 `▸` Jump List 展开；Superbar 四边停靠（底/顶/左/右）、1–3 行解锁调高、超 6 窗竖排紧凑列表、225/500ms 主色 Hot-Track 聚光灯；音量绿色 VU 电平柱与松手音效、三阶缩放日历、尖角气球通知、桌面 `F2` 内联重命名与三档尺寸/排序、锁屏交互式轻松访问模态框。
- [x] **M-99-4（75Hz GPU DWM 动力学 2.0）**：新增零模糊纯透明晶边 `AERO_PEEK_WIREFRAME_PIXEL_SHADER`；校准 `175ms` 3D 打开 / `150ms` 关闭快照残影 / `185ms` 全纹理最大化与还原形变 / `210ms` 最小化飞入；实现光标中心 `260ms` 触边水波纹与 `170ms` 预览平滑展开、拖离最大化按 `cursor_ratio_x` 还原、上下 SSD 边框双击垂直拉伸、鼠标晃动 `AeroShakeDetector` 与连续弧线 `Flip3dState::visual_idx`（含实时桌面 3D 卡）。
- [x] **M-99-5（`aero_dwm_v1` v2 扩展协议、生态适配与双会话终验）**：升级 `aero_dwm_v1.xml` 至向后兼容 **v2**（6 项新请求：三联键掩码/自定义图标/任务栏进度/角标叠加/橙光闪烁/缩略图裁剪）并同步 Rust 服务端与 Python `aero7_dwm_bridge.py` / `aero7_window.py`；落地全局强制 SSD 策略（`should_force_ssd_for_app_id`）、浏览器/Electron Wayland SSD 环境变量、全链路非阻塞音效、开源洁净 `src/themes/qt/aero7-qt.qss`（严格豁免 `potplayer-linux`）与照片查看器底部 56px 真双 Pass 毛玻璃控制带（`dwm_extended_margins=(9,9,36,56)`）。

---

### ADR-0005（`v2.1` Win7 DWM 机制深度对齐与原版 `aero.msstyles` 图集接入：`Phase 1 + Phase 2`） — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通关（2026-12-17）`

> **实测验收摘要**：`cargo test --workspace --offline` **`121/121` 全绿（0 警）**、`cargo build --release --bins --offline` **0 错 0 警**、`aero7-dwm/tests` **`56/56` 全绿**、`dwm_preflight.py`（45 Rust + 14 GLSL）**`0 err / 0 warn`**；裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实证加载 `STREAM/971` `dwm_atlas.png`（`1357×780`, 71 项）+ 真 `window_reflection.png`（`802×604`）+ 125% `66×66` Start Orb，3 窗全 FBO 毛玻璃同拖压测 **`74.76 FPS`**（`100%` 满刷）、稳态空闲跳帧 `617/704`（87.6%），详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **Phase 1（Win7 DWM 渲染管线、WM/输入/XWayland、Scheme I 壳层与锁屏机制重构）**：
  - 零子进程 GSettings 监听迁入 `aero7-dwm-dbus-bridge.py` + `shell/dbus_bridge.rs`（`settings.rs` 仅 `stat` `config.toml`）；`DamageController` 新增 `scene_dirty` 仅光标移动不重算模糊、最小化窗跳过 `send_frame`；
  - 重构 `render/blur.rs`：桌面图标并入 `scene_tex` 透过毛玻璃折射、不透明窗遮挡剔除、修复 `>8` 窗模糊槽覆盖、`320×200` 等比按需 LRU 缩略图缓存（`MAX_THUMBNAILS=32`）；修复 `WINDOW_ANIM_3D_TEX_SHADER` 双重预乘、补齐 `wl_region` 模糊区域、`ExtendedFrameMargins::collapsed_for_maximized()`、灰度 AA 标题与深玻璃白字、多帧动画 XCursor；
  - 补齐 `xdg_toplevel::resize_request` / `show_window_menu`、`CSD_ALLOWLIST`、MRU 焦点栈、模态/父子 Z-order、独立 `Win+M`/`Win+D` 快照、`WINDOWPLACEMENT` `normal_rect`、单按 `Super` 开开始菜单、桌面焦点门控 `F2`、`Shift+Win+Tab`、`Ctrl+Shift+Esc`、`Win+Up` 仅最大化、两段式 `Win+Left/Right`、桌面 `Alt+F4`、`handle_wgestures_window_action`；
  - 壳层与锁屏：Aero Peek 连续命中桥与 300ms 宽限、最小化窗原位预览、按组过滤 MPRIS、`normalize_app_id` 精确匹配、锁定态允许拖拽重排、不定态进度动画、逐应用 `recently-used.xbel`、开始菜单 3 处命中坐标修复、桌面重命名剥离前缀与四边工作区、`Alt+Tab` 超 7 窗多行换行；`aero7_dwm_lock.rs` 改为后台异步 PAM 线程 + 持久双缓冲 `memfd` SHM + 9-slice `authui.dll` 原件渲染。
- [x] **Phase 2（原版 `aero.msstyles` GPU 9-Slice 边框与壳层 9-Slice 原件接入）**：
  - 根治 `IMAGE/899`（`830×55`）26× 拉伸反光缺陷（`is_valid_window_reflection_dims` 校验 + 加载 `p=40` `802×604` `window_reflection.png`）；
  - 新增 `AERO_ATLAS_9SLICE_SHADER` 消费 `STREAM/971` `dwm_atlas.png` + `dwm_atlas_manifest.json`（71 项）渲染三联键与高光；Cairo 侧新增 `draw_nine_slice` 全量接入 `taskbar_tile_strip.png`、`show-desktop-*`、`start-power-*`、`start-avatar-frame`、`peek-*`、`alttab-focus`、动态多态 `tray_*`、`shortcut_arrow` 与 125% `66×66` Start Orb。

---

### Win7 深层内部机制并行对齐（`v2.2` — `milcore` / `uDWM` / `win32k` / `explorer.exe` 11 项架构机制） — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通关（2026-12-17）`

> **实测验收摘要**：`cargo test --workspace --offline` **`143/143` 全绿（`0.02s`，0 警）**、`cargo build --release --bins --offline` **0 错 0 警**、`aero7-dwm/tests` **`57/57` 全绿**、`dwm_preflight.py`（45 Rust + 14 GLSL）**`0 err / 0 warn`**；裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）3 窗满载全 FBO 毛玻璃同拖压测 **`74.61 FPS`**（`100%` 满刷）、稳态空闲跳帧 `582/671`（86.7%），详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **渲染与动效内核（`milcore` / `uDWM`）**：`run_separable_gaussian` 支持 ROI 局部裁剪（H Pass Y 向膨胀 `±6px`、非全玻璃窗拆解四边玻璃带跳过不透明客户区、壳层模糊仅限任务栏与打开浮层）、还原态不透明窗遮挡剔除、多矩形 `blur_behind_rects`；解耦 `u_afterglow_rgb` 与 `0.35×` 失焦玻璃染色；全量接线 `STREAM/971` `p=34` 9-slice 阴影、`p=42/1` 边框、`p=68` Peek、`p=69` Flip 3D 与 `p=40` 回退反光；提交驱动 `surface_commit_gen` 实时缩略图（`640×400` 活窗 / `320×200` 最小化）与 `u_uv_crop` `thumbnail_clip`、`flash_remaining` 有限次橙光闪烁；可打断 `CStoryboard` 动效交接（`handoff_morph`/`handoff_minimize`）。
- [x] **WM / 输入 / XWayland / 壳层与 Portal IPC（`win32k` / `explorer.exe`）**：显式 `ZBand`（`Normal` 父子局部归组 < `Topmost` < `Superbar` < 活动 `Fullscreen` < `Popup`）+ 后台无死锁 `X11EwmhMonitor` 处理 `_NET_WM_STATE_ABOVE/_BELOW/_DEMANDS_ATTENTION`；拖拽/缩放 `Esc` 撤销与系统菜单键盘步进、跨屏 `Win+Left/Right` 与 `Win+Shift+Left/Right`；浮层清指针焦点、滚轮路由与右键/中键 `WM_MOUSEACTIVATE`；Superbar `Shift`/`Ctrl` 修饰键、自动隐藏防吞紧急闪烁、500ms 悬停显示桌面 Peek；开始菜单四区键盘导航、Pinned/MFU 持久分离、动态 `▸` Jump List、三类分组搜索与 `Ctrl+Shift+Enter` 提权；桌面 `Ctrl/Shift` 多选与多图拖拽、800ms 前缀快搜、剪贴板、逐图标右键与 `Ctrl+Wheel` 网格联动缩放；`portal_ipc.rs` 新增 `list_window_rects` / `get_window_geometry` / `move_window`。

---

### Win7 98%+ 机制一致性三轮收口（`v2.3` — 19 项剩余实质缺口全量清零） — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通关（2026-12-17）`

> **实测验收摘要**：`cargo test --workspace --offline` **`163/163` 全绿（`0.02s`，0 警）**、`cargo build --release --bins --offline` **0 错 0 警**、`aero7-dwm/tests` **`61/61` 全绿**、`dwm_preflight.py` **`0 err / 0 warn`**；裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）3 应用稳态跳帧 **`658/681`（96.6%）**、3 窗满载全 FBO 同拖压测 **`74.62 FPS`**（`100.0%` 满刷），详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **渲染、副屏、OpaqueBlend 与缩略图完备（Track 1A）**：全路径减去 `out_geo.loc` 支持多屏视口变换与裁剪；`scene_tex` 与缩略图 FBO 完整绘制标题文字、20×20 应用图标、`p=55` 白雾与 `STREAM/971` 三联键（消除缩略图/Flip3D/3D 动效空白标题栏）；OpaqueBlend 补齐 Snap 预览、壳层投影、Pressed/Restore 与四边 `u_edge` 实心任务栏；移除 960px 标题宽度截断并独立渲染图标；同步 Wayland `XdgToplevelSurfaceData::{min_size,max_size}` (`WM_GETMINMAXINFO`) 并在固定尺寸窗禁用最大化与缩放；落地跨屏共享边低速防误贴壁垒、Aero Shake 归属追踪与批量还原、`WindowSystemMenu` 全键盘导航与助记符、`Alt+Esc`/`Shift+Alt+Esc`、持久化 Jump List/任务栏固定、Peek `CloseWindow` 防闪烁与 380ms 悬停、Wi-Fi 断开与内联密码框，以及桌面 `Auto arrange`/`Align to grid`/自由坐标持久化/新建文件夹与文本/实时回收站图标同步。
- [x] **真 PipeWire 音频 VU 与多屏实效化锁屏（Track 1B）**：`aero7-dwm-dbus-bridge.py` 落地按需零空闲开销 PipeWire/PulseAudio 12Hz `audio_peak` 实时峰值流（关闭飞出即刻清理子进程零僵尸）；`aero7_dwm_lock.rs` 落地多屏仅主屏认证提示、可用 5 语言关机分体弹出菜单（重启/睡眠/休眠/关机）与实效化轻松访问（高对比度/1.35× 放大镜含逆投影点击/屏幕键盘输入 `PasswordBuffer`/粘滞键/取消回滚与 Esc 关闭）。

---

### Win7 ≥ 98% 桌面层机制一致性第 4 轮攻坚（`v2.4` — 零拷贝 `CThumbnailVisual` / 异构多屏动态模糊池 / 跨应用桌面 Wayland DnD） — `✅ 全部完成并在裸金属 GTX 750 Ti 验收通关（2026-12-17）`

> **实测验收摘要**：`cargo test --workspace --offline` **`169/169` 全绿（`0.03s`，0 警）**、`cargo build --release --bins` **0 错 0 警**、`aero7-dwm/tests` **`61/61` 全绿**、`dwm_preflight.py`（46 Rust + 14 GLSL）**`0 err / 0 warn`**；裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）3 窗满载全 FBO 同拖压测 **`74.89 FPS`**（337 帧 100% 满刷）、原生锁屏稳态跳帧 **`96.7%`（`352/364`）**、3 应用静态跳帧 **`550/642`（稳态 >95%）**、Alt+Tab 与 Aero Peek 零拷贝实时 `CThumbnailVisual` 2K 实拍目检 100% 通过，详录见 [PERFORMANCE_LOG.md](../docs/PERFORMANCE_LOG.md)。

- [x] **真零拷贝 75Hz 实时 `CThumbnailVisual`（`render/thumbnail.rs`, `render/shell_pass.rs`, `backend/udev.rs`）**：新增 `LiveThumbnailSurfaceElement`（`CropRenderElement<RescaleRenderElement<WaylandSurfaceRenderElement<GlesRenderer>>>` + `LiveThumbnailIdCache` 独立损伤跟踪 ID + 禁止主平面直出），Aero Peek 悬停卡片与经典 2D `Alt+Tab` 对非最小化映射活窗口 75Hz 直采客户端 GPU 表面纹理并支持 `thumbnail_clip` 裁剪，最小化窗/关闭残影/未提交表面与 3D 透视 Flip 3D 自动无缝回退离屏 FBO 快照；`CompositorHandler::commit` 与 `udev.rs` 事件循环补齐活缩略图即时提交唤醒。
- [x] **异构多屏分键 + 动态 8→16 槽玻璃模糊池（`render/blur.rs`, `render/mod.rs`, `backend/udev.rs`）**：新增 `PerOutputBlurPoolMap<T>` 按 `output.name()` 分键维护各显示器半分辨率 FBO 池（并在 DRM 热拔出与渲染周期自动回收断开输出），消除异构双屏分辨率反复重建 FBO 抖动；新增 `compute_dynamic_blur_slot_budget` 懒分配 `BASE_PER_WINDOW_BLUR_SLOTS = 8` 至 `MAX_DYNAMIC_BLUR_SLOTS = 16` 槽位（≤8 窗零额外常驻显存，9–16 窗堆叠零 slot-0 串色，关窗后自动回收到 `target.max(4)`）。
- [x] **跨应用 Wayland `wl_data_device` 桌面双向文件拖放（`shell/desktop.rs`, `protocols/handlers.rs`, `state.rs`, `input.rs`）**：落地 RFC 2483 `text/uri-list` 编解码、FreeDesktop Trash v1.0 `.trashinfo` 生成器与桌面落点分类（空白格移入/复制至 `~/Desktop` 并落位、桌面文件夹移入/复制、回收站移入并即时刷新满/空图标）；接线 `ClientDndGrabHandler` 非阻塞 `UnixStream::pair()` 预取与释放前接收（规避 Smithay 0.7 `DnDGrab` 取消竞态），以及桌面图标拖至已映射应用窗口上空触发真实 Wayland `ServerDnDGrab` 拖出（保留桌面内自由摆放、`Esc` 取消及本地拖至回收站/文件夹行为）。

---

## 四、高冲突枢纽与风险防线

- **高冲突枢纽文件（仅在 Gate 0 / Gate 1 串行更新）**：`aero7-dwm/Cargo.toml`、`aero7-dwm/protocols/aero_dwm_v1.xml`、`src/apps/common/aero7_dwm_bridge.py`、`src/apps/common/aero7_window.py`、`src/scripts/install.sh` / `uninstall.sh`。
- **关键风险对策**：
  1. **NVIDIA 580 长跑显存/时间戳泄漏** → 严禁逐帧 `GL_TIMESTAMP` + Phase 1 损伤追踪 + Phase 3 4 小时烤机门禁；
  2. **纯 `ctypes` GTK4 `GdkWayland` 句柄跨版本稳定性** → 仅调公开稳定 C ABI + 全路径 `try/except` 静默退避；
  3. **Fcitx5/IBus 候选框焦点竞态** → 严守 `wl_surface` 焦点生命周期同步 + 5 类客户端实机逐项验收；
  4. **Maxwell GM107 PipeWire DMA-BUF 兼容性** → 线性 DMA-BUF 优先 + 自动 MemFd SHM 无缝回退。
