# M20 跨轨开发契约：任务栏 Superbar 深度交互、进度/提醒、原生 3 标签属性与经典气球通知（Frozen Contract）

> **覆盖矩阵条目**：`TB-02`、`TB-03`、`TB-04`、`TB-05`（已锁定底/顶双边停靠 + 自动隐藏 + 小图标 + 锁定多行调高；左/右竖排后置）、`TB-06`、`TB-07`、`TB-08`、`TB-09`、`TB-12`、`SM-05`、`SM-07`（目标覆盖率 `74.13% → 83.77%`，`+9.64 pt`）。

---

## 一、已冻结 GSettings 枢纽键（`org.gnome.shell.extensions.aero7-glass`）

- `taskbar-position` (`s`, `'bottom'` | `'top'`, default `'bottom'`)
- `taskbar-auto-hide` (`b`, default `false`)
- `taskbar-small-icons` (`b`, default `false`)
- `taskbar-locked` (`b`, default `true`)
- `taskbar-rows` (`i`, `1..3`, default `1`)
- `start-menu-power-action` (`s`, `'shutdown'|'switch-user'|'log-off'|'lock'|'restart'|'sleep'`, default `'shutdown'`)
- `enable-balloon-tips` (`b`, default `true`)
- `tray-icon-visibility` (`s`, JSON `id -> 'show'|'hide'|'notifications-only'`, default `'{}'`)
- `wallpaper-slideshow-enabled` (`b`, default `false`)
- `wallpaper-slideshow-interval-sec` (`i`, `10..86400`, default `1800`)
- `wallpaper-slideshow-shuffle` (`b`, default `false`)
- `wallpaper-slideshow-folder` (`s`, default `''`)

---

## 二、四路零冲突并行轨道与接口契约

### Track M20-A（`TB-03 / TB-06 / TB-07`）
- **独占新建/修改**：
  - `src/extension/modules/shared/taskbarLauncherEntry.js` [NEW]
  - `src/extension/modules/shared/mprisThumbnailBar.js` [NEW]
  - `src/extension/modules/shared/iconDominantColor.js` [NEW]
  - `src/extension/modules/aeroPeek.js` [MODIFY]
- **公共契约**：
  - `AeroLauncherEntryWatcher(onChangeCallback)`：`enable()`, `getStateForApp(appId)` -> `{ progress, progressVisible, state: 'normal'|'paused'|'error'|'indeterminate', count, countVisible, urgent }`, `setWindowUrgent(appId, urgent)`, `destroy()`（监听 `com.canonical.Unity.LauncherEntry` D-Bus `Update` 信号与 `global.display` `'window-demands-attention'`/`'window-marked-urgent'`）。
  - `AeroMprisThumbnailController()`：`enable()`, `getPlayerForApp(app)` -> `{ busName, playbackStatus, canGoNext, canGoPrevious, canPlay, canPause } | null`, `sendCommand(busName, 'Previous'|'PlayPause'|'Next')`, `buildToolbarWidget(player, settings)`, `destroy()`。
  - `extractIconDominantRgb(app, fallbackRgb)`（带 `Map` 缓存与纯 GdkPixbuf/Gio.Icon 文件采样 + 饱和度加权，零阻塞主线程，失败自动回退 `getAppHotTrackRgb`）。
  - `AeroPeekManager`：`showForApp()` 超过 6 扇窗口时自动切至 Win7 竖排紧凑文本列表回退（`.aero7-peek-list-shell` / `.aero7-peek-list-row` + 独立红叉关闭按钮），并为支持 MPRIS 的单/多窗缩略图卡片挂载透明玻璃媒体控制栏（`.aero7-peek-mpris-bar`）。

### Track M20-B（`TB-08 / TB-09` 菜单侧）
- **独占修改**：`src/extension/modules/shared/taskbarJumpList.js` [MODIFY]
- **公共契约**：
  - `openJumpList(app, wins, anchor, targetMonitor)`：解析 `~/.local/share/recently-used.xbel` 按应用匹配「最近」文档、`app.get_app_info()?.list_actions?.()` 呈现「任务」段、支持单条目「固定到此列表 / 从此列表取消固定」（持久化至 `~/.config/aero7-glass/jumplist-pins.json`）。
  - `openTaskbarContextMenu(clickX, targetMonitor)`：新增「层叠窗口 (`arrangeWindows('cascade')`)」「堆叠显示窗口 (`arrangeWindows('stacked')`)」「并排显示窗口 (`arrangeWindows('side-by-side')`)」「锁定任务栏 (`taskbar-locked` 勾选项)」与「属性 (`aero7-control-panel --dialog=taskbar-props`)」。

### Track M20-C（`TB-12 / SM-07`）
- **独占新建/修改**：
  - `src/extension/modules/shared/balloonTip.js` [NEW]
  - `src/extension/modules/shared/wallpaperSlideshow.js` [NEW]
  - `src/extension/modules/actionCenterFlyout.js` [MODIFY]
  - `src/extension/modules/desktopIcons.js` [MODIFY]
- **公共契约**：
  - `AeroBalloonTipManager(settings)`：`enable(anchorProvider)`, `showBalloon({ title, body, iconName, timeoutMs })`, `dismiss()`, `updateSettings()`, `destroy()`（纯 Cairo 绘制经典 Win7 淡白渐变 `#FFFFFF→#F4F7FC` + `#767676` 外框 + 底部尖角语音气球，接入 `actionCenterFlyout.js` 新通知推送，受 `enable-balloon-tips` 与勿扰模式控制）。
  - `AeroWallpaperSlideshow(settings)`：`enable()`, `nextWallpaper()`, `updateSettings()`, `destroy()`（定时轮换壁纸并支持 `nextWallpaper()` 立即切换下一张）。
  - `desktopIcons.js`：桌面右键上下文菜单补齐「粘贴」（若剪贴板有文件/文本）、「下一个桌面背景」（调用 `wallpaperSlideshow.nextWallpaper()`）与「屏幕分辨率」（拉起 `aero7-control-panel --page=display`）。

### Track M20-D（`TB-09 / SM-05 / TB-12` 弹窗侧 & M20 测试）
- **独占新建/修改**：
  - `src/apps/controlpanel/dialogs/taskbar_props_dialog.py` [NEW]
  - `src/apps/controlpanel/pages/home_pages.py` [MODIFY]
  - `src/apps/controlpanel/aero7_control_panel.py` [MODIFY]（仅增加 `--dialog=taskbar-props` / `open_taskbar_properties_dialog()` 路由）
  - `tests/test_m20_taskbar_and_notifications.py` [NEW]
- **公共契约**：
  - `Aero7TaskbarPropertiesDialog(Aero7PropertySheetDialog)`：3 标签「任务栏 / 「开始」菜单 / 工具栏」：
    - 任务栏页：锁定任务栏（`taskbar-locked`）、自动隐藏（`taskbar-auto-hide`）、使用小图标（`taskbar-small-icons`）、任务栏位置下拉（`bottom`/`top`）、合并模式下拉（`always`/`when-full`/`never`）、通知区域「自定义...」按钮（打开 3 态通知区域图标管理弹窗，读写 `tray-icon-visibility`）、使用 Aero Peek 预览桌面复选框（`enable-aero-peek`）；
    - 开始菜单页：电源按钮操作下拉（`start-menu-power-action` 6 选项）+ 启用桌面通知气球（`enable-balloon-tips`）+ 隐私/快捷键摘要；
    - 工具栏页：语言栏/桌面/快速启动 Flip 3D 按钮开关（`show-taskbar-flip3d-button`）。
  - `home_pages.py` 将原打开 `gnome-extensions prefs` 的「任务栏和「开始」菜单」入口改为打开原生 `Aero7TaskbarPropertiesDialog`。

### Gate 1 枢纽收口（Coordinator 独占 `taskbar.js` + `startMenu.js` + `extension.js`）
- `taskbar.js`：落地 3 层右缘叠片（`wins.length >= 3`）、按钮拖拽重排 + `favorite-apps` 顺序回写、底/顶双边停靠 + 自动隐藏 2px 边缘唤醒带 + 小图标紧凑模式 + 解锁拖边多行调高（`1..3` 行）、按住上拉打开 Jump List 手势、以及接入 `AeroLauncherEntryWatcher`（绿/黄/红/不定态进度条 + 计数角标 + 橙色呼吸闪烁提醒）和 `extractIconDominantRgb`。
- `startMenu.js`：响应 `start-menu-power-action` 同步默认电源按钮标签与点击动作。
- `extension.js`：初始化/路由/逆序销毁 `AeroBalloonTipManager`、`AeroWallpaperSlideshow` 并贯通 `desktopIcons`/`taskbar`/`actionCenterFlyout`。
