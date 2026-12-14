# WGestures for Linux (`wgestures-linux`)

面向 **AlmaLinux 10 默认 GNOME（GNOME Shell 47–49 / Mutter / Wayland / PipeWire / GTK 4.16）** 的 **WGestures 1.8.5.0 1:1 高保真开源净室复刻套件（v1.0.0 已交付）**。

> **独立定位**：与同仓库的 `potplayer-linux/` 一致，本目录为**完全独立可构建、可安装、可卸载的子项目**，**零依赖** Aero7 Glass 主题套件，可在全新默认 AlmaLinux 10 GNOME（含 SELinux Enforcing）开箱即用，同时在安装了 Aero7 Glass 的环境中保持 100% 和平共存。

## 核心架构一览

为克服 Wayland 输入安全隔离与 GNOME Mutter 无 `wlr-layer-shell` 协议的双重限制，采用 **三层混合架构**：

1. **`inputd/`（`wgestures-inputd`，C11）**：Mode A 最小权限内核输入代理服务（`udev` 规则 + 专用系统账号 `wgestures-input` + `SO_PEERCRED` 活跃会话校验 Unix Socket），通过 `EVIOCGRAB` + `/dev/uinput` 实现零延迟按键扣留/无损重放、200ms 右键拖拽兼容、7 修饰键吞噬、Super 键触发与跨应用按键注入，**全程透传相对位移 `REL_X/Y`** 并内置 500ms 看门狗防锁死、默认忽略触控板。
2. **`shell-extension/`（`wgestures-shell@wgestures-linux`，GJS ESM）**：GNOME Shell 47–49 伴生扩展（仅 `"session-modes": ["user"]`），负责全桌面多屏穿透三层 Cairo 轨迹与浮动命令 HUD、指针下窗口/全屏/应用上下文感知、4 触发角 + 4 摩擦边多屏检测、7 种窗口控制、剪贴板桥接、模态十字瞄准选窗与顶栏托盘指示器。
3. **`daemon/` & `ui/`（Python 3.12 + GTK 4.16 + `liblua-5.4.so`）**：零第三方 pip 依赖核心识别引擎（4/8 方向 + 7 修饰键 + 立即执行）、全部 12 类内置命令（含嵌入式 Lua 5.4 5 秒熔断沙箱）、中英双语（`zh-CN` / `en`）与原版 WGestures 浅色扁平风格 GTK4 4 标签设置界面。

## 快速安装、卸载与打包（AlmaLinux 10）

```bash
# 一键安装（Mode A：编译安装 inputd、udev/systemd 服务、Shell 扩展、守护进程与 GTK4 UI）
sudo ./install.sh --user "$USER"

# 打开设置界面 / 快速入门
wgestures-ui --settings
wgestures-ui --quickstart

# 100% 对称无损卸载（默认保留 ~/.config/wgestures-linux；加 --purge 一并清除配置）
sudo ./uninstall.sh --user "$USER"
sudo ./uninstall.sh --user "$USER" --purge

# 构建 AlmaLinux 10 (EL10) RPM & SRPM（内置 %check 全量测试）
./packaging/build_rpm.sh
```

## 自动化测试与验证

```bash
# 运行全栈静态守卫、契约、识别、12 命令、Lua 与安装对称性单测（42 项）
python3 -m unittest discover -s tests -v

# 运行守护进程单元测试（22 项）
python3 -m unittest discover -s daemon/tests -v

# 编译并运行 C11 inputd 单元测试（13 项，需 Linux + gcc）
make -C inputd test

# AlmaLinux 10 实机三层端到端烟测
./tests/e2e_verify_alma.sh --user "$USER"
```

## 治理与架构文档导航

| 文档 | 职责 |
| :--- | :--- |
| [ROADMAP.md](ROADMAP.md) | **总开发路线图（M0–M5，17/17 里程碑已全部完成）**与 5 轨交付状态 |
| [docs/CHARTER.md](docs/CHARTER.md) | **总开发纲要与永久架构锁（L1–L6）**、安全红线与 DoD |
| [docs/PROTOCOL_CONTRACTS.md](docs/PROTOCOL_CONTRACTS.md) | **冻结跨层契约 v1**：`inputd` Socket、ShellBridge D-Bus、Daemon D-Bus 与 JSON Schema |
| [docs/FEATURE_SPEC.md](docs/FEATURE_SPEC.md) | **1:1 功能、算法与浅色扁平 UI 规范**：识别参数、助记符、4 色轨迹、热区与 12 命令 |
| [docs/SESSION_BRIEFS.md](docs/SESSION_BRIEFS.md) | Track A–E 5 路并行实施任务书与联调核查记录 |

## 项目目录结构（98 文件，100% Unix LF）

```text
wgestures-linux/
├── README.md
├── ROADMAP.md
├── docs/                       # CHARTER / PROTOCOL_CONTRACTS / FEATURE_SPEC / SESSION_BRIEFS
├── inputd/                     # Track A: C11 evdev/uinput 代理 + Makefile + systemd/udev + C 单测
├── shell-extension/            # Track B: GNOME Shell 47-49 伴生扩展 (wgestures-shell@wgestures-linux)
├── daemon/                     # Track C: Python 核心引擎、4/8 向识别、12 命令、liblua-5.4.so 与单测
├── ui/                         # Track D: GTK4 浅色扁平 4 标签设置界面、录制器、SearchBox 与快速入门
├── assets/                     # 原创 SVG 图标、5 页快速入门插图与 .desktop 模板
├── packaging/                  # Track E: AlmaLinux 10 RPM Spec 与 build_rpm.sh
├── tests/                      # 42 项全栈单测/净室静态守卫 + e2e_verify_alma.sh
├── install.sh                  # Mode A 对称安装脚本 (Unix LF)
└── uninstall.sh                # Mode A 对称无损卸载脚本 (Unix LF)
```
