# M14 经典桌面附件工具群 1:1 复刻 & 任务管理器像素收口契约（Frozen Contract — v1.8 / M14.0）

> **冻结日期**：2026-12-14  
> **基线版本**：`Aero7 Glass Suite v1.7.0`（`3c5b7ce`）  
> **视觉真源**：Windows 7 旗舰版 SP1（`2560×1440 @ 125%` 无损参考图集 `build/captures/win7_ref_c_{photoviewer,calc,calc_sci,calc_prog,notepad,run,gadgets}.png` + `media_1797129345422_84367090.jpg` 截图工具 + `media_1797130427106_e79eddbc.jpg` / `media_1797130701577_547f20b3.jpg` 关闭 Windows）& Windows 10 任务管理器六标签内部规范  
> **对比基线**：AlmaLinux 10.3（GNOME 49 Wayland / GTK 4.16，`2560×1440`，`build/captures/m14_ref/alma_*.png` 9 屏实拍）  
> **并行策略**：四路零冲突并行轨道（**Track A1 / Track A2 / Track A3 / Track A4**），任何两轨之间**写文件交集为空（Ø）**。

---

## 一、永久红线与跨轨设计锁（Non-Negotiable Locks）

1. **视觉保真与永久产品设计锁**：
   - 7 大经典附件工具（照片查看器、截图工具、计算器、记事本、运行、桌面小工具、关闭 Windows）严格遵循 **Windows 7 旗舰版 SP1（2K@125%）拟物玻璃与 Win32 控件规范**。
   - **任务管理器（`src/taskmgr/`）永久设计锁**：**必须严格保持「Aero7 四边毛玻璃外框 + 1:1 Windows 10 六标签内部界面（`进程 / 性能 / 启动 / 用户 / 详细信息 / 服务`）」**，严禁擅自回退为 Windows 7 六标签布局或替换掉 Win10 琥珀热力图与左侧折线边栏。
2. **统一复用 M12 公共原语（禁止另起炉灶）**：
   - **Win32 菜单**：所有菜单栏下拉与右键上下文菜单统一迁移至 `common.aero7_window.Win32MenuPopover`（左 `28px` 图标凹槽 + `#E2E3E3`/`#FFFFFF` 蚀刻竖线 + 冰蓝胶囊悬停 + 勾选/单选/快捷键右对齐 + 级联子菜单）。
   - **Win32 弹窗底座**：复用 `common.aero7_window.Aero7DialogWindow` / `Aero7PropertySheetDialog`（特别注意 `aero7_notepad.py` 需移除重复定义的本地 `Aero7DialogWindow` 影子类，统一复用 `common.aero7_window.Aero7DialogWindow`）。
   - **GTK4 CSS 零警告铁律**：严禁使用 `cursor`、`text-decoration`、`user-select`、`box-sizing`、`position`、`overflow`、`white-space`、`z-index`、`gap`、`flex-*`、`align-items`、`justify-content`、非法逗号多值 `box-shadow`；所有 `.css` 与内联 CSS 必须通过实机 GTK 4.16 `Gtk.CssProvider` **0 错误、0 警告**校验。
3. **既有回归守卫不可破坏清单（Existing Unit Tests Guard）**：
   - `src/apps/photoviewer/photoviewer.css`：`button.pv-play-orb.pv-sprite-btn:disabled` 透明覆盖规则**必须**位于 `button.pv-play-orb:disabled` 之后（`test_shell_compat_and_symmetry.py` 守卫）。
   - `src/apps/shutdown/aero7_shutdown.py` & `shutdown.css`：保留 `DIALOG_WIDTH=628`、`DIALOG_HEIGHT=310`、`BANNER_HEIGHT=90`、`COMPUTER_ICON_SIZE=40`、`ACTIONS=("switch-user","logout","restart","sleep","shutdown")`、`_hide_titlebar_caption_controls`、`Gtk.SignalListItemFactory`、`set_has_arrow(False)`、`_sync_dropdown_popup_width`、`spacing=10`、无 `_draw_banner_divider`、`drawingarea.aero7-shutdown-banner { background-color: #f0f0f0; }`（禁 `#ffffff`）及底部 `98×27px` 三键与 `21px` `#3399ff` 尖角下拉行规则（`TestShutdownDialogVisualParityGuards` 守卫）。
   - `src/taskmgr/sys_backend.py`：保持 `test_backends_unit.py` 导入的全部纯函数签名与行为 100% 兼容（`parse_proc_stat`、`parse_proc_meminfo`、`parse_proc_pid_stat`、`parse_proc_diskstats`、`parse_proc_net_dev`、`parse_desktop_file` 及格式化函数）。
4. **工程规范**：
   - 所有修改/新增的 `.py` / `.css` 文件必须为 **纯 Unix LF (`\n`)**，零第三方 pip 依赖；
   - 各应用 5 语言词典（`en / zh-CN / zh-TW / ja / ko`）必须 100% 键集合严格对齐（过 `preflight.py --scope apps --strict-i18n`）；
   - 并行期间**严禁修改 `ROADMAP.md`、`src/apps/common/**`、`tokens/**`、`dist/`、`wgestures-linux/`**。

---

## 二、双机 2K@125% 逐应用实测差距清单（Evidence Matrix）

### 2.1 Track A1 — 媒体与捕获类（照片查看器 & 截图工具）

| 应用 | Win7 真源参考图 | AlmaLinux 当前基线差距（实拍定位） | M14.1 验收标尺 |
| :--- | :--- | :--- | :--- |
| **照片查看器**<br>`src/apps/photoviewer/` | `win7_ref_c_photoviewer.png` | 1. 顶部命令栏菜单仍缺 Win7 助记符（`文件(F) ▾ / 打印(P) ▾ / 打开(O) ▾`）且未使用 `Win32MenuPopover`；<br>2. 错误/空状态使用带投影白卡片框，偏离 Win7 纯净 `#EEF3FA` 无卡片居中文字；<br>3. 底部控制栏呈偏灰不透明带，中央蓝晶幻灯片播放球与左右 `◀/▶` 银色翼片纵向轻微错位/裁切，左右功能组与 `|` 细分隔线及红 `✕` 比例不够精致。 | 1. 顶部冰蓝玻璃命令栏（`#F3F7FD -> #E0EAF6`）+ `Win32MenuPopover` 下拉菜单 + 右侧 `18px` 蓝圆 `?`；<br>2. 主画布保持纯净 `#EEF3FA` 浅冰蓝无卡片背景（空态/错误态直接居中浅灰提示，无阴影白卡片）；<br>3. 底部 `~52px` 浅冰蓝 Aero 玻璃托盘：居中对称 `~30px` 金属银翼胶囊（左 `🔍▾` + 实际大小，中 `◀ [44px 凸出蓝晶播放球] ▶` 严格垂直居中不裁切，右 `↺ / ↻ | 红✕`）；保留 `button.pv-play-orb.pv-sprite-btn` 透明覆盖顺序；精修全屏暗色 HUD 与图片信息弹窗。 |
| **截图工具**<br>`src/apps/snipping/` | `media_1797129345422_84367090.jpg`（右上角） | 1. 启动浮窗提示语在行尾出现单字折行（`开始捕获屏\n幕。`），下方还多出 Win7 原版不存在的灰字状态行；<br>2. 工具栏按钮使用灰单色符号图标且下拉菜单使用原版 `Gtk.Popover` 而非 `Win32MenuPopover`；<br>3. 批注编辑器工具栏与选项弹窗可向 Win7 经典 Win32 风格收紧。 | 1. 精修紧凑启动浮窗（仅最小化 + 关闭键，约 `340×118px`）：单行清晰工具栏（Win7 助记符 `新建(N) ▾` / `延迟` / `取消` / `选项(O)` + 彩色剪刀/红叉/齿轮绘制图标）+ 两行均衡提示语（零单字折行、去除多余第 3 行状态灰字）+ 右下 `18px` 蓝圆 `?`；<br>2. 全部菜单（模式/延迟/编辑器 `文件/编辑/工具/帮助` 与画笔下拉）升级为 `Win32MenuPopover`；<br>3. 精修选项弹窗（`#F0F0F0` 底 + Win32 GroupBox）与批注编辑器（经典 `22px` 菜单栏 + 冰蓝工具栏 + 选区白雾红框反馈），支持 `--mode editor` 预览检验。 |

### 2.2 Track A2 — 办公计算类（计算器 & 记事本）

| 应用 | Win7 真源参考图 | AlmaLinux 当前基线差距（实拍定位） | M14.2 验收标尺 |
| :--- | :--- | :--- | :--- |
| **计算器**<br>`src/apps/calc/` | `win7_ref_c_calc.png`<br>`win7_ref_c_calc_sci.png`<br>`win7_ref_c_calc_prog.png` | 1. 菜单栏缺 Win7 助记符（`查看(V) / 编辑(E) / 帮助(H)`），未使用 `Win32MenuPopover`；<br>2. **明显视觉差距**：三层按键（记忆键 `MC..M-`、数字键 `0–9/.`、运算键 `←..=`）质感过于雷同扁平、数字字号偏小、缺少 Win7 标志性双半段玻璃反光与琥珀金悬停光晕；<br>3. LCD 显示屏灰底偏平，缺少 Win7 垂直淡蓝→纯白渐变与 crisp `#8E9CAD` 凹框；标准模式窗高略偏高（`~425px` vs Win7 `~396px`）。 | 1. `22px` 经典菜单栏（`查看(V) / 编辑(E) / 帮助(H)`）全面迁移 `Win32MenuPopover`（带单选圆点切换标准/科学/程序员与勾选历史/单位换算/日期计算）；<br>2. 精确分层三套 Win7 按键表面：记忆键柔和雾冰蓝 `#D4E0ED`、数字键雪白高光 `#F7FAFE->#EBF1F8` + 清晰 `12pt` 数字、运算键经典上下两段玻璃切面 + **琥珀金悬停光晕（`#FFDB00` 边框 / `#FFF7D6->#FFE48A`）**；<br>3. 校准 LCD 凹陷渐变屏（`#E5EEFB->#FFFFFF`）与紧致标准/科学/程序员三模式几何（含科学 `度/弧度/梯度` 框、程序员 64 位可点二进制位格与进制/字长单选框）+ 侧板换算/日期计算，新增 `--mode standard|scientific|programmer` 与 `--panel conversion|date` CLI 参数便于直达与实测。 |
| **记事本**<br>`src/apps/notepad/` | `win7_ref_c_notepad.png` | 1. `aero7_notepad.py` 内部残留本地重复定义的 `Aero7DialogWindow`，未复用 `common.aero7_window.Aero7DialogWindow` 与 `Win32MenuPopover`；<br>2. 菜单栏缺 Win7 助记符（`文件(F) / 编辑(E) / 格式(O) / 查看(V) / 帮助(H)`）；<br>3. 底部状态栏显示了 Win10/11 风格多余列（`100% | Unix (LF) | UTF-8`），偏离 Win7 极简 `第 1 行，第 1 列`。 | 1. 删除重复本地 `Aero7DialogWindow`，全面复用 `common.aero7_window.Aero7DialogWindow` 与 `Win32MenuPopover`（菜单项含右侧快捷键对齐与自动换行/状态栏勾选标记）；<br>2. 菜单栏补齐 5 项经典 Win7 助记符；<br>3. 底部 `22px` `#F0F0F0` 状态栏回归 Win7 经典极简排布（左凹槽 + 竖分割线 + 右对齐 `第 N 行，第 M 列` + 右下 3 排点状缩放握把；编码/换行保留于「另存为」与状态提示 tooltip）；<br>4. 精修查找 / 替换 / 转到行 / 字体 / 页面设置 5 个经典 `#F0F0F0` Win32 弹窗（含查找 `方向` 向上/向下 GroupBox），并支持 `--dialog find|replace|goto|font` CLI 直达实测。 |

### 2.3 Track A3 — 系统工具与小工具类（运行、桌面小工具、关闭 Windows）

| 应用 | Win7 真源参考图 | AlmaLinux 当前基线差距（实拍定位） | M14.3 验收标尺 |
| :--- | :--- | :--- | :--- |
| **运行**<br>`src/apps/run/` | `win7_ref_c_run.png` | 1. **明显差距**：整个客户区为均匀浅灰 `#F0F0F0`，缺少 Win7 标志性 **纯白 `#FFFFFF` 上半说明输入区 + `1px #DFDFDF` 分隔线 + `#F0F0F0` 底部按钮栏**；<br>2. 顶部图标较淡模糊，标题栏多了左侧小图标（Win7「运行」标题栏仅显示文字与单个红色 `×`）；<br>3. 历史下拉未接入 `Win32MenuPopover`，空输入时「确定」按钮未置灰。 | 1. 严格二分结构：上半纯白 `#FFFFFF` 区（左清晰 `32×32` 经典 Win7 运行图标 + 2 行说明文字 + `打开(O):` 经典 Win32 可编辑组合框与历史 `Win32MenuPopover` + 可选管理权限盾牌提示）+ `1px #DFDFDF` 分隔线 + 下半 `#F0F0F0` 按钮页脚（右对齐 `确定` / `取消` / `浏览(B)...`）；<br>2. 标题栏仅保留文字与单红色 `×` 关闭键（隐藏标题栏图标与最小/最大化键）；<br>3. 输入框为空时「确定」自动禁用，输入后即时启用，`Esc` 关闭、`Enter` 执行。 |
| **桌面小工具**<br>`src/apps/gadgets/` | `win7_ref_c_gadgets.png` | 1. 小工具库顶部为普通四按钮工具条，偏离 Win7 标志性 `◀ 第 1 页，共 1 页 ▶` 分页栏 + 右侧 `搜索小工具 🔍` + 淡冰蓝玻璃质感；<br>2. 底部永久占用大片详情与自启动复选框区域，而非 Win7 紧凑的 `⌄ 显示详细信息` 折叠开关条；<br>3. 右键菜单仍为原版 `Gtk.Popover`。 | 1. 小工具库 1:1 对齐 Win7：顶栏左侧 `◀ 第 1 页，共 1 页 ▶` + 右侧 Win7 搜索框（含即时过滤与清除）+ 中部大图标玻璃网格（悬停冰蓝框、双击启动、右键 `Win32MenuPopover` 含「添加 / 全部启动 / 侧边展示 / 全部关闭 / 登录自动恢复」）；<br>2. 底部收敛为 Win7 紧凑底栏：左 `⌄ 显示详细信息`（点击平滑展开/折叠当前小工具详细说明与「添加」按钮）+ 右快捷操作链接；<br>3. 精修 5 款浮动小工具（时钟 / CPU 仪表盘 / 日历 / 便笺 / 图片幻灯片）表面细节、右侧悬停透明工具条（关闭/选项/拖拽）与 `Win32MenuPopover` 右键菜单，支持 `--launch-gadget clock|cpu|calendar|notes|slideshow` CLI 实测。 |
| **关闭 Windows**<br>`src/apps/shutdown/` | `media_1797130427106_e79eddbc.jpg`<br>`media_1797130701577_547f20b3.jpg` | 整体已高度贴合，仅 2 处微调空间：<br>1. 中文 `zh-CN` 环境下顶部横幅未优先匹配本地化中文品牌图/中文标题（显示英文 `Windows 7 Ultimate` 而非 `Windows 7 旗舰版`）；<br>2. 5 语言长文案溢出复核与键盘焦点环/助记符 (`Alt+W` / `Alt+H`) 收口。 | **严守 `TestShutdownDialogVisualParityGuards` 全部常量与 CSS 守卫**（`628×310`、`BANNER_HEIGHT=90`、`#f0f0f0` 无缝横幅、`98×27px` 三键、尖角 `#3399ff` 下拉）；仅精修本地化横幅文字/BYOA 语言感知回退、5 语言长文案截断防护与键盘无障碍焦点环。 |

### 2.4 Track A4 — 任务管理器像素收口（严守 Win10 内部永久锁）& M14 回归护栏

| 目标 | 设计标尺 | AlmaLinux 当前基线差距（实拍定位） | M14.4 / M14.5 验收标尺 |
| :--- | :--- | :--- | :--- |
| **任务管理器**<br>`src/taskmgr/` | **永久锁**：Aero7 四边毛玻璃外框 + **1:1 Windows 10 六标签内部界面** | 1. **实测 Bug**：`aero7-taskmgr --tab performance` 未能切到「性能」标签，停留在「进程」页；<br>2. 顶栏菜单（`文件(F) / 选项(O) / 查看(V)`）与表格右键菜单仍使用普通 `Gtk.Popover`，未接入 M12 `Win32MenuPopover`；<br>3. 顶排 `9% CPU / 31% 内存` 汇总表头排序箭头 `⌄` 略紧贴顶边，6 标签底部与白底表格衔接线、列细分割线及性能页左侧 Cairo 缩略折线/右侧多引擎网格抗锯齿可进一步收口。 | 1. **严守永久产品锁**：完整保留 6 标签（`进程 / 性能 / 启动 / 用户 / 详细信息 / 服务`）、Win10 四级琥珀热力图与进程三层分组树；<br>2. 修复并完善 `--tab processes|performance|startup|users|details|services` 与 `--compact` CLI 参数分发；<br>3. 全部菜单栏与右键菜单升级至 `Win32MenuPopover`（含 `总在最前` / `更新速度` 勾选与单选圆点）；<br>4. 像素收口 6 标签衔接线、汇总表头排序箭头留白与垂直细分割线、4 级琥珀热力图层次、性能页 Cairo `0.5px` 像素对齐网格与多核/内存/磁盘/网络/GPU 折线抗锯齿、底部 `⌃ 简略信息(D)` / `结束任务(E)` 页脚及 `is-active` 失焦外框同步；保持 `sys_backend.py` 公开纯函数 100% 向后兼容。 |
| **M14 回归测试**<br>`tests/test_m14_accessories_parity.py` | 全量 stdlib `unittest` 门禁 | 尚无 M14 专项回归测试。 | 新增 `tests/test_m14_accessories_parity.py`：覆盖 8 款应用纯 Unix LF / 零第三方导入 / 5 语言 i18n 严格对齐 / 8 份外部 CSS + 内联 CSS 零 GTK4 非法属性 / `taskmgr` **Win10 六标签永久锁**与 `--tab` 解析 / `calc` 计算引擎纯逻辑 / `Win32MenuPopover` 与 `Aero7DialogWindow` 落地（跨轨项在合流前采用平滑断言，总控合流后统一收紧为无条件硬断言）。 |

---

## 三、四路零冲突并行轨道与独占文件边界（Zero-Conflict Split）

| 轨道 | 独占修改文件（写白名单） | 只读参考（严禁写入） | 交付目标 |
| :--- | :--- | :--- | :--- |
| **Track A1**（媒体与捕获类） | `src/apps/photoviewer/aero7_photoviewer.py`<br>`src/apps/photoviewer/photoviewer.css`<br>`src/apps/snipping/aero7_snipping.py`<br>`src/apps/snipping/snipping.css` | `src/apps/common/**`<br>`docs/M14_ACCESSORIES_PARITY_CONTRACT.md` | **M14.1**：照片查看器顶部命令栏/无卡片冰蓝画布/居中凸出蓝晶播放球胶囊 + 截图工具紧凑无孤字启动浮窗/Win32 菜单/批注编辑器 |
| **Track A2**（办公计算类） | `src/apps/calc/aero7_calc.py`<br>`src/apps/calc/calc.css`<br>`src/apps/notepad/aero7_notepad.py`<br>`src/apps/notepad/notepad.css` | `src/apps/common/**`<br>`docs/M14_ACCESSORIES_PARITY_CONTRACT.md` | **M14.2**：计算器三层 Win7 质感玻璃键 + 琥珀悬停光晕 + 三模式/侧板 CLI + 记事本移除重复 Dialog 基类 + Win32 菜单 + 极简 Win7 状态栏 + 5 弹窗 |
| **Track A3**（系统工具与小工具类） | `src/apps/run/aero7_run.py`<br>`src/apps/run/run.css`<br>`src/apps/gadgets/aero7_gadgets.py`<br>`src/apps/gadgets/gadget_widgets.py`<br>`src/apps/gadgets/gadgets_core.py`<br>`src/apps/gadgets/gadgets.css`<br>`src/apps/shutdown/aero7_shutdown.py`<br>`src/apps/shutdown/shutdown.css` | `src/apps/common/**`<br>`tests/test_shell_compat_and_symmetry.py`<br>`docs/M14_ACCESSORIES_PARITY_CONTRACT.md` | **M14.3**：运行白/灰二分经典弹窗 + 桌面小工具分页搜索玻璃库/折叠详情/5 款浮动小工具 + 关闭 Windows 本地化与键盘无障碍收口（严守既有单测） |
| **Track A4**（任务管理器收口 & M14 测试） | `src/taskmgr/aero7_taskmgr.py`<br>`src/taskmgr/charts.py`<br>`src/taskmgr/i18n.py`<br>`src/taskmgr/prefs.py`<br>`src/taskmgr/sys_backend.py`<br>`src/taskmgr/taskmgr.css`<br>`src/taskmgr/win10_table.py`<br>`tests/test_m14_accessories_parity.py` | `src/apps/common/**`<br>`tests/test_backends_unit.py`<br>`docs/M14_ACCESSORIES_PARITY_CONTRACT.md` | **M14.4 + M14.5**：严守 Aero7 外框 + Win10 六标签永久锁像素收口、`--tab` 修复、`Win32MenuPopover` 迁移、性能 Cairo 抗锯齿优化与 M14 回归护栏 |

> **零冲突证明**：四轨独占写文件集合完全两两不相交（Ø），各自拥有独立的 `.css` 与 5 语言词典。并行期间各轨**禁止**修改 `ROADMAP.md`、`dist/`、`src/apps/common/**`、`tokens/**`、`tests/test_shell_compat_and_symmetry.py` 及 `wgestures-linux/`；各轨交付前均须通过 `preflight.py --scope apps --strict-i18n`、既有受影响单测及 AlmaLinux 10.3 实机 `visual-loop` 抓图与 GTK4 CSS 0 错 0 警告自检。
