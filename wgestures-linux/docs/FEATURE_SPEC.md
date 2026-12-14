# WGestures for Linux 1:1 功能、算法与浅色扁平 UI 规范（Feature & Visual Spec）

> **设计真源**：对标 Windows 版 **WGestures 1.8.5.0** 全部核心手感、视觉元素、12 类命令与 4 标签浅色扁平设置界面，并原生适配 **AlmaLinux 10 默认 GNOME（Wayland）**。

---

## 一、手势识别算法与助记符规范

### 1.1 助记符（Mnemonic）显示规则
完整格式：`[触发键助记符] [方向序列] [修饰键助记符]`（右键触发且带方向时，在轨迹标签中可按原版习惯将修饰符置于手势名之后；列表列中统一清晰展示）。

- **触发键**：右键 `◑`、中键 `●`、侧键 X1 `X1`、侧键 X2 `X2`（`Super` 键等价于右键 `◑`）。
- **8 个方向**：`0=↑`、`1=↗`、`2=→`、`3=↘`、`4=↓`、`5=↙`、`6=←`、`7=↖`。
- **7 种修饰键**：上滚 `▲`、下滚 `▼`、中键 `●`、左键 `◐`、右键 `◑`、侧键 `X1`、侧键 `X2`。

### 1.2 轨迹切分与方向判定（`GestureParser`）
- **采样步距（`step_size`）**：默认 `3px`（逻辑像素），位移不足 `step_size` 的抖动点过滤不入队。
- **启动死区（`initial_valid_move`）**：默认 `5px`；触发键按下后，累计位移达到死区才进入手势态（或者按下任意合法修饰键直接进入纯修饰键手势态）。
- **有效方向步长（`effective_move`）**：默认 `20px`；相对上一拐点/参考点移动距离 ≥ `effective_move` 时，计算向量 `(dx, dy)` 角度 `atan2(-dy, dx)`（屏幕坐标系 Y 向下取反）：
  - **4 方向模式**（`enable_8_dir = false`）：按 90° 扇区划分（`±45°` 归入 `↑ / → / ↓ / ←`）；
  - **8 方向模式**（`enable_8_dir = true`）：按 45° 扇区划分（`±22.5°` 归入 8 方向，为降低斜线误判，水平/垂直主轴扇区可给轻微宽容如 `±26°`、斜轴 `±19°`）；
  - **相邻去重**：新方向与 `dirs[-1]` 相同时仅推进参考点不重复追加；超过 `max_gesture_steps`（默认 `12`）停止追加方向。
- **修饰键与立即执行（`execute_on_modifier`）**：
  - 手势进行中收到 `modifier` 事件时，按当前 `(button, dirs, modifier)` 查表；
  - 若命中意图且 `execute_on_modifier = true`（如右键+上滚/下滚切换标签、右键↑+滚轮缩放、右键↑→↓+滚轮调音量），**立即执行命令而不退出手势态**，允许连续滚轮反复触发；
  - 若命令实现修饰键生命周期（`TaskSwitcherCommand`、`ChangeAudioVolumeCommand`、`ScriptCommand(handle_modifiers=true)`），依次触发 `on_recognized` → 多次 `on_modifier(mod)` → `on_ended`。
- **超时规则**：
  - **起始停留超时（`initial_stay_timeout`, 默认 `true` / `200ms`）**：按下触发键未超死区且持续静止 ≥ 200ms → `inputd` 补发物理按下进入原生透传，保证右键拖拽（如文件管理器右键拖动、3D 视口旋转）100% 无损；
  - **中途停留超时（`stay_timeout`, 默认 `false` / `500ms`）**：画手势中途停顿超时自动取消手势，不再执行命令（`perform_normal_on_timeout=true` 时可补发普通点击）。

---

## 二、桌面轨迹与浮动 HUD 视觉规范（Track B）

完全对齐 WGestures `CanvasWindowGestureView` 的经典观感：

| 视觉元素 | 精确规范 |
| :--- | :--- |
| **轨迹主色（识别命中时）** | 右键/Super：`#27D9F8`；中键：`#2DDD00`；X1/X2 键：`#FF8040` |
| **轨迹未识别色** | `#667999`（当当前轨迹无匹配意图时实时平滑切换为灰蓝） |
| **轨迹描边与投影** | 三层 Cairo 渲染：底层柔和暗阴影（`rgba(0,0,0,0.28)`，宽 `path_width + 2*border + shadow`）→ 中层纯白描边（`#FFFFFF`，宽 `path_width + 2*border`）→ 顶层彩色主线（宽 `4.0px`，圆头 `LINE_CAP_ROUND` + 圆角连接 `LINE_JOIN_ROUND` + 二次贝塞尔平滑），路径最大点数上限 `512` 防止超长乱画拖慢帧率 |
| **浮动命令 HUD 胶囊** | 居中于当前手势所在显示器中下方（或略偏下 `y ≈ 62%`），深色半透明圆角胶囊（`rgba(32, 36, 42, 0.84)`，大圆角 `8px`，轻投影）：主行大号白字显示**命令名称**（命中时可切换或高亮原版天青/系统强调色），右侧或下行显示**手势助记符**（如 `◑ ↓ →`）或动态状态反馈（如 `音量 64%` / `已静音`）；未识别时仅显示助记符（浅灰文字） |
| **淡出动画（`fade_out`）** | 释放触发键后，以 60fps 在 ~180–220ms 内将整层透明度由 `1.0 → 0.0` 平滑淡出并彻底隐藏销毁绘制负载 |

---

## 三、触发角 & 摩擦边检测规范（Track B）

对标 WGestures `EdgeInteractDetector` + 4 触发角，完整支持多显示器：

1. **4 触发角**（`left_top` / `right_top` / `left_bottom` / `right_bottom`）：
   - 命中区：当前显示器四角 `3×3` 逻辑像素角区；
   - 触发条件：指针进入角区（可选短暂防误触阈值 `30ms`）即触发一次，需移出角区安全边距（`24px`）且间隔冷却 `400ms` 后才可再次触发；
   - 冲突协调：若用户启用了左上角触发角且开启 `override_gnome_top_left_corner`，扩展临时接管/屏蔽 GNOME 原生左上角 Overview 热区，`disable()` 时无损还原。
2. **4 摩擦边**（`left` / `top` / `right` / `bottom`）：
   - 边带厚度：`4px`（指针贴紧屏幕最外沿，跨多屏共享内拼接边自动忽略，仅在物理外边界生效！）；
   - 来回摩擦判定：指针贴靠某外边带时，沿边轴向移动（如左/右边看 `Y` 轴，上/下边看 `X` 轴），在 `700ms` 窗口内出现 **≥ 2 次方向折返**（单次折返幅度 ≥ `40px`），立即触发该边对应命令，冷却 `800ms`；
   - **全屏联动**：当 `disable_in_fullscreen = true` 且当前显示器存在全屏窗口时，所有触发角与摩擦边自动静默。

---

## 四、12 类命令细节与默认 Linux 预设库（Track C）

### 4.1 关键命令实现细则
- **`SendTextCommand` 语法**：
  - 修饰前缀：`^` = Ctrl、`+` = Shift、`%` = Alt；
  - 特殊键花括号：`{enter}`、`{tab}`、`{esc}`、`{backspace}`、`{delete}`、`{up}`/`{down}`/`{left}`/`{right}`、`{home}`/`{end}`、`{pgup}`/`{pgdn}`、`{f1}`..`{f12}`、`{space}`；
  - 延迟指令：`{sleep N}`（毫秒，`N` 上限 `10000`）；
  - 非 ASCII / 中文字符段落：暂存原剪贴板 → 写入文本 → `uinput` 注入 `Ctrl+V` → 延迟 `80ms` 后还原原剪贴板。
- **`CmdCommand` 环境变量与描述提取**：
  - 自动注入 6 个环境变量：`WG_PROCID`、`WG_WINID`、`WG_STARTPOINT_X`、`WG_STARTPOINT_Y`、`WG_ENDPOINT_X`、`WG_ENDPOINT_Y`；
  - 自动提取脚本首行 `# 描述`（亦兼容 `:: 描述`）作为命令摘要描述；
  - `auto_working_dir = true`：优先解析目标进程子 shell 的 `/proc/<child>/cwd`（终端应用），其次 `/proc/<pid>/cwd`，失败回退 `$HOME`。
- **`ScriptCommand`（Lua 5.4 原生 API）**：
  - 每个手势持有独立持久化的 Lua 5.4 State（通过 `ctypes` 调用 AlmaLinux 预装的 `liblua-5.4.so`）；
  - 注入全局 `Context` 表（`StartX`, `StartY`, `EndX`, `EndY`, `ProcId`, `WinId`, `AppId`, `Title`, `GestureButton`, `ActivateTargetWindow()`）与全局 `WG` 模块（`WG.SendKeys(seq)`, `WG.HotKey(mods, keys)`, `WG.WindowAction(op)`, `WG.Exec(cmd)`, `WG.GetClipboard()`, `WG.SetClipboard(s)`, `WG.ReportStatus(text)`, `WG.Sleep(ms)`）；
  - 保护机制：启用 Lua 指令钩子（`lua_sethook`）限制单次执行时间（默认 `5s`），防止死循环拖垮守护进程。
- **`WebSearchCommand`**：
  - 内置引擎：`必应 / Bing`（`https://www.bing.com/search?q={0}`）、`Google`（`https://www.google.com/search?q={0}`）、`百度 / Baidu`（`https://www.baidu.com/s?wd={0}`）、自定义 URL；
  - 流程：保存旧剪贴板 → 注入 `Ctrl+C` → 等待 `120ms` 读取剪贴板 → 若文本变化且非空则 URL 编码替换 `{0}` 打开浏览器；否则发送 `OpenSearchBoxRequested` 弹出紧凑 `SearchBox` 输入窗。

### 4.2 开箱即用默认手势预设（Linux 原生版）
严格保留 WGestures 经典肌肉记忆，全部映射为 AlmaLinux GNOME 原生快捷键/命令：

| 分类 | 助记符 | 名称 | 执行动作 |
| :--- | :--- | :--- | :--- |
| **编辑与文本** | `◑ ↑` | 复制 | `Ctrl+C` |
| | `◑ ↓` | 粘贴 | `Ctrl+V` |
| | `◑ ↓ ◐` | 粘贴并回车 | `SendText: ^v{enter}` |
| | `◑ ↑ ◐`（立即） | 剪切 | `Ctrl+X` |
| | `◑ ↓ → ↑ → ↓` | 撤销 | `Ctrl+Z` |
| | `◑ ← →` | 退格 | `BackSpace` |
| | `◑ ← → ← →` | 删除 | `Delete` |
| | `◑ ↓ → ↓` | 回车 | `Return` |
| | `◑ ↑ ↓` | Web 搜索 | `WebSearch (Bing)` |
| **窗口与桌面** | `◑ ↗` | 最大化/还原 | `WindowControl: maximize_restore` |
| | `◑ ↙` | 最小化 | `WindowControl: minimize` |
| | `◑ ↗ ●`（立即） | 全屏 | `F11` |
| | `◑ ↓ →` | 关闭标签/窗口 | `Ctrl+W` |
| | `◑ ↓ ←` | 退出应用 | `Alt+F4` |
| | `◑ ↓ ← ◐` | 强制结束进程 | `Cmd: kill -9 $WG_PROCID` |
| | `◑ ↑ → ↑` | 窗口置顶 | `WindowControl: toggle_top_most` |
| | `◑ ↖` | 活动概览/开始 | `Super` |
| | `◑ ↘` | 显示桌面 | `Super+D` |
| | `◑ → ↓ →` | 切换上一个窗口 | `Alt+Tab` |
| | `◑ → ↓ → ▲`（立即） | 交互式任务切换 | `TaskSwitcher` |
| | `X1 →` / `X1 ←` | 下一个/上一个工作区 | `Ctrl+Alt+Right` / `Ctrl+Alt+Left` |
| **导航与缩放** | `◑ →` / `◑ ←` | 前进 / 后退 | `Alt+Right` / `Alt+Left` |
| | `◑ → ↑` / `◑ → ↑ ●` | 地址栏 / 添加书签 | `Ctrl+L` / `Ctrl+D` |
| | `◑ → ↓` / `◑ → ↓ ◐`（立即） | 新标签 / 恢复关闭标签 | `Ctrl+T` / `Ctrl+Shift+T` |
| | `◑ ← ↑ →` / `◑ ← ↑ → ◐` | 刷新 / 强制刷新 | `F5` / `Ctrl+Shift+R` |
| | `◑ ← ↑` / `◑ ← ↓` | 跳到顶部 / 底部 | `Home` / `End` |
| | `◑ ▲` / `◑ ▼`（立即） | 上一标签 / 下一标签 | `Ctrl+Shift+Tab` / `Ctrl+Tab` |
| | `◑ ◐` / `◑ ●`（立即） | 新标签 / 关闭标签 | `Ctrl+T` / `Ctrl+W` |
| | `◑ ↑ ▲` / `◑ ↑ ▼` / `◑ ↑ ●`（立即） | 放大 / 缩小 / 重置缩放 | `Ctrl+=` / `Ctrl+-` / `Ctrl+0` |
| **媒体与音量** | `◑ ↑ → ↓` | 静音切换 | `AudioVolume (mute toggle)` |
| | `◑ ↑ → ↓ ▲`（立即） | 音量调节 | `AudioVolume (wheel)` |
| | `◑ ↓ → ↑ →` + `●`/`▲`/`▼` | 媒体播放/暂停/上下曲 | `XF86AudioPlay` / `Prev` / `Next` |
| **应用专属示例** | 终端（GNOME Terminal / Ptyxis） | 复制 / 粘贴 | `Ctrl+Shift+C` / `Ctrl+Shift+V` |
| | 文件管理器（Nautilus） | 新窗口 / 重命名 | `Ctrl+N` / `F2` |

---

## 五、浅色扁平设置界面视觉与布局规范（Track D）

严格贴近原版 WGestures 1.8.5.0 WinForms 的**清爽、高密度浅色扁平美学**（基于 GTK 4.16 自定义 CSS，强制浅色样式隔离，不跟随系统深色主题或 Aero7 毛玻璃破坏布局）：

### 5.1 浅色扁平视觉 Token
- **窗口主背景**：`#FFFFFF`（内容区）+ `#F5F7FA`（顶部标签栏、左侧应用列表、分组底色）
- **主强调色**：`#1FA9E0`（按钮高亮/选中条/标签下划线），呼应手势轨迹标志色 `#27D9F8`
- **文字色**：主文 `#22262A`、副文/说明 `#6B7480`、危险提示 `#D9383A`
- **边框与圆角**：`1px solid #DCE1E8` 细线分割，控件小圆角 `3px`（列表/输入框 `2px`，彻底告别现代 Libadwaita 巨大卡片与 12px 大圆角）
- **推荐默认窗口尺寸**：`780 × 560`（最小 `720 × 500`，支持 HiDPI 1x/1.25x/2x 自适应）

### 5.2 主窗口 4 大标签页（顶部扁平标签条）
1. **手势（Gestures）**（默认激活页）：
   - **左栏（~200px）**：应用列表（首行置顶 `(全局)`，下方按应用图标 + 名称排列，支持拖拽排序），底部紧凑操作栏：`+ 添加`、`编辑`、`- 删除`；
   - **右上区**：选中应用头部栏（应用图标 + 名称 + 复选框 `禁用手势` + `继承全局手势`）+ 手势多列列表（`手势助记符` | `名称` | `操作摘要`，支持拖拽排序与右键/工具条操作：`+ 添加手势`、`修改手势`、`- 删除`、`导出/恢复默认` 菜单）；
   - **右下区（操作配置面板）**：`修饰键立即执行` 复选框 + `操作类型` 下拉框（12 项）+ 动态切换的命令参数子面板（12 套对应 `CommandView`）。
2. **触发角 & 摩擦边（Hot Corners & Rub Edges）**：
   - 顶部复选框：`启用触发角`、`启用摩擦边`、`接管 GNOME 原生左上角热区`；
   - 中央标志性 **显示器交互示意图**（8 个单选点：4 个角 + 4 条边，选中态天青高亮，悬浮显示当前绑定命令摘要）；
   - 下方/右侧复用统一的 `操作类型` 下拉框 + 动态参数子面板。
3. **常规（General）**：
   - 紧凑双列分组布局（扁平细线分组标题）：
     - **触发与识别**：触发键复选框（右键 / 中键 / X1&X2 键 / Win(Super) 键）、允许 8 方向斜线、启动灵敏度（死区 px）、起始停留超时（含 ms 微调框，右键拖拽兼容）、轨迹停留超时（含 ms + 转为普通点击）、总是作用于指针下方窗口、全屏模式禁用；
     - **视觉外观**：显示轨迹、显示手势名称、淡出效果、4 枚扁平色块拾色器（右键主色 `#27D9F8` / 中键色 `#2DDD00` / X 键色 `#FF8040` / 未识别色 `#667999`）；
     - **系统与热键**：开机自启动、显示托盘图标、全局暂停快捷键录制按钮（默认 `Ctrl+Alt+Shift+W`）、界面语言切换（`简体中文` / `English`，即时热刷新）。
4. **关于（About）**：
   - 应用原创 SVG 图标、版本号、架构运行态诊断（`inputd` 连接状态 / `shell-extension` 连接状态 / 设备列表）、`打开快速入门` 按钮与简洁更新日志。

### 5.3 4 个配套子窗口
- **手势录制弹窗（`EditGestureForm`）**：打开即调用 `Daemon.StartCaptureMode()`，中央浅天青虚线框实时显示当前划出的手势助记符 + 冲突校验提示 + 名称输入框 + `确定`/`取消`。
- **添加/编辑应用弹窗（`EditAppForm`）**：标志性 **「点击十字瞄准器选取目标窗口」** 按钮（调用 `ShellBridge.PickWindow()`）+ 从已安装 `.desktop` 应用选择 + 浏览可执行文件 + 显示名称/匹配规则预览。
- **迷你 Web 搜索窗（`SearchBox`）**：无选中文本触发 `WebSearchCommand` 时在指针附近弹出极简无边框单行搜索框（回车即搜、`Esc` 即关）。
- **交互式快速入门（`QuickStartGuide`）**：浅天青色主题 5 页幻灯片引导（手势概念 → 助记符 → 常用手势 → 触发角与摩擦边 → 完成），支持真实使用手势翻页/关闭！
