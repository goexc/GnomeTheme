# WGestures for Linux 并行会话任务书（Session Task Briefs）

> **用途**：本文件为 Wave 1（会话 1–4 并行）与 Wave 2（会话 5 联调收口）提供**完整、自包含、零冲突的实施任务书**。  
> **用法**：新建实施会话后，直接复制对应会话的「启动指令」，或指令中写明“严格按 `wgestures-linux/docs/SESSION_BRIEFS.md` 中**会话 X（Track X）**要求实施”。  
> **共同前置必读**：[CHARTER.md](CHARTER.md)、[PROTOCOL_CONTRACTS.md](PROTOCOL_CONTRACTS.md)、[FEATURE_SPEC.md](FEATURE_SPEC.md)。

---

## 会话 1：Track A — C11 底层输入代理 `wgestures-inputd`（Wave 1）

### 启动指令（可直接复制给新会话）
> 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md`、`wgestures-linux/docs/PROTOCOL_CONTRACTS.md`（契约 1）以及 `wgestures-linux/docs/SESSION_BRIEFS.md` 中的**会话 1（Track A）**，认领并完整实施 **M0.1 + M1.1**。严禁修改 `wgestures-linux/inputd/` 以外的任何文件。

### 1. 里程碑范围与独占目录
- **里程碑**：`M0.1` + `M1.1`
- **独占目录**：`wgestures-linux/inputd/**`（禁止触碰 `shell-extension/`、`daemon/`、`ui/`、`docs/` 及根目录 `ROADMAP.md`）

### 2. 必须交付的文件清单
```text
wgestures-linux/inputd/
├── Makefile                        # 支持 make / make test / make install / make clean (gcc -std=c11 -Wall -Wextra -Werror)
├── 99-wgestures-inputd.rules       # udev 规则：授予 wgestures-input 组访问 /dev/uinput 与 /dev/input/event*
├── wgestures-inputd.service        # systemd 系统服务（Mode A 最小权限：User=wgestures-input, SupplementaryGroups=input, RuntimeDirectory=wgestures）
├── src/
│   ├── main.c                      # poll/epoll 主事件循环、信号清理 (SIGTERM/SIGINT)、看门狗定时器、热插拔接入
│   ├── evdev_mgr.c / evdev_mgr.h   # /dev/input/event* 自动扫描、inotify 热插拔、鼠标/键盘识别、默认排除触控板、EVIOCGRAB
│   ├── uinput_dev.c / uinput_dev.h # /dev/uinput 虚拟鼠标（支持 BTN_LEFT/RIGHT/MIDDLE/SIDE/EXTRA + REL_X/Y/WHEEL/HWHEEL）与虚拟键盘创建及注入
│   ├── state_machine.c / .h        # 触发键扣留/死区判定/起始停留超时/中途停留超时/7修饰键吞噬/Super键单点&组合键无损回放/左手模式/暂停热键/Shift+左+中
│   ├── ipc_server.c / ipc_server.h # /run/wgestures/inputd.sock (AF_UNIX)、SO_PEERCRED + /run/systemd/seats/seat0 活跃会话校验、单客户端管理
│   └── protocol.c / protocol.h     # 轻量纯 C NDJSON 编解码器（严格匹配契约 1.3 & 1.4）
└── tests/
    └── test_state_machine.c        # 无需真实硬件/root 的纯 C 单元测试（状态机、超时、左手映射、Super 键、NDJSON 编解码）
```

### 3. 核心技术要求与避坑红线
1. **相对位移零漂移透传（L2）**：无论是否处于触发键扣留或手势绘制态，**所有 `EV_REL` (`REL_X`/`REL_Y`) 事件必须立即原样转发到虚拟鼠标 `/dev/uinput`**；状态机仅在内部累加位移用于判断 `initial_valid_move` 与更新停留计时器。
2. **绝不锁死鼠标（L3 防锁死铁律）**：
   - 未连接合法 `daemon`、或连续 **500ms** 未收到 `daemon` 任何消息/心跳时，立即清空所有扣留状态（若曾扣留/按住修饰键则补发安全抬起）并切入 **100% 透传模式**；
   - `SIGTERM`/`SIGINT`/`SIGPIPE` 触发安全释放所有 `EVIOCGRAB` 与销毁虚拟设备；
   - 创建的虚拟 `uinput` 设备命名含 `WGestures Virtual`，扫描 `/dev/input/event*` 时按设备名/`ID_INPUT` 严格排除自身虚拟设备，防止无限回环！
3. **设备精准识别**：
   - 鼠标判定：必须具备 `EV_REL` (`REL_X` & `REL_Y`) + `BTN_RIGHT`，且**排除触控板**（具备 `BTN_TOOL_FINGER` / `ABS_MT_POSITION_X` 的设备默认不抓取，绝不破坏 GNOME 三指触控手势）；
   - 键盘监听：监听物理键盘用于 `enable_super_trigger`（`KEY_LEFTMETA`）与 `pause_hotkey`（默认 `Ctrl+Alt+Shift+W`）。注意：仅当 `enable_super_trigger=true` 时才需要对键盘做 `EVIOCGRAB` 扣留 `KEY_LEFTMETA`；否则仅只读监听热键即可（或安全透传全部其他键），确保按下 `Super+E`/`Super+Tab` 或单点 `Super` 时零异常！
4. **左手鼠标与右键拖拽**：
   - `left_handed=true` 时，逻辑“右键触发”映射至物理 `BTN_LEFT`，逻辑“左键修饰”映射至物理 `BTN_RIGHT`；
   - `initial_stay_timeout=true` 且在 `initial_stay_timeout_ms`（默认 `200ms`）内位移未超 `initial_valid_move`（默认 `5`），立即向 `uinput` 补发该触发键 `DOWN` 并转入当前按键周期的原生透传，实现 1:1 右键拖拽！
5. **虚拟注入（`inject_keys` & `inject_mouse`）**：
   - 支持按步骤数组执行 `down` / `up` / `tap` / `sleep`（注意 `sleep` 采用非阻塞定时队列或独立轻量派发，**严禁在主事件循环内长时间 `usleep` 阻塞鼠标移动**！）。
6. **`SO_PEERCRED` 活跃会话校验**：
   - 校验客户端 UID 等于 `/run/systemd/seats/seat0` 指向活跃图形会话的 UID；同时支持环境变量 `WGESTURES_INPUTD_ALLOW_UID` 便于在测试环境运行联调。

### 4. 自测与完成定义（DoD）
- [ ] 在 AlmaLinux 10.3 上执行 `make` 达到 `gcc -std=c11 -Wall -Wextra -Werror` 零警告编译；
- [ ] 执行 `make test` 通过全部 C 单元测试（涵盖：短按重放、超死区进手势、起始停留 200ms 转拖拽、7 修饰键吞噬、Super 键单点/组合/手势三分支、左手反转、500ms 看门狗超时降级、NDJSON 编解码）；
- [ ] 所有文件纯 Unix LF 换行，零外部非内核第三方库依赖。

---

## 会话 2：Track B — GNOME Shell 47–49 伴生扩展 `wgestures-shell`（Wave 1）

### 启动指令（可直接复制给新会话）
> 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md`、`wgestures-linux/docs/PROTOCOL_CONTRACTS.md`（契约 2）、`wgestures-linux/docs/FEATURE_SPEC.md`（§2–§3）以及 `wgestures-linux/docs/SESSION_BRIEFS.md` 中的**会话 2（Track B）**，认领并完整实施 **M0.2 + M1.3 + M2.1 + M3.1**。严禁修改 `wgestures-linux/shell-extension/` 以外的任何文件。

### 1. 里程碑范围与独占目录
- **里程碑**：`M0.2` + `M1.3` + `M2.1` + `M3.1`
- **独占目录**：`wgestures-linux/shell-extension/**`

### 2. 必须交付的文件清单
```text
wgestures-linux/shell-extension/wgestures-shell@wgestures-linux/
├── metadata.json          # uuid="wgestures-shell@wgestures-linux", shell-version=["47","48","49"], session-modes=["user"]
├── extension.js           # Extension 入口：生命周期管理、D-Bus 导出 org.wgestures.ShellBridge、协调各子模块
├── dbusInterface.js       # 严格对齐契约 2 的 D-Bus XML 接口定义与全部方法/信号转发
├── trailOverlay.js        # 全虚拟桌面穿透 Cairo 轨迹画布 + 浮动 HUD 胶囊 + 60Hz StrokeSample 采样 + 60fps 淡出动画
├── windowTracker.js       # 指针下 Z 序窗口命中、焦点窗口上下文、/proc/<pid>/exe 解析、7 种 WindowAction、模态十字准星 PickWindow、St.Clipboard 读写
├── edgeDetector.js        # 多显示器 4 触发角 + 4 摩擦边检测（忽略拼接内边、全屏静默、可选接管 GNOME 左上角 Overview 热区）
├── trayIndicator.js       # 原生 GNOME 顶栏 PanelMenu.Button 托盘（彩色/黑白暂停态 SVG、中英菜单、兼容顶栏隐藏场景）
└── stylesheet.css         # 扩展内极简样式
```

### 3. 核心技术要求与避坑红线
1. **GNOME 47–49 / Wayland 严格兼容**：
   - 使用标准 GNOME 45+ ESM 导入（`Extension` from `resource:///org/gnome/shell/extensions/extension.js`）；
   - 严禁使用已移除旧 API（如 `Clutter.Point` 须改用 `Graphene.Point`）；
   - `metadata.json` **严禁**出现 `"unlock-dialog"`；`disable()` 必须逆序断开全部信号、注销 D-Bus、移除全部 `GLib.Source` 定时器、销毁 Overlay 与顶栏按钮、还原被接管的 GNOME 左上角热区并释放任何残留 `Main.popModal`。
2. **穿透轨迹画布与 HUD（`trailOverlay.js`）**：
   - 挂载于 `Main.layoutManager.uiGroup` 顶层，设置 `reactive: false`、`can_focus: false`，覆盖整个多显示器虚拟边界（监听 `monitors-changed` 动态更新），绝不抢占应用焦点；
   - 三层 Cairo 绘制：暗色软阴影 → `#FFFFFF` 白描边 → 彩色主线（圆头圆角 + 二次贝塞尔平滑 + 最多保留 512 点防止卡顿）；
   - `BeginTrail` 后开启 ~16ms（60Hz）定时采样 `global.get_pointer()`，局部追加点并重绘，同时发送 `StrokeSample(x, y, ts_ms)` 给 `daemon`；`EndTrail(fade_out, flash_accent)` 后立刻停止采样，若 `fade_out=true` 在 ~200ms 内 60fps 淡出隐藏。
   - HUD 胶囊位于当前起笔所在显示器的中下部（`y ≈ 62%`），支持主命令名 + 助记符 + 动态状态反馈（如 `音量 64%`），命中态高亮强调色。
3. **指针下窗口与多维识别（`windowTracker.js`）**：
   - `GetContextAtPointer()` 按 `global.get_window_actors()` 逆序（顶层优先）遍历可见非跳过窗口，用 `win.get_frame_rect()` 命中指针 `(x, y)`；
   - 结合 `Shell.WindowTracker.get_default().get_window_app(win)` 获取 `app_id` / `display_name` / `icon_name`，结合 `win.get_wm_class()`、`win.get_pid()`、异步/容错读取 `GLib.file_read_link('/proc/' + pid + '/exe')` 组装契约 2.3 JSON；
   - `WindowAction(win_id, op)` 完整实现 `maximize_restore` / `minimize` / `close` / `toggle_top_most`（`make_above`/`unmake_above`）/ `dock_left` / `dock_right`（按所在显示器 `get_work_area_for_monitor` 精准左/右半屏）/ `activate`；
   - `PickWindow()` 使用 `Main.pushModal` + `global.display.set_cursor(Meta.Cursor.CROSSHAIR)` 捕获下一次左键点击（`Esc` 或右键取消），在 `finally` 中必还原光标与 `popModal`！
4. **触发角与摩擦边（`edgeDetector.js`）**：
   - 仅当 `enable_hot_corners` 或 `enable_rub_edges` 启用且存在已绑定动作时才启用低频/自适应边缘检测（远离边缘时降频省电，靠近边缘 30px 内升至 60Hz，杜绝空转耗 CPU）；
   - 多显示器场景必须过滤掉两屏相邻的**内部拼接边**，仅在物理外边缘触发摩擦边；全屏应用激活且 `disable_in_fullscreen=true` 时静默。
5. **顶栏托盘与 Aero7 共存（`trayIndicator.js`）**：
   - 内置轻量原创矢量图标（`St.Icon` / Cairo 绘制彩色态与黑白暂停态，零外部图片路径依赖）；菜单项严格中英双语热刷新（`暂停/继续`、`打开设置`、`快速入门`、`退出`），点击触发 `TrayAction` 信号。

### 4. 自测与完成定义（DoD）
- [ ] 全文件 JS/ESM 语法静态检查零报错，`enable()`/`disable()` 信号/定时器/Actor 清理 100% 对称审计通过；
- [ ] 完整实现契约 2 中全部 13 个 D-Bus 方法与 6 个信号签名（与 `PROTOCOL_CONTRACTS.md` 逐字对齐）；
- [ ] 在 AlmaLinux 10.3（GNOME 49.5 Wayland）实机安装启用后，`journalctl` 零 JS 报错，使用 `gdbus call` 可成功调用 `Ping`、`GetContextAtPointer`、`BeginTrail`/`SetTrailFeedback`/`EndTrail`、`WindowAction`、`GetClipboardText` 与 `PickWindow`；
- [ ] 所有文件纯 Unix LF 换行。

---

## 会话 3：Track C — Python 核心守护进程、识别引擎与 12 大命令（Wave 1）

### 启动指令（可直接复制给新会话）
> 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md`、`wgestures-linux/docs/PROTOCOL_CONTRACTS.md`（契约 1–4）、`wgestures-linux/docs/FEATURE_SPEC.md`（§1, §4）以及 `wgestures-linux/docs/SESSION_BRIEFS.md` 中的**会话 3（Track C）**，认领并完整实施 **M0.3 + M1.2 + M2.2 + M2.3 + M3.2**。严禁修改 `wgestures-linux/daemon/` 以外的任何文件。

### 1. 里程碑范围与独占目录
- **里程碑**：`M0.3` + `M1.2` + `M2.2` + `M2.3` + `M3.2`
- **独占目录**：`wgestures-linux/daemon/**`

### 2. 必须交付的文件清单
```text
wgestures-linux/daemon/
├── bin/
│   └── wgestures-daemon               # 可执行启动入口 (#!/usr/bin/env python3, Unix LF)
├── wgestures-daemon.service.in        # systemd --user 服务模板
└── wgestures_daemon/
    ├── __init__.py
    ├── __main__.py
    ├── app.py                         # GLib.MainLoop 主协调器：连接 inputd + ShellBridge，导出 org.wgestures.Daemon，监听锁屏、断线指数重连、200ms 心跳
    ├── config.py                      # ~/.config/wgestures-linux/{config,gestures}.json 原子读写、默认值补全与 Schema 校验
    ├── defaults.py                    # 完整 Linux 原生出厂预设（对齐 FEATURE_SPEC §4.2 全部全局手势 + 终端/文件管理器示例 + 触发角/摩擦边）
    ├── i18n.py                        # 核心文案 zh-CN / en 100% 键对齐
    ├── inputd_client.py               # 非阻塞 Unix Socket NDJSON 客户端（GLib.IOChannel / socket + 抽象传输层便于单测 Mock）
    ├── shell_client.py                # Gio D-Bus 代理封装 org.wgestures.ShellBridge（同步/异步调用 + 信号订阅 + Mock 接口）
    ├── gesture_model.py               # TriggerButton / GestureDir / GestureModifier / Gesture / 助记符生成器 / 冲突判定
    ├── gesture_parser.py              # 4/8 方向识别状态机、纯修饰键手势、execute_on_modifier 立即执行、修饰键生命周期调度、录制捕获模式
    ├── context_matcher.py             # 多维应用匹配（app_id / wm_class / exe_path）、继承全局/黑名单判定、实时向 inputd 推送 passthrough 状态
    ├── key_map.py                     # 键名 ↔ Linux evdev KEY_* 码表 + SendText 语法词法解析器 (^/+/%/{enter}/{sleep N}/UTF-8 文本段)
    ├── lua_runtime.py                 # ctypes 动态加载系统 liblua-5.4.so（或 liblua.so），封装持久化 Lua State、Context & WG API、5s lua_sethook 超时熔断
    └── commands/
        ├── __init__.py
        ├── base.py                    # AbstractCommand、GestureContext、ModifiersAware 协议、CommandResult
        ├── registry.py                # 12 类命令工厂与 Schema 校验
        ├── hotkey.py                  # HotKeyCommand
        ├── send_text.py               # SendTextCommand（ASCII/功能键走 uinput，UTF-8/中文走剪贴板保存→Ctrl+V→80ms 还原）
        ├── window_control.py          # WindowControlCommand（6 操作映射 ShellBridge.WindowAction）
        ├── task_switcher.py           # TaskSwitcherCommand（按住 Alt 轻击 Tab → 滚轮 Shift+Tab/Tab → 松开 Alt）
        ├── audio_volume.py            # ChangeAudioVolumeCommand（PipeWire wpctl 静音/调音 + ReportStatus 实时 HUD 反馈）
        ├── web_search.py              # WebSearchCommand（保存剪贴板→Ctrl+C→120ms 对比→打开浏览器或发 OpenSearchBoxRequested）
        ├── goto_url.py                # GotoUrlCommand（xdg-open / Gio.AppInfo）
        ├── open_file.py               # OpenFileCommand（支持 .desktop / 文件 / 可执行程序）
        ├── cmd.py                     # CmdCommand（/bin/bash -c、6 个 WG_* 环境变量、首行 #/:: 描述提取、AutoSetWorkingDir 终端子 shell cwd 解析、可选终端弹窗）
        ├── lua_script.py              # ScriptCommand（InitScript/Script/HandleModifiers 3 生命周期钩子 + ReportStatus）
        ├── pause.py                   # PauseWGesturesCommand
        └── do_nothing.py              # DoNothingCommand
```

### 3. 核心技术要求与避坑红线
1. **零第三方 pip 依赖（L4）**：仅限 Python 3.12 标准库 + `gi.repository` (`GLib`, `Gio`) + `ctypes` 加载系统预装 `liblua-5.4.so`。严禁 `import evdev`、`import lupa`、`import requests`、`import pynput` 等外部库！
2. **绝不阻塞主循环**：所有命令执行（尤其是 `CmdCommand`、`WebSearchCommand`、`SendTextCommand` `{sleep N}`、`ScriptCommand` Lua 执行）必须在后台工作线程（`concurrent.futures.ThreadPoolExecutor`）执行，回传状态或触发 D-Bus/Socket 操作时通过 `GLib.idle_add` 切回主线程，确保 `200ms` `inputd` 心跳永不抖动超时！
3. **锁屏与黑名单零延迟**：
   - 订阅 `org.gnome.ScreenSaver` `ActiveChanged(bool)`，锁屏时立刻发 `{"type":"state","paused":false,"passthrough":true,"reason":"locked"}`；
   - 收到 `ActiveContextChanged` 时立即根据黑名单/全屏规则更新 `passthrough` 态推给 `inputd`；
   - `prefer_cursor_window=true` 时，在 `trigger_down` / `gesture_start` 时查 `GetContextAtPointer()`，执行命令前如目标窗非焦点则自动调用 `WindowAction(win_id, "activate")`！
4. **Lua 5.4 `ctypes` 健壮性**：
   - 兼容库名探测顺序：`liblua-5.4.so`、`liblua.so.5.4`、`liblua.so`（在非 Linux / Windows 本地单测环境中若找不到 `.so` 应优雅降级报错提示而不影响其他模块导入）；
   - 正确处理 Lua 5.4 C 宏等价调用（例如 `lua_pcallk`、`luaL_loadbufferx`、`lua_tonumberx`、`lua_tointegerx`、`lua_setglobal`、`lua_getglobal`，避免误调已宏化的旧 5.1 符号！）。
5. **原生默认预设与纯 Linux 配置**：不写任何 `.wg2`/`.wgb` 解析器；首次启动自动写入干净的 `config.json` 与 `gestures.json`（Unix LF）。

### 4. 自测与完成定义（DoD）
- [ ] `python3 -m py_compile` 全量通过，AST 检查零非标准库/非 `gi` 依赖；
- [ ] 内置自测（使用 Mock `inputd` 与 Mock `ShellBridge`）验证：4/8 方向识别、纯修饰键与 `execute_on_modifier`、助记符格式化、`SendText` 词法（含 `{sleep}` 与中文分段）、多维应用匹配优先级、全部 12 类命令分发及 `i18n.py` `zh-CN`/`en` 100% 键对齐；
- [ ] 在 AlmaLinux 10.3 上验证 `liblua-5.4.so` 真实加载、Lua 脚本执行与 5s 死循环超时熔断通过；
- [ ] 所有文件纯 Unix LF 换行。

---

## 会话 4：Track D — 原版浅色扁平 GTK4 设置界面与原创资产（Wave 1）

### 启动指令（可直接复制给新会话）
> 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/docs/CHARTER.md`、`wgestures-linux/docs/PROTOCOL_CONTRACTS.md`（契约 2–4）、`wgestures-linux/docs/FEATURE_SPEC.md`（§5）以及 `wgestures-linux/docs/SESSION_BRIEFS.md` 中的**会话 4（Track D）**，认领并完整实施 **M4.1 + M4.2 + M4.3**。严禁修改 `wgestures-linux/ui/` 与 `wgestures-linux/assets/` 以外的任何文件。

### 1. 里程碑范围与独占目录
- **里程碑**：`M4.1` + `M4.2` + `M4.3`
- **独占目录**：`wgestures-linux/ui/**`、`wgestures-linux/assets/**`

### 2. 必须交付的文件清单
```text
wgestures-linux/assets/
├── icons/
│   ├── wgestures-logo.svg             # 原创矢量应用主图标（天青手势轨迹风格）
│   ├── wgestures-tray.svg             # 托盘彩色态 SVG
│   ├── wgestures-tray-paused.svg      # 托盘黑白暂停态 SVG
│   └── crosshair.svg                  # 十字瞄准选窗图标 SVG
├── quickstart/
│   └── slide-1.svg .. slide-5.svg     # 5 张原创浅天青主题快速入门插图 SVG
├── org.wgestures.Linux.desktop.tmpl   # 应用菜单 .desktop 模板
└── wgestures-autostart.desktop.tmpl   # XDG 开机自启 .desktop 模板

wgestures-linux/ui/
├── bin/
│   └── wgestures-ui                   # 可执行启动入口 (#!/usr/bin/env python3, 支持 --settings / --quickstart / --search-box)
└── wgestures_ui/
    ├── __init__.py
    ├── __main__.py
    ├── app.py                         # 单实例 Gtk.Application (org.wgestures.Settings)，监听 Daemon 信号唤起设置/快速入门/SearchBox
    ├── style.css                      # 浅色扁平专用 CSS（隔离系统深色/外部主题，严格对齐 FEATURE_SPEC §5.1 Token）
    ├── i18n.py                        # 完整 UI 中英双语表 (zh-CN / en 100% 键对齐) + 即时热刷新机制
    ├── dbus_client.py                 # 对接 org.wgestures.Daemon 与 org.wgestures.ShellBridge.PickWindow（无 daemon 时优雅降级离线编辑）
    ├── config_store.py                # 读写 ~/.config/wgestures-linux/{config,gestures}.json（原子写入 + 保存即调 Daemon.ReloadConfig）
    ├── settings_window.py             # 780×560 顶部扁平 4 标签主窗（手势 / 触发角与摩擦边 / 常规 / 关于）
    ├── tab_gestures.py                # 左栏应用列表（拖拽排序+增删改）+ 右上应用头与手势表（禁用/继承/拖拽排序/恢复默认/导出导入原生JSON）+ 右下操作编辑区
    ├── tab_hotzones.py                # 交互式显示器 8 热区示意图（4角+4边单选与悬浮摘要）+ 启用开关 + 复用命令编辑区
    ├── tab_general.py                 # 紧凑双列分组：触发键/8向/死区与超时/指针下窗口/全屏禁用/视觉4色拾色器/自启/托盘/暂停热键录制/中英语言切换
    ├── tab_about.py                   # 原创 Logo、版本号、inputd/shell 连接诊断、打开快速入门按钮、更新日志
    ├── command_views.py               # 全部 12 类命令参数编辑子视图 + ShortcutRecordButton 快捷键录制控件
    ├── dialogs.py                     # EditGestureDialog（实时调 StartCaptureMode 录制手势与冲突校验）+ EditAppDialog（十字瞄准 PickWindow + .desktop 选择 + 可执行文件浏览）
    ├── search_box.py                  # SearchBoxWindow（极简无边框单行搜索窗，回车打开浏览器、Esc 关闭）
    └── quick_start.py                 # QuickStartWindow（5 页浅天青滑动引导，支持翻页按钮、键盘左右及真实手势翻页/关闭）
```

### 3. 核心技术要求与避坑红线
1. **严格浅色扁平视觉（L5）**：
   - 使用 `Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", False)` 并以高优先级 `Gtk.CssProvider`（`STYLE_PROVIDER_PRIORITY_USER`）将主背景锁在 `#FFFFFF` / `#F5F7FA`、细边框 `1px solid #DCE1E8`、强调色 `#1FA9E0`、小圆角 `2–3px`；
   - **禁止使用 `Adw.PreferencesGroup` 巨大圆角白卡风格**，直接使用原生 `Gtk 4.16` 布局容器呈现原版 WGestures 紧凑清晰的工程表单密度！
2. **零第三方 pip 依赖 & 版权净室（L4, L6）**：
   - 仅用 Python 3.12 标准库 + `gi.repository` (`Gtk 4.0`, `Gdk 4.0`, `Gio`, `GLib`, `Pango`, `GObject`)；
   - 所有图标与插图必须是原创 SVG，严禁复制 Windows 安装目录任何 `.png`/`.ico`！
3. **优雅降级与单实例**：
   - 即使 `wgestures-daemon` 或 `wgestures-shell` 尚未运行，启动 `wgestures-ui` 也必须正常渲染全部 4 标签页并允许编辑/保存配置（在「关于」页明确显示服务离线状态提示，十字瞄准按钮在 Shell 离线时给出友好提示而非崩溃）；
   - 重复执行 `wgestures-ui` 时由 `Gtk.Application` 自动激活已有主窗口（1:1 复刻“再次运行打开设置”）。
4. **原生 JSON 导出/导入**：仅支持本项目原生 `gestures.json`/`config.json` 打包备份与覆盖/合并恢复，**不实现** Windows `.wg2`/`.wgb` 导入。
5. **GTK 4.16 避坑**：
   - 严禁使用 GTK3 废弃 API（如 `Gtk.Dialog.run()`、`show_all()`、`Gtk.FileChooserDialog` → 统一改用 `Gtk.Window` + `Gtk.FileDialog` / `Gtk.ColorDialog`）；
   - CSS 不写 GTK4 不支持的属性（如多值 `box-shadow` 兼容检查、无 `outline-offset` 异常），确保在 AlmaLinux 10.3 GTK 4.16 下零 CSS 解析警告。

### 4. 自测与完成定义（DoD）
- [ ] `python3 -m py_compile` 全量通过，`ui/i18n.py` 中 `zh-CN` 与 `en` 键 100% 对齐且无空串；
- [ ] 全部 12 类命令编辑视图往返序列化（JSON → Widget → JSON）无损一致；
- [ ] 在 AlmaLinux 10.3 Wayland 实机拉起 `wgestures-ui`，GTK 4.16 零 CSS 警告、4 标签页与全部子窗口切换流畅、中英实时热切换生效；
- [ ] 所有文件纯 Unix LF 换行，全部资产为原创 SVG。

---

## 会话 5：Track E — 自动化测试、对称安装/卸载、RPM 打包与实机联调验收（Wave 2）

> **启动时机**：Wave 1（会话 1–4）已全部交付并通过总控跨层验收，**当前即可立即启动**。

### 启动指令（可直接复制给新会话）
> 请加载 `wgestures-linux-dev` Skill，阅读 `wgestures-linux/ROADMAP.md`、`wgestures-linux/docs/CHARTER.md`、`wgestures-linux/docs/PROTOCOL_CONTRACTS.md` 以及 `wgestures-linux/docs/SESSION_BRIEFS.md` 中的**会话 5（Track E）**，认领并完整实施 **M5.1 + M5.2 + M5.3**（全套测试、安装/卸载脚本、EL10 RPM 打包与 AlmaLinux 10.3 实机端到端联调验收）。

### 1. 里程碑范围与职责边界
- **里程碑**：`M5.1` + `M5.2` + `M5.3`
- **主责目录**：`wgestures-linux/tests/**`、`wgestures-linux/packaging/**`、`wgestures-linux/install.sh`、`wgestures-linux/uninstall.sh`
- **联调权限**：仅当实机联调发现跨轨道接口不匹配或 Bug 时，允许对 `inputd/`、`shell-extension/`、`daemon/`、`ui/` 做最小精准修复并记录在验收报告中；严禁触碰仓库根目录 `src/`、`tokens/` 或 Aero7 `ROADMAP.md`。

### 2. 必须交付的文件清单
```text
wgestures-linux/
├── install.sh                         # 一键对称安装脚本（Mode A：编译 inputd、建 wgestures-input 组、装 udev/systemd、装 Shell 扩展与 daemon/ui、启用服务与自启，Unix LF）
├── uninstall.sh                       # 100% 对称无损回滚卸载脚本（停服务、删扩展/udev/二进制/桌面项，可选 --purge 清配置，Unix LF）
├── packaging/
│   ├── wgestures-linux.spec           # AlmaLinux 10 (EL10) RPM Spec
│   └── build_rpm.sh                   # 本地 SRPM/RPM 构建脚本 (Unix LF)
└── tests/
    ├── test_static_integrity.py       # 净室无 Windows 二进制、纯 LF、零 pip 依赖 AST、zh-CN/en 键 100% 对齐、Shell 无 unlock-dialog & disable 对称审计
    ├── test_protocol_and_config.py    # 契约 1–4 编解码、默认值补全、配置原子读写、12 命令 Schema 往返测试
    ├── test_gesture_parser.py         # 4/8 方向识别、死区、修饰键立即执行、助记符与冲突检测单测
    ├── test_commands_and_lua.py       # SendText 解析器、Cmd 6 环境变量与注释提取、多维应用匹配、Lua 5.4 执行与 5s 熔断测试
    ├── test_install_symmetry.py       # install.sh / uninstall.sh 对称性与 RPM Spec 完整性校验
    └── e2e_verify_alma.sh             # AlmaLinux 10.3 实机综合烟测脚本（检查 inputd/daemon/shell 三层连通、零 journalctl 报错、卸载干净）
```

### 3. Wave 1 → Wave 2 交接核查要点（实机联调必关注）
总控审计已验证 Wave 1 四轨道（82 文件）100% Unix LF 且契约 1–4 逐字对齐，联调期需特别落实以下 4 项集成细节：
1. **模板占位符与路径统一**：
   - `inputd/wgestures-inputd.service` 中 `ExecStart=/usr/local/libexec/wgestures-inputd`（RPM Spec 打包时改为 `%{_libexecdir}/wgestures-inputd`），需在 AlmaLinux 10.3 实机验证 `ProtectSystem=strict` + SELinux 下 `wgestures-input` 用户正常打开 `/dev/uinput`、`/dev/input/event*` 与 `/run/wgestures/inputd.sock`；
   - `daemon/wgestures-daemon.service.in` 占位符为 `@DAEMON_EXEC@`；
   - `assets/org.wgestures.Linux.desktop.tmpl` 占位符为 `@WGESTURES_UI_BIN@`、`@WGESTURES_ICON@`；
   - `assets/wgestures-autostart.desktop.tmpl` 占位符为 `@WGESTURES_DAEMON_BIN@`、`@WGESTURES_ICON@`。
2. **自启去重一致**：`ui/wgestures_ui/config_store.py:811` 的开机自启开关固定读写 `~/.config/autostart/wgestures-linux.desktop`。`install.sh` / `uninstall.sh` 须确保 `wgestures-daemon.service`（systemd --user）与 XDG autostart 不会重复拉起两个 daemon 实例（建议在 `install.sh` 统一以一种为主或在 `wgestures-daemon` / `sync_autostart` 做清晰协同，并在 `uninstall.sh` 中两边对称清理）。
3. **离线默认预设对齐（小修项）**：`daemon/wgestures_daemon/defaults.py`（`build_default_gestures()`，46 条全局 + 3 个应用）与 `ui/wgestures_ui/config_store.py` 离线回退默认预设（44 条全局 + 2 个应用）略有数量差异；联调期可顺手对齐二者默认预设，确保在线 `ResetDefaultGestures` 与离线重建结果完全一致。
4. **Python 包安装路径**：`daemon/bin/wgestures-daemon` 与 `ui/bin/wgestures-ui` 须确保安装至 `/usr/local/bin/`（及 RPM `/usr/bin/`）后能可靠导入 `wgestures_daemon` / `wgestures_ui`（例如安装到 `/usr/local/share/wgestures-linux/` 或 site-packages 并保持 `PYTHONPATH` 解析有效）。

### 4. 核心联调与验收清单（M5.3 实机必测项）
1. **Mode A 权限安全**：确认桌面普通用户不在 `input` 组时，手势全部正常工作；伪造非活跃 UID 连接 `/run/wgestures/inputd.sock` 被 `SO_PEERCRED` 拒绝。
2. **核心手感闭环**：右键短按正常弹菜单；右键按住静止 200ms 正常右键拖拽；右键划 `↑`/`↓`/`↓→`/`↗` 显示清晰蓝线轨迹与 HUD 并正确执行复制/粘贴/关闭/最大化；按住右键滚轮实时切标签与调音量（HUD 显示实时音量）；`Super` 键单点开概览/开始菜单、按住 `Super` 划手势不误弹概览。
3. **12 命令 + 触发角 + 摩擦边 + 选窗**：逐项验证 `WindowControl`（含置顶）、`TaskSwitcher`、`WebSearch`（有选区 & 无选区 `SearchBox`）、`Lua` 脚本、`Cmd`（6 环境变量）、4 触发角与 4 摩擦边、十字瞄准器 `PickWindow`。
4. **安全与共存回归**：锁屏期间输入自动透传且 `unlock-dialog` 零注入；杀死 `wgestures-daemon` 后 500ms 内 `inputd` 自动恢复纯透传、鼠标绝不锁死；在 Aero7 共存环境与默认 GNOME 环境下均零报错；`uninstall.sh` 执行后系统 100% 复原。
5. **收口更新**：全部通过后统一更新 `wgestures-linux/ROADMAP.md` 勾选状态并汇总交付报告给路线图会话。
