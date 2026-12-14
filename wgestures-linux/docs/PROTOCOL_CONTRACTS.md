# WGestures for Linux 跨层接口与数据契约（Frozen Protocol Contracts v1）

> **状态**：已冻结（Frozen v1.0，2026-12-13）  
> **用途**：确保并行开发的 Track A（C11 `inputd`）、Track B（GNOME Shell 扩展）、Track C（Python 核心守护进程）、Track D（GTK4 设置 UI）与 Track E（测试/打包）在零沟通下 100% 二进制/接口对齐。  
> **变更规则**：任何实施会话不得单边更改本文件中的路径、Bus 名、字段名或枚举值；确需演进须回报路线图会话统一升版。

---

## 契约 1：`wgestures-inputd` ↔ `wgestures-daemon` Unix Socket 协议

### 1.1 传输与鉴权（Mode A 最小权限）
- **Socket 路径**：`/run/wgestures/inputd.sock`（`AF_UNIX`，`SOCK_STREAM`，权限 `0666`，目录 `/run/wgestures` 权限 `0755`，由 `systemd` `RuntimeDirectory=wgestures` 自动管理）。
- **连接鉴权（`SO_PEERCRED`）**：
  1. `inputd` 在 `accept()` 后立即调用 `getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &cred, ...)` 获取对端 `uid`/`pid`；
  2. 读取 `/run/systemd/seats/seat0` 的 `ACTIVE=<session_id>` 及 `/run/systemd/sessions/<session_id>` 的 `UID=<uid>`（验证 `TYPE=wayland` 或 `TYPE=x11`），仅放行与当前活跃图形会话 `UID` 相同的客户端（单测模式支持环境变量 `WGESTURES_INPUTD_ALLOW_UID=<uid>` 覆盖）；
  3. 同一时刻仅允许 **1 个** 活跃 `daemon` 连接；新合法连接接入时优雅关闭旧连接。
- **帧格式**：**NDJSON（每行一条 UTF-8 JSON 对象，以 `\n` 结尾，单行上限 `8192` 字节）**。
- **看门狗防锁死**：
  - `daemon` 每 `200ms` 发送一次 `ping`；
  - 若 `inputd` 连续 `500ms` 未收到来自已连接 `daemon` 的任何消息，或对端断开，立即中止任何扣留状态（补发必要的 `UP` 避免卡键）、关闭连接并降级为 **100% 透传模式**。

### 1.2 通用位掩码枚举（跨全栈统一）

| 枚举名 | 数值定义（十进制 / 位） |
| :--- | :--- |
| **`TriggerButton`** | `0=None`, `1=Right`, `2=Middle`, `4=X1 (BTN_SIDE)`, `8=X2 (BTN_EXTRA)`, `16=Super (KEY_LEFTMETA)` |
| **`GestureModifier`** | `0=None`, `1=WheelUp`, `2=WheelDown`, `4=Middle`, `8=Left`, `16=Right`, `32=X1`, `64=X2` |
| **`GestureDir`** | `0=Up(↑)`, `1=RightUp(↗)`, `2=Right(→)`, `3=RightDown(↘)`, `4=Down(↓)`, `5=LeftDown(↙)`, `6=Left(←)`, `7=LeftUp(↖)` |

### 1.3 `daemon → inputd` 控制消息

```jsonc
// 1. 握手（连接后首条消息）
{"type":"hello","version":1}

// 2. 下发输入层运行参数（启动、配置变更或左手模式变更时下发）
{
  "type": "config",
  "trigger_mask": 15,                 // TriggerButton 位掩码 (1|2|4|8=15; 含 Super 为 31)
  "enable_super_trigger": false,      // 是否允许按住 Super 键等同右键触发
  "initial_valid_move": 5,            // 触发死区像素 (REL 欧氏位移累加阈值)
  "initial_stay_timeout": true,       // 起始停留超时（右键拖拽兼容）
  "initial_stay_timeout_ms": 200,
  "stay_timeout": false,              // 轨迹中途停留超时
  "stay_timeout_ms": 500,
  "perform_normal_on_timeout": false, // 中途超时是否转为普通点击
  "left_handed": false,               // 同步 GNOME left-handed 鼠标设置
  "pause_hotkey": {"mods": ["ctrl", "alt", "shift"], "key": "W"}
}

// 3. 实时运行态切换（由 daemon 根据黑名单/全屏/锁屏/手动暂停推送，保证点击零延迟直通）
{"type":"state","paused":false,"passthrough":false,"reason":"ok"}
// reason ∈ "ok" | "paused" | "blacklisted" | "fullscreen" | "locked" | "capture_ui"

// 4. 取消当前进行中的手势（可选补发普通点击）
{"type":"gesture_cancel","replay_normal":false}

// 5. 虚拟键盘注入（用于 HotKey / SendText / TaskSwitcher / WebSearch Ctrl+C）
// code 使用标准 Linux evdev KEY_* 整数码（如 KEY_LEFTCTRL=29, KEY_C=46, KEY_LEFTALT=56, KEY_TAB=15）
{
  "type": "inject_keys",
  "steps": [
    {"op": "down", "code": 29},
    {"op": "tap",  "code": 46},
    {"op": "sleep","ms": 20},
    {"op": "up",   "code": 29}
  ]
}

// 6. 虚拟鼠标注入
{"type":"inject_mouse","op":"click","btn":1,"delta":0}
// op ∈ "click" | "down" | "up" | "wheel"; btn: 1=Left, 2=Right, 3=Middle, 4=X1, 5=X2

// 7. 心跳（每 200ms）
{"type":"ping","seq":42}
```

### 1.4 `inputd → daemon` 事件消息

```jsonc
// 1. 握手确认
{"type":"hello_ack","version":1,"devices":[{"path":"/dev/input/event4","name":"Logitech Mouse","has_x1":true,"has_x2":true}]}

// 2. 触发键按下（已被 inputd 扣留，尚未判定是否进入手势）
{"type":"trigger_down","btn":1,"ts":1734076800123}

// 3. 移动超过 initial_valid_move，正式进入手势态（或按下任意修饰键直接进入）
{"type":"gesture_start","btn":1,"dist":6,"ts":1734076800130}

// 4. 手势期间按下的修饰键（已被 inputd 吞噬）
{"type":"modifier","btn":1,"mod":1,"ts":1734076800180}

// 5. 触发键抬起（was_gesture=false 时 inputd 已自动重放普通点击）
{"type":"trigger_up","btn":1,"was_gesture":true,"ts":1734076800250}

// 6. 超时通知（kind="initial" 时 inputd 已自动补发按下进入原生拖拽透传）
{"type":"stay_timeout","kind":"initial","btn":1,"ts":1734076800323}

// 7. 全局暂停快捷键 / Shift+左+中 显隐托盘
{"type":"hotkey_pause","ts":1734076800400}
{"type":"tray_toggle","ts":1734076800450}

// 8. 心跳响应
{"type":"pong","seq":42}
```

---

## 契约 2：GNOME Shell 伴生扩展 D-Bus 接口（`wgestures-shell`）

- **扩展 UUID**：`wgestures-shell@wgestures-linux`
- **Session Modes**：严格仅 `["user"]`（禁止 `"unlock-dialog"`）
- **D-Bus Bus Name**：`org.wgestures.ShellBridge`（运行于用户 Session Bus）
- **Object Path**：`/org/wgestures/ShellBridge`
- **Interface Name**：`org.wgestures.ShellBridge`

### 2.1 方法列表（Methods）

| 方法签名 | 说明 |
| :--- | :--- |
| `Ping() -> (s version)` | 连通性检测，返回扩展版本号（如 `"0.1.0"`） |
| `GetContextAtPointer() -> (s json)` | 返回指针坐标与指针正下方顶层窗口上下文 JSON（见 §2.3） |
| `GetFocusedContext() -> (s json)` | 返回当前焦点窗口上下文 JSON |
| `GetMonitorInfo() -> (s json)` | 返回所有显示器矩形、缩放因子与主屏索引 JSON 数组 |
| `BeginTrail(s options_json) -> (b ok)` | 启动全桌面穿透 Cairo 覆盖层并开启 ~60Hz 指针逻辑坐标采样（发射 `StrokeSample`）；`options_json` 含 `{color, border_color, width, show_path, show_label, fade_out, start_x, start_y}` |
| `SetTrailFeedback(s feedback_json) -> (b ok)` | 实时更新轨迹颜色与浮动 HUD 文本：`{color, label, mnemonic, recognized, status_text, accent_color}` |
| `EndTrail(b fade_out, b flash_accent) -> (b ok)` | 停止采样；若 `fade_out=true` 播放原版淡出动画后清空画布，否则立即隐藏 |
| `WindowAction(u win_id, s op) -> (b ok)` | 对指定窗口执行操作：`op` ∈ `maximize_restore` \| `minimize` \| `close` \| `toggle_top_most` \| `dock_left` \| `dock_right` \| `activate` |
| `PickWindow() -> (s json)` | 进入模态十字准星选窗（`Main.pushModal` + 十字光标），用户左键点击目标窗返回其上下文 JSON，按 `Esc`/右键返回 `{"cancelled":true}` |
| `GetClipboardText() -> (s text)` | 通过 `St.Clipboard.get_default()` 异步读取剪贴板纯文本（供 `WebSearchCommand` 与 `SendTextCommand` 使用） |
| `SetClipboardText(s text) -> (b ok)` | 写入纯文本到剪贴板 |
| `SetHotZoneConfig(s config_json) -> (b ok)` | 更新触发角与摩擦边配置：`{enable_hot_corners, enable_rub_edges, active_corners:[...], active_edges:[...], disable_in_fullscreen, override_gnome_top_left}` |
| `SetTrayState(b paused, b visible, s lang) -> (b ok)` | 刷新 GNOME 顶栏托盘图标（彩色/黑白暂停态）、可见性与中英菜单文案 |

### 2.2 信号列表（Signals）

| 信号签名 | 触发时机 |
| :--- | :--- |
| `ActiveContextChanged(s json)` | 焦点窗口切换、窗口全屏状态变更，或指针下应用切换（当 `prefer_cursor_window=true` 时按需触发） |
| `StrokeSample(i x, i y, t ts_ms)` | 仅在 `BeginTrail`～`EndTrail` 期间以 ~60Hz 发送精确逻辑屏幕坐标 |
| `HotCornerTriggered(s corner, i monitor_idx)` | `corner` ∈ `left_bottom` \| `left_top` \| `right_top` \| `right_bottom` |
| `EdgeRubbed(s edge, i monitor_idx)` | `edge` ∈ `left` \| `top` \| `right` \| `bottom` |
| `TrayAction(s action)` | `action` ∈ `toggle_pause` \| `open_settings` \| `quick_start` \| `quit` |
| `LeftHandedChanged(b left_handed)` | GNOME `left-handed` 设置实时变化 |

### 2.3 窗口上下文 JSON 格式

```json
{
  "x": 1280,
  "y": 720,
  "monitor": 0,
  "win_id": 1048581,
  "pid": 18294,
  "app_id": "org.mozilla.firefox",
  "wm_class": "firefox",
  "exe_path": "/usr/lib64/firefox/firefox",
  "display_name": "Firefox",
  "icon_name": "firefox",
  "title": "AlmaLinux - Mozilla Firefox",
  "is_fullscreen": false,
  "is_above": false,
  "is_maximized": false,
  "is_desktop": false
}
```

---

## 契约 3：`wgestures-daemon` ↔ `wgestures-ui` D-Bus 接口

- **D-Bus Bus Name**：`org.wgestures.Daemon`（Session Bus）
- **Object Path**：`/org/wgestures/Daemon`
- **Interface Name**：`org.wgestures.Daemon`

| 类型 | 签名 | 说明 |
| :--- | :--- | :--- |
| Method | `GetStatus() -> (s json)` | 返回 `{paused, inputd_connected, shell_connected, version, active_app}` |
| Method | `SetPaused(b paused) -> (b ok)` | 切换暂停/运行态 |
| Method | `ReloadConfig() -> (b ok, s err)` | 重新加载 `~/.config/wgestures-linux/{config,gestures}.json` 并热同步到 `inputd` 与 `shell` |
| Method | `StartCaptureMode() -> (b ok)` | 进入手势录制模式（供 `EditGestureForm` 实时抓取下一次手势而不执行命令） |
| Method | `StopCaptureMode() -> (b ok)` | 退出手势录制模式 |
| Method | `ResetDefaultGestures() -> (b ok)` | 恢复出厂 Linux 默认手势预设并重载 |
| Method | `TestCommand(s cmd_json) -> (b ok, s err)` | 测试执行一条命令 JSON |
| Method | `OpenSettings() -> (b ok)` | 单实例唤起设置窗口（转发信号或拉起 `wgestures-ui`） |
| Method | `OpenQuickStart() -> (b ok)` | 唤起交互式快速入门窗口 |
| Method | `Quit() -> (b ok)` | 优雅退出守护进程与 UI |
| Signal | `StatusChanged(s json)` | 暂停态或子层连接态变化 |
| Signal | `GestureCaptured(s gesture_json)` | 录制模式下捕获到手势：`{"button":1,"dirs":[4,2],"modifier":0}` |
| Signal | `ConfigReloaded()` | 配置重载完成 |
| Signal | `OpenSearchBoxRequested(s engine_name, s url_template, s browser_cmd)` | `WebSearchCommand` 无选中文本时拉起 `SearchBox` 迷你搜索弹窗 |

---

## 契约 4：Linux 原生 JSON 配置 Schema（v1）

配置目录：`$XDG_CONFIG_HOME/wgestures-linux/`（默认 `~/.config/wgestures-linux/`），包含两份 UTF-8 + Unix LF 文件。

### 4.1 `config.json`（常规与视觉配置）

```json
{
  "schema_version": 1,
  "language": "zh-CN",
  "first_run": true,
  "auto_start": true,
  "tray_icon_visible": true,
  "trigger_buttons": 15,
  "enable_super_trigger": false,
  "enable_8_dir": true,
  "max_gesture_steps": 12,
  "initial_valid_move": 5,
  "effective_move": 20,
  "step_size": 3,
  "initial_stay_timeout": true,
  "initial_stay_timeout_ms": 200,
  "stay_timeout": false,
  "stay_timeout_ms": 500,
  "perform_normal_on_timeout": false,
  "prefer_cursor_window": true,
  "disable_in_fullscreen": false,
  "enable_hot_corners": true,
  "enable_rub_edges": true,
  "override_gnome_top_left_corner": false,
  "pause_hotkey": {"mods": ["ctrl", "alt", "shift"], "key": "W"},
  "view": {
    "show_path": true,
    "show_command_name": true,
    "fade_out": true,
    "main_path_color": "#27D9F8",
    "middle_btn_path_color": "#2DDD00",
    "x_btn_path_color": "#FF8040",
    "unrecognized_path_color": "#667999",
    "path_border_color": "#FFFFFF",
    "path_width": 4.0,
    "path_border_width": 2.0,
    "path_shadow_width": 4.0
  }
}
```

### 4.2 `gestures.json`（全局手势、每应用规则、触发角与摩擦边）

```json
{
  "schema_version": 1,
  "global": {
    "enabled": true,
    "intents": [
      {
        "id": "uuid-or-slug",
        "name": "复制",
        "gesture": {"button": 1, "dirs": [0], "modifier": 0},
        "execute_on_modifier": false,
        "command": {"type": "hotkey", "mods": ["ctrl"], "keys": ["C"]}
      }
    ]
  },
  "apps": [
    {
      "id": "app-firefox",
      "name": "Firefox",
      "icon_name": "firefox",
      "match": {
        "app_id": "org.mozilla.firefox",
        "wm_class": "firefox",
        "exe_path": ""
      },
      "enabled": true,
      "inherit_global": true,
      "intents": []
    }
  ],
  "hot_corners": {
    "left_bottom":  {"type": "hotkey", "mods": ["super"], "keys": []},
    "left_top":     {"type": "hotkey", "mods": ["alt"], "keys": ["Tab"]},
    "right_top":    {"type": "hotkey", "mods": ["super"], "keys": ["Tab"]},
    "right_bottom": {"type": "hotkey", "mods": ["super"], "keys": ["D"]}
  },
  "rub_edges": {
    "left":   {"type": "cmd", "code": "# 设置\ngnome-control-center", "show_window": false, "auto_working_dir": false},
    "top":    {"type": "cmd", "code": "# 锁屏\nloginctl lock-session", "show_window": false, "auto_working_dir": false},
    "right":  {"type": "cmd", "code": "# 系统监视器\ngnome-system-monitor", "show_window": false, "auto_working_dir": false},
    "bottom": {"type": "do_nothing"}
  }
}
```

### 4.3 全部 12 类 `command` 对象标准 Schema

| `type` | 必填/可选字段 |
| :--- | :--- |
| `"hotkey"` | `mods: string[]` (`ctrl`/`shift`/`alt`/`super`), `keys: string[]` |
| `"send_text"` | `text: string`（支持 `^` Ctrl / `+` Shift / `%` Alt / `{enter}` / `{tab}` / `{esc}` / `{sleep N}` 与任意 UTF-8 文本） |
| `"window_control"` | `op: "maximize_restore" \| "minimize" \| "close" \| "toggle_top_most" \| "dock_left" \| "dock_right"` |
| `"task_switcher"` | 无额外字段（内置 `IGestureModifiersAware` 交互式 `Alt+Tab`） |
| `"audio_volume"` | `delta: int`（每次滚轮步进百分比，默认 `4`） |
| `"web_search"` | `engine_name: string`, `url_template: string`（含 `{0}`）, `browser_cmd: string`（空则默认浏览器） |
| `"goto_url"` | `url: string` |
| `"open_file"` | `path: string` |
| `"cmd"` | `code: string`, `show_window: bool`, `auto_working_dir: bool` |
| `"lua_script"` | `init_script: string`, `script: string`, `handle_modifiers: bool`, `on_recognized: string`, `on_modifier: string`, `on_ended: string` |
| `"pause"` | 无额外字段 |
| `"do_nothing"` | 无额外字段 |
