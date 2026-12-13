# M12 / v1.6 公共窗口底座与文件资源管理器 1:1 跨轨开发契约（Frozen Contract）

> **用途**：为 **M12（v1.6）三路零冲突并行轨道（Track E1 / Track E2 / Track E3）** 提供唯一真相源，冻结 Windows 7 旗舰版 SP1（`2560×1440 @ 125%` DPI）文件资源管理器与共享 Win32 窗口底座的逐像素标尺、视觉差距清单、跨轨 Python/CSS 契约接口、5 语言 i18n 键清单与文件独占边界。  
> **视觉真源**：本地 Windows 7 旗舰版 SP1 参考机实拍（`build/captures/win7_ref_c_explorer.png`、`2560×1440 @ 125%`）+ `ExplorerFrame.dll`（56 项原生图标/位图）+ `aero.msstyles`（601 项控件图像）+ AlmaLinux 10.3 基线实拍（`build/captures/alma_explorer_after.png`）。  
> **版权与安全红线**：本文档仅沉淀像素标尺、色彩值、资源 ID 编号与纯开源实现契约；**严禁**将任何 Windows 二进制/提取 PNG 写入 `src/` 或 `git add -f`。

---

## 一、双机 2K@125% 逐像素测绘与核心差距清单（M12.0 冻结）

基于 `win7_ref_c_explorer.png`（Win7 旗舰版 SP1 `2560×1440 @ 125%`）与 `alma_explorer_after.png`（v1.5.1 基线）实测对照：

| 区域 / 指标 | Win7 原版真源（2K@125%） | v1.5.1 现状 | M12 目标标尺与修复归属 |
| :--- | :---: | :---: | :--- |
| **左右底毛玻璃边框**（含外/内 1px 框） | **`9 px`**（`1px` 外框 + `1px` 白倒角 + `5px` 玻璃 + `1px` 内白晕 + `1px` 客户区框线） | `9 px`（v1.5.1 已收紧，客户区外缘 1px 白晕略弱） | **Track E1**：保持 `padding: 0 7px 7px 7px`（`9px` 总宽），补强客户区外缘 `1px rgba(255,255,255,0.52)` 蚀刻白晕与 `:backdrop` 失焦褪红 |
| **顶部玻璃导航带**（外顶缘 → 命令栏顶） | **`77 px`**（地址栏白底 `24 px`，上方 `43 px`，下方 `10 px`） | `79 px` | **Track E1/E2**：锁定 `.aero7-titlebar { min-height: 75px }` + `.aero7-nav-row { padding: 34px 1px 7px 1px }`，总高 **`77–79 px`** |
| **右上角三联按钮**（Min / Max / Close） | Close `56×23 px` 贴顶（`top: 1px, right: 10px`），失焦全褪红 | `34/34/56 × 25 px` | **Track E1**：统一 `aero7_chrome.css` / `gtk.css.tmpl` 顶部贴边零缝、`Close=56×24px`、`:backdrop` 100% 褪红 |
| **后退/前进融合导航球 (`Win7NavBar`)** | `ExplorerFrame.dll #589`（`348×36`，4×`87×36`）+ `#585..#588`（`68×34`）+ 下拉小三角 | 已有 1x/125x 双轨精灵，缺 `:backdrop` 柔和降饱和态 | **Track E1**：为 `Win7NavBar` 增补 `set_backdrop(bool)` 失焦降饱和渲染，并统一地址栏/搜索框共享样式原语 |
| **冰蓝命令栏 (`Command Bar`)** | **`39 px`**，`#FDFEFF → #DCE6F4 → #CDDAEA` + 1px 底分隔线；按位置动态切换真实 Win7 按钮 | `38 px`，仅静态/简版按钮（「计算机」缺系统属性/卸载程序/映射网络驱动器） | **Track E2**：按「计算机 / 普通文件夹 / 库 / 图片 / 音乐 / 回收站」动态切换 1:1 Win7 上下文命令，并补齐右侧 8 档视图滑块 + 预览键 + `?` |
| **经典菜单栏（`组织 → 布局 → 菜单栏`）** | `22 px` 银灰经典栏（文件/编辑/查看/工具/帮助），默认隐藏，`Alt` 临时呼出 | **缺失** | **Track E2**：新增经典 22px 菜单栏 + `组织 → 布局 → 菜单栏` 与 `Alt` 键切换 |
| **左侧导航窗格（`Navigation Pane`）** | 客户区内宽 **`198 px`**，纯白 `#FFFFFF`，右 1px `#D6E5F5` 分隔线；悬停浮现空心/实心三角（`▷/◢`） | `200 px`，缺悬停淡入淡出三角、行距略松 | **Track E2**：紧致 `22–24 px` 行高、纯白无灰底、悬停浮现经典 `▷/◢` 折角三角、冰蓝细框胶囊选中态 |
| **视图模式体系** | **8 档**（超大/大/中/小图标 + 列表 + 详细信息 + 平铺 + 内容）+ 垂直带刻度滑块 | **仅 6 档**（缺「列表」与「内容」） | **Track E2**：补齐全部 **8 档视图** 及对应垂直 8 档刻度滑块、详细信息列头右键选列与排序列微灰底 `#F7F7F7` |
| **底部详细信息窗格 & 状态栏** | 仅 **`66 px` 详细信息窗格**直接贴底（顶部 3px 阶梯折光 `#CCD9EA→#D9E3F0→#E8EEF7`），状态栏默认**关闭** | 详细信息窗格（`65 px`）+ 冗余灰状态栏（`25 px`）同时显示（共 `91 px`） | **Track E2**：默认隐藏状态栏（`show_status_bar = False`，仅菜单栏可开启），详细信息窗格精确 **`66 px`** 贴底并支持拖拽调高 |
| **右键上下文菜单** | Win32 `#F0F0F0` + `#979797` 0px 外框 + **左 `28 px` 图标凹槽 + `#E2E3E3`/`#FFFFFF` 双蚀刻竖线** + 悬停冰蓝胶囊 | 缺 28px 图标槽双竖线与公共复原基类 | **Track E1** 提供 `Win32MenuPopover` 基类；**Track E2** 全面迁移右键/组织/面包屑子目录菜单并补齐级联「查看/排序/分组/新建」 |
| **文件属性弹窗（`properties_dialog.py`）** | Win32 `#F0F0F0` 灰底 **3 标签**（`常规 / 权限 / 详细信息`），无最小/最大化键，底右对齐 `确定 / 取消 / 应用(A)` | 仅 2 标签（缺「详细信息」标签与图片宽高解析） | **Track E1** 提供 `Aero7PropertySheetDialog`；**Track E3** 升级 3 标签并解析完整 POSIX/MIME/图片分辨率元数据 |
| **文件夹选项（`folder_options_dialog.py`）** | Win7 经典 **双标签**（`常规 / 查看`）带高级设置勾选树、隐藏扩展名、显示隐藏文件、始终显示菜单、还原默认值 | 仅单页 4 个勾选项的简陋窗口 | **Track E3** 独立新建 `src/explorer/folder_options_dialog.py` 1:1 复刻双标签「文件夹选项」，由 Track E2 调用联动 |
| **复制/移动进度窗 & 冲突框** | 40px 绿色渐隐头带 + 立体绿/黄/红进度条 + `▾ 详细信息` 折叠速率/剩余时间 + 三选一大卡片冲突框 | 功能已备，顶部绿带/详细信息折叠排版与冲突卡片视觉需向 Win7 精修 | **Track E3** 在 `progress_dialog.py` 精修毛玻璃进度窗与三选一冲突卡片 1:1 视觉与纯逻辑回归覆盖 |

---

## 二、Win7 `ExplorerFrame.dll` & `aero.msstyles` 关键像素标尺

### 2.1 窗口与导航栏标尺（2K@125% 默认，1080p@100% 同步兼容）
- **四边毛玻璃外框**：`border: 1px solid rgba(16, 44, 76, 0.86); padding: 0 7px 7px 7px;` + 客户区 `.aero7-client-frame { border: 1px solid rgba(34, 70, 108, 0.80); box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.54); }` → 总宽 **`9 px`**。
- **Mutter 窗口玻璃同步**（`src/extension/modules/windowGlass.js` 已于 `v1.5.1` 同步）：`BEZEL_THICKNESS = 8`、`EXTENDED_HEADER_BAND_HEIGHT = 80`、`HEADER_BAND_HEIGHT = 54`。
- **ExplorerFrame.dll 原生导航精灵**（已由 `win_asset_converter.py` 导出至 `local-assets/ui/nav-bar/`，纯开源回退由 `Win7NavBar` Cairo 绘制）：
  - `125%`: `nav-frame-125x.png` (`348×36`, `#589`)、`nav-orbs-{normal,hover,disabled,pressed}-125x.png` (`68×34`, `#585..#588`)；
  - `100%`: `nav-frame-1x.png` (`280×29`, `#280`)、`nav-orbs-{normal,hover,disabled,pressed}-1x.png` (`54×27`, `#577..#581`)。

### 2.2 色彩真相源（统一沉淀至 `tokens/aero7-tokens.json`）
- **Win32 菜单**：底色 `#F0F0F0`、外框 `1px solid #979797`（`border-radius: 0`）、左 `28px` 图标槽右缘双蚀刻竖线 `#E2E3E3` (1px) + `#FFFFFF` (1px)、悬停项 `#DCECFD → #C2DCFD` + `1px solid #7DA2CE` + 内白描边 `rgba(255,255,255,0.86)`。
- **Win32 属性窗（Property Sheet）**：窗内底色 `#F0F0F0`、标签卡激活态纯白 `#FFFFFF` 无底边线贴合内容页、未激活标签 `#EAEAEA → #DFDFDF`、GroupBox 标题 `#003399` + 边框 `#D5DFE5`。
- **Explorer 冰蓝命令栏**：`linear-gradient(to bottom, #FDFEFF 0%, #EEF4FB 46%, #DCE6F4 47%, #CDDAEA 100%)`，底边 `1px solid #B6C7DC`。
- **Explorer 列表选中/悬停胶囊**：
  - 悬停：`linear-gradient(to bottom, #FAFDFE, #EBF3FD)` + `1px solid #B8D6FB`
  - 选中（焦点）：`linear-gradient(to bottom, #DCEBFC, #C1DBFC)` + `1px solid #7DA2CE`
  - 选中（失焦）：`linear-gradient(to bottom, #F8F8F8, #E5E5E5)` + `1px solid #D9D9D9`
- **Explorer 计算机分组头与容量条**：分组标题 `#1E3287`，右侧 `1px` 渐隐蓝线 `linear-gradient(to right, #C6D4E5, rgba(198,212,229,0))`；磁盘条 `150×15px`（高光绿 `#26A0DA` / Win7 蓝绿 `#1695C6 → #2FB9E4` 正常、猩红 `#DA2626` ≥90% 满，背景 `#E6E6E6` 凹槽 + `#BCBCBC` 1px 框）。
- **Explorer 底部详细信息窗格**：`min-height: 66px`，顶部 3px 阶梯蓝光边 `#CCD9EA` / `#D9E3F0` / `#E8EEF7`，底色 `linear-gradient(to bottom, #F1F5FB 0%, #E4ECF7 100%)`。

---

## 三、跨轨 Python API 与共享原语契约（零冲突联调保证）

### 3.1 Track E1 在 `src/apps/common/aero7_window.py` 导出的新公共组件
所有新增类均保持**纯 GTK4 零第三方依赖**，且不破坏现有 `Aero7AppWindow` / `Aero7DialogWindow` / `ensure_aero7_css` 签名：

1. **`Win32MenuPopover(anchor: Gtk.Widget, *, extra_class: str = "", min_width: int = 180)`**：
   - 继承 `Gtk.Popover`，自动挂载 CSS 类 `aero7-popover aero7-win32-menu`（带 28px 左图标槽 + 双蚀刻竖线，零箭头、0px 外圆角）。
   - 核心方法：
     - `add_item(label: str, callback: Callable[[], None] | None = None, *, icon_name: str | None = None, shortcut: str = "", sensitive: bool = True, checked: bool = False, radio: bool = False, bold: bool = False, on_hover: Callable[[], None] | None = None) -> Gtk.Button`
     - `add_submenu(label: str, builder: Callable[[Win32MenuPopover], None], *, icon_name: str | None = None, sensitive: bool = True) -> Gtk.Button`（支持悬停自动展开、移到其他行自动收起、关闭父菜单时安全回收子 Popover）
     - `add_separator() -> None`（从 28px 槽线右侧起绘水平分隔线，1:1 Win7 视觉）
     - `popup_at(x: float | None = None, y: float | None = None) -> None`
2. **`Aero7PropertySheetDialog(Aero7DialogWindow)`**：
   - 专为 Win32 多标签属性窗（资源管理器属性 / 文件夹选项 / M13 声音·鼠标·区域）打造的基类：
     - 默认 `white_client=False`（`#F0F0F0` 灰底）、`resizable=False`、仅显示关闭按钮 `×`；
     - 内置 `self.notebook: Gtk.Notebook`（CSS 类 `aero7-tabs aero7-propsheet-tabs`）与底部右对齐三按钮 **`确定 / 取消 / 应用(A)`**（`self.btn_ok`、`self.btn_cancel`、`self.btn_apply`，`set_dirty(bool)` 自动控制「应用」按钮可用态）；
     - 方法：`add_tab(title: str, content: Gtk.Widget) -> int`、`make_groupbox(title: str) -> tuple[Gtk.Box, Gtk.Box]`（返回外框与内部内容区，标题蓝字 `#003399`）、`set_dirty(dirty: bool) -> None`、虚方法 `on_apply_changes() -> bool`。
3. **`Win7NavBar.set_backdrop(is_backdrop: bool) -> None`**（`src/apps/common/aero7_nav_bar.py`）：
   - 在窗口失焦（`notify::is-active`）时柔和降低后退/前进水晶球饱和度与高光对比度，对齐 Win7 失焦光学。

> **独立开发兜底约定**：Track E2 / E3 在各自并行分支中，通过 `try: from aero7_window import Win32MenuPopover, Aero7PropertySheetDialog` 导入；若并发期间尚未合入 E1，提供优雅降级至 `Gtk.Popover` / `Aero7DialogWindow`，合入主线后自动无缝启用完整 Win32 公共基类。

### 3.2 Track E2 ↔ Track E3 跨文件调用契约（`folder_options_dialog.py` & `properties_dialog.py`）
1. **`src/explorer/folder_options_dialog.py`**（由 **Track E3** 新建并独占）：
   - 导出纯 Python 数据类 `FolderOptionsState`：
     ```python
     @dataclass
     class FolderOptionsState:
         show_hidden: bool = False
         hide_extensions: bool = False
         show_menu_bar: bool = False
         show_status_bar: bool = False
         show_nav_pane: bool = True
         show_details_pane: bool = True
         show_preview_pane: bool = False
         single_click_open: bool = False
         show_file_icon_on_thumb: bool = True
     ```
   - 导出纯函数 `default_folder_options() -> FolderOptionsState`（供「还原默认值」按钮与单元测试调用）；
   - 导出弹窗类 `Aero7FolderOptionsDialog(parent, state: FolderOptionsState, i18n, on_apply: Callable[[FolderOptionsState], None])`（双标签「常规 / 查看」Win32 Property Sheet）。
2. **`src/explorer/properties_dialog.py`**（由 **Track E3** 独占）：
   - 保持 `Aero7PropertiesDialog(parent, entry, i18n, on_changed=None)` 签名 100% 向后兼容；
   - 新增纯 Python 辅助函数 `read_detail_rows(path: str | None, meta: PosixFileMeta | None, i18n: Any) -> list[tuple[str, str]]`（含纯 stdlib PNG/JPEG/GIF/BMP 宽高头解析，零 Pillow 依赖）支撑第 3 标签「详细信息」。
3. **Track E2 在 `src/explorer/i18n.py` 必须同步落盘的 5 语言共享键（`en / zh-CN / zh-TW / ja / ko`）**：
   - 视图模式：`view.list`（列表）、`view.content`（内容）；
   - 经典菜单栏：`menu.file`、`menu.edit`、`menu.view`、`menu.tools`、`menu.help`、`cmd.show_menu_bar`（菜单栏）、`cmd.show_status_bar`（状态栏）；
   - 上下文命令栏：`cmd.system_props`（系统属性）、`cmd.uninstall_prog`（卸载或更改程序）、`cmd.map_drive`（映射网络驱动器）、`cmd.include_lib`（包含到库中）、`cmd.share_with`（共享）、`cmd.slideshow`（幻灯片放映）、`cmd.play_all`（全部播放）；
   - 属性第 3 标签：`props.tab_details`（详细信息）、`props.col_property`（属性）、`props.col_value`（值）、`props.dimensions`（分辨率）、`props.mime_type`（MIME 类型）；
   - 文件夹选项：`fopt.tab_general`（常规）、`fopt.tab_view`（查看）、`fopt.browse_group`（浏览文件夹）、`fopt.click_group`（打开项目的方式）、`fopt.single_click`（通过单击打开项目）、`fopt.double_click`（通过双击打开项目）、`fopt.nav_group`（导航窗格）、`fopt.adv_group`（高级设置）、`fopt.hide_ext`（隐藏已知文件类型的扩展名）、`fopt.always_menu`（始终显示菜单）、`fopt.show_status`（显示状态栏）、`fopt.thumb_icon`（在缩略图上显示文件图标）、`fopt.restore_defaults`（还原默认值）。

---

## 四、M12 三路零冲突文件独占边界

| 并行轨道 | 独占修改文件 | 严禁修改文件 |
| :--- | :--- | :--- |
| **Track E1（公共底座与导航条）** | `src/apps/common/aero7_window.py`<br>`src/apps/common/aero7_nav_bar.py`<br>`src/apps/common/aero7_chrome.css`<br>`tokens/aero7-tokens.json`<br>`src/themes/gtk-4.0/gtk.css.tmpl` | `src/explorer/**`、`ROADMAP.md`、`tests/test_m12_*.py`、`src/logon/**` |
| **Track E2（Explorer 主界面与 5 语言词表）** | `src/explorer/aero7_explorer.py`<br>`src/explorer/explorer.css`<br>`src/explorer/fs_backend.py`<br>`src/explorer/thumbnailer.py`<br>`src/explorer/i18n.py` | `src/apps/common/**`、`tokens/**`、`src/explorer/properties_dialog.py`、`src/explorer/progress_dialog.py`、`src/explorer/folder_options_dialog.py`、`ROADMAP.md` |
| **Track E3（Explorer 二级弹窗与 M12 测试护栏）** | `src/explorer/properties_dialog.py`<br>`src/explorer/progress_dialog.py`<br>`src/explorer/archive_helper.py`<br>`src/explorer/folder_options_dialog.py` *(新增)*<br>`tests/test_m12_explorer_parity.py` *(新增)* | `src/apps/common/**`、`tokens/**`、`src/explorer/aero7_explorer.py`、`src/explorer/explorer.css`、`src/explorer/i18n.py`、`ROADMAP.md` |

> **并行交付红线**：三路会话**严禁并发修改 `ROADMAP.md` 或全量覆盖 `dist/`**；每路交付前必须通过 `preflight.py --scope apps`（或 `--scope themes`）与对应单测，并在 AlmaLinux 10.3 上用 `remote_ops.ps1 -Action sync -Target ...` + `-Action visual-loop` 抓拍 `2560×1440` 实机对照图。
