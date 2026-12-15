# ADR-0004：`aero7-dwm`（精简 2A）双桌面会话正式立项、方案 I 内置模块化壳层与授权跨仓 `aero_dwm_v1` 联动边界

- **状态**：已批准并锁定（Accepted & Locked）
- **决策日期**：2026-12-15
- **前置实证**：`aero7-dwm` PoC-0 → PoC-3（commit `3e2cec6`）已在裸金属 AlmaLinux 10.3 + NVIDIA GeForce GTX 750 Ti（`580.178.04`, `2048 MiB VRAM`, `2560×1440 @ 74.598Hz`）全线通过 Go/No-Go 验收（6 路异构生态同屏 `74.36 FPS`、`glxgears 74.598 FPS`、整机总显存 `297 MiB`、GPU `12%`）。
- **修订范围**：正式修订 [DEVELOPMENT_CHARTER.md](../DEVELOPMENT_CHARTER.md) §3.6 中“不另写独立窗口管理器”的历史非目标条款为**双桌面会话并行共存**，并在严格护栏下解除 PoC 期“方案 A 目录隔离”限制；[ADR-0001](0001-architecture-and-design-locks.md)（L1–L5）、[ADR-0002](0002-dpi-baseline-and-wave12-remediation.md)（L7–L9）与 [ADR-0003](0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)（L10–L12）全部继续有效。
- **适用范围**：`aero7-dwm/`、`src/apps/common/`（可选 `aero_dwm_v1` 探测桥接）、`src/scripts/`（后续可选 `--with-aero7-dwm` 安装）、`packaging/`、`docs/`、`ROADMAP.md`、`.agents/skills/aero7-dwm-compositor/`。
- **关联文档**：[DEVELOPMENT_CHARTER.md](../DEVELOPMENT_CHARTER.md)、[ROADMAP.md](../../ROADMAP.md)、[aero7-dwm/ROADMAP.md](../../aero7-dwm/ROADMAP.md)、[docs/PERFORMANCE_LOG.md](../PERFORMANCE_LOG.md)。

---

## 一、决策总览（永久设计锁 L13–L16）

| 编号 | 决策主题 | 锁定结论 |
| :--- | :--- | :--- |
| **L13** | **双桌面会话零破坏共存** | 正式立项 **精简 2A（`aero7-dwm` 自研 Rust/Smithay Windows 7 DWM Wayland 合成器）**，与既有 **GNOME 49 Aero7 主线** 在 GDM Win7 LogonUI 登录屏并列共存（`Aero7 DWM` vs `GNOME (Aero7)`）。任何 `aero7-dwm` 演进均**不得**破坏 GNOME 主线功能、既有 348+ 项单元测试或独立伴生项目 `potplayer-linux/`、`wgestures-linux/`。 |
| **L14** | **授权解除方案 A 隔离：跨仓 `aero_dwm_v1` 零侵入联动** | 经用户明确授权，允许在 `src/apps/common/` 新增纯标准库零 pip 依赖的 `aero7_dwm_bridge.py` 并在 `aero7_window.py` 接入运行期 Wayland 注册表自动探测：在 `aero7-dwm` 会话下为 10 大原生 GTK4 应用自动启用真双 Pass 导航栏玻璃延展（`extend_frame_into_client_area`）、局部模糊与原生窗口标志（`set_window_flags`）及实时调色广播；**在 GNOME 49 会话下探测不到 `aero_dwm_manager_v1` 时保持 100% 静默无操作（零行为变化）**。 |
| **L15** | **单源视觉/光学/配置/5 语言真相** | `aero7-dwm` 与 GNOME 49 主线严格共享 [ADR-0003](0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)（`100%` 整数物理缩放 + Win7 125% UI 逻辑几何 + 5 档整数清晰字号）、Win7 SP1 实测光学标定真值（Active `α=0.2582, σ=3.45px` / Backdrop `α=0.0745, σ=2.80px`）、`tokens/aero7-tokens.json` 与 **5 语言实时国际化**（`en / zh-CN / zh-TW / ja / ko`），并互通用户个性化设置（玻璃色、透明度、壁纸、任务栏停靠/高度/合并模式与音效方案）。 |
| **L16** | **GTX 750 Ti（2 GiB VRAM / NVIDIA 580）硬预算 + 方案 I 壳层架构锁** | 硬件侧强制锁定：`linux-drm-syncobj-v1` Explicit Sync、GBM Modifier 回退 `DRM_FORMAT_MOD_INVALID`、`Xrgb8888` 主扫描输出、共享半分辨率 Ping-Pong FBO（`~22 MiB`）、LRU 缩略图上限（`64` 窗）、零逐帧 `GL_TIMESTAMP`、完整 `OutputDamageTracker`（空闲 GPU `< 2%`）、日用多窗常驻整机显存 **`< 450 MiB`**、锁屏与 VT 切换零死锁。**壳层进程形态锁定方案 I：合成器内模块化 Rust 壳层引擎 + 共享 22 MiB FBO 管线**（不拆独立 Layer-Shell 进程）。 |

---

## 二、背景（Context）

1. **GNOME 49 / Mutter 49 平台级天花板**：虽然 GNOME 49 主线已在 M19–M24 达成 **96.19%** Win7 Aero Glass 有效功能覆盖率，但受限于 Mutter 架构，仍存在 4 项无法彻底突破的平台硬边界：
   - 无法提供原生 `DwmExtendFrameIntoClientArea` 客户端无缝真双 Pass 延展模糊，拖动期为避免掉帧被迫降载模糊；
   - 无法强制为任意第三方 Wayland/Qt/Electron/XWayland 窗口包裹原生服务器侧（SSD）Win7 毛玻璃窗框；
   - 最小化窗口挂起帧提交导致缩略图/Peek 只能依赖滞后克隆，缺乏合成器级离线缩略图保活与真硬件 3D 透视 Flip 3D；
   - GNOME Shell 单线程 JS + `Shell.BlurEffect` 逐 Actor 全屏回读机制在 2 GiB VRAM 旧独显上填充率开销偏高。
2. **PoC-0 → PoC-3 裸金属验证结果**：基于 `Rust 1.97.1 + Smithay 0.7.0 + GLES 3.2 + XWayland 24.1.9` 的 `aero7-dwm` 原型在裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`）上已一次性打通双后端、Explicit Sync、自底向上 3-Pass Dual-Kawase FBO 模糊、`aero_dwm_v1` 94px 连续导航栏玻璃延展、硬件 3D 透视 Flip 3D 与 6 路异构生态同屏压测，实测仅占用 `297 MiB / 2048 MiB` 显存与 `12%` GPU 负载，彻底消除了核心技术可行性风险。

---

## 三、架构决策与备选取舍

### 1. 为什么选择「精简 2A（自研 DWM 合成器 + 复用 10 大原生 GTK4 应用与全量 Linux 第三方生态）」？
- **采纳方案**：用 `aero7-dwm` 替代 GNOME/Mutter 作为底层“心脏”，通过标准 Wayland/XWayland/Portal 协议 100% 兼容 Chrome、Firefox、VS Code、Qt6、PotPlayer、Fcitx5/IBus 与 X11 应用，同时通过极简 `aero_dwm_v1` 桥接让现有 10 大原生 GTK4 应用直接跃升至真双 Pass DWM 光学体验。
- **放弃备选（重造整套 Win32 GUI 控件库并重写 10 大应用）**：研发周期呈数量级膨胀，且会在很长时间内失去成熟的 96%+ 应用生态，投入产出比远逊于渐进式“先换合成器、复用成熟应用”。

### 2. 为什么桌面壳层进程形态锁定「方案 I（合成器内模块化 Rust 壳层）」而非「方案 II（独立 Layer-Shell 进程）」？
- **方案 I（已锁定）**：将 Superbar、Jump List、Aero Peek 缩略图栏、开始菜单、桌面图标层、音量/网络/时钟/操作中心/`Win+P` 飞出面板与气泡通知组织为 `aero7-dwm` Workspace 内高内聚的模块化 Rust `shell/` 层，直接复用合成器内存中的窗口实时 `GlesTexture` / 最小化缩略图缓存与共享 `22 MiB` Dual-Kawase 模糊金字塔：
  - **零跨进程 DMA-BUF 缩略图导出/拷贝开销**，Aero Peek 与实时缩略图 0 帧延迟、显存占用最省（完美契合 GTX 750 Ti 2 GiB 硬预算）；
  - **零 Layer-Shell 跨进程锚点抖动与焦点竞争**，开始菜单/飞出面板稳定 `< 16ms` 首帧弹出；
  - 仍保留 `zwlr_layer_shell_v1` 协议对外兼容第三方覆盖层工具（如外部锁屏、IME 候选窗、第三方浮层）。
- **放弃备选（方案 II：独立 `aero7-shell` Layer-Shell 进程）**：虽具备壳层单进程崩溃隔离优势，但必须新增复杂的 `aero_shell_control_v1` 跨进程窗口句柄/缩略图 DMA-BUF 共享与同步协议，额外增加 ~35% 显存占用与研发维护税；在 Rust 编译期内存安全保证下，方案 I 的综合收益显著占优。

### 3. 为什么允许跨仓在 `src/apps/common/` 接入 `aero_dwm_v1`（L14）？
- 仅在公共底座 `src/apps/common/aero7_dwm_bridge.py`（纯 stdlib `ctypes` 调用系统 `libwayland-client.so.0` 与 `GdkWayland`，严格遵守 ADR-0001 L4 零第三方 pip 依赖）和 `aero7_window.py` 做运行期探测接入，一次性惠及全部 10 大原生应用，无需在 10 个应用内分散写死合成器逻辑；
- 协议为纯增量可选能力：在 GNOME 49 会话下注册表不含 `aero_dwm_manager_v1`，桥接层直接静默退避，100% 保护 GNOME 主线零回归。

---

## 四、影响范围与同步要求

1. **治理文档**：同步修订 [DEVELOPMENT_CHARTER.md](../DEVELOPMENT_CHARTER.md)、根 [ROADMAP.md](../../ROADMAP.md)，并建立 [aero7-dwm/ROADMAP.md](../../aero7-dwm/ROADMAP.md) 作为四阶段（Alpha → Beta → RC → GA）执行真相源。
2. **协议兼容性**：`aero7-dwm/protocols/aero_dwm_v1.xml` 的一切演进必须严格保持 v1 请求/事件向后兼容，任何字段增补仅以 `v2+` 增量接口追加。
3. **验证与留痕门禁**：每个 M-DWM 阶段收口必须同时通过 `dwm_preflight.py`、`cargo test`、主线 `preflight.py --strict-i18n`（确保零耦合回归）、裸金属 GTX 750 Ti `tty3` KMS 实测（确保零干扰生产服务与 `tty2` GNOME 秒级恢复），并将脱敏性能数据留痕至 [docs/PERFORMANCE_LOG.md](../PERFORMANCE_LOG.md)。
