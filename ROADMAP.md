# Aero7 Glass Suite 总开发路线图（Master Roadmap）

> **当前版本**：**`v1.8.0 + M19–M24`（Win7 Aero Glass 96.19% 功能覆盖率 + 裸金属重登双机视觉/60fps 动效精修收官）** ｜ **更新日期**：2026-12-15  
> **目标平台**：AlmaLinux 10.3 / EL10 & Fedora（GNOME Shell 47–49 / Mutter 49.4 / Wayland / GTK 4.16 / Libadwaita 1.6 / GDM 47）  
> **配套文档**：
> - [docs/DEVELOPMENT_CHARTER.md](docs/DEVELOPMENT_CHARTER.md)（总开发纲要、并行协作与物理机实测门禁）
> - [docs/WIN7_AERO_COVERAGE_MATRIX.md](docs/WIN7_AERO_COVERAGE_MATRIX.md) ｜ [docs/win7_aero_matrix.json](docs/win7_aero_matrix.json)（Windows 7 Aero Glass 90% 功能覆盖率审计矩阵与机器可读账本）
> - [docs/ROADMAP_ARCHIVE.md](docs/ROADMAP_ARCHIVE.md)（M0–M14 已完结里程碑与 Wave 12 之前历史变更逐字归档）
> - [ADR-0001](docs/adr/0001-architecture-and-design-locks.md)（永久架构与视觉设计锁 L1–L5）
> - [ADR-0002](docs/adr/0002-dpi-baseline-and-wave12-remediation.md)（Wave 12 整改决策 L7–L9；L6 已被 ADR-0003 取代）
> - [ADR-0003](docs/adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)（100% 整数物理缩放锁、Win7 125% UI 逻辑基准与独立精选清晰字号 L10–L12）
> - [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md)（局域网裸金属物理机性能实测基线台账）
> - [docs/RELEASE_NOTES_v1.8.md](docs/RELEASE_NOTES_v1.8.md) ｜ [docs/RELEASE_NOTES_v1.0.md](docs/RELEASE_NOTES_v1.0.md) ｜ [packaging/README.md](packaging/README.md)

---

## 一、执行摘要与当前态势

**Aero7 Glass Suite** 是面向 AlmaLinux 10 / Fedora GNOME 47–49 的 **100% 开源净室（Clean-Room）Windows 7 Ultimate Aero Glass 完整桌面体验套件**，并统筹两款独立零反向耦合伴生子项目：

- **主套件（`v1.8.0`）**：
  - GNOME Shell 47–49 合成器真毛玻璃扩展 `aero7-glass@aero7-theme`（25 个 ESM 文件 / 48 个 GSettings 键）
  - 系统级零特权 GDM / 锁屏引擎 `aero7-logon@aero7-theme`（6 模块 `logon*.js` + 熔断降级）
  - 单源 Design Tokens（`tokens/aero7-tokens.json`，521 项语义 Token）编译驱动 GTK4 / GTK3 / Shell / GDM 与 `aero7_tokens.css`
  - **10 大原生 GTK4 核心应用**（资源管理器、任务管理器、控制面板、照片查看器、计算器、记事本、运行、截图工具、桌面小工具、关闭 Windows），统一基于 `src/apps/common/` 单源底座与 `810 / 812 / 815` 三级 CSS 级联
  - 5 语言实时国际化（`en` / `zh-CN` / `zh-TW` / `ja` / `ko`）、开源程序化资产引擎（95/95 图标 + 15/15 三尺寸 XCursor + 7 方案音效）与合法本地 BYOA 双轨工具链
- **独立伴生子项目（零反向耦合，ADR-0001 L5 / ADR-0002 L9）**：
  - [`potplayer-linux/`](potplayer-linux/README.md)（v1.0.0）：PySide6 / Qt6 + `libmpv` OpenGL FBO / GStreamer 0px 尖锐直角媒体播放器
  - [`wgestures-linux/`](wgestures-linux/README.md)（v1.0.0）：C11 `inputd` + GNOME Shell 轨迹扩展 + Python/Lua 5.4 + 浅色扁平 GTK4 全局鼠标手势套件
- **当前推进状态**：
  - **M0–M14（v1.0.0 – v1.8.0）**：全部完成并归档至 [docs/ROADMAP_ARCHIVE.md](docs/ROADMAP_ARCHIVE.md)
  - **M15 / Wave 12**：Phase 0（P0 止血热修）、Phase 1（DPI 基准整理 + 异步化）、Phase 2（六大巨石模块化拆解 + 单源 Token 编译）、Phase 3（测试金字塔 / CI / 文档 / 确定性发包闭环）**全部完成并验收**
  - **M16（渲染管线、动作特效与性能优化专项）**：**已完成并验收（2026-12-14，`M16.1–M16.5` 全量交付物理机实测通过）**
  - **M17（物理机 2K 实测视觉与交互保真精修）**：**全部完成并验收（2026-12-14，`M17.1–M17.4` 全项收口）**（已完成 Aero 大/特大指针系统方案、GTK4 文字锐度修复、任务栏图标悬停左右微边框 1:1 校准、桌面图标悬停/选中框近正方形动态高度与四边等粗边框 1:1 校准）
  - **M18（ADR-0003 收口：100% 整数物理缩放锁、Win7 125% UI 逻辑基准与清晰字体管线）**：**全部完成并验收（2026-12-14，`M18.1–M18.4` 全量交付并在局域网裸金属 2K 物理机 `1.0×` 整数缩放实测通过，全仓 270/270 单元测试全绿）**
  - **M19–M23（Windows 7 Aero Glass 90%+ 规范驱动多模块并行冲刺期）**：**M19–M23 全部 4 期（Wave 1–4）开发与本地全仓 348/348 单元测试已完结（2026-12-15）** — 基于 [WIN7_AERO_COVERAGE_MATRIX.md](docs/WIN7_AERO_COVERAGE_MATRIX.md) 与 Win7 静态/动态/光学自动取证闭环，有效范围覆盖率已从 **`68.52%` → `74.13%` (M19) → `83.77%` (M20) → `92.05%` (M21 🎯 突破 90%) → `96.19%` (M22+M23)**（含平台边界项全量口径亦达 **`91.89%`**，`missing = 0`），正在进入裸金属物理机全量部署、自主重登与双机静态/60fps 动态真机核验阶段。

---

## 二、永久架构与视觉设计锁（ADR-0001 / ADR-0002 / ADR-0003）

| 锁号 | 来源 | 不可违背约束 |
| :--- | :--- | :--- |
| **L1** | ADR-0001 | 合成器单通道真毛玻璃（`Shell.BlurEffect` + Cogl/GLSL），所有应用主体工作区保持 **100% 实心不透明** |
| **L2** | ADR-0001 | 全局严格遵循 **Windows 7 Aero Glass**（个性化**不含屏幕保护程序**）；**唯一永久例外**：任务管理器（`src/taskmgr/`）锁定为 **Aero7 玻璃外框 + 1:1 Windows 10 六标签内部界面** |
| **L3** | ADR-0001 | 主仓库与发行包 **100% 开源净室**，严禁混入微软二进制/字体/素材或主机凭据；个人素材仅经 gitignored BYOA 叠加 |
| **L4** | ADR-0001 | Aero7 主套件 **零第三方 pip 依赖**（Python stdlib + 系统 PyGObject），全栈 5 语言经 GSettings 实时热切换 |
| **L5** | ADR-0001 | `potplayer-linux/` 保持独立可部署、0px 尖锐直角与零主题耦合，仅通过可选 MIME 标志低耦合联动 |
| ~~**L6**~~ | ADR-0002 | ~~DPI 方案 A（96-DPI 基准 + Wayland 分数缩放）~~ — **已由 ADR-0003 L10–L12 正式取代（2026-12-14）** |
| **L7** | ADR-0002 | Wave 12 按 **Phase 0（止血）→ Phase 1（DPI/异步）→ Phase 2（拆包/单源 Token）→ Phase 3（测试/CI/发行）** 推进 |
| **L8** | ADR-0002 | 松绑锁定私有函数名与精确字面量的脆性静态正则，转向运行时行为与契约单元测试 |
| **L9** | ADR-0002 | `wgestures-linux/` 与 `potplayer-linux/` 并列纳入顶层治理，严守零反向耦合与原版浅色扁平 GTK4 规范 |
| **L10** | ADR-0003 | **100% 整数物理缩放锁**：锁定 Wayland 物理显示器缩放为 **`100% (1.0×)` 整数直出**，禁用 `scale-monitor-framebuffer` 分数缩放，消除合成器非整数重采样模糊与 2.5×–4× 超采样模糊开销 |
| **L11** | ADR-0003 | **Win7 125% UI 几何作为 100% 逻辑基准**：Tokens、GTK4/GTK3/Shell/GDM 主题、Shell 扩展（`taskbar-height=50` / `ui-scale-factor=1.25`）、LogonUI 与 10 大原生 GTK4 应用的 UI 像素全部对齐 **Win7 125% 物理标尺** |
| **L12** | ADR-0003 | **文字显示解耦 + 5 档整数清晰字号 + BYOA 字体管线**：全仓 CSS `font-size` 严守纯净 `9pt` 基准（严禁预乘 `1.25×`），独立由 `text-scaling-factor` 提供 **5 档精确整数 DPI / 像素高度预设**（`100%/12px`、`117%/14px`、`125%/15px (2K 推荐)`、`133%/16px`、`150%/18px`），配合 BYOA `Segoe UI` + `Microsoft YaHei`、`65-aero7-win7-fonts.conf` 分级 Hinting 与 FreeType v40 |

---

## 三、已完结里程碑总索引（M0–M14）

> 以下 15 个已完结里程碑的完整逐项清单、技术细节与早期基线快照已无损归档至 [docs/ROADMAP_ARCHIVE.md](docs/ROADMAP_ARCHIVE.md)。

| 里程碑 | 版本 / 波次 | 状态 | 核心交付概要 | 归档详情 |
| :--- | :--- | :---: | :--- | :--- |
| **M0** | 初始原型 | `✅ 已完成` | Shell 49 扩展原型、GTK4/GTK3/Shell/GDM 主题、核心原生应用、开源资产引擎、Win7 参考库与 `potplayer-linux` | [归档 §M0](docs/ROADMAP_ARCHIVE.md#m0) |
| **M1** | Wave 1 | `✅ 已完成` | 构建/安装/卸载技术债清理、`tokens/aero7-tokens.json` 统一收口、首轮视觉校准 | [归档 §M1](docs/ROADMAP_ARCHIVE.md#m1) |
| **M2** | Wave 1–3 | `✅ 已完成` | 音量/网络/操作中心/托盘扩展毛玻璃飞出面板、经典 2D Aero Glass `Alt+Tab`、开始菜单头像与混合搜索 | [归档 §M2](docs/ROADMAP_ARCHIVE.md#m2) |
| **M3** | Wave 1–2 | `✅ 已完成` | `Aero7-Sounds` 音效方案、45 张用户头像联动、GDM/锁屏 `authui` 视觉、字体与 12 个控制面板真子页 | [归档 §M3](docs/ROADMAP_ARCHIVE.md#m3) |
| **M4** | Wave 3 | `✅ 已完成` | `displayMetrics.js` 多分辨率/多显示器自适应、`per-monitor` 任务栏、窗口玻璃 v2 与原生应用动态换色 | [归档 §M4](docs/ROADMAP_ARCHIVE.md#m4) |
| **M5** | Wave 2 | `✅ 已完成` | Explorer 异步进度/压缩/属性/缩略图、任务管理器回迁升级 Win10 六标签、附件深度完善与可选 PotPlayer MIME 联动 | [归档 §M5](docs/ROADMAP_ARCHIVE.md#m5) |
| **M6** | `v1.0.0` | `✅ 已完成` | 根目录零依赖 `unittest` 套件、`remote_ops.ps1` 回归流水线、15/15 开源 XCursor、EL10 RPM 与 ADR-0001 | [归档 §M6](docs/ROADMAP_ARCHIVE.md#m6) |
| **M7** | `v1.1.0` | `✅ 已完成` | 任务栏三合并模式、原生 SNI 托盘发现、第 10 个原生应用 `aero7-shutdown`、Explorer 比例精修与 COPR/RPM 脚手架 | [归档 §M7](docs/ROADMAP_ARCHIVE.md#m7) |
| **M8** | `v1.2.0` | `✅ 已完成` | 2K@125% 真机测绘校准（Phase 1 已由方案 A 托管缩放）、毛玻璃激活/失焦差分与 Win7 原生 `CBS_DROPDOWNLIST` | [归档 §M8](docs/ROADMAP_ARCHIVE.md#m8) |
| **M9** | `v1.3.0` | `✅ 已完成` | 1:1 Win7「个性化」7 大 Aero 主题（无屏保）、桌面背景/窗口颜色/声音/桌面图标/账户图片/4 标签鼠标属性、Start Orb 与锁屏复刻 | [归档 §M9](docs/ROADMAP_ARCHIVE.md#m9) |
| **M10** | `v1.4.0` | `✅ 已完成` | 任务栏图标与紧致磨砂光学调优、全量 Win32 控件基线去现代卡片化、4 标签声音 `.cpl` 与全附件视觉校准 | [归档 §M10](docs/ROADMAP_ARCHIVE.md#m10) |
| **M11** | `v1.5.0 / v1.5.1` | `✅ 已完成` | 独立零特权系统级 GDM 扩展 `aero7-logon@aero7-theme`、取消锁屏大时钟直达密码框、`authui.dll` 37 项精灵与 9-slice 精修 | [归档 §M11](docs/ROADMAP_ARCHIVE.md#m11) |
| **M12** | `v1.6.0` | `✅ 已完成` | 公共 `Win32MenuPopover`/`Aero7PropertySheetDialog` 基类、Explorer 1:1 像素与交互复刻、开始菜单所有程序 Cairo 滚动条 | [归档 §M12](docs/ROADMAP_ARCHIVE.md#m12) |
| **M13** | `v1.7.0` | `✅ 已完成` | 控制面板主页三视图、搜索页、外观/个性化/系统/程序/网络/电源/显示/默认程序与四大 `.cpl` 属性弹窗 1:1 复刻 | [归档 §M13](docs/ROADMAP_ARCHIVE.md#m13) |
| **M14** | `v1.8.0` | `✅ 已完成` | 7 大经典附件 1:1 深度复刻（照片/截图/计算器/记事本/运行/小工具/关闭）与任务管理器 Win10 内部锁像素收口 | [归档 §M14](docs/ROADMAP_ARCHIVE.md#m14) |

---

## 四、活跃路线图（M15 / Wave 12、M16 性能专项、M17 实测视觉精修与 M18 ADR-0003 收口）

### M15 / Wave 12：全架构质量加固、DPI 方案 A 统一与模块化重构 — `Phase 0–3 全部完成（2026-12-14）`
> **架构锁定**：严格遵循 [ADR-0002](docs/adr/0002-dpi-baseline-and-wave12-remediation.md)（DPI 方案 A：100% Win7 96-DPI 逻辑像素 + Wayland 合成器独立缩放；允许松绑脆性静态正则测试转向运行时/行为契约单测；`wgestures-linux/` 正式纳入顶层伴生治理）。

- [x] **Wave 12 Phase 0：全仓 P0 安全、崩溃、桌面锁死与数据丢失止血热修（5 路零冲突并行收口）**：
  - **Track P0-A（Shell / LogonUI / 安装器）**：修复 `install.sh` 非 root 执行必崩（`runuser` 权限分支）、动态主组 `id -gn`、父级 XDG 目录权限与 `TARGET_HOME` 校验；将 `networkFlyout.js` Wi-Fi 密码迁移至 NetworkManager D-Bus（根除 `/proc/cmdline` 明文密码与参数注入）；修复 `logonCore.js` 锁屏电源策略绕过与未声明 `this._destroyed`；清零 `src/extension/stylesheet.css` 7 处非法多层 `box-shadow`；修复 `aeroPeek.js` 切窗永久隐身（`opacity=0`）。
  - **Track P0-B（控制面板 / 资源管理器 / 公共底座）**：修复 `pages_hardware.py:3849` 显示缩放 3 元组解包必崩并消除 `set_startup_sound_enabled()` 自启音效 `sh -c` 命令注入；修复 `pages_personalize.py` `/tmp` 头像可预测路径符号链接风险与 `_THUMB_PIXBUF_CACHE` 无锁竞态；加固 `archive_helper.py` 防 3 条目链式符号链接 Tar Slip / `O_NOFOLLOW` / 4 GiB 解压炸弹上限；重写 `progress_dialog.py` 分块复制为同目录临时文件 + 原子 `os.replace`（取消复制不再删毁原目标）；修复 `aero7_explorer.py` 文本预览 16 KiB 截断防 OOM；补齐 `aero7_chrome.css` 复选/单选框 `:disabled`/`:indeterminate` 状态与 F2 重命名焦点保护。
  - **Track P0-C（经典附件 / BYOA / 安全钩子）**：重构 `aero7_photoviewer.py` 解码 RGBA 字节预算（256 MiB LRU / 128 MiB 单图上限）、`Gdk.TextureDownloader` 直连缓存与原子旋转保存；为 `aero7_snipping.py` 补齐 Portal 30s 超时防永久隐身僵尸及多屏裁切坐标映射；修复 `aero7_notepad.py` 原子写、编码降级确认、>64 KiB ASCII 头 CJK 探测与混合 CR/LF 判定；加固 `win_asset_converter.py` / `import_win7_pack.py` / `byoa_local_override.py` 的 `BI_BITFIELDS` 12 字节掩码、PE/PNG/ZIP 符号链接与只读目录清理；加固 `.agents/hooks/git_safety_guard.py` 拦截 `-Af`/`-fA` 组合标志与畸形 JSON fail-closed。
  - **Track P0-D（`potplayer-linux/`）**：修复 `mpv_backend.py` OpenGL 上下文重建 `_destroyed_flag` 永久黑屏、绑定 `mpv_render_context_update` 与 Wayland/X11 原生显示句柄、加锁消除退出 UAF 竞态、剥离 `thumbnails.py` 后台线程 `QFont` 绘制并加固 `ipc.py` 至 `XDG_RUNTIME_DIR` + `UserAccessOption`（新增 10 项单测，48/48 全绿）。
  - **Track P0-E（`wgestures-linux/`）**：修复 `windowTracker.js` GNOME 49 `pickWindow()` 模态抓取泄漏桌面锁死与 `maximize()` API；加固 C11 `inputd`（`LOCKED_HINT=yes` 锁屏拒接、`handshake_done` 校验、`EVIOCGKEY` 防卡键、`IN_DELETE` 热拔出复位、`\uXXXX` 越界读与 `>256` 步拒绝）；加固 `lua_runtime.py` 剥离 `os.execute/exit`/`io`/`package`/`debug` 沙箱逃逸与 5.4 ABI 校验；对齐 `WGESTURES_INPUTD_SOCKET` 与 250ms 热路径 D-Bus 看门狗超时保护（新增 14 项单测，56/56 + 22/22 全绿）。
  - **顶层治理与 Phase 0 回归**：正式将 `wgestures-linux/` 纳入 `README.md`、`docs/DEVELOPMENT_CHARTER.md`、`AGENTS.md` 与 `.gitattributes`，新增 `tests/test_wave12_phase0_security_and_stability.py`（17 项运行时行为测试）。
- [x] **Wave 12 Phase 1（5 路零冲突并行收口）：ADR-0002 方案 A（100% 96-DPI 逻辑基准）+ 全栈主线程异步化与关键交互修复**：
  - **Track P1-A（Tokens / 系统主题 / GDM / 公共底座 / `install.sh`）**：全部 521 项 Token（含 `metrics`、`lockscreen`、`gdm.tile_*`、`fonts`）及 4 份 CSS 模板与 `aero7_chrome.css` 统一迁至 100% Win7 96-DPI 基准（任务栏 `40px`、外框 `6px`、标题栏 `42px`/`29px`、三联键 `27/27/45×19px`、基础字号 `9pt`、锁屏头像 `190px`、瓷砖 `80px`）；清除 `gnome-shell`/`gdm-overlay` 矛盾 `!important` 规则；修复 `aero7_window.py` `teardown_dynamic_glass_sync()` `CssProvider` 卸载泄漏与去重 GSettings 连接；`aero7_nav_bar.py` 支持浮点分数缩放精灵选型；`install.sh` 对齐 `Segoe UI 9` / `cursor-size 24` 与 `text-scaling-factor` 重置。
  - **Track P1-B（Shell 扩展 17 文件）**：Schema 默认 `taskbar-height=40` / `ui-scale-factor=1.00`；`windowGlass.js` 改用 `displayMetrics.js` 按屏动态计算 30/42/64px 玻璃带高与 6px 边框；`desktopIcons.js` 全面转异步 `Gio.File` + `Gio.Cancellable` + argv 安全启动 + `metadata::trusted` 校验；`startMenu.js` 新增 120ms 防抖异步索引、全舞台遮罩与方向键选择；`volumeFlyout.js` 接入原生事件驱动 `gi://Gvc`；`trayExtrasFlyout.js` 接入 `gi://UPowerGlib`、`PowerProfiles` D-Bus、DBusMenu `AboutToShow(0)` 与 SNI 图标路径防穿越；修复 `taskbar.js` 实机 `St.DrawingArea` 已销毁告警、启动同步音量/网络徽章与锁屏顶栏闪烁；`extension.js` 改选择性 key 路由与失败回滚。
  - **Track P1-C（LogonUI / GDM）**：`logonCore.js` 与 `src/logon/stylesheet.css` 回归 96-DPI 基准，跨锁屏保留 PNG 表面缓存，替换阻塞 `call_select_session_sync` 为异步调用，补齐 Win32 菜单键盘焦点与多屏父偏移修正。
  - **Track P1-D（三大旗舰 GTK4 应用）**：TaskMgr 抽离后台 `ThreadPoolExecutor` 采样线程、`LC_ALL=C` 与 `[Desktop Entry]` 精确写入（严守 Win10 六标签设计锁）；Explorer 迁至 `928×592` 96-DPI、异步目录计数、150ms 搜索防抖、双向系统 `Gdk.Clipboard` URI 剪贴板、递归清空回收站与 GSettings 断开；Control Panel 迁至 `896×576` 96-DPI、落地惰性建页消除启动 8 页同步风暴、对齐 Option A 显示缩放（`gdctl` 成功同步重置 `text-scaling-factor=1.0` 与 `ui-scale-factor=1.0`）、修复声音弹窗应用竞态、异步 `gio mime`、`get_windows()` 单实例复用与 systemd 路径引号转义。
  - **Track P1-E（七大经典附件）**：全部迁至 96-DPI 逻辑标尺（Shutdown `502×248`、Run `389×189`、Calc `226×321`/`421×386`、Snipping `269×122`、Notepad `680×480`、PhotoViewer `780×560`、Gadgets `510×288`）；Shutdown 异步线程执行电源动作与失败回退链；Run 补齐 `pkexec env --` 防降权与 `shutdown` 别名；Calc 修复 34 位 `Mod`、大角度三角约化、程序员 `INT_MIN` 输入与内存截断；Notepad 低优先级分块与单趟打印令牌替换；PhotoViewer 缩放显示缓存与跳过后台 SVG；Snipping 离屏墨水缓存与批量橡皮撤销；Gadgets 登出防擦除 `active_gadgets`、1Hz 静态表盘缓存与异步幻灯片加载。
  - **测试迁移**：按 ADR-0002 L8 同步迁移 5 份测试中 10 项旧 2K@125% 字面量断言，并新增 `tests/test_wave12_phase1_dpi_and_async.py`（9 项运行时行为测试）。
- [x] **Wave 12 Phase 2（6 路零冲突并行收口）：架构模块化拆解、单源 Token 编译与伴生子项目深化**：
  - **Track P2-A（Tokens / 共享 CSS / 构建与安装器）**：抽取 `src/themes/gnome-shell/_logon-shared.css.tmpl` 并为 `build.py` 新增 `{{INCLUDE:...}}` 模板指令，消除 `gnome-shell.css.tmpl` 与 `gdm-overlay.css.tmpl` 67.7% 重复代码；新增 `compile_gtk_tokens_css()` 编译 403 条有效 GTK 4.16 `@define-color` 至 `aero7_tokens.css`；`build.py` 兼容 Python 3.10+ `_rmtree_force()`、同步全部 6 份 `src/logon/logon*.js`、根除 `apps/common` 3× 冗余拷贝并按需跳过 BYOA 覆盖资产（全量构建降至 ~1.95s）；`install.sh` 全量包装器统一注入单源 `PYTHONPATH` 并递归同步，`uninstall.sh` 补齐 `aero7-gadgets-restore.desktop` 清理。
  - **Track P2-B（LogonUI & Shell 扩展公共层拆分）**：将 `logonCore.js`（6,342→883 行）拆解为 `logonConstants` / `logonSprites` / `logonChrome` / `logonUserWall` / `logonAuthPrompt` / `logonCore` 六大零循环 ESM 模块；新建 `src/extension/modules/shared/`（`processUtils.js`、`glassFlyoutBase.js`、`traySniWatcher.js`、`trayPowerIme.js`、`taskbarClockFlyout.js`、`taskbarJumpList.js`），将 `trayExtrasFlyout.js` 从 3,930 行瘦身至 1,074 行，消除三份漂移 `runAsyncCommand/cancelActiveProcs`，正式在 `taskbar.js` 接线 `pinned-sni-ids` 置顶 SNI 图标，并清除 `actionCenterFlyout.js` 过期视觉滑块统一指向控制面板「窗口颜色」。
  - **Track P2-C（控制面板 27.6k 行巨石拆包与内联 CSS 清零）**：将 3 份 27,656 行巨石拆分为 20 个清晰模块（`cp_i18n.py`、`backend/`、`pages/`、`dialogs/`）并保留 100% 向后兼容 Facade；全量迁出 27.3 KB Python 内联 CSS 至外部 `controlpanel.css` / `controlpanel_dialogs.css`（0 B 内联残留）；`Aero7ControlPanelWindow` 统一继承 `Aero7AppWindow` 并收敛至 `810 / 812 / 815` 三级 CSS 优先级。
  - **Track P2-D（资源管理器 & 任务管理器底座统一与拆解）**：`Aero7ExplorerWindow`（4,795→1,742 行 + `explorer_menus/preview/views.py`，删除 375 行废弃回退死代码，接入原生 GTK4 `DragSource/DropTarget` 拖放与文件夹选项 `open_in_new_window`）与 `Aero7TaskManagerWindow`（严守 Win10 六标签永久锁，精简模式改为原位差量更新零控件重建）双双统一继承 `Aero7AppWindow` 并改用单源 `apps/common` 路径引导。
  - **Track P2-E（资产生成器拆包、37 枚开源回退图标与共享像素桥接）**：将 `generate_assets.py`（3,805→165 行）拆分为 `src/assets/generators/` 4 模块并删去 436 行 v0.2 死代码，新增 `skip_sounds/skip_cursors/skip_wallpapers` 提速 4.8×；补齐 37 枚原创 Win7 Aero SVG 图标实现 **95/95 `WINDOWS_ICON_MAP` + `aero7-cp-defaults`** 100% 开源覆盖；XCursor 升级 `{24, 32, 48}px` 三尺寸并重绘 `hand2` 经典白手套食指指针；新建 `common/aero7_pixbuf.py` 零 PNG 往返 `Gdk.TextureDownloader` 桥接并在照片查看器/截图工具/桌面小工具统一复用。
  - **Track P2-F（伴生子项目深化）**：`potplayer-linux/` 拆解 `main_window.py`（2,304→1,140 行 + `shortcut_dispatcher`/`context_menu_builder`/`session_controller`）、修复 GStreamer `bit_perfect`/Seek 误发 `fileLoaded` 与 QtMultimedia `end_time`/LUT/`get_tracks()` SPI 偏差、F5 硬件探测后台异步化、OSD 按需采样、竞争式 CJK `.cue`/`.dpl` 编解码、Wayland 安全内嵌进度条预览、补齐 5 语言 100% 翻译齐平并修正 `PySide6>=6.5.0` 依赖（58/58 全绿）；`wgestures-linux/` 优化 `trailOverlay` 激活屏裁切/`strokePreserve()`/`PangoLayout` 缓存、`edgeDetector` `isPhysicalOuterCorner()` 接缝防误触与 4 档自适应轮询、`flock` 配置并发锁与 `$WGESTURES_CONFIG_DIR`、`ptyxis`/`gnome-terminal` `WG_*` 透传、`EditGestureDialog` 异常清理 `capture_mode`、`DevicePolicy=closed` 服务加固、自定义 `--prefix` 包装器与可选 `WERROR`（66/66 + 22/22 全绿）。
  - **测试与实机验真**：同步升级 `preflight.py` / `css_section_map.py` / `packaging/build_release.py` / `remote_ops.ps1` 与模块化测试契约，新增 `tests/test_wave12_phase2_modularity_and_tokens.py`（7 项测试）；本地 207/207 + 58/58 + 66/66 + 22/22 = **353/353 全绿**，洁净发版演练 747 文件 0 违规，AlmaLinux 10.3 虚拟机（`2560×1440 @ 1.25×`）全量部署与 15/15 GTK4 CSS、15/15 应用模块、4 场景真机视觉验收 0 错 0 警通过。
- [x] **Wave 12 Phase 3（4 路零冲突并行收口）：测试金字塔现代化、CI、确定性发包、GDM 跨升级防护与文档治理**：
  - **Track P3-A（确定性发包 / RPM / GDM 跨升级安全 / 多语言 BYOA）**：重构 `packaging/build_release.py` 为字节级确定性 `gzip`/`tar`（支持 `SOURCE_DATE_EPOCH`、固定 `uid/gid/mtime`/排序、两次构建 `SHA256SUMS` 完全一致）并随包附带全新 [docs/RELEASE_NOTES_v1.8.md](docs/RELEASE_NOTES_v1.8.md)；升级 `packaging/aero7-glass-suite.spec`（`Recommends: glib2-devel`、`.release-version` 升级感知与 `--uninstall`）与 `wgestures-linux.spec`（`%check` 补跑 `daemon/tests` 22 项、`%post` systemd preset、`%postun` ACL 清理）；加固 `install.sh`/`uninstall.sh` 写入 `.aero7-backup.meta`（防止 `dnf upgrade gnome-shell` 后旧备份覆写新系统 gresource）、合并保留其他 GDM 扩展、快照保留并还原用户原 `favorite-apps`；升级 `win_asset_converter.py` / `import_win7_pack.py` 支持多语言 MUI、大小写不敏感 Linux glob、`cursor-schemes-hklm.reg`、`oobe/background.bmp` 与增量重跑清理。
  - **Track P3-B（预检扩展 / 远程脚本加固 / GitHub Actions CI）**：`preflight.py` 新增 5 份 `.sh` 的 `bash -n` 语法检查、15 份独立 CSS（含 St 单阴影与 GTK4 非法属性）静态校验及 5 语言 `{placeholder}` 格式令牌一致性校验；`remote_ops.ps1` 动态探测 OpenSSH、新增 `-Target logon`、同步 `explorer`/`taskmgr` 时自动联动 `apps/common` 并实现 `/tmp` 失效时的自愈回滚；新建 `.github/workflows/ci.yml` 覆盖 `aero7-suite`（Python 3.10+3.12 矩阵、确定性发包、非 root 沙箱安装/卸载）、`potplayer-linux` 与 `wgestures-linux`（真 C11 `gcc` + `liblua5.4`）。
  - **Track P3-C（运行时单测与 POSIX 非 root 沙箱回归）**：新建 `tests/test_wave12_phase3_runtime_and_ci.py`（22 项测试），补齐 7 大经典附件全部 17 项运行期行为测试、真实 POSIX 非 root `install.sh`+`uninstall.sh` 隔离沙箱实跑、双次构建确定性哈希验证与 CI/文档契约守卫。
  - **Track P3-D（文档与路线图治理收口）**：对齐 `README.md` 至 `v1.8.0（Wave 12）` / `10 大原生 GTK4 应用` / 96-DPI 方案 A 与 4 套测试总览；将 M0–M14 历史详情无损归档至 [docs/ROADMAP_ARCHIVE.md](docs/ROADMAP_ARCHIVE.md) 使 `ROADMAP.md` 瘦身 **−73.5%**（`128.3 KB → 33.9 KB`）；同步 `.agents/skills/aero7-gtk4-apps/references/app-architecture.md` 至 Phase 2 真实模块结构与代码行数。
  - **全量与实机验真**：本地 `preflight.py --strict-i18n`（0 错 0 警）、`0 CRLF`、**229 + 58 + 66 + 22 = 375 项测试全绿**；AlmaLinux 10.3 虚拟机实机完成全量 `--with-gdm` 部署、`verify`（`failures=0`）、22/22 POSIX 非 root 沙箱实跑（0 skip）、C11 `inputd`（`WERROR=0` & `WERROR=1`）编译测试与真 `liblua-5.4.so` 沙箱测试全部通过。

### M16：专项迭代（渲染管线重构、动作特效丝滑度与虚拟化/物理机性能深度优化） — `已完成并验收（2026-12-14，5 项核心任务 M16.1–M16.5 全量交付）`
> **立项背景与实机诊断基线（2026-12-14）**：在同等虚拟化硬件规格下，AlmaLinux 10.3（GNOME Shell 49.5 / Mutter 49.4 / Mesa 26.1.1 Gallium `svga` / `vmwgfx 2.21.0`）动作特效较 Windows 7 DWM 存在明显顿挫，实机定位由两类因素叠加导致：① **虚拟化与合成器底座局限**（`vmwgfx` 不支持硬件 `DRM_IOCTL_WAIT_VBLANK`、缺少 `DRM_CAP_SYNCOBJ` 与 `EGL_KHR_swap_buffers_with_damage`/`partial_update`，日志触发 `Invalid sequence for VSYNC frame info`，且 OpenGL ES 经 `svga`→`DX12` 双重转译与 GNOME Shell 单线程架构放大开销）；② **扩展自身渲染热路径瓶颈**（实机日志已捕获 `Over 50 separate fragment/vertex shaders / programs` 告警，源于 `glassShader.js` 逐实例调用 `set_shader_source()` 绕过类级着色器缓存；`Shell.BlurEffect` + `Clutter.ShaderEffect` 双离屏 FBO 与每帧 `_resolveTargetMetrics()` FFI 查询；开始菜单/Aero Peek 每次开关全量销毁重建；任务栏 Hot-Track `motion-event` 高频 CPU Cairo 重绘；`windowGlass.js` 与 `aeroEffects.js` 缩放期硬切显隐冲突；`flip3d.js` 重复解码壁纸；GTK4 启动枚举 `libvulkan_lvp.so` 软件 Vulkan）。
> **实测验收摘要（2026-12-14）**：已在局域网裸金属物理机（AlmaLinux 10.3 + NVIDIA GTX 750 Ti + `2560×1440 @ 74.6Hz`）完成 M16.1–M16.5 全量部署与实测，直连真实 `Mutter-17 / Clutter-17` 实例化 180 个着色器对象 0 告警、硬件 Vulkan 护栏自动保留独显 `GskVulkanRenderer`、`verify` `failures=0`、`journalctl` 0 新增 JS/CSS/Shader 报错，详录见 [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md)。

- [x] **M16.1（P0）着色器类级缓存与渲染热路径止血（`glassShader.js` + 运行时告警清零）**：
  - 将 `AeroGlassShaderEffect`、`AeroWindowGlassShaderEffect` 与 `AeroCornerClipEffect` 由 `_init()` 调用 `this.set_shader_source(...)` 重构为覆写 Clutter-17 类级静态方法 **`vfunc_get_static_shader_source()`**，所有毛玻璃实例共享类级已编译 `CoglProgram`（全生命周期固定 3 套，彻底根治 `Over 50 separate fragment/vertex shaders / programs` 告警与重复 PSO 编译掉帧）；
  - 将 `AeroGlassShaderEffect.vfunc_paint_target()` 中每帧执行的 `_resolveTargetMetrics()` 改为 `vfunc_set_actor()` 监听 `notify::allocation` / `notify::size` / `notify::position` / `notify::resource-scale` 的 `_metricsDirty` 脏标记按需刷新，并补充 `destroy()` 信号断开与 `setSuspended()`；
  - 清零 `startMenu.js`、`altTabSwitcher.js`、`flip3d.js` 中的 `background-size: cover`（消除 GNOME Shell 49 `Ignoring length property that isn't a number` 告警）并加固 `taskbar.js` `St.DrawingArea` 销毁守卫。
- [x] **M16.2（P0）高频 Shell 弹窗预热常驻复用 & 交互热路径去 CPU Cairo 化（`startMenu.js` / `aeroPeek.js` / `taskbar.js` / `flip3d.js`）**：
  - **开始菜单与 Aero Peek 池化复用**：`startMenu.js` 与 `aeroPeek.js` 在关闭或切换悬停应用时改为 `hide()` + `setSuspended(true)`（关闭 `Shell.BlurEffect` 与着色器实现零 GPU 开销）复用节点、画布与 FBO，打开时仅增量同步与淡入，扩展 `disable()`、分辨率/DPI/显示器或语言切换时完整销毁零泄漏；
  - **任务栏 Hot-Track 光晕纯 GPU 化（`taskbar.js`）**：改用单次预烘焙 `hotTrackSprite` + `motion-event` 纯 GPU `translation_x` 位移（0 CPU Cairo 重绘与 0 `glTexSubImage2D` 上传），完整保留 M17.3 未运行固定图标左右微边框视觉；
  - **Flip 3D 背景纹理零解码复用（`flip3d.js`）**：主遮罩与桌面卡片均优先改用 `Clutter.Clone` 复用显存中的 `Main.layoutManager._backgroundGroup`（按显示器裁剪），回退路径改用显式像素 `background-size`。
- [x] **M16.3（P0）窗口拖动/缩放自适应降载 & Win7 DWM 动作特效一体化（`windowGlass.js` / `aeroEffects.js`）**：
  - **拖动/调整大小自适应降载**：在 `windowGlass.js` 中监听 `grab-op-begin` / `grab-op-end`（覆盖 `MOVING` 与全向 `RESIZING_*`），交互期间自动挂起 `blurEffect.enabled = false`（零 FBO 重建、保留折射玻璃流光），松手瞬间无缝恢复完整 `Shell.BlurEffect`；
  - **消除窗口打开/关闭玻璃闪现跳变**：`windowGlass.js` 在轻缩放区间（`0.86..1.15`）直接镜像窗口 `scale_x/y`、`pivot_point` 与 `opacity`（不再硬切 `hide()/show()`），关闭窗口时同步执行 `155ms` 折射玻璃淡出并在 `destroy()` 严格回收 `_closingContainers`；
  - **统一 Win7 DWM 动作特效**：在 `aeroEffects.js` 协同 `map`、`destroy`、`minimize`、`unminimize` 信号，接入 `win.get_icon_geometry()` 任务栏图标缩略飞入/飞出轨迹与 Win7 DWM 三次缓动曲线（`EASE_OUT_CUBIC` / `EASE_IN_CUBIC`）。
- [x] **M16.4（P1）GTK4 渲染后端显式化、系统运行调优与虚拟化最佳实践文档（`install.sh` / `uninstall.sh` / `docs/`）**：
  - 在 `install.sh` 新增 `detect_hardware_vulkan_gpu()`（联检 `/sys/class/drm/card*/device/driver` 与 `/usr/share/vulkan/icd.d/`）：仅当无硬件 Vulkan GPU（如 VMware `vmwgfx`/软件 `lvp_icd`）时写入 `~/.config/environment.d/90-aero7-gsk.conf`（`GSK_RENDERER=ngl`，保留 `.aero7-backup`），裸金属 NVIDIA/AMD/Intel 物理机自动保留原生硬件 Vulkan；`uninstall.sh` 实现 100% 对称清理与备份恢复；
  - 新增 [docs/PERFORMANCE_TUNING.md](docs/PERFORMANCE_TUNING.md)，系统沉淀 M16 架构、ADR-0003 整数缩放填充率取舍、GTK4 `GSK_RENDERER` 选型、VMware/KVM 调优与物理机高刷排障命令。
- [x] **M16.5（P2）静态桌面预模糊壁纸缓存管线 & 性能回归守卫测试（`glassShader.js` / `taskbar.js` / `tests/`）**：
  - **P2 静态桌面预模糊缓存**：在 `glassShader.js`（`setStaticWallpaperMode`）与 `taskbar.js`（`_syncStaticBackdrops`）实现空桌面无窗口遮挡任务栏时以 `Shell.BlurMode.ACTOR` 预模糊壁纸 `Clutter.Clone` 替代逐帧 `BACKGROUND` 帧缓冲回读，窗口进入任务栏区域、拖拽或打开概览时瞬间切回实时模糊；
  - **自动化守卫与物理机实机验收**：新增 `tests/test_m16_performance_and_motion.py`（12/12 全绿）；物理机全量 `--with-gdm` 部署、`verify`（`failures=0`）、180 实例 GJS 着色器实测与遥测已留痕至 [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md)。

### M17：专项迭代（物理机 2K 实测视觉与交互保真精修） — `已完成并验收（2026-12-14，M17.1–M17.4 全部收口）`
> **立项背景（2026-12-14）**：基于裸金属物理机（`2560×1440 @ 74.6Hz`、Wayland `125%` 分数缩放）部署 Aero7 套件后的实机体验与 Windows 7 视觉真源对照反馈，收敛出影响日常视觉保真的高优细节缺口，独立成期跟踪并在交付前经 **局域网物理机 `kmsgrab` 无损抓图** 与 Win7 参考素材 1:1 局部放大对照验收。

- [x] **M17.1 补齐 `Windows Aero（大）（系统方案）` 与 `Windows Aero（特大）（系统方案）` 鼠标指针方案**：
  - **开源 + BYOA 双轨指针主题包生成**：在 `src/assets/generators/cursors_sounds.py` 中新增大号（`Aero7-Cursors-Large`，对应 Win7 大号标尺）与特大号（`Aero7-Cursors-XL`，对应 Win7 特大号标尺）全套 15 角色多尺寸（`24/32/48/64px`）二进制 XCursor 开源回退生成；在 `src/tools/win_asset_converter.py` 与 `src/tools/byoa_local_override.py` 中打通 Win7 原版标准/`_l`/`_xl` 三套资产提取（45 规范指针 / 339 XCursor 文件）与本地叠加；
  - **构建、安装与回滚对称闭环**：同步更新 `src/scripts/build.py`、`src/scripts/install.sh`、`src/scripts/uninstall.sh` 与 `packaging/build_release.py`，对称安装/清理三套系统级与用户级 Aero 指针主题（含 GDM `/usr/share/icons`）并将 `cursor-size` 对齐至 Win7 `32px` 基准（彻底消除 `Gdk-WARNING`）；
  - **控制面板「鼠标 属性 → 指针」完整接入**：在 `src/apps/controlpanel/backend/hardware_backend.py`、`src/apps/controlpanel/dialogs/mouse_dialog.py`、`src/apps/controlpanel/pages/hardware_pages.py` 与 `src/apps/controlpanel/cp_i18n.py` 中注册三套 5 语言本地化系统方案，切换时同步更新 `cursor-theme` 与 `cursor-size` 并在预览框呈现真实尺寸差异。
- [x] **M17.2 根治 125% Wayland 分数缩放下控制面板、鼠标属性等 GTK4 窗口文字模糊问题**：
  - **多因定位与实机修复**：通过物理机 `WAYLAND_DEBUG=client` 与 8 组实时 A/B 抓图确认双根因——① 非 4 倍数 CSD 阴影外扩（`0 18px 46px` `+130` / `0 14px 36px` `+102` / `0 4px 12px` `+34` / `0 6px 18px` `+50`）叠加非 4 倍数弹窗高度导致 Mutter 全表面双线性模糊；② GTK 4.16 默认 `gtk-font-rendering=automatic` + `hintslight`。全量将 CSD 阴影半径对齐至 `mod 4 == 0`（`48px / 40px / 14px / 20px`），在 `Aero7AppWindow` / `Aero7DialogWindow` 接入 `snap_logical_dimension(4)` 与 `Gtk.FontRendering.MANUAL` + `gtk-hint-font-metrics=true`；
  - **对称固化与 3× 放大验收**：在 `install.sh` / `uninstall.sh` 中对称接入 `~/.config/gtk-4.0/settings.ini`（含 `.aero7-backup` 回滚）与 `font-hinting='full'`；实机验证控制面板（`1032×712 → 1290×890`）与鼠标属性（`556×636 → 695×795`）均命中 `exact125=True`、`0` 警告，3× 前后对比文字与 1px 边框全线锐利。
- [x] **M17.3 底部任务栏程序图标悬停效果 1:1 Windows 7 像素校准（与 M16.2 协同）**：
  - **证据先行取证**：测量 `extracted/win7-reference` `aero.msstyles` `IMAGE_1014` 第 8/9 帧真实 RGBA 曲线，重构 `src/extension/modules/taskbar.js`（`_createTaskButton()`）：将未运行固定图标悬停（`!state.isRunning && hoverActive`）与运行态瓷砖彻底分流，消除封闭四边选中玻璃框，仅绘竖向居中渐隐的 2px 雕蚀左右微边框 + 柔和不裁切顶边的 Hot-Track 径向辉光；已运行未聚焦与聚焦激活态维持清晰三级层次；
  - **自动化守卫与部署验证**：新增 `tests/test_m17_baremetal_visual_parity.py`（8/8 通过）并同步部署物理机，`journalctl` 0 新增 JS/CSS 错误（Wayland Shell 扩展 ESM 更新将于下次重登后激活）。
- [x] **M17.4 桌面图标悬停/选中浅色框 1:1 Windows 7 正方形比例与四边等粗边框校准（`desktopIcons.js` / `displayMetrics.js` / `stylesheet.css`）**：
  - **动态近正方形比例校准**：在 `displayMetrics.js` 与 `desktopIcons.js` 为三档桌面图标新增 `tileMinH`（单行近正方形高亮框）与 `tileH`（双行上限）：小 `88×76..92`（cell `96×104`）、中 `96×88..108`（cell `104×124`，单行高宽比 `0.917`）、大 `116×108..128`（cell `124×144`）；`_createTile()` 移除强锁固定高框 `height: metrics.tileH`，改用 `min-height: tileMinH / max-height: tileH`，同步改造拖拽幽灵、落点命中、吸附预览与框选矩形读取实际瓷砖高度 `_getTileHeight()`；
  - **四边等粗 1px 细边框校准**：精修 `src/extension/stylesheet.css`（`.aero7-desktop-tile:hover` / `.selected` / `.selected:hover` / `.drop-target` / `.aero7-desktop-snap-preview`），对称化内边距（`padding: 5px 4px 5px 4px`），彻底清除造成顶边加粗的 `border-top-color` 与 `inset 0 1px 0`，改为统一四边 `1px` 细边框配合单层均匀四边内高光 `box-shadow: inset 0 0 0 1px rgba(255, 255, 255, ...)`；
  - **自动化守卫与部署验证**：在 `tests/test_m17_baremetal_visual_parity.py` 新增 `TestM174DesktopIconSquareAndUniformBorder`（11/11 全绿），全量部署物理机并通过 `verify`（`failures=0`），已留痕至 [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md)（Wayland Shell 扩展 ESM 更新将于下次重登激活）。

### M18：专项迭代（ADR-0003 全量收尾：100% 整数物理缩放锁、Win7 125% UI 逻辑基准与独立清晰字体管线） — `已完成并验收（2026-12-14，M18.1–M18.4 全量交付）`
> **实测验收摘要（[ADR-0003](docs/adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md) L10–L12）**：已全量完成 **100% 整数物理缩放锁**（禁用 `scale-monitor-framebuffer`，物理机 `gdctl show` 锁定 `Scale: 1.0`）、**Win7 125% Aero Glass UI 几何基准**（Tokens、系统主题、Shell 扩展、LogonUI 及全部 10 大原生 GTK4 应用）与 **5 档精确整数清晰字号解耦 + BYOA `Segoe UI / Microsoft YaHei / Consolas` + 分级 Hinting Fontconfig 管线**；全仓 `preflight.py --scope all --strict-i18n` 0 错 0 警、`256/256` 单元测试全绿（1 Linux 沙箱跳过），并在局域网裸金属物理机（`2560×1440 @ 74.6Hz` / `Scale: 1.0`）完成 `--with-gdm` 全量部署、`verify` (`failures=0`)、`fc-match` 分级 Hinting 核验及 2×/3× `kmsgrab` 无损像素锐度验收，详录见 [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md)。

- [x] **M18.1 10 大原生 GTK4 应用默认窗口尺寸、内部控件与局部 CSS 全量对齐 Win7 125% 逻辑基准（`src/apps/` / `src/explorer/` / `src/taskmgr/`）**：
  - 全量补齐全部 10 款原生 GTK4 应用的 Win7 125% 逻辑尺寸与控件几何：`aero7_explorer.py`（`1160×740`、`details_height=66`、`Win7NavBar(..., large=True)` 原生 125% 导航球）、`aero7_control_panel.py`（`1120×720`、`large=True`）、`aero7_taskmgr.py` / `prefs.py`（`940×640`，严守 Win10 六标签永久锁）、`aero7_photoviewer.py`（`1040×700`）、`aero7_calc.py`（`278×376` / `524×376` / `524×464`）、`aero7_notepad.py`（`860×580`）、`aero7_run.py`（`504×252`）、`aero7_snipping.py`（`348×120` / `860×580`）、`aero7_gadgets.py`（`636×348`）、`aero7_shutdown.py`（`628×310` / `90px` 横幅 / `40px` 图标 / `420px` 下拉）及 10 份外部 CSS；
  - 严守防双重缩放铁律（ADR-0003 L12）：全仓 CSS `font-size` 保持纯净 `9pt` 基准，中和 Shell `.aero7-*-125` 历史字号预乘，在控制面板「显示」与「字体」页彻底移除无级滑块、分数缩放开关与任意 `SpinButton`，收敛为 5 档精确整数清晰字号预设（`100%/12px`、`117%/14px`、`125%/15px [2K 推荐]`、`133%/16px`、`150%/18px`）+ 屏幕 100% 整数缩放锁定状态与一键复位（5 语言齐平）。
- [x] **M18.2 自动化测试守卫与回归契约全量切换至 ADR-0003（`tests/`）**：
  - 迁移全部 10 份受 ADR-0003（及 M17.1 四尺寸指针帧）影响的既有测试文件至最新契约；
  - 新增 `tests/test_m18_crisp_fonts_and_integer_scale.py`（7/7 全绿），覆盖 L10（`install.sh` 禁用分数缩放、解析 Mutter 49 `gdctl show` 锁定 100% 与 `uninstall.sh` 对称还原）、L11（Tokens / Shell / 10 大应用 125% 基准像素一致性）、L12（5 档整数 DPI/像素公式、`65-aero7-win7-fonts.conf` 与 `90-aero7-fonts.conf` 对称清理、全仓防双重 `font-size` 缩放及控制面板离散 UI 守卫）；全仓 `unittest` **`256/256` 全绿**（1 Linux 沙箱跳过）。
- [x] **M18.3 治理规范、开发文档与用户使用说明全面同步至 ADR-0003（`AGENTS.md` / `docs/` / `README.md` / `.agents/`）**：
  - 完成 `AGENTS.md` 红线 #4、`docs/DEVELOPMENT_CHARTER.md`、`docs/adr/0002-*.md`、`docs/adr/0003-*.md`、`README.md` 及 `.agents/skills/aero7-gtk4-apps/references/app-architecture.md` 的全量同步，统一指向 **ADR-0003（100% 整数缩放 + Win7 125% UI 逻辑基准 + 5 档独立清晰字号）**；
  - 明确沉淀第三方应用与低分屏使用边界：2K@100% 下浏览器默认网页缩放建议设为 `125%`、Qt 应用可按需设 `QT_SCALE_FACTOR=1.25`；`1920×1080 @ 100%` 可按需切 `ui-scale-factor=1.00` + `100% (12px)` 兼顾紧凑布局。
- [x] **M18.4 补齐 BYOA 微软雅黑 / Consolas 字体提取与物理机 100% 整数缩放实机视觉验收（`src/tools/` + 物理机实测）**：
  - 从本地 Win7 Ultimate SP1 参考机提取 `msyh.ttf` / `msyhbd.ttf` / `consola*.ttf` / `simsun.ttc` 并经 `win_asset_converter.py`（新增 `.ttc` 支持）汇总全部 15 枚 Win7 字体至 gitignored `local-assets/fonts/`；优化 `65-aero7-win7-fonts.conf` 规则优先级，物理机 `fc-match` 实测确认 `sans-serif:lang=zh-cn` 命中 `Microsoft YaHei (hintfull)` + `Segoe UI (hintfull)` + `Noto Sans CJK SC (hintslight)`、`monospace` 命中 `Consolas (hintfull)`；
  - 修正 `install.sh` 对 Mutter 49 树状 `gdctl show` 输出的解析并在局域网裸金属物理机完成 `--with-gdm` 全量部署，确认 `gdctl show` 为 **`Scale: 1.0`**、`text-scaling-factor=1.25 (120 DPI / 15px)`、`verify` `failures=0`；经 `kmsgrab` 无损采集控制面板「显示」/「字体」、资源管理器、任务管理器及任务栏/桌面图标并做 **2×/3× 像素放大验收**，中英文字形与 125% UI 比例 1:1 锐利达标，已留痕至 [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md)。

### M19–M23：Windows 7 Aero Glass 90%+ 规范驱动冲刺期（`68.52% → 74.13% → 83.77% → 92.05% → 96.19% [当前]`） — `✅ Wave 1–4 全部开发完成（2026-12-15）`
> **协同治理与已锁定范围决策（2026-12-15）**：
> - **推进节奏**：稳健逐期 **`Wave 1 (M19 ✅) → Wave 2 (M20 ✅) → Wave 3 (M21 ✅，突破 90%) → Wave 4 (M22 + M23 并发 ✅)`**，每期严格执行 **Gate 0（Win7 Oracle 取证 + 契约与枢纽预冻结）→ 3–5 路文件互斥并行 Track → Gate 1（枢纽接线收口 + 全仓预检/单测 + 覆盖率刷新）**；
> - **范围锁定**：`TB-05` 在 M20 交付**底/顶双边停靠 + 自动隐藏 + 小图标模式 + 锁定/解锁多行调高**（左/右竖向任务栏拆出后置）；新增原生弹窗统一挂载于 `src/apps/controlpanel/dialogs/` 与 `src/apps/common/`（仅 `fontview` 暴露独立 CLI 包装器 `aero7-fontview` 与字体 MIME 关联）；
> - **实时量化验收**：每期完成后同步更新 [docs/win7_aero_matrix.json](docs/win7_aero_matrix.json) 并运行 `python .agents/skills/aero7-deploy-verify/scripts/win7_coverage_report.py --strict`（实测达 **`96.19%`**）。

#### M19：DWM 特效完备、全量 Win7 快捷键与 `Win+P` 投影玻璃浮层（实测 `68.52% → 74.13%`，`+5.61 pt`，`dwm_effects` 达 `97.00%`） — `✅ 已完成并同步物理机（2026-12-15）`
- [x] **M19.1（Track M19-A：`DWM-03 / DWM-04 / DWM-06`）**：在 `aeroEffects.js` / `windowGlass.js` / `aeroPeek.js` 补齐窗口最大化/还原 `size-change` 195ms DWM 弹性玻璃过渡动画与 `_sizeChangingActors` 同步、上下边缘双击垂直拉伸（Aero Stretch，`set_maximize_flags` GNOME 49 / `maximize` 47–48 兼容）与 `Win+Down` 二段行为（先还原、再最小化）、以及 `Win+Space` 键盘 Aero Peek 透视桌面与最小化窗缩略图实体克隆预览。
- [x] **M19.2（Track M19-B：`DWM-07 / DWM-08 / DWM-10`）**：升级 `flip3d.js`（支持按住 `Super+Tab` 松开提交 + 独立 `Win+Ctrl+Tab` 驻留）与 `altTabSwitcher.js`（接管 `cycle-windows`/`cycle-windows-backward` 实现 `Alt+Esc` 瞬时 Z-Order 轮换）；新建独立 `src/extension/modules/win7Shortcuts.js` 集中承载 `Win+1..9`（含 Shift/Ctrl/Alt）、`Win+T`、`Win+B`、`Win+Home`、`Win+D`、`Win+M`/`Win+Shift+M`、`Win+Pause`、`Win+G`，并经 `taskbar.js` 与 `extension.js` 完成零泄漏对称接线。
- [x] **M19.3（Track M19-C：`DWM-09` & 回归守卫）**：对照 Win7 Oracle 真源（`DisplaySwitchUIWnd` `882×186px @ 125%`）新建 `src/extension/modules/displaySwitchFlyout.js` 实现 1:1 `Win+P` 4 卡片毛玻璃居中浮层（Cairo 矢量图标 + Mutter `DisplayConfig` D-Bus 异步查询/切换 + 5 语言 `winp.*` 文案 + `.aero7-winp-*` 纯 `9pt` 单阴影 CSS）；新建 `tests/test_m19_dwm_and_shortcuts.py`（14/14，含 Node.js ESM 真运行时测试）并同步裸金属物理机通过 `verify` (`failures=0`)。

#### M20：任务栏 Superbar 深度交互、进度/角标/提醒、原生 3 标签属性与经典气球通知（实测 `74.13% → 83.77%`，`+9.64 pt`） — `✅ 已完成（2026-12-15）`
- [x] **M20.1（Track M20-A：`TB-03 / TB-06 / TB-07`）**：新建 `shared/taskbarLauncherEntry.js`（`Unity.LauncherEntry` 绿/黄/红/不定态进度条与计数角标 + `demands-attention` 橙色闪烁）、`shared/mprisThumbnailBar.js`（缩略图 MPRIS 控制栏）、`shared/iconDominantColor.js`（图标像素主色提取）及 `aeroPeek.js` 超 6 窗竖排文本列表回退。
- [x] **M20.2（Track M20-B：`TB-08 / TB-09` 菜单侧）**：升级 `shared/taskbarJumpList.js` 支持 `recently-used.xbel` 最近文档、`.desktop Actions` 任务段、单条目固定，以及任务栏右键层叠/堆叠/并排窗口与锁定任务栏。
- [x] **M20.3（Track M20-C：`TB-12 / SM-07`）**：新建 `shared/balloonTip.js`（托盘区尖角语音气球通知）与 `shared/wallpaperSlideshow.js`（壁纸幻灯片定时轮换引擎），桌面右键补齐「屏幕分辨率」「粘贴」「下一个桌面背景」。
- [x] **M20.4（Track M20-D：`TB-09 / SM-05 / TB-12` 弹窗侧 + Gate 1 `TB-02 / TB-04 / TB-05`）**：新建 `controlpanel/dialogs/taskbar_props_dialog.py` 原生 3 标签「任务栏和「开始」菜单属性」（含 3 态通知区域图标管理）；收口期在 `taskbar.js` 落地 3 层右缘叠片、按钮拖拽重排、底/顶双边停靠、自动隐藏、小图标与锁定多行调高（左/右竖排后置）及上拉 Jump List 手势。

#### M21：Win32 控件动效精修、公共原语补全与开始菜单深度交互（实测 `83.77% → 92.05%` 🎯 突破 90%，`+8.28 pt`） — `✅ 已完成（2026-12-15）`
- [x] **M21.1（Track M21-A：`CTL-02 / CTL-03 / CTL-04 / CTL-05 / CTL-06`）**：按 `win7_uxtheme.json` 实测毫秒值（`225/1000/635/1275/750ms`）落地默认按钮 2000ms 蓝色脉冲呼吸动画、Win7 浅渐变 `#767676` Tooltip、`1px dotted` 焦点虚线框、GTK3 进度条扫光与 `.paused`/`.error` 态、通用 `searchentry`/GTK3 ComboBox/步进滚动条与 `filechooser` 样式。
- [x] **M21.2（Track M21-B：`CTL-07 / CTL-08`）**：新建 `common/aero7_dialogs.py`（完整 `Aero7TaskDialog` 含 CommandLink/详情展开/验证框 + `Aero7AboutWindowsDialog (winver)`）与 `common/aero7_controls.py`（`Win32SplitButton`/`Win32ComboBox`/`Win32MenuBarController`）；升级 `Win32MenuPopover` 全键盘导航/助记符/对角移动宽限与 `Alt+Space` 系统菜单。
- [x] **M21.3（Track M21-C：`SM-02 / SM-03 / SM-04`）**：新建 `shared/startMenuTree.js` 实现开始菜单「所有程序」分类折叠文件夹树、条目右键菜单、独立固定列表/频率 MFU/拖拽固定/新程序淡橙高亮，以及搜索匹配词 Pango 加粗高亮与直接运行命令。
- [x] **M21.4（Track M21-D：`APP-09` & M21 测试）**：修复 `aero7_run.py` `mmsys.cpl` 指向原生声音弹窗，补齐 `main.cpl`/`services.msc`/`msconfig`/`resmon`/`fonts`/`dpiscaling`/`shell:*` 别名、`%VAR%` 展开、`Ctrl+Shift+Enter` 提权运行与 `winver` 接线。

#### M22：文件资源管理器与任务管理器（Win10 锁）日用深度交互收口（实测 `92.05% → 93.42%`，`+1.37 pt`） — `✅ 已完成（2026-12-15）`
- [x] **M22.1（Track M22-A：`APP-02`）**：Explorer 补齐偏好/列宽持久化、`Ctrl+Z/Y` 撤销重做栈、异步递归搜索与地址栏绿条、内联 F2 重命名、驱动器右键、多选聚合属性、Details 框选、原生 `Open With` / `Send To` 与全套快捷键。
- [x] **M22.2（Track M22-B：`APP-03`）**：TaskMgr（严守 Win10 六标签永久锁）修复 `Hide when minimized` 与经 `org.aero7.ShellBridge` D-Bus 实现 Wayland 原生 `Always on top`、补齐列头「选择列」、内存/磁盘/网络独立数值/百分比切换、性能/服务底链与完整键盘助记符。

#### M23：控制面板去 GNOME 外跳化与 7 大经典附件终极打磨（实测 `93.42% → 96.19%`，`+2.77 pt`） — `✅ 已完成（2026-12-15）`
- [x] **M23.1（Track M23-A：`APP-05 / TB-11`）**：新建原生 `timedate_dialog.py`、`keyboard_dialog.py`、`fontview_dialog.py`（含 `aero7-fontview` 包装器与 `.ttf/.otf/.ttc` MIME 对称注册）、显示页原生 `gdctl` 分辨率/刷新率切换（锁定 `--scale 1`）、`intl.cpl` 持久化及任务栏时钟飞出链接与月/年/十年三级缩放。
- [x] **M23.2（Track M23-B：`APP-06 / APP-10 / APP-12`）**：PhotoViewer 修复 `Ctrl+C` 复制图像纹理、补动态 GIF/EXIF/设为壁纸/幻灯片菜单/旋转保存提示；Snipping 补未保存关闭确认/打印/发送截图/隐藏提示与凿尖画笔；Shutdown 补收起态下拉首字母快选（`S/R/L/U`）。
- [x] **M23.3（Track M23-C：`APP-07 / APP-08 / APP-11`）**：Calc 补 `Alt+4` 统计模式/科学程序员全快捷键/历史编辑/持久化；Notepad 补 `.LOG` 自动时间戳与 `Win32MenuPopover` 编辑器右键；Gadgets 补透明度/置顶/Wayland 坐标 `org.aero7.ShellBridge` 持久化/时钟 8 表盘与选项弹窗。

#### M24：裸金属双机实测静态、光学与 60fps 动效 1:1 复刻精修 — `✅ 已完成并在裸金属重登复验（2026-12-15）`
> **立项依据**：完成 M19–M23 全量部署并在裸金属物理机自主注销/经 GDM Win7 LogonUI 重新登录后，对照 Windows 7 Ultimate SP1（`2560×1440 @ 125%`）完成 14 组无损静态场景、2×/3× 像素局部放大及 6 组 60fps 双机 Filmstrip 审计，收敛出以下 7 项明确可执行的视觉、光学与动效差距并全量落地：
- [x] **M24.1（开始菜单新程序高亮去误报 & 实时 5 语言应用名）**：修复 `startMenuTree.js` 刚部署即把内置 `org.aero7.*` 应用标橙的问题（引入 `baselineMs` 基准与内置系统应用排除，且 `startMenu.js` 仅对非固定真实新装应用高亮），并新增 `resolveLocalizedAppName()` 按 `theme-language` 动态读取 `.desktop` 的 `Name[zh_CN/zh_TW/ja/ko]` 消除左栏英文/右栏中文混排；将 `.aero7-start-new-program` 调柔至 Win7 淡香槟金（`#fffaf0 → #fee9bd`）。
- [x] **M24.2（`Win+P` 玻璃外框、卡片高度、分隔线与淡入时长 1:1 校准）**：对照 `win7_win-p.png` 将 `displaySwitchFlyout.js` 外框增厚至 Win7 `10px` 透亮毛玻璃（`FRAME_PAD_96DPI=8.0`）、默认隐藏底部提示文案释放 4 张竖卡片完整高度、增补卡片间 `#d6dde6` 1px 竖向细分隔线与更大 `104×64` Cairo 图标，选中卡渐变调至 `#e3f0fd → #b7d6f5`，弹出时长收紧至 `80ms`。
- [x] **M24.3（光学毛玻璃 & 开始菜单比例精修）**：对照 `win7_optics_report.json` 与 3× 局部对比图，柔和化 `glassShader.js` 任务栏顶边 1px 白色内高光（`0.58` 混色 / `0.36` 透明度），提升开始菜单/飞出玻璃蓝宝石通透度（去灰暗泥感），并将开始菜单头像外框调至 Win7 `73px`、壳高 `590px`、时钟飞出外框扩至 `8px`。
- [x] **M24.4（动效时长 & 原生弹窗细节收口）**：收紧开始菜单开关淡入至 `75ms`、`aeroEffects.js` 最大化/还原至 `175ms` 对齐 Win7 DWM 节奏；修复 `timedate_dialog.py` 日期星期名 5 语言本地化（消除 `(Tuesday)`）与 `aero7_dialogs.py` `winver` 在 `WAYLAND_DISPLAY` 下准确识别 `GNOME 49 (Wayland)`。

---

## 五、活跃并行工作轨道（M19–M23 零冲突分轨矩阵）

> 历史 M1–M14 已收口并行分轨表见 [docs/ROADMAP_ARCHIVE.md#historical-tracks](docs/ROADMAP_ARCHIVE.md#historical-tracks)；M16–M18 已全量完结收口（详见上文与变更历史）。  
> **枢纽文件串行红线**：`gschema.xml`、`extension.js`、`i18n.js`、`stylesheet.css`、`aero7-tokens.json`、`aero7_window.py`、`build.py`/`install.sh`、`ROADMAP.md` 由协调者在 **Gate 0 预冻结** 与 **Gate 1 统一接线**，严禁并发 Track 同时修改。

| 阶段 | 并行轨道 | 独占修改/新建文件边界 | 对应条目与验收要点 |
| :--- | :--- | :--- | :--- |
| **Wave 1: M19（已收口）** | **Track M19-A（DWM 动效与 Snap/Peek）** | `src/extension/modules/aeroEffects.js`、`src/extension/modules/aeroPeek.js`、`src/extension/modules/windowGlass.js` | `DWM-03 / DWM-04 / DWM-06`（已完成）：最大化 `size-change` 玻璃过渡、垂直拉伸、`Win+Down` 二段最小化、`Win+Space` Peek 与最小化窗预览 |
| **Wave 1: M19（已收口）** | **Track M19-B（切窗与全局快捷键总线）** | `src/extension/modules/win7Shortcuts.js`（新建）、`src/extension/modules/flip3d.js`、`src/extension/modules/altTabSwitcher.js`、`src/extension/modules/desktopMode.js` | `DWM-07 / DWM-08 / DWM-10`（已完成）：Flip 3D 按住释放与 `Win+Ctrl+Tab`、`Alt+Esc` 轮换、`Win+1..9/T/B/Home/D/M/Pause/G` 全局键绑与零泄漏清理 |
| **Wave 1: M19（已收口）** | **Track M19-C（`Win+P` 投影浮层与测试）** | `src/extension/modules/displaySwitchFlyout.js`（新建）、`tests/test_m19_dwm_and_shortcuts.py`（新建） | `DWM-09`（已完成）：1:1 `882×186px @ 125%` 4 卡片毛玻璃浮层、Mutter `DisplayConfig` D-Bus 切换与 M19 全项单元测试（14/14） |
| **Wave 2: M20** | **Track M20-A（进度/提醒/MPRIS/主色）** | `src/extension/modules/shared/{taskbarLauncherEntry,mprisThumbnailBar,iconDominantColor}.js`（新建）、`src/extension/modules/aeroPeek.js` | `TB-03 / TB-06 / TB-07`：`LauncherEntry` 进度角标与橙色闪烁、MPRIS 缩略图栏、图标主色提取、超 6 窗列表回退 |
| **Wave 2: M20** | **Track M20-B（Jump List 与窗口排列）** | `src/extension/modules/shared/taskbarJumpList.js` | `TB-08 / TB-09`：最近文档/Tasks/单项固定、层叠/堆叠/并排窗口、锁定任务栏 |
| **Wave 2: M20** | **Track M20-C（气球通知与壁纸幻灯片）** | `src/extension/modules/shared/{balloonTip,wallpaperSlideshow}.js`（新建）、`actionCenterFlyout.js`、`desktopIcons.js` | `TB-12 / SM-07`：尖角 Balloon Tip、壁纸幻灯片引擎、桌面右键分辨率/粘贴/下一张壁纸 |
| **Wave 2: M20** | **Track M20-D（原生任务栏属性 & 测试）** | `src/apps/controlpanel/dialogs/taskbar_props_dialog.py`（新建）、`pages/home_pages.py`、`tests/test_m20_*.py`（新建）；Gate 1 收口 `taskbar.js` | `TB-09 / SM-05 / TB-02 / TB-04 / TB-05`：原生 3 标签属性弹窗 + 3 层叠片、拖拽重排、底/顶停靠、自动隐藏、小图标、锁定多行调高 |
| **Wave 3: M21** | **Track M21-A（Win32 控件 CSS 与动效）** | `src/themes/{gtk-4.0,gtk-3.0,gnome-shell}/*.tmpl`、`src/apps/common/aero7_chrome.css` | `CTL-02..06`：默认按钮蓝光呼吸脉冲、Tooltip、焦点虚线框、GTK3 进度条与黄/红态、FileChooser |
| **Wave 3: M21** | **Track M21-B（公共 Win32 对话框与原语）** | `src/apps/common/{aero7_dialogs,aero7_controls}.py`（新建）、`aero7_window.py`（Gate 1 收口） | `CTL-07 / CTL-08`：完整 `TaskDialog`/`winver`/`SplitButton`/`ComboBox`/`MenuBarController`、`Win32MenuPopover` 键盘导航与 `Alt+Space` |
| **Wave 3: M21** | **Track M21-C（开始菜单树/右键/搜索）** | `src/extension/modules/shared/startMenuTree.js`（新建）、`src/extension/modules/startMenu.js` | `SM-02 / SM-03 / SM-04`：所有程序文件夹树、右键菜单、独立置顶/MFU/新程序高亮、搜索加粗高亮与直接运行 |
| **Wave 3: M21** | **Track M21-D（Run 升级与 M21 测试）** | `src/apps/run/aero7_run.py`、`tests/test_m21_*.py`（新建） | `APP-09`：修 `mmsys.cpl`、补全别名与 `%VAR%`、`Ctrl+Shift+Enter` 提权、接入 `winver` |
| **Wave 4: M22+M23** | **Track M22-A/B + Track M23-A/B/C（5 轨并发）** | `src/explorer/`、`src/taskmgr/`、`src/apps/controlpanel/dialogs/{timedate,keyboard,fontview}_dialog.py`、`src/apps/{photoviewer,snipping,shutdown,calc,notepad,gadgets}/` | `APP-02/03/05..12 / TB-11`：10 大原生应用日用深度交互、去 GNOME 外跳化与 `fontview` 字体查看安装全收口 |

---

## 六、路线图维护与近期变更记录

- **更新时机**：任何里程碑条目完成、拆分或新增重大需求时，执行会话必须在收尾阶段同步勾选状态并简要记录于下表；更早的 Wave 12 之前变更记录（`v1.8.0 / M14` 至首期基线 `9116b8e`）已完整归档至 [docs/ROADMAP_ARCHIVE.md#historical-changelog](docs/ROADMAP_ARCHIVE.md#historical-changelog)。
- **近期变更历史（M19、M18、M17、M16 & Wave 12）**：
  - `2026-12-15 (M24 裸金属全量部署、自主注销重登与 Win7 双机静态/60fps 动效审计精修收官)`：在局域网裸金属物理机完成 M19–M23 全量 `--with-gdm` 部署并优雅注销桌面会话、抓拍验证真实 GDM Win7 LogonUI 后自主重登激活全部新版 Wayland ESM 模块（`org.aero7.ShellBridge` 在线、`Scale: 1.0`、5 项在线宿主服务零中断）；对标 Win7 SP1（`2560×1440 @ 125%`）完成 14 组静态场景、2×/3× 像素局部放大与 6 组 60fps 双机 Filmstrip 审计，并立即立项执行 **M24（M24.1–M24.4）**：① 清零开始菜单刚部署时的 6 项橙色新程序误报并实现 `resolveLocalizedAppName()` `.desktop` 5 语言实时中文应用名对齐；② 将 `Win+P` 浮层升级至 10px 透亮毛玻璃外框 + 4 张全高卡片 + 竖向细分隔线 + 80ms 淡入（`within_8px` 像素一致率 `+10.15 pt`，60fps 实测活跃时长 `16.7ms` 对齐 Win7 `25.3ms`）；③ 柔和化任务栏顶边 1px 白色内高光、提升开始菜单/飞出玻璃蓝宝石通透度并校准 73px 头像/590px 菜单高/8px 时钟飞出框；④ 收紧开始菜单（75ms）与最大化/还原（175ms）动效，修复 `timedate.cpl` 星期名 5 语言本地化与 `winver` `WAYLAND_DISPLAY` 会话探测；同步物理机再次重登复验 `verify` `failures=0`、`journalctl` 0 错 0 警，详录见 [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md)。
  - `2026-12-15 (Wave 2–4 M20–M23 全量多轨并发收口：Win7 Aero Glass 有效覆盖率 74.13% → 96.19%，348/348 单测全绿)`：按 Gate 0/1 稳健逐期完成 **Wave 2 (`M20`)**、**Wave 3 (`M21`)** 与 **Wave 4 (`M22 + M23`)** 共 13 条零冲突并行轨道：① **M20** 落地 `taskbarLauncherEntry.js` / `mprisThumbnailBar.js` / `iconDominantColor.js` / `balloonTip.js` / `wallpaperSlideshow.js`、Jump List XBEL/Tasks/单条目固定、窗口层叠/堆叠/并排排列、3 层叠片/拖拽重排/底顶停靠/自动隐藏/小图标/多行调高及原生 3 标签 `taskbar_props_dialog.py`（覆盖率 `83.77%`）；② **M21** 按 Win7 `UxTheme.dll` 毫秒实测落地 2000ms 默认按钮蓝光脉冲呼吸、Win7 浅灰渐变 Tooltip、焦点虚线框、GTK3 进度条扫光与 `.paused/.error`、公共 `aero7_dialogs.py`（`Aero7TaskDialog` / `winver`）与 `aero7_controls.py`、`startMenuTree.js` 分类折叠树/6 项右键/独立置顶与 72h 新程序高亮/Pango 加粗搜索及 `aero7_run.py` 别名提权升级（覆盖率 **`92.05%` 🎯 突破 90%**）；③ **M22+M23** 落地 `org.aero7.ShellBridge` Wayland 窗口管理 D-Bus 桥接、Explorer 偏好持久化/撤销栈/递归绿条搜索/内联 F2/`open_with_dialog.py`/多选属性、TaskMgr Win10 锁内 `Always on top`/`Hide when minimized` SNI/选择列/多维百分比、原生 `timedate_dialog.py`/`keyboard_dialog.py`/`fontview_dialog.py`（含 `aero7-fontview` 对称安装与 MIME）、时钟飞出三级日历缩放与 7 大经典附件终极打磨（覆盖率跃升至 **`96.19%`**，`missing=0`，全仓 `preflight.py --strict-i18n` 0 错 0 警、`348/348` 单元测试全绿）。
  - `2026-12-15 (建立 Win7 90% 覆盖率规范矩阵 + 静态/动态/光学 Oracle 闭环 + Wave 1 M19 三轨并行收口：覆盖率 68.52% → 74.13%)`：① 落地 [docs/win7_aero_matrix.json](docs/win7_aero_matrix.json)、[docs/WIN7_AERO_COVERAGE_MATRIX.md](docs/WIN7_AERO_COVERAGE_MATRIX.md) 与 `win7_coverage_report.py`，将 Aero7 主套件按官方 WUXG/DWM/Win7 手册拆为 6 大域 57 有效项（+4 平台边界）并冻结 M19–M23 冲刺路线图；② 落地零第三方依赖的 Win7 Oracle（`win7_oracle.cs`）、纯 stdlib 图像对比/Filmstrip/玻璃光学反演分析器（`visual_diff.py`）与 `remote_ops.ps1` 60fps 裸金属动态采集闭环，实测直读 Win7 `UxTheme.dll` 毫秒过渡（PushButton `225/1000/150/1000ms`）与 DWM Active/Backdrop 光学反演（$\alpha \approx 0.258 / 0.075$、$\sigma \approx 3.45 / 2.8\text{ px}$）；③ 按 Gate 0 契约（[docs/M19_DWM_SHORTCUTS_CONTRACT.md](docs/M19_DWM_SHORTCUTS_CONTRACT.md)）三轨零冲突并行交付 **M19（M19.1–M19.3）**：最大化/还原 195ms DWM 玻璃过渡、垂直拉伸与 `Win+Down` 二段最小化、`Win+Space` Aero Peek 与最小化窗实体预览、Flip 3D 按住释放与 `Win+Ctrl+Tab`、`Alt+Esc` 瞬时 Z-Order 轮换、`win7Shortcuts.js` 全套 `Win+1..9/T/B/Home/D/M/Pause/G` 以及 1:1 `882×186@125%` `displaySwitchFlyout.js` (`Win+P` + Mutter `DisplayConfig` D-Bus)；④ 新增 `tests/test_win7_oracle_and_coverage.py`（4/4）与 `tests/test_m19_dwm_and_shortcuts.py`（14/14），全仓 `preflight.py --strict-i18n` 0 错 0 警、`js_outline.py --check` 27/27 JS 全绿、同步裸金属物理机 `verify` `failures=0`（Wayland Shell 扩展 ESM 更新于下次会话重登激活），覆盖率跃升至 **`74.13%`**（`dwm_effects` 达 **`97.00%`**）。
  - `2026-12-14 (M17.4 与 M18 四轨并行收口：桌面图标正方形等粗边框校准 + 10 大 GTK4 应用与 9 份 Skill/治理文档深度精修 + 物理机 2K@100% 实机验收)`：并行完成 **M17.4（`Track Fix-4`）** 与 **M18 深度精修（`Track ADR3-1/2/3`）** 并完成裸金属物理机全量 `--with-gdm` 部署与实机验收：① 桌面图标三档升级动态近正方形高亮框（小 `88×76` / 中 `96×88` / 大 `116×108`，双行展开无裁切），去除 `border-top-color` 与 `inset 0 1px 0` 改用均匀四边 `1px` 细边框 + 单层 `inset 0 0 0 1px` 内高光；② 审计并精修全部 10 款原生 GTK4 应用与共享框体（20 文件），清零 14 处 `9.1–9.6pt` 防双重缩放残项、对齐 Explorer/ControlPanel/TaskMgr/Run/PhotoViewer/Calc/Snipping 125% 细节几何与 `mod 4 == 0` 弹窗阴影；③ 新增 `tests/test_adr0003_integer_scale_and_crisp_fonts.py`（6/6）与 `TestM174DesktopIconSquareAndUniformBorder`（3/3），并同步 9 份治理与 Skill 文档至 ADR-0003 L10–L12；④ 全仓 `preflight.py --strict-i18n` 0 错 0 警、`265/265` 单元测试全绿（1 Linux 跳过），物理机 `verify` `failures=0`、15 枚 BYOA 字体全量就位、4 场景 `kmsgrab` 2×/3× 放大像素锐度验收通过并留痕至 `docs/PERFORMANCE_LOG.md`。
  - `2026-12-14 (M18 全量收口：ADR-0003 100% 整数物理缩放锁、Win7 125% UI 几何基准与独立清晰字体管线实机验收)`：完成 **M18.1–M18.4** 并在局域网裸金属物理机（`2560×1440 @ 74.6Hz` / **`Scale: 1.0`**）全量 `--with-gdm` 部署与实测收口：① Tokens、系统主题、Shell 扩展（`taskbar-height=50` / `ui-scale-factor=1.25`，中和 `.aero7-*-125` 字号防双重缩放）、LogonUI 及全部 10 大原生 GTK4 应用全量对齐 Win7 125% 逻辑尺寸；② 控制面板「显示」与「字体」页彻底移除无级滑块、分数缩放开关与任意 `SpinButton`，锁定仅开放 5 档精确整数清晰字号（`100%/12px`、`117%/14px`、**`125%/15px` [2K 推荐]**、`133%/16px`、`150%/18px`）+ 屏幕 100% 整数锁定状态与一键复位；③ 提取本地 BYOA 15 枚 Win7 字体（`segoeui*`/`msyh*`/`consola*`/`simsun.ttc`），优化净室 `65-aero7-win7-fonts.conf`（`fc-match` 实测确认中文走 `Microsoft YaHei (hintfull)` + `Segoe UI (hintfull)`、等宽走 `Consolas (hintfull)`、开源回退 `Noto Sans CJK SC (hintslight)`）并修正 `install.sh` Mutter 49 `gdctl show` 解析锁定 `Scale: 1.0`；④ 新增 `tests/test_m18_crisp_fonts_and_integer_scale.py`（7/7）并完成全仓测试与文档同步，`preflight.py --strict-i18n` 0 错 0 警、`256/256` 单元测试全绿、物理机 `verify` `failures=0` 且 2×/3× `kmsgrab` 无损像素锐度验收通过，已留痕至 `docs/PERFORMANCE_LOG.md`。
  - `2026-12-14 (新增 M18：ADR-0003 100% 整数物理缩放锁、Win7 125% UI 逻辑基准与清晰字体管线 4 项收尾任务)`：正式将 [ADR-0003](docs/adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)（L10–L12）纳入路线图永久架构设计锁表（取代 ADR-0002 L6），并在 **M18** 下增补 4 项待启动收尾任务（**`M18.1`–`M18.4`**）与 3 条零冲突并行轨道（`Track ADR3-1 / ADR3-2 / ADR3-3`）：涵盖 10 大原生 GTK4 应用默认窗口与内部控件 125% 基准对齐、自动化测试守卫切换至 ADR-0003、治理文档与使用边界同步，以及本地 BYOA 微软雅黑/Consolas 提取与物理机 `2560×1440 @ 100%` 整数缩放 3× 无损抓图验收。
  - `2026-12-14 (M16 渲染管线重构、动作特效丝滑度与性能深度优化全量验收)`：完成 **M16.1–M16.5** 并直接在局域网裸金属物理机（`2560×1440 @ 74.6Hz` / NVIDIA GTX 750 Ti）完成 `--with-gdm` 部署与实测验收：① `glassShader.js` 全部 3 类着色器迁至类级 `vfunc_get_static_shader_source()` + 信号脏标记 `_resolveTargetMetrics()`，实测 Mutter-17 批量实例化 180 对象 0 告警，清零全扩展 `background-size: cover` CSS 告警；② `startMenu.js`/`aeroPeek.js` 常驻池化复用、`taskbar.js` 纯 GPU `hotTrackSprite` 与 P2 空桌面 `Shell.BlurMode.ACTOR` 预模糊壁纸静态缓存、`flip3d.js` 零解码 `Clutter.Clone`；③ `windowGlass.js` 拖拽/缩放自适应模糊降载与轻缩放镜像同步，协同 `aeroEffects.js` 统一 Win7 DWM 窗口动画；④ `install.sh`/`uninstall.sh` 硬件 Vulkan 感知的对称 `90-aero7-gsk.conf` 护栏（物理机自动保留原生 NVIDIA Vulkan）与 `docs/PERFORMANCE_TUNING.md`；新增 `tests/test_m16_performance_and_motion.py`（12/12 全绿），物理机 `verify` `failures=0` 并留痕至 `docs/PERFORMANCE_LOG.md`。
  - `2026-12-14 (M17 增补 M17.4：桌面图标悬停/选中浅色框正方形比例与等粗边框 1:1 校准)`：基于实机桌面图标悬停对比 Windows 7 的视觉反馈，在 **M17** 下新增待启动项 **`M17.4`** 与并行轨道 **`Track Fix-4`**，记录并定位两大根因——`displayMetrics.js` 三档固定竖长方形预设（`80×90 / 92×112 / 112×132`）配合 `desktopIcons.js` 固定高度锁导致悬停框高大于宽，以及 `stylesheet.css` `.aero7-desktop-tile:hover/.selected` 叠加仅顶边 `inset 0 1px 0` 内高光导致上边框视觉明显偏粗，明确正方形/近似正方形几何重构、四边等粗边框校准与物理机 `kmsgrab` 1:1 验收方案。
  - `2026-12-14 (M17 物理机 2K@125% 视觉与交互保真精修全项收口)`：完成 **M17.1–M17.3** 并直接在局域网裸金属物理机（`2560×1440 @ 74.6Hz`、`125%` 缩放）完成实测验真与台账留痕：① 开源 + BYOA 双轨补齐 `Aero7-Cursors-Large` 与 `Aero7-Cursors-XL`（45 规范指针 / 339 XCursor 文件、4 尺寸 `24/32/48/64px`）并接入控制面板 5 语言鼠标属性与 GDM 对称安装/卸载；② 根治 125% 分数缩放 GTK4 模糊——全量修正 CSD 阴影至 `mod 4 == 0`（`48/40/14/20px`）、`Aero7AppWindow`/`Aero7DialogWindow` 引入 4px 逻辑网格对齐与 `Gtk.FontRendering.MANUAL`、`install.sh`/`uninstall.sh` 对称接入 `gtk-4.0/settings.ini` 与 `font-hinting='full'`，实机 `WAYLAND_DEBUG=client` 验证控制面板（`1032×712`）与鼠标属性（`556×636`）均命中 `exact125=True` 且 3× 放大文字全线锐利、0 告警；③ 参照 `aero.msstyles` `IMAGE_1014` 重构 `taskbar.js` 未运行固定图标悬停为隐约竖向渐隐左右微边框 + 柔和 Hot-Track 光晕；新增 `tests/test_m17_baremetal_visual_parity.py`，核心回归 90/90 全通过、`preflight.py --strict-i18n` 0 错 0 警。
  - `2026-12-14 (弃用 AlmaLinux 虚拟机，全仓开发与实测统一切换至局域网裸金属物理机)`：正式停用 AlmaLinux VMware 测试虚拟机，将局域网裸金属物理机（AlmaLinux 10.3 `6.12.0-264.25.1` + NVIDIA GTX 750 Ti `580.178.04` + `2560×1440@74.6Hz` Wayland）确立为唯一 AlmaLinux 开发与实测目标环境（保留 Windows 7 参考虚拟机用于视觉真源对比）；升级 `.agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1` 原生支持物理机 `ffmpeg -f kmsgrab` 无弹窗零损 `2560×1440` 抓图，并同步更新 `DEVELOPMENT_CHARTER.md`、`PERFORMANCE_LOG.md` 与 `ROADMAP.md`。
  - `2026-12-14 (新增 M17 物理机 2K@125% 实测视觉与交互保真精修专项)`：基于裸金属物理机（`2560×1440 @ 74.6Hz`、Wayland `125%` 缩放）首轮真机实测反馈，在路线图中正式增补 **M17（M17.1–M17.3）** 及三路并行轨道（`Track Fix-1 / Fix-2 / Fix-3`）：① 补齐 `Windows Aero（大）（系统方案）` 与 `Windows Aero（特大）（系统方案）` 开源 + BYOA 双轨 XCursor 主题及控制面板注册；② 排查并根治 `125%` 分数缩放下控制面板/鼠标属性等 GTK4 窗口文字模糊（`gtk-hint-font-metrics` / 抗锯齿与 Hinting / GSK 后端 / Cairo 缩放审计）；③ 对照 Win7 真机 1:1 重构 `taskbar.js` 任务栏悬停效果（未运行图标悬停仅显隐约左右边框与 Hot-Track 光晕，彻底消除误显选中框问题，并与 `M16.2` 协同推进）。
  - `2026-12-14 (Wave 12 Phase 3 落地，Wave 12 全四阶段圆满收官)`：完成 **Wave 12 Phase 3（Track P3-A 至 P3-D）** 四路零冲突并行收口，落地字节级确定性 `build_release.py`（`SOURCE_DATE_EPOCH` 双次哈希一致）与 `docs/RELEASE_NOTES_v1.8.md`、GDM `.aero7-backup.meta` 跨版本升级防护与 `favorite-apps` 保留恢复、多语言与大小写不敏感 BYOA、扩展 `preflight.py`（`bash -n`/15 份独立 CSS/`{placeholder}` 校验）与 `remote_ops.ps1`、新建三工程全覆盖 `.github/workflows/ci.yml`、新增 `test_wave12_phase3_runtime_and_ci.py`（22 项测试覆盖 7 大经典附件运行期与真实 POSIX 非 root 安装/卸载沙箱），并完成 `README.md`、`docs/ROADMAP_ARCHIVE.md`（`ROADMAP.md` 瘦身 73.5%）与 `app-architecture.md` 对齐；全仓 **375 项 Python 测试 + 14 项 Linux C11 测试 + 真 `liblua-5.4.so` + AlmaLinux 10.3 虚拟机非 root 沙箱与 `verify`** 全绿收官。
  - `2026-12-14 (Wave 12 Phase 2 落地：六大巨石模块化拆解 + 单源 Token/CSS 收敛 + 37 枚缺失开源图标 + 伴生子项目深化)`：完成 **Wave 12 Phase 2（Track P2-A 至 P2-F）** 六路零冲突并行重构，收口单源 `aero7_tokens.css` 与 `_logon-shared.css.tmpl`、收敛 GTK4 样式至 `810/812/815` 三级并根除 `apps/common` 3× 冗余拷贝（本地全量构建缩至 ~1.95s）；拆分 `logonCore.js`（6 模块）、`trayExtrasFlyout.js`/`taskbar.js` 共享层、控制面板（20 模块、清零 27.3 KB 内联 CSS）、资源管理器（4 模块、删 375 行死代码、接入原生拖放与新窗口模式）、`generate_assets.py`（4 模块、删 436 行死代码、补齐 95/95+`aero7-cp-defaults` 图标与三尺寸 `hand2` 光标）以及 `potplayer-linux`/`wgestures-linux` 深度升级；全仓 4 套测试 353/353 全绿，通过 747 文件纯净室发版演练与 AlmaLinux 10.3 虚拟机（`2560×1440 @ 1.25×`）全量部署及 15/15 CSS + 4 场景实机验收。
  - `2026-12-14 (Wave 12 Phase 1 落地：ADR-0002 方案 A 100% 96-DPI 基准迁移 + 全栈主线程异步化)`：完成 **Wave 12 Phase 1（Track P1-A 至 P1-E）** 五路零冲突并行重构，全套 Design Tokens（521 项）、GTK4/GTK3/Shell/GDM 主题、Shell 扩展（`taskbar-height=40` / `ui-scale-factor=1.00`）、LogonUI 与 10 大原生 GTK4 应用统一回归 100% Win7 96-DPI 逻辑基准，根除 2K@1.25× 下的 `1.5625×` 双重放大与 1080p/1366×768 溢出；全面消除 Shell/GTK4 主线程同步阻塞（接入 `Gvc`/`UPowerGlib`/`PowerProfiles` D-Bus、异步 `Gio.File`、TaskMgr 后台采样线程、ControlPanel 惰性建页、Explorer 异步计数与系统剪贴板、Shutdown 异步执行、Gadgets/PhotoViewer/Snipping 静态与离屏缓存），并修复 `taskbar.js` 已销毁 `St.DrawingArea` 告警。按 ADR-0002 L8 同步迁移 10 项旧 2K@125% 字面量测试并新增 9 项 Phase 1 运行时测试，全仓预检与回归测试全绿。
  - `2026-12-14 (确立两阶段实测门禁与性能基线台账)`：将「**阶段一：AlmaLinux 虚拟机实测通过 → 阶段二：局域网物理机目标环境实测并留痕性能指标**」固化为 [docs/DEVELOPMENT_CHARTER.md](docs/DEVELOPMENT_CHARTER.md) DoD 规范，并新建 [docs/PERFORMANCE_LOG.md](docs/PERFORMANCE_LOG.md) 记录 M16 优化前双端（VM + 物理机）初始基线（所有主机 IP 与凭据严格隔离在 gitignored `deploy.local.json` 与 `AGENTS.md` 中）。
  - `2026-12-14 (新增 M16 渲染管线、动作特效流畅度与性能优化专项)`：基于 AlmaLinux 10.3（GNOME Shell 49.5 / Mutter 49.4 / Mesa 26.1.1 `svga` / `vmwgfx 2.21.0`）与 Windows 7 虚拟机同硬件规格对比诊断（实测捕获 `Over 50 separate fragment/vertex shaders / programs` 告警、`vmwgfx` 缺硬件 VBlank/`SYNCOBJ`/`swap_buffers_with_damage`、双离屏 FBO 与热路径重绘瓶颈），在路线图中正式增补 **M16（M16.1–M16.5，按 P0/P1/P2 分级）** 及三路零冲突并行轨道（`Track Perf-1 / Perf-2 / Perf-3`），覆盖类级静态着色器缓存、Start Menu / Aero Peek 常驻复用、任务栏 Hot-Track 去 CPU Cairo 化、Flip 3D 背景纹理零解码复用、窗口拖动自适应降载与打开/最小化动效玻璃一体化、GTK4 `GSK_RENDERER=ngl` 对称环境调优、虚拟化/物理机性能调优文档与 P2 静态桌面预模糊缓存及性能回归测试守卫。
  - `2026-12-14 (Wave 12 Phase 0 全仓止血热修 + wgestures-linux 治理纳入 + ADR-0002 锁定)`：完成全仓多维度架构排查与 **Wave 12 Phase 0（Track P0-A 至 P0-E）** 五路零冲突并行止血热修，修复 `install.sh` 非 root 必崩、控制面板显示缩放必崩与自启音效命令注入、资源管理器链式 Tar Slip / 取消复制误删原文件 / 预览 OOM、Shell Wi-Fi 明文密码与 7 处非法多阴影、LogonUI 锁屏电源策略绕过与 `_destroyed` 守卫、Aero Peek 切窗透明归零、照片查看器 3× 解码 OOM、截图工具 Portal 30s 超时与多屏裁切、记事本原子写与编码保护、BYOA `BI_BITFIELDS`/PE/PNG/ZIP 符号链接与 `git_safety_guard.py` 绕过、`potplayer-linux` OpenGL 重建黑屏/退出 UAF/`QFont` 线程崩溃，以及 `wgestures-linux` GNOME 49 桌面锁死/最大化 API/C11 锁屏与越界读/Lua 5.4 沙箱逃逸；正式落盘 [ADR-0002](docs/adr/0002-dpi-baseline-and-wave12-remediation.md)（DPI 方案 A + 测试现代化）并将 `wgestures-linux/` 纳入顶层 `README.md`/`DEVELOPMENT_CHARTER.md`/`AGENTS.md`/`.gitattributes` 治理体系，全仓 4 套自动化测试套件 + 严格预检全绿通过。
