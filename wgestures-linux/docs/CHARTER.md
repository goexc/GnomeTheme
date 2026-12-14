# WGestures for Linux 总开发纲要（Development Charter）

> **生效日期**：2026-12-13  
> **适用范围**：所有参与 `wgestures-linux/` 实施的开发者与多会话并行 AI Agent。  
> **配套文档**：[ROADMAP.md](../ROADMAP.md)、[PROTOCOL_CONTRACTS.md](PROTOCOL_CONTRACTS.md)、[FEATURE_SPEC.md](FEATURE_SPEC.md)。

---

## 一、项目定位与独立边界

`wgestures-linux/` 是一个面向 **AlmaLinux 10（默认 GNOME Shell 47–49 / Mutter 49 / Wayland / GTK 4.16 / PipeWire）** 的 **100% 开源净室（Clean-Room）WGestures 1.8.5.0 复刻项目**。

- **严格独立、零反向耦合**：不得依赖本仓库根目录下的 `src/`、`tokens/`、`aero7-glass@aero7-theme` 或 `potplayer-linux/`；在全新默认 AlmaLinux 10 GNOME 环境下应能一键安装并达到 100% 完整体验。
- **与 Aero7 Glass 和平共存**：若目标机同时安装了 Aero7 Glass Suite，本扩展与 `aero7-glass` 必须在以下 4 个交互面保持互不冲突：
  1. `Super` 键：仅当用户按住 `Super` 并产生鼠标有效移动时吞噬 `KEY_LEFTMETA`，单点 `Super` 或 `Super+R/E/Tab` 原样透传给 GNOME/Aero7；
  2. `Alt+Tab`：`TaskSwitcherCommand` 注入标准 `Alt+Tab` 键盘事件，天然兼容原生 GNOME 切换器与 Aero7 2D `Alt+Tab`；
  3. 托盘显示：扩展默认在原生 GNOME Top Bar 注册 `PanelMenu.Button`；若检测到 Top Bar 被隐藏（或启用 SNI 模式），同时兼容标准 `StatusNotifierItem`；
  4. 窗口样式：`wgestures-ui` 自身遵循原版 WGestures 浅色扁平风格，不强行侵入全局 GTK 主题。

---

## 二、永久架构锁（Architecture Locks L1–L6）

以下 6 项为核心架构决策，后续实施会话**必须严格遵守**，未经路线图会话或用户明确批准不得推翻：

| 锁号 | 决策主题 | 锁定规范 |
| :---: | :--- | :--- |
| **L1** | **三层混合架构** | `inputd`（C11 `evdev`/`uinput`）+ `shell-extension`（GJS ESM）+ `daemon`/`ui`（Python 3.12 + GTK4 + `liblua-5.4.so`）。严禁试图用纯 GNOME 扩展 `captured-event` 拦截 Wayland 应用右键，也严禁删去 Shell 伴生扩展退化为无轨迹盲操作。 |
| **L2** | **相对位移零漂移透传原则** | `inputd` 仅扣留触发键（Right/Middle/X1/X2/Super）与吞噬手势期修饰键（Left/Middle/Right/Wheel/X1/X2），**所有 `REL_X`/`REL_Y` 鼠标移动事件必须原样实时透传至 `/dev/uinput`**；轨迹绘制、触发角与摩擦边坐标全部以 Shell 扩展的 `global.get_pointer()` 逻辑坐标为单一真相源。 |
| **L3** | **Mode A 最小权限输入服务 & 防锁死铁律** | 安装时通过 `udev` 规则（专用组 `wgestures-input` 访问 `/dev/uinput` 与 `/dev/input/event*`）+ `systemd` 系统服务 `wgestures-inputd.service` 运行 `inputd`，**禁止要求把普通桌面用户加入 `input` 组**，也**禁止把 Python/Lua/UI 跑在 root 下**。Unix Socket (`/run/wgestures/inputd.sock`) 必须通过 `SO_PEERCRED` 校验连接方 UID。`inputd` 必须内置 **500ms 心跳看门狗**（用户态守护进程断连或无响应时立刻降级为全透传）、信号清理、热插拔检测与**默认忽略触控板**（避免破坏 GNOME 多指手势）。 |
| **L4** | **零第三方 pip 依赖 & 纯 Linux 原生配置** | Python 代码仅允许使用 **Python 3.12 标准库 + AlmaLinux 10 官方仓库预装的 PyGObject (`GTK4`/`Gio`/`Gdk`/`Cairo`/`Pango`) + `ctypes` 加载系统预装 `liblua-5.4.so`**。采用干净的 Linux 原生 JSON 配置格式（`~/.config/wgestures-linux/`），**明确不实现** Windows `.wg2`/`.wgb` 旧配置导入。 |
| **L5** | **视觉宪法：原版 WGestures 浅色扁平布局** | 设置界面严格贴近 Windows 原版 WGestures 1.8.5.0 的**清爽浅色扁平风格**（纯白 `#FFFFFF` 内容底 + 极浅灰 `#F7F8FA` 侧栏/分组底 + 标志性天青蓝 `#27D9F8` / `#1BA8D8` 强调色 + 1px `#DDE2E8` 细边框 + 紧凑表单密度 + 4 标签结构），**不套用 Aero7 毛玻璃，也不堆砌大圆角重阴影 Web 卡片**。桌面轨迹覆盖层 1:1 复刻原版 4 色方案与白边投影胶囊 HUD。 |
| **L6** | **中英双语优先 & 净室安全规范** | 所有用户可见界面、托盘菜单、HUD 反馈与预设描述必须同步提供 **`zh-CN`（简体中文）与 `en`（英文）** 100% 键对齐并支持实时切换。**严禁**将任何 Windows `.exe`/`.dll`/`.ico`/`.png` 原版二进制或图标复制进仓库，所有图标/插图必须为原创 SVG。所有脚本/源码/配置文件必须使用 **Unix LF (`\n`)** 换行。 |

---

## 三、目录所有权与并行开发隔离矩阵

为支持多会话同时推进而不产生文件冲突，按模块切分为 **5 条独立轨道（Track A–E）**：

| 轨道 | 归属目录（独占写入边界） | 技术栈 | 禁止触碰范围 |
| :--- | :--- | :--- | :--- |
| **Track A（输入代理层）** | `wgestures-linux/inputd/**` | C11 / Makefile / systemd / udev | 禁止修改 `shell-extension/`、`daemon/`、`ui/`、`docs/PROTOCOL_CONTRACTS.md` |
| **Track B（Shell 伴生扩展）** | `wgestures-linux/shell-extension/**` | GJS ESM / GNOME Shell 47–49 / Cairo | 禁止修改 `inputd/`、`daemon/`、`ui/`、`docs/PROTOCOL_CONTRACTS.md` |
| **Track C（核心引擎与命令）** | `wgestures-linux/daemon/**` | Python 3.12 stdlib / Gio / ctypes `liblua` | 禁止修改 `inputd/`、`shell-extension/`、`ui/`、`docs/PROTOCOL_CONTRACTS.md` |
| **Track D（设置 UI 与引导）** | `wgestures-linux/ui/**`、`wgestures-linux/assets/**` | Python 3.12 + GTK 4.16 + CSS + SVG | 禁止修改 `inputd/`、`shell-extension/`、`daemon/` |
| **Track E（测试、安装与打包）** | `wgestures-linux/tests/**`、`wgestures-linux/packaging/**`、`wgestures-linux/install.sh`、`wgestures-linux/uninstall.sh` | Python `unittest` / Bash / RPM Spec | 仅在联调收口期按需小修其他轨道集成缺陷 |

> **契约变更红线**：`docs/PROTOCOL_CONTRACTS.md` 为跨轨道冻结契约。如实施会话发现协议字段确需调整，**不得擅自单边修改**，必须在回复中明确列出提案，回到路线图会话统一修订后再同步下游轨道。

---

## 四、不可违反的安全与兼容性红线

1. **锁屏彻底隔离**：
   - `shell-extension/metadata.json` **严禁**包含 `"unlock-dialog"`（仅允许 `"session-modes": ["user"]`）；
   - `daemon` 监听 `org.gnome.ScreenSaver` 的 `ActiveChanged(bool)`，锁屏激活期间立即通知 `inputd` 进入 `passthrough` 模式。
2. **信号与资源零泄漏**：
   - GNOME Shell 扩展在 `disable()` 中必须 100% 断开所有信号、注销 D-Bus 对象、销毁 Cairo 叠加层与顶栏按钮、移除全部 `GLib.Source` 定时器并释放任何活动 `pushModal`。
3. **无损对称安装与卸载**：
   - `install.sh` 写入的 `udev` 规则、系统组、`/usr/local/libexec/wgestures-inputd`、`systemd` 服务、GNOME Shell 扩展、`~/.local/share/applications/` `.desktop` 与自启项，必须在 `uninstall.sh` 中 100% 对称清理，且不得破坏任何系统既有配置。
4. **左手鼠标与多屏 HiDPI 兼容**：
   - 必须响应 `org.gnome.desktop.peripherals.mouse left-handed` 与显示器热插拔（`monitors-changed`），严禁写死单屏 `1920×1080` 或 `2560×1440` 像素常量。

---

## 五、单次任务完成定义（Definition of Done, DoD）

每个实施会话交付本轨道任务前，必须满足：

1. **语法与静态完整**：
   - Track A：`gcc -Wall -Wextra -Werror -std=c11` 在 AlmaLinux 10.3 零警告编译通过；
   - Track B：`gjs` / JS 语法检查零报错，静态审计 `enable()`/`disable()` 清理对称；
   - Track C/D：`python3 -m py_compile` 零报错、无第三方 pip 依赖、中英文 i18n 键 100% 对齐；
   - 全部提交文件 100% Unix LF 换行，零 Windows 原版二进制/图片污染。
2. **契约符合性**：
   - 严格按照 [PROTOCOL_CONTRACTS.md](PROTOCOL_CONTRACTS.md) 实现报文结构、D-Bus 签名与配置字段，并提供对应的 Mock/单元测试覆盖。
3. **实机验证（涉及输入、Shell、命令或安装流时）**：
   - 在 AlmaLinux 10.3（GNOME 49.5 Wayland）测试机验证功能无异常且 `journalctl` 无新增报错。
4. **回报路线图状态**：
   - 实施会话结束后**不要并发改写根目录 `ROADMAP.md`**；仅在汇报中列出完成的任务编号（如 `M0.1`、`M1.2`）或由集成收口步骤统一勾选 `wgestures-linux/ROADMAP.md`。
