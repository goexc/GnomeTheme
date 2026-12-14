# ADR-0003：100% 整数物理缩放锁、Win7 125% UI 逻辑基准、独立精选清晰字号与 Segoe UI + 微软雅黑 BYOA 字体管线

- **状态**：已批准并锁定（Accepted & Locked）
- **决策日期**：2026-12-14
- **取代范围**：正式取代 [ADR-0002](0002-dpi-baseline-and-wave12-remediation.md) 中的 **L6（DPI 方案 A：Wayland 125% 分数缩放 + 96-DPI UI 逻辑像素）**；ADR-0001（L1–L5）及 ADR-0002 的 L7–L9 继续有效。
- **适用范围**：全仓（`tokens/`、`src/themes/`、`src/gdm/`、`src/extension/`、`src/logon/`、`src/apps/`、`src/explorer/`、`src/taskmgr/`、`src/scripts/`、`src/tools/`、`packaging/`、`tests/`）
- **关联文档**：[ADR-0001](0001-architecture-and-design-locks.md)、[ADR-0002](0002-dpi-baseline-and-wave12-remediation.md)、[DEVELOPMENT_CHARTER.md](../DEVELOPMENT_CHARTER.md)、[ROADMAP.md](../../ROADMAP.md)

---

## 决策总览

| 编号 | 决策主题 | 锁定结论 |
| :--- | :--- | :--- |
| **L10** | **100% 整数物理缩放锁** | 主题默认并锁定 Wayland 物理显示器缩放为 **100% (`1.0×`) 整数缩放**，禁用 `scale-monitor-framebuffer` 分数缩放，保证 GNOME Shell、GTK4、GTK3、Qt6、Chromium/Electron 与 XWayland 全部 1:1 物理像素直出，彻底根除合成器非整数重采样模糊 |
| **L11** | **Win7 125% UI 几何作为 100% 逻辑基准** | `tokens/aero7-tokens.json`（`metrics`、`lockscreen`、`gdm`）、GTK4/GTK3/Shell/GDM 主题、Shell 扩展（`taskbar-height=50`、`ui-scale-factor=1.25`）、LogonUI 与 10 大原生 GTK4 应用的 UI 几何像素全部对齐 **Windows 7 125% Aero Glass 物理标尺**，在 `2560×1440 @ 100%` 整数屏上像素级 1:1 复现 Win7 2K@125% 视觉比例 |
| **L12** | **文字显示脱节 + 离散整数像素清晰字号 + Segoe UI / 微软雅黑 BYOA** | 文字显示与屏幕物理缩放完全解耦：全仓 CSS `font-size` 统一保持纯净 **96-DPI `pt` 基准（正文 `9pt`）**，由 `org.gnome.desktop.interface text-scaling-factor` 独立控制；控制面板仅提供 **5 档经数学验证同时命中精确整数 DPI 与精确整数像素高度的精选档位**（禁用无级滑块与自由点数字号输入框，2K 默认推荐 **`125% / 15px / 120 DPI`**）；个人 BYOA 字体管线采用 `Segoe UI` + `Microsoft YaHei`（Win7 原版 `msyh.ttf`/`msyhbd.ttf` 仅存 gitignored `local-assets/fonts/`）配合专属 `65-aero7-win7-fonts.conf` 分级 Hinting 与 `FREETYPE_PROPERTIES="truetype:interpreter-version=40"` |

---

## 背景（Context）

在裸金属物理机（`2560×1440 @ 74.6Hz`）实测中发现，即使在 M17.2 已落实 CSD 阴影 `mod 4 == 0`、4px 窗口量子对齐与 GTK 4.16 `Gtk.FontRendering.MANUAL` + `gtk-hint-font-metrics=true` 之后，运行在 Wayland `125%` 分数缩放下仍存在三项结构性画质折损：
1. **分数缩放固有局限**：GTK4 GPU 管线在非整数缩放下无法做完整整数像素网格对齐且放弃了 RGB 亚像素；未原生支持 `wp-fractional-scale-v1` 的第三方应用与 XWayland 程序会遭受合成器双线性缩放模糊；
2. **缺少微软雅黑与分级 Hinting**：本地 `local-assets/fonts/` 仅含英文 `Segoe UI`，导致中文全量回退至无低分屏手工 TrueType Hinting 的 `Noto Sans CJK SC`，再叠加全局 `hintfull` 反而出现笔画发虚、粗细不均；
3. **文字尺寸与屏幕缩放强绑定且提供无级调节**：此前切换缩放强制重置 `text-scaling-factor = 1.0`，而控制面板同时提供了 `0.75–2.00` 步进 `0.05` 的连续滑块与任意 SpinButton 字号，易选到非整数 DPI / 非整数像素字高导致二次发糊。

---

## 精选离散清晰文字尺寸契约（L12 数学基线）

在 `100% (1.0×)` 整数物理缩放下，系统基准 `9pt`（`12px @ 96 DPI`）与 `org.gnome.desktop.interface text-scaling-factor` 满足：

$$\text{Xft DPI} = 96 \times f, \qquad \text{物理字高（9pt）} = 12 \times f \text{ px}$$

仅当 $f$ 为 $1/12$ 的整数倍时，**系统 Xft DPI 与 9pt 基准物理像素高度同时为精确整数**。因此「文字显示大小」仅允许以下 5 档精选预设：

| 档位 ID | 显示名称 | `text-scaling-factor` | 精确 Xft DPI | 9pt 基准物理字高 | 适用场景 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `100` | 小（100% · 12px） | `1.00` | `96 DPI` | `12 px` | 1080p 屏幕或高密度紧凑布局（Win7 100%） |
| `117` | 偏小（117% · 14px） | `1.166667` | `112 DPI` | `14 px` | 微软雅黑/Segoe UI 14px 锐利小号 |
| **`125`** | **标准（125% · 15px · 2K 推荐）** | **`1.25`** | **`120 DPI`** | **`15 px`** | **2K 2560×1440 默认推荐（1:1 Win7 125% `9pt @ 120 DPI`）** |
| `133` | 舒适（133% · 16px） | `1.333333` | `128 DPI` | `16 px` | 微软雅黑/Segoe UI 16px 黄金清晰度 |
| `150` | 大（150% · 18px） | `1.50` | `144 DPI` | `18 px` | Win7 150% 大字阅读 |

- **防双重缩放铁律**：全仓 CSS `font-size` 一律保留 `9pt` 96-DPI 基准（绝不预乘 `1.25×`），Shell 扩展 `-125` 样式类仅调整容器内边距/间距与阴影，不得叠加放大 `font-size`。

---

## 版权与开源净室边界（与 ADR-0001 L3 一致）

- `Segoe UI`（`segoeui*.ttf`）、`Microsoft YaHei`（`msyh.ttf` / `msyhbd.ttf`）、`Consolas`（`consola*.ttf`）及 `SimSun`（`simsun.ttc`）**仅存在于 gitignored `extracted/` 与 `local-assets/fonts/`**，经本地 BYOA 流水线打入 `dist/fonts/`，**严禁进入 `src/`、Git 仓库或开源离线发行包**。
- `src/themes/fontconfig/65-aero7-win7-fonts.conf` 为 100% 原创开源 XML 配置：存在本地 BYOA 字体时优先路由至 `Segoe UI` + `Microsoft YaHei` + `Consolas` 并启用 `hintfull`；纯开源环境无 BYOA 字体时自动无损回退至 `Selawik` / `Noto Sans` / `Noto Sans CJK SC` 并自动切换为 `hintslight` 保护笔画完整性。
