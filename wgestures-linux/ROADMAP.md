# WGestures for Linux 总开发路线图（Master Roadmap）

> **基线日期**：2026-12-13（**v1.0 全量交付收口：Wave 1 Track A–D 与 Wave 2 Track E 已全部完成并通过 AlmaLinux 10.3 GNOME 49.5 Wayland 实机端到端验收，17/17 里程碑全绿落盘**）  
> **配套文档**：[docs/CHARTER.md](docs/CHARTER.md)（架构锁 L1–L6 与红线）、[docs/PROTOCOL_CONTRACTS.md](docs/PROTOCOL_CONTRACTS.md)（冻结 Socket / D-Bus / JSON 契约）、[docs/FEATURE_SPEC.md](docs/FEATURE_SPEC.md)（1:1 识别算法、12 命令、默认预设与浅色扁平 UI 规范）、[docs/SESSION_BRIEFS.md](docs/SESSION_BRIEFS.md)（5 路并行会话详细任务书与验收清单）。  
> **治理定位**：本路线图作为总控看板，具体编码任务由独立并行会话按下方 **Track A–E** 认领实施；各实施会话**勿并发修改本文件**，阶段收口时统一更新状态。

---

## 一、最终交付目标（v1.0 North Star）

在 **全新默认 AlmaLinux 10（GNOME 49 / Wayland / PipeWire / GTK 4.16）** 桌面环境中，打造零依赖 Aero7、开箱即用、长期稳定日用的 **WGestures 1.8.5.0 1:1 开源复刻套件**：

1. **输入手感 1:1**：右键 / 中键 / X1 / X2 / Super 键触发、4/8 方向识别、7 种修饰键与立即执行、短按右键无延迟重放、起始停留 200ms 无损右键拖拽、中途停留超时、左手鼠标同步、全局暂停热键。
2. **视觉反馈 1:1**：跨多屏/HiDPI/全屏窗口的零抢焦透明 Cairo 平滑轨迹（4 色自定义 + 白边投影）、浮动命令名称与助记符/动态音量状态 HUD 胶囊、60fps 淡出动画。
3. **12 大内置命令 + 触发角与摩擦边**：全部 12 类命令（含 PipeWire 音量实时反馈、交互式 `Alt+Tab`、Web 搜索与 `SearchBox`、`Cmd` 6 环境变量与工作目录、原生 `liblua-5.4.so` 沙箱脚本）、4 触发角 + 4 摩擦边多屏检测。
4. **应用上下文规则 1:1**：指针下方窗口优先、全屏自动禁用、按应用独立手势/继承全局/黑名单、跨窗十字瞄准器取应用。
5. **浅色扁平 UI & 中英双语**：贴近原版 WGestures 浅色扁平 4 标签设置界面、实时手势录制、交互式快速入门、`zh-CN` / `en` 100% 双语即时热切换。
6. **Mode A 最小权限安全发行**：`udev` 规则 + `wgestures-inputd.service` + `SO_PEERCRED` 鉴权 + 500ms 看门狗防锁死 + 锁屏自动透传 + 对称 `install.sh` / `uninstall.sh` + EL10 RPM Spec + 自动化测试全绿。

---

## 二、分阶段里程碑清单（M0 – M5）

> 状态图例：`[ ]` 待启动 ｜ `[/]` 进行中 ｜ `[x]` 已验收落盘

### M0：三层核心通道 PoC 与实机去风险（Wave 1 首要闭环 — `已完成 3/3`）
- [x] **M0.1（Track A）**：实现 `inputd/` C11 原型（`wgestures-inputd`、`Makefile`、`99-wgestures-inputd.rules`、`wgestures-inputd.service`）：
  - 自动发现带 `EV_REL` + `BTN_RIGHT` 的鼠标设备（默认排除触控板）与键盘设备；
  - `EVIOCGRAB` + `/dev/uinput` 虚拟鼠键创建、**相对位移 `REL_X`/`REL_Y` 零延迟透传**；
  - 右键按下扣留、死区外发 `gesture_start`、死区内抬起无损重放右键点击、起始停留 `200ms` 补发按下进入原生右键拖拽；
  - `/run/wgestures/inputd.sock` NDJSON 协议、`SO_PEERCRED` 活跃会话校验、500ms 心跳看门狗自动降级全透传、`SIGTERM`/`SIGINT` 安全退出与热插拔监控。
- [x] **M0.2（Track B）**：实现 `shell-extension/` GNOME Shell 47–49 伴生扩展基础骨架（`wgestures-shell@wgestures-linux`）：
  - `metadata.json`（严格 `"session-modes": ["user"]`）、Session D-Bus `org.wgestures.ShellBridge` 导出；
  - `GetContextAtPointer()`、`GetFocusedContext()`、`GetMonitorInfo()`；
  - 全桌面穿透 `St.DrawingArea` Cairo 轨迹画布（`BeginTrail` / `SetTrailFeedback` / `EndTrail` + ~60Hz `StrokeSample` 逻辑坐标流）；
  - `disable()` 零泄漏完整销毁验证。
- [x] **M0.3（Track C）**：实现 `daemon/` 最小协调主循环与配置底座：
  - 连接 `inputd.sock`（含 200ms 心跳）与 `org.wgestures.ShellBridge`，导出 `org.wgestures.Daemon`；
  - `config.json` / `gestures.json` 读写校验与默认生成；
  - 跑通核心协调闭环（已通过 Mock 与实机 Session D-Bus + Socket 心跳验证；三层全联动实机验证由 `M5.3` 统一收口）。

### M1：完整手势识别引擎、全触发修饰矩阵与视觉完全体（Wave 1 — `已完成 3/3`）
- [x] **M1.1（Track A）**：`inputd` 完整输入矩阵：
  - 支持全部触发键（Right / Middle / X1 / X2 + **Super 键触发且单点/组合键无损回放**）；
  - 手势期间吞噬全部 7 种修饰键（滚轮上下 / 左 / 中 / 右 / X1 / X2）；
  - 中途停留超时（`stay_timeout` + `perform_normal_on_timeout`）、左手鼠标交换同步；
  - 全局暂停快捷键（`Ctrl+Alt+Shift+W` 可配置）与 `Shift+左+中` 显隐托盘监听；
  - 完整 `inject_keys`（含 `down`/`up`/`tap`/`sleep`）与 `inject_mouse` 虚拟注入引擎。
- [x] **M1.2（Track C）**：`GestureParser` 1:1 识别引擎：
  - 4/8 方向扇区判定、`step_size`/`effective_move`/`max_gesture_steps`、相邻去重；
  - 纯修饰键无轨迹手势、`execute_on_modifier` 立即重复执行、修饰键命令生命周期（`on_recognized`/`on_modifier`/`on_ended`）；
  - 录制捕获模式（`StartCaptureMode`/`StopCaptureMode` → 发射 `GestureCaptured`）；
  - 完整助记符生成器（`◑ ↑ → ●`）与冲突检测器。
- [x] **M1.3（Track B）**：`CanvasGestureOverlay` 视觉完全体与顶栏托盘：
  - 三层 Cairo 渲染（投影 + `#FFFFFF` 白边 + 4 色主线 `#27D9F8`/`#2DDD00`/`#FF8040`/`#667999` + 贝塞尔平滑 + 512 点上限）；
  - 浮动命令名 / 助记符 / 动态状态反馈 HUD 胶囊（命中高亮强调色）与 60fps 淡出动画；
  - 原生 GNOME 顶栏 `PanelMenu.Button` 托盘指示器（彩色/黑白暂停态、中英菜单、点击开关/设置/快速入门/退出）及隐藏顶栏环境兼容。

### M2：12 大内置命令执行器与默认 Linux 预设库（Wave 1 — `已完成 3/3`）
- [x] **M2.1（Track B）**：Shell 侧系统能力接口补齐：
  - `WindowAction(win_id, op)` 全部 7 种操作（最大化/还原、最小化、关闭、置顶切换、左半屏、右半屏、激活窗口）；
  - `GetClipboardText()` / `SetClipboardText()` 异步剪贴板桥接；
  - `PickWindow()` 模态十字准星跨窗点选器。
- [x] **M2.2（Track C）**：全部 12 类命令执行器落地：
  - 基础输入类：`HotKeyCommand`、`SendTextCommand`（含 `{sleep N}` 与剪贴板原子 UTF-8/中文输入 + 还原）、`TaskSwitcherCommand`（交互式 `Alt+Tab` + 滚轮切窗）；
  - 系统与窗口类：`WindowControlCommand`、`ChangeAudioVolumeCommand`（PipeWire `wpctl` 静音/调音 + `ReportStatus` 实时 HUD 反馈）、`PauseWGesturesCommand`、`DoNothingCommand`；
  - 外部启动与搜索类：`WebSearchCommand`（自动 `Ctrl+C` + 剪贴板比对 + 搜索引擎/浏览器选择 + 无选区拉起 `SearchBox`）、`GotoUrlCommand`、`OpenFileCommand`、`CmdCommand`（6 个 `WG_*` 环境变量 + 首行注释描述 + `AutoSetWorkingDir` + 终端选项）；
  - 脚本引擎：`ScriptCommand`（`ctypes` 加载系统 `liblua-5.4.so`，独立持久化 State、修饰键生命周期钩子、`Context` & `WG` API、`lua_sethook` 5s 超时熔断）。
- [x] **M2.3（Track C）**：出厂 Linux 默认手势预设库（`defaults.py`）与 `zh-CN` / `en` 核心文案模块（`i18n.py`）。

### M3：应用上下文规则、触发角与摩擦边（Wave 1 — `已完成 2/2`）
- [x] **M3.1（Track B）**：`EdgeInteractDetector` 1:1 多屏移植与上下文推送：
  - 4 触发角 + 4 摩擦边（仅在外边界触发、忽略多屏内拼接边、防误触冷却、全屏静默、可选接管 GNOME 原生左上角热区）；
  - `ActiveContextChanged` 实时信号（焦点/全屏/指针下窗口变化）与 `LeftHandedChanged` 信号。
- [x] **M3.2（Track C）**：上下文规则与状态同步器：
  - 指针下方窗口优先（`prefer_cursor_window`）+ 执行前自动激活窗口；
  - 多维应用匹配（`app_id` / `wm_class` / `exe_path`）、每应用独立手势/继承全局/黑名单，实时向 `inputd` 推送 `passthrough` 状态保证黑名单与全屏应用点击零延迟；
  - `org.gnome.ScreenSaver` 锁屏监听自动切入安全透传；
  - 绑定 4 触发角 + 4 摩擦边至统一 12 类命令调度器。

### M4：1:1 原版浅色扁平 GTK4 设置界面与辅助窗口（Wave 1 — `已完成 3/3`）
- [x] **M4.1（Track D）**：原创 SVG 资产与浅色扁平样式体系（`assets/` + `ui/style.css` + `ui/i18n.py`）：
  - 原创 SVG 托盘彩色/黑白图标、应用 Logo、十字瞄准图标、快速入门插图；
  - 严格对齐 [FEATURE_SPEC.md](docs/FEATURE_SPEC.md) §5 的浅色扁平 CSS（`#FFFFFF`/`#F5F7FA`/`#1FA9E0`/`1px #DCE1E8` 细框，隔离系统深色/外部主题干扰）；
  - 完整 `zh-CN` / `en` 双语热切换（切换后即时刷新 UI + 通知 `daemon`/`shell`）。
- [x] **M4.2（Track D）**：4 标签主设置窗（`ui/settings_window.py`）与 12 套命令编辑视图（`ui/command_views.py`）：
  - **手势页**：左侧应用列表（拖拽排序 + 增删改）、右侧手势表（禁用/继承开关、拖拽排序、增删改、恢复默认/导出导入原生 JSON）、底部 `修饰键立即执行` + 12 套动态命令参数面板（含实时快捷键录制按钮）；
  - **触发角 & 摩擦边页**：交互式显示器 8 热区示意图 + 复用命令编辑面板；
  - **常规页**：触发键、8 方向、灵敏度/超时微调框、指针下窗口/全屏禁用、4 色拾色器、开机自启、托盘显隐、暂停热键录制、双语选择；
  - **关于页**：版本信息、`inputd`/`shell` 实时健康诊断、快速入门入口与更新日志。
- [x] **M4.3（Track D）**：4 个配套子窗落地：
  - `EditGestureDialog`（实时手势录制 + 助记符预览 + 冲突提示）；
  - `EditAppDialog`（十字瞄准器调 `ShellBridge.PickWindow()` + `.desktop` 列表浏览 + 可执行文件选择器）；
  - `SearchBoxWindow`（无边框极简搜索弹窗，响应 `OpenSearchBoxRequested`）；
  - `QuickStartWindow`（5 页交互式手势入门，真实手势可翻页/关闭）。

### M5：集成验收、自动化测试与 AlmaLinux 10 发行打包（Wave 2 — `已完成 3/3`）
- [x] **M5.1（Track E）**：全栈自动化单元测试与静态守卫（`tests/`）：
  - 静态完整性守卫：零第三方 pip 依赖 AST 检查、Unix LF 检查、净室无 Windows 二进制审计、`zh-CN`/`en` 100% 键对齐、Shell 扩展 `unlock-dialog` 禁用与启停清理审计；
  - 协议契约与核心单测：NDJSON 帧编解码、`GestureParser` 4/8 方向与修饰键、`SendText` 解析器、应用多维匹配、Lua 5.4 沙箱超时、`EdgeInteractDetector` 折返判定、安装/卸载对称性测试。
- [x] **M5.2（Track E）**：对称安装/卸载脚本与 EL10 RPM 打包：
  - `install.sh` / `uninstall.sh`（Unix LF）：编译安装 `wgestures-inputd`、部署 `udev` 规则 + `wgestures-input` 组 + `systemd` 系统服务 + `systemd --user` 守护进程服务（与 XDG 自启去重）+ GNOME Shell 扩展 + GTK4 UI `.desktop`；`uninstall.sh` 100% 对称无损清理（支持 `--purge`）；
  - `packaging/wgestures-linux.spec` 与 `packaging/build_rpm.sh`（已在 AlmaLinux 10.3 实机成功构建 `.x86_64.rpm` 与 `.src.rpm` 并通过 `%check`）。
- [x] **M5.3（联合验收）**：AlmaLinux 10.3 实机端到端回归：
  - 全新默认 GNOME 49.5 Wayland 会话（双屏 2560×1440 + 1920×1080）& Aero7 Glass 共存会话双场景全绿；
  - SELinux Enforcing + Mode A 最小权限、`SO_PEERCRED` 越权拦截、USB 鼠标热插拔、触控板零误抓、右键短按/200ms 拖拽/修饰键立即执行、左手鼠标同步、12 命令与真实 `liblua-5.4.so`、500ms 看门狗防锁死与 `uninstall.sh` 100% 复原全部实测通过。

---

## 三、多会话零冲突并行派发矩阵（Wave 调度表）

按照冻结契约 [docs/PROTOCOL_CONTRACTS.md](docs/PROTOCOL_CONTRACTS.md)，**Wave 1 即可同时开启 4 路并行会话**（互不阻塞、独占目录、零文件冲突）：

| 派发批次 | 并行轨道 | 独占目录边界 | 认领里程碑 | 当前状态 |
| :---: | :--- | :--- | :--- | :---: |
| **Wave 1** | **Track A**（C11 输入代理） | `wgestures-linux/inputd/**` | `M0.1` + `M1.1` | ✅ 已验收（15 文件 / 13/13 C 单测 / 0 warning） |
| **Wave 1** | **Track B**（GNOME Shell 扩展） | `wgestures-linux/shell-extension/**` | `M0.2` + `M1.3` + `M2.1` + `M3.1` | ✅ 已验收（8 文件 / GNOME 49.5 实机双屏验收） |
| **Wave 1** | **Track C**（Python 核心与 12 命令） | `wgestures-linux/daemon/**` | `M0.3` + `M1.2` + `M2.2` + `M2.3` + `M3.2` | ✅ 已验收（31 文件 / 22/22 单测 / Lua 5.4 实测） |
| **Wave 1** | **Track D**（GTK4 浅色扁平 UI） | `wgestures-linux/ui/**`, `wgestures-linux/assets/**` | `M4.1` + `M4.2` + `M4.3` | ✅ 已验收（28 文件 / 263 键双语 / GTK 4.16 零警告） |
| **Wave 2** | **Track E**（测试、安装与实机联调） | `wgestures-linux/tests/**`, `wgestures-linux/packaging/**`, `install.sh`, `uninstall.sh` | `M5.1` + `M5.2` + `M5.3` | ✅ 已验收（10 文件 / 42+22+13 全测全绿 / EL10 RPM & 实机双场景验收） |

### 可直接复制的多会话派发指令模板

在新建实施会话中，直接发送以下对应指令即可零铺垫开工：

- **会话 1（Track A — `inputd`）**：
  > 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md` 与 `wgestures-linux/docs/PROTOCOL_CONTRACTS.md`（契约 1），认领 **Track A（`M0.1` + `M1.1`）**，在 `wgestures-linux/inputd/` 内完成 C11 `wgestures-inputd`、Makefile、udev 规则与 systemd 服务文件，并在 AlmaLinux 10.3 测试机验证零警告编译与看门狗安全机制。
- **会话 2（Track B — `shell-extension`）**：
  > 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md`、`PROTOCOL_CONTRACTS.md`（契约 2）与 `FEATURE_SPEC.md`（§2–§3），认领 **Track B（`M0.2` + `M1.3` + `M2.1` + `M3.1`）**，在 `wgestures-linux/shell-extension/` 内完成 GNOME Shell 47–49 伴生扩展（Cairo 轨迹与 HUD、指针下窗口感知、触发角与摩擦边、窗口控制、剪贴板、十字准星选窗与顶栏托盘）。
- **会话 3（Track C — `daemon`）**：
  > 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md`、`PROTOCOL_CONTRACTS.md`（契约 1–4）与 `FEATURE_SPEC.md`（§1, §4），认领 **Track C（`M0.3` + `M1.2` + `M2.2` + `M2.3` + `M3.2`）**，在 `wgestures-linux/daemon/` 内完成 Python 3.12 核心守护进程、4/8 向手势识别器、全部 12 类命令（含 `liblua-5.4.so` 脚本沙箱）、默认 Linux 预设、上下文同步与中英双语模块。
- **会话 4（Track D — `ui` & `assets`）**：
  > 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md`、`PROTOCOL_CONTRACTS.md`（契约 2–4）与 `FEATURE_SPEC.md`（§5），认领 **Track D（`M4.1` + `M4.2` + `M4.3`）**，在 `wgestures-linux/ui/` 与 `wgestures-linux/assets/` 内完成原版 WGestures 浅色扁平风格 GTK4 设置界面（4 标签 + 12 套命令子视图 + 录制弹窗 + 十字瞄准添加应用 + SearchBox + 5 页交互式快速入门 + 原创 SVG 资产 + 中英双语热切换）。
- **会话 5（Track E — 集成验收、测试与打包，Wave 1 交付后启动）**：
  > 请加载 `wgestures-linux-dev` Skill，认领 **Track E（`M5.1` + `M5.2` + `M5.3`）**，补全 `wgestures-linux/tests/` 全套单元测试与净室静态守卫、编写对称 `install.sh`/`uninstall.sh` 与 EL10 RPM Spec，并在 AlmaLinux 10.3 实机完成端到端联调验收。

---

## 四、路线图变更记录

- `2026-12-13 (v1.0.1 热修 & AlmaLinux 10.3 常驻安装实测通过)`：修复 VMware Workstation 无缝绝对鼠标 `/dev/input/event2`（`EV_ABS` + `BTN_RIGHT`，同样兼容 QEMU/KVM USB Tablet 与 VirtualBox）被 `inputd` 跳过的实机问题——扩展 `evdev_mgr.c` / `uinput_dev.c`（按需创建 `"WGestures Virtual AbsPointer"`）/ `state_machine.c` / `main.c`（无截断定点绝对位移累加 + L2 零漂移透传），C 单测扩充至 **14/14** 全绿，并在 AlmaLinux 10.3 完成 Mode A 常驻安装与实机多轮手势验证通过。
- `2026-12-13 (Wave 2 / Track E v1.0 收口)`：完成 `M5.1` + `M5.2` + `M5.3`（17/17 里程碑全部勾绿）——交付 `tests/` 全套 42 项静态守卫与单元/契约测试 + `e2e_verify_alma.sh`、Mode A 对称 `install.sh`/`uninstall.sh`、EL10 `packaging/wgestures-linux.spec` 与 `build_rpm.sh`；联调收口修复 4 项交接/实机细节（`wgestures-ui` 增补 `/usr/local/share/wgestures-linux/ui` 导入路径、`ui/config_store.py` 离线预设 1:1 对齐 `daemon/defaults.py` 46 全局+3 应用并实现 `systemd --user` / XDG 自启去重、`daemon/app.py` 消除 `SIGTERM` 时 GLib `source_remove` 双删警告）；在 AlmaLinux 10.3（GNOME 49.5 Wayland + SELinux Enforcing）实机完成硬件 `evdev`/`uinput` 热插拔与触控板隔离、500ms 看门狗防锁死、`SO_PEERCRED` 拦截、默认双屏（2560×1440 + 1920×1080）与 Aero7 共存双场景联调、真实 `liblua-5.4.so` 测试、EL10 RPM/SRPM 构建及 `uninstall.sh` 100% 对称还原验收。
- `2026-12-13 (Wave 1 验收收口)`：完成 Track A–D 四路并行交付总控核查——共 82 个源码/资产文件 100% Unix LF、44/44 Python 文件 `py_compile` 零报错、AST 零第三方 pip 依赖、契约 1–4（NDJSON 报文、`org.wgestures.ShellBridge` 13 方法/6 信号、`org.wgestures.Daemon` 10 方法/4 信号、`config.json` 24+11 键、12 类命令、`--search-box` CLI 参数、`daemon` 98 键与 `ui` 263 键中英双语）100% 跨轨道对齐；13 项 C 单测 + 22 项 Daemon 单测 + 4 轨道 AlmaLinux 10.3 实机单项验证全绿。正式勾选 `M0.1–M4.3`（14/14），开放 **Wave 2（Track E：`M5.1–M5.3`）**。
- `2026-12-13 (立项冻结)`：完成 WGestures 1.8.5.0 深度逆向拆解与 AlmaLinux 10.3（GNOME 49.5 Wayland）实机可行性验证；确立独立子目录 `wgestures-linux/`、Mode A 最小权限输入服务、纯 Linux 原生配置（不导入 `.wg2`/`.wgb`）、中英双语与浅色扁平 UI 规范；冻结跨层契约并发布 M0–M5 路线图及 Track A–E 五路并行派发表。
