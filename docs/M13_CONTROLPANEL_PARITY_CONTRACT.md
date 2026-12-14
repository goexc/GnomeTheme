# M13 控制面板（Control Panel）1:1 Windows 7 旗舰版像素与交互差距契约（Frozen Contract — v1.7 / M13.0）

> **冻结日期**：2026-12-14  
> **基线版本**：`Aero7 Glass Suite v1.6.0`（`c7d50b8`）  
> **视觉真源**：Windows 7 旗舰版 SP1（`2560×1440 @ 125%` 实机无损截图集 `build/captures/win7_ref_b*.png` + `aero.msstyles` / `ExplorerFrame.dll` 切片）  
> **对比基线**：AlmaLinux 10.3（GNOME 49 Wayland / GTK 4.16，`2560×1440`，`build/captures/m13_ref/alma_cp_*.png` 12 屏实拍）  
> **并行策略**：三路零冲突并行轨道（**Track C1 / Track C2 / Track C3**），任何两轨之间**写文件交集为空（Ø）**。

---

## 一、永久红线与跨轨设计锁（Non-Negotiable Locks）

1. **视觉保真与范围锁**：
   - 严格复刻 **Windows 7 旗舰版 SP1 控制面板**（2K@125% 标尺）；
   - 「个性化」明确**不包含屏幕保护程序**（底部仅 3 项：`桌面背景 / 窗口颜色 / 声音`，禁止添加屏幕保护入口或弹窗）；
   - 严禁出现任何现代 Libadwaita 卡片风、大圆角胶囊、暗色默认背景、GTK4 无效 CSS 属性（`text-decoration`、`cursor`、逗号分隔多值 `box-shadow` 需经 GTK4 实测零警告验证）。
2. **复用 M12 公共原语（禁止各轨另起炉灶）**：
   - **Win32 菜单**：统一复用 `common.aero7_window.Win32MenuPopover`（左 `28px` 图标凹槽 + `#E2E3E3`/`#FFFFFF` 蚀刻竖线 + 悬停冰蓝胶囊 + 单选勾选点/级联子菜单）。
   - **Win32 多标签属性弹窗**：统一复用或严格对齐 `common.aero7_window.Aero7PropertySheetDialog`（仅右上 `×` 关闭键、`#F0F0F0` 经典灰底、顶排贴合 `#FFFFFF` 白面标签、`#003399` 蓝字 GroupBox、底部右对齐 `确定 / 取消 / 应用(A)` 及脏状态追踪）。
   - **融合玻璃导航条失焦态**：统一同步窗口 `notify::is-active` → `Win7NavBar.set_backdrop(not active)`（与 M12 Explorer 完全一致）。
3. **跨轨稳定接口契约（不得破坏现有导入签名）**：
   - `aero7_control_panel.py` 从 `pages_personalize.py` 导入的公开符号保持兼容：
     - `PERS_STRINGS`, `_schema_has_key`, `cleanup_personalize_timers`, `rebuild_change_picture_page`, `rebuild_desktop_background_page`, `rebuild_fonts_page`, `rebuild_personalization_page`, `rebuild_users_page`, `rebuild_window_color_page`, `sync_personalization_from_gsettings`
   - `aero7_control_panel.py` 从 `pages_hardware.py` 导入的公开符号保持兼容：
     - `HW_STRINGS`, `cleanup_hardware_timers`, `rebuild_default_programs_page`, `rebuild_display_page`, `rebuild_mouse_page`, `rebuild_sound_page`
     - `pages_personalize.py` 通过 `pages_hardware` 动态调用的跨轨入口保持兼容：`open_sound_properties_dialog(...)`、`open_mouse_properties_dialog(...)`、`get_active_sound_scheme_id()`、`get_active_sound_scheme_summary(...)`、`apply_sound_scheme(...)`。
   - `Aero7ControlPanelWindow` 提供给子页的公开方法/属性保持兼容：
     - `self.navigate(page_id)`、`self._make_subpage_shell(...)`、`self._make_sidebar(...)`、`self._make_section_header(...)`、`self._make_win7_link(...)`、`self._make_kv_row(...)`、`self._show_notice(...)`、`self._settings`、`self._i18n`、`self.t(key)`。
4. **工程规范**：
   - 所有新增/修改的 `.py` / `.css` 文件必须为 **纯 Unix LF (`\n`)**；
   - 三份独立 5 语言词典（`CP_STRINGS`、`PERS_STRINGS`、`HW_STRINGS`）必须保持 `en / zh-CN / zh-TW / ja / ko` 键集合 **100% 严格一致**（过 `preflight.py --scope all --strict-i18n`）；
   - 并行开发期间**严禁修改 `ROADMAP.md`、`src/apps/common/**`、`tokens/**`、`dist/`、`wgestures-linux/`**。

---

## 二、双机 2K@125% 逐页实测差距清单（Evidence Matrix）

### 2.1 Track C1 — 控制面板外壳、主页三视图、搜索页与系统/程序/网络/电源/区域

| 页面 / 区域 | Win7 真源参考图 | AlmaLinux 当前差距（实拍定位） | M13.1 / M13.3 验收标尺 |
| :--- | :--- | :--- | :--- |
| **外壳顶栏 & 菜单** | `win7_ref_b4_home.png` | 1. 缺 `Win7NavBar.set_backdrop()` 失焦态联动；<br>2. 历史下拉 / 面包屑 `▸` / `查看方式` / 程序 `组织 ▾` 仍用普通 `_make_popover()` 而非 `Win32MenuPopover`；<br>3. 地址栏右侧缺下拉历史 `▾` 按钮；<br>4. 默认窗体偏矮（`alma_cp_network.png` 底部第 3 项被裁切）；<br>5. CLI 缺常用别名（`personalize`/`wallpaper`/`wincolor`/`defaults` 会回落主页）。 | 1. `notify::is-active` 同步 `set_backdrop()`；<br>2. 全量弹出菜单切换 `Win32MenuPopover`（带 28px 图标槽竖线与选中圆点）；<br>3. 地址栏补齐 `▾` 下拉分段按钮 + 刷新按钮 + 面包屑段悬停凹陷；<br>4. 默认窗体调至 `1120×720`（最小 `860×580`），零底边裁切；<br>5. 全子页右上角补齐 Win7 标志性 `18px` 蓝色圆形 `?` 帮助按钮；<br>6. 补齐 `PAGE_ALIASES` 映射。 |
| **主页（类别 / 大图标 / 小图标 / 搜索）** | `win7_ref_b4_home.png` | 类别双列整体偏左贴边（左右留白不均）、大/小图标与搜索分组排版密度不够紧致。 | 类别视图居中平衡双列（左右留白约 `48–56px`），`#003399` 标题 `14pt` 与右上 `查看方式: 类别 ▾` 对齐；`48px` 分类图标 + `#006E12` 绿标题（`11.5pt`）+ 紧致 `#0066CC` 蓝子链；大图标 `32px` / 小图标 `16px` 纯白紧凑多列流式网格；搜索结果按类别蓝绿分组 + 关键词加粗高亮。 |
| **系统 (`sysdm.cpl`)** | `win7_ref_b4_system.png` | 1. 左侧栏「控制面板主页」下方多了生硬横线、极光底纹偏淡；<br>2. 节标题（`Windows 版本`、`系统`等）下方横线未与文字同行右延；<br>3. 右侧 Win7 徽标球与正版徽章比例偏小。 | 1. 左侧 `#F1F5FB` 极光渐变竖带（底部经典斜弧极光波纹）+ 无多余分割线 + UAC 盾牌小图标；<br>2. 节标题改为 Win7 同行基线右延 `#D6DFEE` 1px 细线（`#003399` `9.5pt`）；<br>3. 右侧 `96px` 立体徽标球与 `96×34px` 正版徽章精准对齐。 |
| **程序和功能 (`appwiz.cpl`)** | `win7_ref_b4_programs.png` | 1. 顶部命令条仍常驻「卸载/更改/修复」且右侧堆了程序计数、缺视图切换与蓝圆 `?`；<br>2. 底部详情栏高度与排版未对齐 M12 Explorer `66px` 冰蓝详情窗格。 | 1. 全宽 `36px` Win7 冰蓝玻璃命令条：`组织 ▾`（`Win32MenuPopover`）常驻，`卸载/更改/修复` 选中后动态出现，右侧对齐视图切换按钮 + 蓝圆 `?`；<br>2. 底部 `66px` 贴底浅冰蓝详情窗格（左 `32px` 图标 + 未选中时显示「当前安装的程序 / 总大小 / N 个安装的程序」，选中时显示发布者/版本/大小/安装时间/说明）。 |
| **网络和共享中心** | `win7_ref_b4_network.png` | 活动网络行纵向过高，导致底部「更改网络设置」第 3/4 项在默认窗口高度下被裁切。 | 顶部 3 节点拓扑紧凑（`~82px` 高）+ 右上 `查看完整映射`；`查看活动网络` 同行细线 + 右侧 `连接或断开连接`；活动网络改为紧凑 2 列对齐（左网络名/类型，右 `访问类型 / 连接`）；底部 3–4 项操作链完整可见无裁切。 |
| **电源选项 (`powercfg.cpl`)** | `win7_ref_b4_power.png` | 主页直接平铺了额外显示器/亮度大段控件，与 Win7 极简电源计划布局偏离。 | `首选计划` 同行细线 + 单选计划行（加粗标题与右侧 `更改计划设置` 严格同行、下方缩进说明）；`显示附加计划` 全宽细线 + 右侧圆形 `⌄` 展开按钮；显示器休眠与亮度调节收纳进可展开的「更改计划设置」/「显示与屏幕设置」子区，保持主页经典清爽轮廓。 |
| **区域和语言 (`intl.cpl`)** | `win7_ref_b4_region.png` | 当前将 4 标签控件生硬嵌在巨大空白子页中，缺少独立 Win32 属性窗形态。 | 新增基于 M12 `Aero7PropertySheetDialog` 的 4 标签模态弹窗 `open_region_properties_dialog()`（`格式 / 位置 / 键盘和语言 / 管理`，仅 `×` 键、`#F0F0F0` 底、白面标签、底部 `确定 / 取消 / 应用(A)` + `其他设置(D)...`），并保持嵌入式 `region` 子页可一键呼出该经典属性窗与实时 5 语言同步。 |

### 2.2 Track C2 — 「外观和个性化」完整子链路、用户帐户、字体与「桌面图标设置」弹窗

| 页面 / 弹窗 | Win7 真源参考图 | AlmaLinux 当前差距（实拍定位） | M13.2 / M13.4 验收标尺 |
| :--- | :--- | :--- | :--- |
| **个性化主页** | `win7_ref_b2_personalize.png` | 1. 主题预览卡片左下毛玻璃迷你窗块略小、扇形三层叠图立体感可再增强；<br>2. 底部「声音」图标当前为单色灰喇叭，非 Win7 彩色音符喇叭；<br>3. 「窗口颜色」色块高光略平。 | 1. 7 大 Aero 主题单行排布 + 「我的主题」保存/删除；增强 Cairo 主题卡毛玻璃折角窗块（`~52×44px` 含主题窗色折射 + 3 层叠图白边阴影）；<br>2. 底部 3 项（**严格不含屏幕保护程序**）：`桌面背景`（实时缩略图细框）、`窗口颜色`（实时玻璃色 38×38px 立体折射色块）、`声音`（全彩经典 Win7 音符喇叭图标 + 实时方案名）；<br>3. 左侧精确 3 项任务链 + 底部 `另请参阅` 3 项。 |
| **桌面背景** | `win7_ref_b2_wallpaper.png` | 1. **明显偏差**：所有缩略图左上角常驻刺眼白框复选框，且分组头带 `[ ]` 复选框而非 Win7 `◢` 折叠三角；<br>2. 底部「图片位置」仅纯文本下拉，缺少 Win7 标志性带当前壁纸预览缩略图的 `44px` 高下拉按钮。 | 1. 分组头改为 Win7 实心/空心三角（`◢` / `▷`）+ `#003399` 蓝字 + 同行右延细线；<br>2. 未选中缩略图**隐藏复选框**，仅选中态与悬停态左上角浮现 Win7 冰蓝复选徽标（`☑`）+ 柔蓝外光晕框；<br>3. 底部「图片位置」改为含 `44×32px` 实时壁纸排版小预览（填充/适应/拉伸/平铺/居中）的 Win7 高组合按钮；底部 `#F0F0F0` 48px 页脚条右置 `保存修改 / 取消`。 |
| **窗口颜色和外观** | `win7_ref_b2_wincolor.png` | 1. 16 块玻璃色块偏小且自定义/默认色时未标出选中态外框；<br>2. 缺 `ⓘ 在此计算机上启用透明效果可能会影响性能` 提示行；<br>3. 颜色浓度滑块出现现代蓝色填充条；<br>4. 「显示颜色混合器」折叠按钮为小圆点而非 Win7 圆形 `⌄/⌃` 按钮。 | 1. 16 块 `52×52px` 立体折射玻璃色块（2×8）+ 选中态 `#3399FF` 冰蓝外框光晕；<br>2. 补齐透明效果复选框下方 `ⓘ` 性能提示行；<br>3. 颜色浓度滑块采用 Win7 无蓝填细灰槽 + 倒五边形盾牌滑块；<br>4. `18px` 立体圆圈 `⌄/⌃` 折叠按钮平滑展开 3 条 HSV 色谱栏，支持取消无损回滚。 |
| **用户帐户 & 更改账户图片** | `win7_ref_b4_users.png` & `media_1797140678974_d7db20ae.jpg` | 1. **明显偏差**：用户帐户主页直接平铺了庞大的 45 头像内联网格（喧宾夺主），未按 Win7 简洁双栏呈现；<br>2. 「更改图片」独立向导页头像网格选中框与底部页脚可再精细校准。 | 1. 用户帐户主页 1:1 还原 Win7 经典双栏：左列蓝字任务链（`更改账户图片`、`更改密码`、`管理凭据`、`打开主文件夹`等），右侧轻量浅蓝玻璃用户卡（`~210×86px`，水晶边框 `56×56px` 头像 + 粗体用户名 + `管理员 / 密码保护`），点击头像或「更改账户图片」进入独立向导；<br>2. 精修「更改图片」向导：顶部水晶框用户预览 + 9 列紧致 48px 网格 + `#3399FF` 选中外框 + `浏览更多图片...` + 底部 `#F0F0F0` 按钮条。 |
| **桌面图标设置 (`desk.cpl`)** | `win7_ref_b2_deskicons.png` | 此前自建 `Aero7DialogWindow`，未统一复用 M12 `Aero7PropertySheetDialog` 公共底座。 | 迁移至 `Aero7PropertySheetDialog`（仅 `×` 关闭键、单标签 `桌面图标` 白面页、`桌面图标` GroupBox 2 列 5 勾选 + 白底凹陷 5 图标预览框 + `更改图标(H)...` / `还原默认值(S)`、`允许主题更改桌面图标(L)`、底部 `确定 / 取消 / 应用(A)` 脏状态联动）。 |
| **字体管理 (`fonts`)** | Win7 字体库 | 预览画布与列表顶栏可向 Win7 文件夹式浏览体验收紧。 | 精修纯白多字号标本画布、顶栏紧凑 Win7 控件节奏，并保持异步 `fc-list` 零卡顿。 |

### 2.3 Track C3 — 硬件/声音/显示/鼠标/默认程序、Win32 `.cpl` 弹窗与 M13 回归门禁

| 页面 / 弹窗 | Win7 真源参考图 | AlmaLinux 当前差距（实拍定位） | M13.3 / M13.4 / M13.5 验收标尺 |
| :--- | :--- | :--- | :--- |
| **声音 (`mmsys.cpl` 4 标签弹窗 + 子页)** | `win7_ref_b3_sound_schemes.png` & `win7_ref_b3_sound_playback.png` | 1. 子页使用了单色黑喇叭图标（`audio-volume-high-symbolic`）；<br>2. 4 标签弹窗可统一对齐 M12 `Aero7PropertySheetDialog` 视觉基线与脏状态 `应用(A)` 逻辑。 | 1. 升级 `open_sound_properties_dialog` 继承/严格对齐 `Aero7PropertySheetDialog`（`418×472px`，4 白面标签 `播放 / 录制 / 声音 / 通信`，`确定 / 取消 / 应用(A)`）；<br>2. `声音` 页严格对齐 Win7：`声音方案(H)` + `另存为(V)...` + `删除(D)` 同行、白底凹陷 `程序事件(E)` 树（`Windows` 根节点 + 缩进喇叭图标）、`播放 Windows 启动声音(P)`、底部 `声音(S)` + 绿三角 `▶ 测试(T)` + `浏览(B)...`；<br>3. 嵌入式 `sound` 页换用全彩 Win7 音频图标，直通对应标签页。 |
| **鼠标属性 (`main.cpl` 4 标签弹窗 + 子页)** | `win7_ref_b1_mouse2.png` & `media_1797140655083_0cefcbd0.jpg` | 1. 子页底部 `24px / 32px / 48px` 单选按钮间距略挤；<br>2. 4 标签弹窗需统一继承/对齐 M12 `Aero7PropertySheetDialog`。 | 1. 升级 `open_mouse_properties_dialog` 继承/严格对齐 `Aero7PropertySheetDialog`（`418×485px`，4 白面标签 `鼠标键 / 指针 / 指针选项 / 滑轮`，默认进入「指针」页，`确定 / 取消 / 应用(A)` 无损回滚）；<br>2. 「指针」页精确对齐 Win7：`方案(S)` GroupBox 左侧下拉+按钮、右侧 `64×64px` 白底凹陷实时 XCursor 预览框；`自定义(C)` 白底 2 列列表（左角色名、右真实光标图、`#3399FF` 选中蓝）；底部 2 复选框 + `使用默认值(F)` / `浏览(B)...`；<br>3. 修正嵌入式 `mouse` 页单选框间距。 |
| **显示 (`display`)** | `win7_ref_b3_display.png` | 1. **实测 Bug**：显示会话误报为 `TTY`（Wayland 下未优先检测 `WAYLAND_DISPLAY`）；<br>2. 顶部缩放预览画布过暗过大，偏离 Win7 轻盈迷你桌面框。 | 1. 修复会话检测逻辑：`WAYLAND_DISPLAY` 存在时正确显示 `Wayland`；<br>2. 顶部 1:1 还原 `win7_ref_b3_display.png`：左 3 档单选（`较小 - 100%` / `中等 - 125%` / `较大 - 150%`）、右 `预览` 同行细线 + 经典浅蓝 Aero 迷你桌面预览窗（随档位实时缩放比例）+ 底部分隔线与右对齐 `应用(A)`；下方紧凑排布显示器拓扑与夜间模式。 |
| **默认程序 (`default_programs`)** | `win7_ref_b3_defaults.png` | 第 4 项入口显示单色灰 `⚠️` 缺省图标，列表紧凑度可再优化。 | 全部 4 项入口配齐 Win7 全彩图标（`32px` + `#0066CC` 蓝标题 + 紧致单行副标题），底部 `按类别设置默认应用程序` 表头与下拉控件紧致对齐 Win32 标尺。 |
| **M13 自动化回归护栏** | — | 尚无 M13 专项测试。 | 新增 `tests/test_m13_controlpanel_parity.py`（纯 stdlib `unittest`）：覆盖三轨公共接口契约、Unix LF、CSS 零非法属性、5 语言 i18n 严格对齐、M12 `Win32MenuPopover` / `Aero7PropertySheetDialog` / `set_backdrop()` 落地、个性化无屏保锁、Wayland 会话检测、CLI 别名及 4 弹窗（声音/鼠标/桌面图标/区域）结构校验。 |

---

## 三、三路零冲突并行轨道与独占文件边界（Zero-Conflict Split）

| 轨道 | 独占修改文件（写白名单） | 只读参考（严禁写入） | 交付目标 |
| :--- | :--- | :--- | :--- |
| **Track C1**（外壳、主页三视图、搜索 + 系统/程序/网络/电源/区域） | `src/apps/controlpanel/aero7_control_panel.py`<br>`src/apps/controlpanel/controlpanel.css` | `src/apps/common/**`<br>`docs/M13_CONTROLPANEL_PARITY_CONTRACT.md` | **M13.1 + M13.3（系统/程序/网络/电源）+ M13.4（区域 `intl.cpl` 4 标签弹窗）** |
| **Track C2**（外观与个性化子链路 + 用户帐户 + 字体 + 桌面图标弹窗） | `src/apps/controlpanel/pages_personalize.py` | `src/apps/common/**`<br>`src/apps/controlpanel/aero7_control_panel.py`<br>`docs/M13_CONTROLPANEL_PARITY_CONTRACT.md` | **M13.2 + M13.3（用户帐户）+ M13.4（桌面图标 `desk.cpl` 属性弹窗）** |
| **Track C3**（声音/鼠标 `.cpl` 属性弹窗 + 显示/默认程序 + M13 回归测试） | `src/apps/controlpanel/pages_hardware.py`<br>`tests/test_m13_controlpanel_parity.py` | `src/apps/common/**`<br>`src/apps/controlpanel/aero7_control_panel.py`<br>`docs/M13_CONTROLPANEL_PARITY_CONTRACT.md` | **M13.3（显示/默认程序）+ M13.4（声音 `mmsys.cpl` / 鼠标 `main.cpl`）+ M13.5** |

> **零冲突证明**：三轨独占文件集合两两不相交，且三份 5 语言词典（`CP_STRINGS` / `PERS_STRINGS` / `HW_STRINGS`）与样式表（`controlpanel.css` / `_B2_SCOPED_CSS` / `_HW_SCOPED_CSS`）完全独立。并行期间各轨**禁止**修改 `ROADMAP.md`、`dist/`、`src/apps/common/**`、`tokens/**` 及 `wgestures-linux/`；各轨交付前须通过 `preflight.py --scope apps --strict-i18n` 与远程增量同步 `-Action sync -Target apps -SkipBuild` + `-Action visual-loop` 实机抓图自检。
