# `aero7-dwm` 正式开发路线图（精简 2A — Master Roadmap）

> **当前基线**：**`v0.3.0`（PoC-0 → PoC-3 裸金属实测全线通关，commit `3e2cec6`）** ｜ **立项日期**：2026-12-15  
> **架构锁依据**：[ADR-0004](../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md)（L13–L16 + **方案 I：合成器内模块化 Rust 壳层 + 共享 22 MiB FBO**）、[ADR-0003](../docs/adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)（L10–L12）  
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
  - `crates/aero7-portal/`（Phase 3）：轻量 `xdg-desktop-portal-aero7`（PipeWire Screencast/Screenshot + Win7 系统文件框 + Settings）；
  - `../src/apps/common/aero7_dwm_bridge.py`（Phase 1，L14 授权）：纯标准库零 pip 依赖 `ctypes` `libwayland-client.so.0` 探测桥接，在 `aero7-dwm` 下为全部 10 大原生 GTK4 应用开启真双 Pass 导航栏玻璃延展与原生窗口标志，在 GNOME 49 下静默无操作零回归。

---

## 三、正式四阶段里程碑（M-DWM-0 → M-DWM-4）

> **推进纪律**：每期严格执行 **Gate 0（契约冻结 + Win7 SP1 Oracle 基线取证）→ 文件互斥并行 Track → Gate 1（`dwm_preflight.py` + `cargo test` + 主线 `preflight.py --strict-i18n` + 裸金属 GTX 750 Ti `tty3` KMS 实测 + `docs/PERFORMANCE_LOG.md` 留痕）**。

### M-DWM-0：收口、立项治理与 Workspace 奠基 — `进行中（M-DWM-0.1 / 0.2 ✅，M-DWM-0.3 待启动）`

- [x] **M-DWM-0.1**：PoC-0～PoC-3 审阅加固（`Cargo.lock`、`.gitattributes` LF、0 `.unwrap()`、`dwm_ops.ps1` base64/PID-1 KMS）并独立提交（`3e2cec6`）。
- [x] **M-DWM-0.2**：正式落盘 [ADR-0004](../docs/adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md)（L13–L16 + 方案 I）、修订 [DEVELOPMENT_CHARTER.md](../docs/DEVELOPMENT_CHARTER.md) 与 [../ROADMAP.md](../ROADMAP.md)，并独立提交 GNOME 主线 M19–M24（`9d7d94b`）。
- [ ] **M-DWM-0.3（Alpha 前置解耦）**：将 `aero7-dwm/` 重构为 Cargo Workspace（`aero7-dwm-protocol` + `aero7-dwm`），拆分 `src/state.rs`（`1,314L`）为 `wm/`、`protocols/`、`output/`、`shell/`（单文件 `< 800L`），并同步更新 `dwm_preflight.py` 与 `dwm_ops.ps1`。

---

### M-DWM-1（Milestone Alpha）：渲染引擎产品化、10 大原生应用贯通与壳层骨架 — `待启动`

> **阶段目标**：补齐伤害区域追踪、锁屏、多屏与完整弹出菜单底座；经 L14 授权打通全部 10 大原生 GTK4 应用的 `aero_dwm_v1` 真双 Pass 延展毛玻璃；落地真实壁纸、桌面图标层与 5 语言/配置双会话互通。

- [ ] **Track A1（合成器加固与损伤追踪）**：
  - 落地完整 `OutputDamageTracker` + Scissor 局部模糊重绘（目标：空闲 GPU `< 2%`，5 窗高速同拖满刷 `74.6Hz` 零掉帧）；
  - 落地 **`ext-session-lock-v1`** 锁屏协议、`ext-idle-notify-v1`、`zwp_pointer_constraints_v1`、`zwp_relative_pointer_v1`、完整多级 `xdg_popup` 边界防裁切、多显示器逻辑拓扑与热插拔（10 次 VT/锁屏切换 0 死锁）。
- [ ] **Track A2（10 大原生 GTK4 应用 `aero_dwm_v1` 全面贯通 — L14）**：
  - 新建纯 stdlib 零 pip 依赖的 `src/apps/common/aero7_dwm_bridge.py`（`ctypes` `libwayland-client.so.0` + `GdkWayland` 句柄），在 `Aero7AppWindow` / `Aero7DialogWindow` 接入运行期自动探测；
  - 实测验收全部 10 款原生应用：Explorer / Control Panel `75px` 连续导航栏零延迟真毛玻璃、TaskMgr（Win10 内部锁）及 7 大附件 `36px` 玻璃框、Gadgets `set_blur_behind` + `skip_taskbar` 与 `< 16ms` 实时调色广播；GNOME 49 主线 `348/348` 单测与 `preflight.py --strict-i18n` 保持 0 回归。
- [ ] **Track A3（真实壁纸管线、桌面图标与 5 语言/配置互通）**：
  - 接入真实 PNG/JPG 壁纸 GPU 纹理加载（开源极光默认 + BYOA Win7 极光壁纸自动识别 + 多模式填充 + 幻灯片轮播）；
  - 基于方案 I 在 `shell/desktop.rs` 落地桌面图标层（`~/Desktop` + 计算机/用户/网络/回收站、ADR-0003 近正方形等粗高亮框、网格吸附、框选、拖拽、右键菜单）；
  - 接入 5 语言 i18n（`en/zh-CN/zh-TW/ja/ko`）与共享个性化配置同步（响应控制面板「窗口颜色/个性化」实时热改）。
- [ ] **Track A4（自动化单测金字塔与 Win7 SP1 光学/60fps 基准守卫）**：
  - 扩充 `aero7-dwm` 单元测试至 `≥ 40` 项；裸金属 `visual_diff.py` 实测 Active/Backdrop 光学反演误差 `< 3%`、窗口打开/最大化/最小化 60fps Filmstrip 误差 `< ±16ms`。

---

### M-DWM-2（Milestone Beta）：完整 Win7 日用桌面壳层与系统服务闭环 — `待启动`

> **阶段目标**：补齐方案 I 内置模块化壳层的全部日用功能与系统服务联动，实现从 Win7 LogonUI 登录 `Aero7 DWM` 后全天日用闭环。

- [ ] **Track B1（Superbar 完全体）**：三合并模式（始终/满时/从不）、未运行固定图标左右微边框 + Hot-Track 径向光晕、多窗叠片、按钮拖拽重排、进度条覆盖层与橙色闪烁提醒、悬停真多窗 **Aero Peek 缩略图栏**（实时 GPU 纹理 + 最小化保活 + 红叉关闭 + 全屏线框透视 + MPRIS 控制栏）、右键 Jump List、自动隐藏、小图标、底/顶双边停靠与锁定调高（12 窗同开悬停 `74.6Hz`、显存增量 `< 24 MiB`）。
- [ ] **Track B2（开始菜单完全体 + 全量 Win7 快捷键 + `Alt+Tab` / `Win+P`）**：异步 `.desktop` 5 语言应用索引、实时搜索（应用/控制面板即时过滤）、`所有程序` 折叠树、73px 水晶头像、关机拆分按钮（对接 `aero7-shutdown` / logind）；全套 `Win+1..9/Home/Space/E/R/L/D/M/Pause`、经典 2D 毛玻璃 `Alt+Tab`、`Win+Ctrl+Tab` 持久 Flip 3D 与 1:1 `Win+P` 投影模式玻璃浮层（首帧弹出 `< 16ms`）。
- [ ] **Track B3（系统托盘 SNI + 四大毛玻璃飞出面板 + 通知气泡）**：内置 D-Bus `org.kde.StatusNotifierWatcher` + `DBusMenu` 托管第三方托盘图标及折叠弹出框；落地音量混音器（PipeWire/PulseAudio）、网络 Wi-Fi/以太网（NetworkManager D-Bus）、时钟与月历（模拟表盘 + 月历 + 跳转 `timedate.cpl`）、操作中心/电源（UPower/PowerProfiles）四大毛玻璃飞出面板与 `org.freedesktop.Notifications` Win7 气泡通知。
- [ ] **Track B4（Win7 锁屏、会话守护集成与 `wgestures-linux` 适配）**：基于 `ext-session-lock-v1` 实现原生 Win7 LogonUI 锁屏与 PAM 解锁（`Win+L` / 闲置锁屏，5 轮解锁 100% 稳定）；落地 `aero7-dwm-session` 启动器同步 `systemd --user` / D-Bus / Polkit / XDG Autostart / `Aero7-Sounds` 音效；为 `wgestures-linux` 增加零反向耦合的 `aero7-dwm` 窗口上下文/轨迹适配层。

---

### M-DWM-3（Milestone RC）：第三方生态深度适配、Portal 闭环与 4 小时烤机压测 — `待启动`

> **阶段目标**：彻底打通中文输入法、录屏/截图/文件框 Portal、全屏零拷贝与重型第三方应用长时间零泄漏稳定性。

- [ ] **Track C1（中文输入法全链路与剪贴板/拖放完备）**：完善 `zwp_input_method_manager_v2` + `zwp_text_input_manager_v3` 双向桥接与 `input_popup_surface` 光标跟随定位，裸金属实测 **Fcitx5 & IBus 中文输入**覆盖 GTK4 / Qt6 / Chromium / Firefox / VS Code / XWayland；补齐双向文件拖放（`text/uri-list`）、图片/富文本剪贴板、完整 X11 `NET_WM` 状态与 `xdg-foreign-v2`。
- [ ] **Track C2（`xdg-desktop-portal-aero7` 录屏、截图与 Win7 文件框）**：落地轻量 `xdg-desktop-portal-aero7`（PipeWire DMA-BUF + SHM 回退 ScreenCast/Screenshot，打通 `aero7-snipping` / OBS / 浏览器会议共享；Win7 风格系统文件打开/保存框；Settings Portal 联动，其余能力委托 `xdg-desktop-portal-gtk`）。
- [ ] **Track C3（全屏 Direct Scanout & 4 小时裸金属烤机压测）**：实现全屏单窗 Direct Scanout 零拷贝；在 GTX 750 Ti 裸金属上并发长跑 Firefox/Chromium + VS Code + PotPlayer + 10 大原生应用 + XWayland 3D 连续 **4 小时烤机**（验收：RSS 波动 `< 5%`、整机 VRAM 稳态 **`< 450 MiB`**、0 崩溃、0 显式同步闪屏、0 焦点丢失、宿主机生产服务零波动）。

---

### M-DWM-4（Milestone GA）：`aero7-dwm v1.0.0` 日用生产级发布与视觉终验 — `待启动`

- [ ] **Track D1（Win7 SP1 双机全量光学 & 60fps 动效终验）**：对 `aero7-dwm` 会话执行全量 `visual_diff.py` 2×/3× 静态与 60fps Filmstrip 对比并更新 [WIN7_AERO_COVERAGE_MATRIX.md](../docs/WIN7_AERO_COVERAGE_MATRIX.md) 双会话口径（突破 GNOME 平台 4 项豁免边界，目标有效保真度 **`≥ 98%`**、光学误差 `< 3%`、5 窗同拖满刷 `74.6Hz` 零降载）。
- [ ] **Track D2（无损安装器、EL10 RPM、CI 与发布收口）**：扩展 `src/scripts/install.sh` / `uninstall.sh` 支持 `--with-aero7-dwm` 对称安装与完全回滚；新增 `packaging/aero7-dwm.spec`、`.github/workflows/ci.yml` `aero7-dwm` 构建/单测/预检作业与 `docs/RELEASE_NOTES_aero7_dwm_v1.0.md`。

---

## 四、高冲突枢纽与风险防线

- **高冲突枢纽文件（仅在 Gate 0 / Gate 1 串行更新）**：`aero7-dwm/Cargo.toml`、`aero7-dwm/protocols/aero_dwm_v1.xml`、`src/apps/common/aero7_dwm_bridge.py`、`src/apps/common/aero7_window.py`、`src/scripts/install.sh` / `uninstall.sh`。
- **关键风险对策**：
  1. **NVIDIA 580 长跑显存/时间戳泄漏** → 严禁逐帧 `GL_TIMESTAMP` + Phase 1 损伤追踪 + Phase 3 4 小时烤机门禁；
  2. **纯 `ctypes` GTK4 `GdkWayland` 句柄跨版本稳定性** → 仅调公开稳定 C ABI + 全路径 `try/except` 静默退避；
  3. **Fcitx5/IBus 候选框焦点竞态** → 严守 `wl_surface` 焦点生命周期同步 + 5 类客户端实机逐项验收；
  4. **Maxwell GM107 PipeWire DMA-BUF 兼容性** → 线性 DMA-BUF 优先 + 自动 MemFd SHM 无缝回退。
