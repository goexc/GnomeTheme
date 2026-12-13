# M11 / v1.5 Windows 7 LogonUI & GDM 1:1 跨轨开发契约（Frozen Contract）

> **用途**：为 v1.5 / M11 三路零冲突并行轨道（Track L1 / L2 / L3）提供唯一真相源，冻结 `authui.dll` / `basebrd.dll` 逐像素标尺、双轨资产落盘路径、共享 JS 引擎接口及 GNOME Shell 49.5（`unlock-dialog` + `gdm`）DOM/安全熔断规范。  
> **视觉真源**：本地 Windows 7 旗舰版 SP1（`2560×1440 @ 125%` DPI）`authui.dll`（112 项位图）+ `zh-CN/basebrd.dll.mui`（6 项位图）+ `imageres.dll` 极光登录壁纸。  
> **红线声明**：本文档仅记录像素标尺、资源 ID 与开源实现接口；严禁将任何 Windows 原版二进制/PNG 放入 `src/` 或提交至 Git。

---

## 一、三项已锁定产品决策（2026-12-13）

1. **锁屏直达密码主屏**：按 `Super+L` 锁定后直接进入 Windows 7 头像 + 密码框主视图，**取消 GNOME 49 现代前置大时钟幕布拦截**（多屏统一铺满无模糊、无压暗的纯净极光背景）。
2. **GDM 突破纯 CSS 局限**：引入独立、零桌面特权的系统级 GDM 扩展 **`aero7-logon@aero7-theme`**（仅声明 `"session-modes": ["gdm"]`，安装于 `/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme/`，通过 `/etc/dconf/db/gdm.d/99-aero7-glass` 启用），与 `unlock-dialog` 共享同一套 Win7 LogonUI 渲染引擎；同时保留升级后的 `gdm-overlay.css`（编译进 `gnome-shell-theme.gresource`，保留不可变 `.aero7-backup`）作为零闪屏与回退双保险。
3. **防变砖熔断与 100% 对称回滚**：GDM 扩展内建全链路 `try/catch` 熔断器，任何运行时异常立即还原原生 `LoginDialog` 与 `#panel`（绝不阻断密码输入与登录）；`uninstall.sh --restore-gdm` 必须 100% 清理系统扩展、`/usr/share/aero7-glass/logon/`、`gdm.d/99-aero7-glass` 并恢复原厂 `gnome-shell-theme.gresource`。

---

## 二、Win7 旗舰版 SP1 `authui.dll` & `basebrd.dll` 精确像素标尺（M11.0 实测冻结）

### 2.1 头像水晶相框几何（枕形外鼓圆角方框）

| 资源 ID | DPI 档位 | PNG 画布 | 可视外玻璃框 | 内嵌头像透明窗（Cutout） | 玻璃框厚 | 用途 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `authui.dll #12238` | **125% (2K 默认)** | `238×238` | `x=[27..212], y=[28..213]` (`186×186`) | `x=[41..197], y=[41..197]` (`157×157`) | `~14px` | 锁屏/登录当前激活用户大头像框 |
| `authui.dll #12223` | 100% (1080p) | `190×190` | `x=[21..169], y=[22..170]` (`149×149`) | `x=[32..157], y=[32..157]` (`126×126`) | `~11px` | 1080p@1x 当前激活用户大头像框 |
| `authui.dll #12233` | **125%** | `100×100` | `x=[14..86], y=[13..85]` (`73×73`) + 外青蓝辉光 | `x=[21..78], y=[20..77]` (`58×58`) | `~7px` | GDM 水平用户瓷砖 **悬停/聚焦态** |
| `authui.dll #12234 / #12235` | **125%** | `100×100` | 双层银白外圈 | `58×58` | `~7px` | GDM 水平用户瓷砖 **选中/按压态** |
| `authui.dll #12236 / #12237` | **125%** | `100×100` | 清透枕形玻璃框 | `58×58` | `~7px` | GDM 水平用户瓷砖 **常态** |
| `authui.dll #12218..12222` | 100% | `80×80` | `x=[11..69], y=[10..68]` (`59×59`) | `x=[17..62], y=[16..61]` (`46×46`) | `~6px` | 1080p@1x 用户瓷砖五态 |

> **开源 Cairo 1:1 复刻要求（Track L1/L2）**：外轮廓四边带轻微外凸贝塞尔弧度（枕形 squircle，非平直圆角矩形），上半银白强反射、中线 `y≈49%` 锐利折光分界、下半半透冷灰蓝 + 底缘及左右下角醒目青蓝色（`#47DCFF`）焦散反光边 + 宽柔外投影。

### 2.2 控件精灵与五态映射（`authui.dll`）

| 控件 | 100% / 125% 尺寸 | `authui.dll` 资源 ID 映射 | 目标文件名（统一落地至 `logon/`） |
| :--- | :---: | :--- | :--- |
| **大头像水晶框** | `190×190` / `238×238` | `#12223` (100%)、`#12238` (125%) | `avatar-frame-100.png`、`avatar-frame-125.png` |
| **用户瓷砖框（常态/悬停/选中）** | `80×80` / `100×100` | `#12237` (normal)、`#12233` (hover/focus)、`#12235` (active) | `tile-frame-normal.png`、`tile-frame-hover.png`、`tile-frame-active.png` |
| **蓝晶玻璃按钮底板（提交/辅助）** | `35×28` -> `44×35` @125% | `#12260` (blue normal)、`#12259` (blue hover)、`#12261` (blue focus)、`#12262` (blue pressed)、`#12263` (blue disabled) | `btn-blue-{normal,hover,focus,pressed,disabled}.png` |
| **浅银蓝玻璃底板（轻松访问/切换用户）** | `35×28` -> `44×35` @125% | `#12265` (normal)、`#12264` (hover)、`#12266` (focus)、`#12267` (pressed)、`#12268` (disabled) | `btn-glass-{normal,hover,focus,pressed,disabled}.png` |
| **蓝晶圆形箭头提交球（备选/返回）** | `30×30` / `38×38` @125% | `#12279` (normal)、`#12277` (hover)、`#12278` (pressed)、`#12283` (disabled) | `orb-arrow-{normal,hover,pressed,disabled}.png` |
| **红宝石电源主段** | `38×28` -> `48×35` @125% | `#12303` (normal)、`#12304` (hover)、`#12305` (focus)、`#12306` (pressed) | `power-main-{normal,hover,focus,pressed}.png` |
| **红宝石电源右翼箭头段** | `21×28` -> `26×35` @125% | `#12292` (normal)、`#12293` (hover)、`#12294` (focus)、`#12295` (pressed) | `power-arrow-{normal,hover,focus,pressed}.png` |
| **轻松访问圆轮图标** | `24×24` | `#12213` | `glyph-a11y.png` |
| **白色电源图标（闭环竖线）** | `24×24` | `#12215` | `glyph-power.png` |
| **白色上三角箭头** | `9×6` | `#12217` | `glyph-chevron-up.png` |
| **中文/英文锁屏品牌水印** | `438×63` @125% (`350×50` @100%) | 优先 `zh-CN/basebrd.dll.mui #1120`（`Windows 7 旗舰版`），英文回退 `basebrd.dll #1120`（`Windows 7 Ultimate`） | `aero7-logon-brand-zh.png`、`aero7-logon-brand.png`（`wallpapers/`） |

### 2.3 屏幕布局锚点标尺（2K `2560×1440 @ 125%` 基准，1080p 按 `density=1.0` 同比缩放）

- **中心认证单元垂直锚点**：头像大框中心位于屏幕垂直 **`43%–45%`** 处（略偏上于几何中心，避免底部水印拥挤）。
- **头像 → 用户名 → 状态 → 密码行 → 切换用户 节奏**：
  - 大头像框外框 `238×238`（含投影；可视玻璃框 `186×186`，内头像 `157×157`）；
  - 用户名：`Segoe UI` `24px` (`font-weight: 400`) 纯白 + 柔和黑底影，距头像可视底缘 `8px`；
  - 状态副标题（仅 `unlock-dialog` 锁屏显示「已锁定」，`gdm` 冷启动隐藏）：`13.5px` 浅冰白 `rgba(236, 246, 255, 0.92)`，距用户名 `2px`；
  - 密码输入行（距上方 `14px`）：纯白内凹输入框 **`262 × 32px`**（`border-radius: 3px`、细框 `1px solid #2A5784`、聚焦轻盈青蓝框 `#5AC2F8` + 克制 `0 0 6px` 外光晕、内置斜体灰提示 `密码`，**彻底隐藏 GNOME 眼睛图标**）+ 右侧间距 **`4px`** + 蓝晶玻璃 `→` 提交按钮 **`34 × 32px`**（水平严格居中于屏幕，密码框偏移补偿使整体或输入框视觉居中）；
  - 「切换用户」按钮（距密码行 `24px`）：半透冰蓝双层玻璃胶囊 **`min-width: 132px; height: 32px`**，居中；
  - **认证过渡态（「欢迎 / 正在解锁」）**：提交后隐藏密码行与切换用户，原位显示 **Win7 青蓝旋转圆环（`26×26px`）+ 纯白「欢迎」/「正在解锁」**；
  - **错误态**：隐藏密码行并原位展示纯白错误说明文字 + 单枚居中玻璃 **`确定`** 按钮（点击或按 `Enter`/`Esc` 恢复密码输入并聚焦）。
- **四角与底部三区**：
  - **左上角**（`top: 20px; left: 24px`）：仅当系统存在 ≥2 个键盘布局/输入法时展示 Win7 浅蓝语言栏小方块（`EN` / `CH`）；
  - **左下角**（`bottom: 24px; left: 26px`）：蓝晶「轻松访问」按钮 **`44 × 35px`**（内置 `glyph-a11y`），点击向上弹出经典 Win7 浅灰弹窗（`#F0F0F0` 底 + `#979797` 框）；
  - **底部正中**（`bottom: 22px`）：高清白字半透品牌水印 **`438 × 63px`**（按 locale 自动优先 `aero7-logon-brand-zh.png`，其次 `aero7-logon-brand.png`，最后开源 Cairo `Aero7 Glass`）；
  - **右下角**（`bottom: 24px; right: 26px`）：红宝石拆分电源按钮 **`48 + 26 = 74 × 35px`**（主段点击执行默认关机/安全确认，右翼 `▴` 点击向上弹出 **经典 Win32 浅银灰 `#F0F0F0` 菜单**，含 `切换用户 / 注销 / 重新启动 / 睡眠 / 关机`，菜单项采用 Win7 浅蓝高亮 `#DCECFD → #C2DCFD` + `#7DA2CE` 细框）。
- **GDM 水平多用户瓷砖墙（`gdm` 专属）**：
  - 多用户列表居中水平排布（`spacing: 28px`，超 5 人自动换行居中），每枚用户为 **`100×100` 枕形水晶瓷砖框**（内头像 `58×58`，优先读 `AccountsService` 图标）+ 下方 `6px` 居中纯白用户名（`16px`）；
  - 悬停/键盘选中切换 `tile-frame-hover`（青蓝外辉光），点击后平滑进入上述 `238×238` 单用户密码视图；下方提供轻透「其他用户」按钮。

---

## 三、资产目录与系统部署路径契约（Track L1 / L2 / L3 严格遵守）

1. **构建产物目录（`dist/`）**：
   - `dist/logon/`：包含纯开源 SVG/PNG 兜底资产；运行 `byoa_local_override.py` 时合并 `local-assets/logon/*.png`（覆盖同名文件，零版权入 Git）。
   - `dist/wallpapers/aero7-logon.png`、`dist/wallpapers/aero7-logon-brand.png`、可选 `dist/wallpapers/aero7-logon-brand-zh.png`。
   - `dist/logon-extension/aero7-logon@aero7-theme/`：独立零特权 GDM 系统扩展完整目录（`metadata.json`、`extension.js`、`logonCore.js`、`stylesheet.css`）。
2. **Linux 系统安装目录（`install.sh --with-gdm` 落盘，`0644` 全局可读确保 `gdm` 用户可访问）**：
   - `/usr/share/aero7-glass/logon/`（所有 LogonUI 精灵 PNG/SVG）
   - `/usr/share/backgrounds/aero7-glass/aero7-logon.png`
   - `/usr/share/backgrounds/aero7-glass/aero7-logon-brand.png`（及存在时的 `aero7-logon-brand-zh.png`）
   - `/usr/share/gnome-shell/extensions/aero7-logon@aero7-theme/`
   - `/etc/dconf/db/gdm.d/99-aero7-glass`：
     ```ini
     [org/gnome/login-screen]
     logo='/usr/share/backgrounds/aero7-glass/aero7-logon-brand.png'

     [org/gnome/shell]
     disable-user-extensions=false
     enabled-extensions=['aero7-logon@aero7-theme']
     ```
     （若系统 locale 为 `zh_*` 且存在 `aero7-logon-brand-zh.png`，`logo` 优先指向 `aero7-logon-brand-zh.png`）。
   - `/usr/share/gnome-shell/gnome-shell-theme.gresource`（叠加编译后的 `dist/gdm/gdm-overlay.css`，保留不可变 `.aero7-backup`）。
3. **扩展运行时资产解析顺序（`logonCore.js`）**：
   - 精灵目录按序探测：`${extensionPath}/assets/logon` → `/usr/share/aero7-glass/logon` → `~/.local/share/aero7-glass/logon`；缺省任意单张均自动无损回退至 1:1 开源 Cairo 矢量绘制。
   - 水印按当前语言自动探测：中文优先 `aero7-logon-brand-zh.png` → `aero7-logon-brand.png`（依次查 `/usr/share/backgrounds/aero7-glass/`、`~/.local/share/backgrounds/aero7-glass/`）→ 开源 Cairo `Aero7 Glass`。

---

## 四、共享引擎模块接口与安全隔离契约（Track L2）

- **`src/logon/logonCore.js`**（纯 ESM 共享引擎，零桌面管理器依赖，无 `prefs`/GSettings 强依赖——`gdm` 模式下无需用户 schema 即可独立运行）：
  - `export class Win7LogonEngine`:
    - `constructor({ mode, extensionPath, settings = null, lang = null })`（`mode` 为 `'unlock-dialog'` 或 `'gdm'`）
    - `enable()` / `updateSettings()` / `destroy()`
  - **GNOME 49.5 `UnlockDialog` 适配**：
    - 自动跳过前置 `dialog._clock`（调用 `dialog._showPrompt?.()` 或在 `_stack` 切换至 `_clock` 时立即切回 `_promptBox`），确保锁屏直达 Win7 密码主屏；
    - 隐藏 `PasswordEntry` 眼睛按钮（`entry.secondary_icon.visible = false` / `entry.show_peek_icon = false`）；
    - 移除静默 `catch (_e) {}`，改为限频 `logError`（同类仅报一次），并在遭遇结构异常时触发 `_tripCircuitBreaker()` 完整复原原生界面。
  - **GNOME 49.5 `LoginDialog`（GDM）适配**：
    - 严格校验 `Main.sessionMode?.currentMode === 'gdm'`；
    - 接管 `Main.screenShield._dialog`（`LoginDialog`）：隐藏 `#panel`、铺设无模糊极光壁纸、将 `_userList` 改造为居中水平水晶方框瓷砖墙、选中用户后切入与锁屏同构的 `238×238` 密码视图、保留右下低干扰会话选择菜单、底栏三区完整可用；
    - 熔断护栏：任意步骤抛出异常时立即调用 `destroy()` 还原全部原生 GDM 控件，确保永远可输入密码登录。
- **`src/extension/modules/lockScreenStyle.js`**：保留 `export class AeroLockScreenStyler` 对外类名与签名（兼容现有 `extension.js` 与单元测试），内部委托给共享逻辑（构建期由 `build.py` 同步复制 `src/logon/logonCore.js` 至 `dist/extension/aero7-glass@aero7-theme/modules/logonCore.js` 与 `dist/logon-extension/aero7-logon@aero7-theme/logonCore.js`）。
- **`src/logon/metadata.json`**：
  - `uuid`: `"aero7-logon@aero7-theme"`
  - `shell-version`: `["47", "48", "49"]`
  - `session-modes`: `["gdm"]`

---

## 五、三路并行文件边界矩阵（严禁越界修改）

| 轨道 | 独占修改文件 | 禁止触碰 |
| :--- | :--- | :--- |
| **Track L1（资产与 BYOA）** | `src/tools/win_asset_converter.py`、`src/tools/byoa_local_override.py`、`src/assets/generate_assets.py`、`src/apps/controlpanel/pages_personalize.py`（仅头像同步至 AccountsService 钩子） | `src/logon/**`、`src/extension/**`、`src/gdm/**`、`install.sh`、`ROADMAP.md` |
| **Track L2（共享引擎 + 锁屏 + GDM 扩展）** | `src/logon/**`（新建 `logonCore.js`, `extension.js`, `metadata.json`, `stylesheet.css`）、`src/extension/modules/lockScreenStyle.js`、`src/extension/extension.js`、`src/extension/modules/i18n.js` | `src/tools/**`、`src/gdm/**`、`tokens/**`、`install.sh`、`ROADMAP.md` |
| **Track L3（GDM CSS/Tokens + 安装回滚 + 打包 + 测试）** | `tokens/aero7-tokens.json`、`src/gdm/gdm-overlay.css.tmpl`、`src/themes/gnome-shell/gnome-shell.css.tmpl`、`src/scripts/build.py`、`src/scripts/install.sh`、`src/scripts/uninstall.sh`、`packaging/**`、`tests/**` | `src/tools/**`、`src/logon/**`、`src/extension/**`、`ROADMAP.md` |
