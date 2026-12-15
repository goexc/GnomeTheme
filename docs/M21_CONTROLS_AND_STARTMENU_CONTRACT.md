# M21 跨轨开发契约：Win32 控件动效精修、公共原语补全与开始菜单深度交互（Frozen Contract）

> **覆盖矩阵条目**：`CTL-02`、`CTL-03`、`CTL-04`、`CTL-05`、`CTL-06`、`CTL-07`、`CTL-08`、`SM-02`、`SM-03`、`SM-04`、`APP-09`（目标覆盖率 `83.77% → 92.05%` 🎯 突破 90% 达标线，`+8.28 pt`）。
> **Win7 `UxTheme.dll` 实测真源（`build/oracle/win7_uxtheme.json`）**：
> - `Button.PushButton`: `Normal→Hover = 225ms`, `Hover→Normal = 1000ms`, `Normal→Pressed = 150ms`, `Default Pulse half-cycle = 1000ms` (full cycle `2000ms`)
> - `Combobox / Edit`: `Normal→Hover = 225ms`, `Hover→Normal = 635ms`
> - `Scrollbar`: `Normal→Hover = 225ms`, `Hover→Normal = 1275ms`
> - `TabItem`: `750ms`

---

## 一、已冻结枢纽新增键

### 1. Tokens (`tokens/aero7-tokens.json` `colors.*`)
- `btn_default_glow`（既有 `rgba(60, 214, 250, 0.78)`）
- `tooltip_bg_top`: `#FFFFFF`, `tooltip_bg_bot`: `#E4E5F0`, `tooltip_border`: `#767676`, `tooltip_fg`: `#2B2B2B`
- `progress_paused_top`: `#FDF3B3`, `progress_paused_mid_a`: `#F4DC46`, `progress_paused_mid_b`: `#DAAD06`, `progress_paused_bot`: `#F0D22E`
- `progress_error_top`: `#FAB6B0`, `progress_error_mid_a`: `#E84C3D`, `progress_error_mid_b`: `#C81E12`, `progress_error_bot`: `#DC3A2E`
- `focus_dotted_color`: `#333333`
- `start_new_program_bg`: `#FFE9BE`, `start_new_program_border`: `#E5B567`

### 2. GSettings (`org.gnome.shell.extensions.aero7-glass`)
- `start-menu-pinned-apps` (`as`, default `[]` — 独立开始菜单左栏固定列表；为空时兼容回退 `favorite-apps`)

### 3. Shell `i18n.js`（5 语言齐平新增）
- `start.ctxOpen`, `start.ctxRunAdmin`, `start.ctxPinStart`, `start.ctxUnpinStart`, `start.ctxPinTaskbar`, `start.ctxUnpinTaskbar`, `start.ctxOpenLocation`, `start.ctxProperties`, `start.catAccessories`, `start.catSystem`, `start.catInternet`, `start.catOffice`, `start.catMedia`, `start.catUtilities`, `start.runCommand`

---

## 二、四路零冲突并行轨道

### Track M21-A（`CTL-02..06`）
- **独占修改**：
  - `src/themes/gtk-4.0/gtk.css.tmpl`
  - `src/themes/gtk-3.0/gtk.css.tmpl`
  - `src/themes/gnome-shell/gnome-shell.css.tmpl`
  - `src/apps/common/aero7_chrome.css`
- **交付**：
  - `.default`/`.suggested-action` 2000ms Win7 蓝色呼吸脉动 `@keyframes aero7-default-btn-pulse` + 按 `UxTheme` 实测值校准 `transition` 时长（`225ms` hover / `150ms` pressed）；
  - 全栈 Win7 经典 Tooltip（`#FFFFFF → #E4E5F0` 渐变 + `1px solid #767676` + `#2B2B2B` 文本）与键盘 `:focus-visible` `1px dotted` 焦点虚线框；
  - GTK3 进度条 `@keyframes` 扫光动画 + GTK4/GTK3 `.paused` 琥珀黄 & `.error` 猩红进度态；
  - 通用 `searchentry` Win7 搜索框、GTK3 锐角 ComboBox & SpinButton & 步进滚动条、通用弹出菜单 28px 图标槽与 GTK4/GTK3 `filechooser` 专用样式；
  - 严守 ADR-0003 纯净 `9pt` 字体铁律与 GTK4 合法属性集（无 `backdrop-filter`/`z-index`）。

### Track M21-B（`CTL-07`, `CTL-08`）
- **独占新建/修改**：
  - `src/apps/common/aero7_dialogs.py` [NEW]
  - `src/apps/common/aero7_controls.py` [NEW]
  - `src/apps/common/aero7_window.py` [MODIFY]
- **交付**：
  - `aero7_dialogs.py`：完整 Win7 `Aero7TaskDialog`（含绿箭头 Command Link 大项、可展开/折叠「查看详细信息」、验证复选框「不再提示」、页脚图标与说明、单选/进度条）与标准 `Aero7AboutWindowsDialog` (`winver` 经典横幅 + 内核/Aero7 版本信息 + 确定按钮)；
  - `aero7_controls.py`：可复用 `Win32SplitButton`、`Win32ComboBox`（0px 锐角下拉、`F4`/`Alt+Down`/首字母快选）、`Win32MenuBarController`（已展开顶栏菜单悬停丝滑切换）；
  - `aero7_window.py`：升级 `Win32MenuPopover` 支持 `Up/Down/Left/Right/Home/End` 全键盘导航、下划线助记符与子菜单对角移动 `220ms` 宽限防误关；为 `Aero7AppWindow` 增加 `Alt+Space` 系统窗口菜单（还原/最小化/最大化/关闭）与双击左上角窗口图标关闭；重导出新公共原语保持 100% 向后兼容。

### Track M21-C（`SM-02`, `SM-03`, `SM-04`）
- **独占新建/修改**：
  - `src/extension/modules/shared/startMenuTree.js` [NEW]
  - `src/extension/modules/startMenu.js` [MODIFY]
- **交付**：
  - `startMenuTree.js`：按 `.desktop` `Categories=` 构建 Win7 经典「所有程序」可展开/折叠分类文件夹树（附件、系统工具、Internet、办公、影音、实用工具等），管理独立固定列表（`start-menu-pinned-apps`）、频率加权 MFU（`~/.config/aero7-glass/start-mfu.json`）与 72 小时新安装程序检测（`.aero7-start-new-program` 淡橙高亮）；
  - `startMenu.js`：接入折叠文件夹树；为左栏与所有程序条目增加完整右键上下文菜单（打开、以管理员身份运行 `pkexec`、固定/取消固定到开始菜单、固定/取消固定到任务栏、打开文件位置、属性）；支持拖拽条目至顶部固定区；即时搜索新增 Pango `<b>...</b>` 匹配词加粗高亮，并支持输入路径/命令/Win7 别名按 Enter 直接运行！

### Track M21-D（`APP-09` & M21 回归测试）
- **独占修改/新建**：
  - `src/apps/run/aero7_run.py` [MODIFY]
  - `tests/test_m21_controls_and_startmenu.py` [NEW]
- **交付**：
  - `aero7_run.py`：修复 `mmsys.cpl` 指向 `aero7-control-panel --page=sound`；补齐 `main.cpl`、`services.msc`、`msconfig`、`resmon`、`fonts`、`dpiscaling`、`nusrmgr.cpl`、`shell:startup`、`shell:recent`、`shell:network`；支持 `%USERPROFILE%`/`%TEMP%`/`%HOME%`/`$ENV` 环境变量展开；支持 `Ctrl+Shift+Enter` 直接提权运行；输入 `winver` 打开标准 `Aero7AboutWindowsDialog`（带 CLI `--about-windows` 独立模式支持）。
  - `tests/test_m21_controls_and_startmenu.py`：全面覆盖 M21 全部 11 项（Tokens 编译、GTK4/3 Tooltip/脉冲动画/焦点虚线框/进度状态、TaskDialog/winver/SplitButton/ComboBox/MenuBarController、`Win32MenuPopover` 键盘与 `Alt+Space`、开始菜单树/MFU/右键/搜索高亮、`aero7_run` 别名与 `%VAR%` 展开）。
