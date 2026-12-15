# M19 跨轨开发契约：DWM 特效完备、全量 Win7 快捷键与 `Win+P` 投影玻璃浮层（Frozen Contract）

> **用途**：为 **M19 三路零冲突并行轨道（Track M19-A / M19-B / M19-C）** 提供唯一真相源，冻结 Windows 7 旗舰版 SP1 真机 Oracle 测绘尺寸、GSettings 键清单、5 语言 i18n 键清单、跨模块 JS 接口签名与文件独占边界。  
> **覆盖矩阵条目**：`DWM-03`、`DWM-04`、`DWM-06`、`DWM-07`、`DWM-08`、`DWM-09`、`DWM-10`（预期覆盖率 `68.52% → 74.13%`，`+5.61 pt`）。  
> **视觉与光学真源**：
> - `build/oracle/win7_scene_win-p/win7_win-p.png` & `win7_win-p.geometry.json`：`DisplaySwitchUIWnd` 实测 `882×186 px @ 125% (120 DPI)`（等效 `706×149 px @ 96 DPI`），居中显示；4 卡片等宽、纯白主腔体 + 外层 Aero 玻璃框 + 选中态淡冰蓝渐变（`#E8F3FC → #C9E1F9`，`1px solid #7DA2CE`）+ 4 组双屏/投影图标。
> - `build/oracle/win7_calibrate/win7_optics_report.json`：Active 玻璃 $\alpha \approx 0.258$ / $\sigma \approx 3.40\text{–}3.54\text{ px}$；Backdrop 玻璃 $\alpha \approx 0.075$ / $\sigma \approx 2.55\text{–}3.01\text{ px}$。
> - `build/oracle/win7_uxtheme.json`：Win7 系统参数 `mouse_hover_time = 100ms`、`window_min_max_animate = true`。

---

## 一、已冻结 GSettings 枢纽键（`org.gnome.shell.extensions.aero7-glass`）

| 键名 | 类型 | 默认值 | 消费模块 |
| :--- | :---: | :--- | :--- |
| `enable-vertical-maximize` | `b` | `true` | `aeroEffects.js`（上下边双击垂直拉伸 + `Win+Down` 二段最小化） |
| `enable-win-p-switcher` | `b` | `true` | `displaySwitchFlyout.js`（`Win+P` 投影玻璃浮层） |
| `enable-win7-shortcuts` | `b` | `true` | `win7Shortcuts.js`（全套 Win7 快捷键与 `Alt+Esc` 轮换） |
| `flip3d-sticky-shortcut` | `as` | `['<Super><Primary>Tab']` | `flip3d.js`（Flip 3D 驻留模式） |
| `aero-peek-shortcut` | `as` | `['<Super>space']` | `aeroPeek.js` / `win7Shortcuts.js`（`Win+Space` 按住透视桌面） |
| `display-switch-shortcut` | `as` | `['<Super>p']` | `displaySwitchFlyout.js`（`Win+P`） |
| `show-desktop-shortcut` | `as` | `['<Super>d']` | `win7Shortcuts.js`（`Win+D`） |
| `minimize-all-shortcut` | `as` | `['<Super>m']` | `win7Shortcuts.js`（`Win+M`） |
| `restore-all-shortcut` | `as` | `['<Super><Shift>m']` | `win7Shortcuts.js`（`Win+Shift+M`） |
| `aero-home-shortcut` | `as` | `['<Super>Home']` | `win7Shortcuts.js`（`Win+Home` 键盘版 Aero Shake） |
| `taskbar-cycle-shortcut` | `as` | `['<Super>t']` | `win7Shortcuts.js`（`Win+T` 循环任务栏程序预览） |
| `tray-focus-shortcut` | `as` | `['<Super>b']` | `win7Shortcuts.js`（`Win+B` 聚焦通知区域） |
| `system-props-shortcut` | `as` | `['<Super>Pause']` | `win7Shortcuts.js`（`Win+Pause` 打开控制面板系统页） |
| `gadgets-front-shortcut` | `as` | `['<Super>g']` | `win7Shortcuts.js`（`Win+G` 置顶桌面小工具） |
| `taskbar-slot-shift-1..9` | `as` | `['<Super><Shift>1']..['<Super><Shift>9']` | `win7Shortcuts.js`（`Win+Shift+1..9` 新开应用窗口） |
| `taskbar-slot-alt-1..9` | `as` | `['<Super><Alt>1']..['<Super><Alt>9']` | `win7Shortcuts.js`（`Win+Alt+1..9` 打开该槽位 Jump List） |

> 注：`<Super>1..9`（`switch-to-application-1..9`）、`<Super><Control>1..9`（`open-new-window-application-1..9`）、`<Alt>Escape`（`cycle-windows` / `cycle-windows-backward`）与 `<Super>Down`（`unmaximize`）均通过 GNOME 49 原生 `Main.wm.setCustomKeybindingHandler()` 无冲突接管，并在 `destroy()` 中完整恢复默认 Handler。

---

## 二、已冻结 5 语言 i18n 键（`src/extension/modules/i18n.js`）

- `winp.title`（投影选项 / Project）
- `winp.pcOnly`（仅计算机 / Computer only）
- `winp.duplicate`（复制 / Duplicate）
- `winp.extend`（扩展 / Extend）
- `winp.projectorOnly`（仅投影仪 / Projector only）
- `winp.singleMonitorHint`（仅检测到单个显示器，需连接外部显示器后切换 / Single display detected）
- `winp.hint`（按 Win+P 或方向键选择，Enter 确认，Esc 取消）

---

## 三、三路零冲突并行轨道与接口契约

### Track M19-A（`aeroEffects.js`, `aeroPeek.js`, `windowGlass.js`）
- **`AeroEffectsManager`**：
  - 连接 `global.window_manager` `'size-change'` 信号（`Meta.SizeChange.MAXIMIZE` / `Meta.SizeChange.UNMAXIMIZE`），应用 Win7 DWM 195ms `EASE_OUT_CUBIC` 轻缩放弹性过渡，并向 `windowGlass` 透传协调；
  - 支持垂直拉伸（Aero Stretch）：`toggleVerticalMaximize(win)`（及顶/底调整边界双击触发：`grab-op-begin` 检测 380ms 内对 `RESIZING_N` / `RESIZING_S` 双击，调用 `win.maximize(Meta.MaximizeFlags.VERTICAL)` 或 `unmaximize(Meta.MaximizeFlags.VERTICAL)`，兼容 GNOME 49 `maximize()` 参数）；
  - 接管 `unmaximize`（`Win+Down`）二段行为：已最大化→还原，未最大化→`win.minimize()`（受 `enable-vertical-maximize` 控制，且 `destroy()` 完整恢复默认 `unmaximize` handler）；
  - 导出公共方法 `triggerAeroHome(activeWin)`（供 Track M19-B 的 `Win+Home` 直接复用 Aero Shake 的最小化/还原逻辑！）。
- **`AeroPeekManager`**：
  - 导出 `toggleKeyboardPeek(active)` / `startDesktopPeek()` / `endDesktopPeek()` 供 `Win+Space` 透视桌面；
  - 缩略图悬停最小化窗口时，临时绘制半透明实体克隆覆盖于线框之上并在 `endAeroPeek()` 时 100% 清理零残留。
- **`AeroWindowGlassManager`**：
  - 放宽过渡期间（`size-change` / `maximize`）玻璃容器同步，避免最大化/还原过渡中玻璃瞬时闪隐或错位。

### Track M19-B（`win7Shortcuts.js` [NEW], `flip3d.js`, `altTabSwitcher.js`, `desktopMode.js`）
- **`AeroFlip3D` (`flip3d.js`)**：
  - `open(stickyMode = false)`：普通 `Super+Tab`（`flip3d-shortcut`）进入按住 `Super` 释放即提交模式（`key-release-event` 检测 `Super_L`/`Super_R` 抬起自动提交选中窗；若为 Quick Launch 按钮点击或 `Win+Ctrl+Tab`（`flip3d-sticky-shortcut`）则进入驻留模式直至 Enter/Click/Esc）。
- **`AeroAltTabSwitcher` (`altTabSwitcher.js`)**：
  - 接管 `cycle-windows`（`Alt+Esc`）与 `cycle-windows-backward`（`Shift+Alt+Esc`），无弹窗瞬时按 Z-Order 切换至下一/上一普通窗口，并在 `destroy()` 还原默认 handler。
- **`AeroWin7Shortcuts` (`src/extension/modules/win7Shortcuts.js` [NEW])**：
  - 构造签名：`new AeroWin7Shortcuts(settings, callbacks)`
  - `callbacks` 契约：
    - `toggleShowDesktop()`
    - `activateTaskSlot(slotIndex, mode)`（`slotIndex` `0..8`，`mode`: `'activate' | 'new-window' | 'cycle' | 'jump-list'`）
    - `cycleTaskbarPreview()`（`Win+T`）
    - `focusSystemTray()`（`Win+B`）
    - `triggerAeroHome(win)`（`Win+Home`）
    - `startDesktopPeek()` / `endDesktopPeek()`（`Win+Space`）
    - `toggleDisplaySwitch()`（`Win+P`）
    - `launchAeroBin(binName, args, desktopId)`（`Win+Pause` → `aero7-control-panel --page=system`；`Win+G` → 置顶或启动 `aero7-gadgets`）
  - 完整实现 `enable()` / `updateSettings()` / `destroy()`，所有 `addKeybinding`、`setCustomKeybindingHandler` 与临时计时器/信号在 `destroy()` 中 100% 逆序清理恢复。

### Track M19-C（`displaySwitchFlyout.js` [NEW], `tests/test_m19_dwm_and_shortcuts.py` [NEW]）
- **`AeroDisplaySwitchFlyout` (`src/extension/modules/displaySwitchFlyout.js` [NEW])**：
  - 构造签名：`new AeroDisplaySwitchFlyout(settings)`
  - 导出：`enable()`, `open()`, `close()`, `toggle()`, `cycleNext()`, `updateSettings()`, `destroy()`
  - 视觉规格（1:1 对齐 `win7_win-p.geometry.json`）：
    - 外层 `createGlassBackdrop` 真毛玻璃容器，基础逻辑尺寸 `706×149 px` × `metrics.density`（`1.25` 基准下精确 `882×186 px`），居中于主显示器；
    - 4 张水平等宽卡片（`pc-only` / `duplicate` / `extend` / `projector-only`），纯 Cairo 绘制 Win7 经典笔记本/双屏/投影仪图标；
    - 完整键盘交互：`Win+P` 连续按循环下一项、`Left`/`Right`/`Tab` 切换、`Enter`/`Space` 应用、`Esc`/外部点击关闭，且安全管理 `Main.pushModal` / `Main.popModal`；
    - 通过 `Gio.DBus.session` 调用 `org.gnome.Mutter.DisplayConfig` (`GetCurrentState` / `ApplyMonitorsConfig`) 真实探测与切换多显示器布局；单屏时展示清晰本地化提示而不报错。
- **`tests/test_m19_dwm_and_shortcuts.py` [NEW]**：覆盖 M19 全 7 条目静态契约、GSettings schema 完整性、5 语言键完整性、`disable()` 对称清理守卫与 `DisplaySwitchFlyout` / `Win7Shortcuts` 结构验收。

---

## 四、Gate 1 枢纽收口归属（Coordinator 独占）
- 在 [taskbar.js](file:///d:/Code/GnomeTheme/src/extension/modules/taskbar.js) 暴露轻量辅助接口：`activateTaskSlot(slotIndex, mode)`、`cycleTaskbarPreview()`、`focusSystemTray()`（复用既有 `_toggleShowDesktop()` 与 `_openJumpList()`）；
- 在 [extension.js](file:///d:/Code/GnomeTheme/src/extension/extension.js) 实例化、接线、路由设置并逆序销毁 `AeroDisplaySwitchFlyout` 与 `AeroWin7Shortcuts`；
- 全仓运行 `js_outline.py --check`、`preflight.py --scope all --strict-i18n`、`unittest` 与裸金属物理机部署验证。
