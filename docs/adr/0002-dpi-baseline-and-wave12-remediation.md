# ADR-0002：DPI 单一缩放契约（方案 A）、Wave 12 分阶段整改与独立伴生治理对齐

- **状态**：部分取代（Partially Superseded — **L6 已于 2026-12-14 由 [ADR-0003](0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md) L10–L12 正式取代**；L7–L9 继续有效）
- **决策日期**：2026-12-14
- **适用范围**：全仓（`tokens/`、`src/`、`packaging/`、`tests/`、`potplayer-linux/`、`wgestures-linux/`、顶层治理文档与 `.gitattributes`）
- **关联文档**：[ADR-0001](0001-architecture-and-design-locks.md)、[ADR-0003](0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)、[DEVELOPMENT_CHARTER.md](../DEVELOPMENT_CHARTER.md)、[ROADMAP.md](../../ROADMAP.md)

---

## 决策总览

| 编号 | 决策主题 | 锁定结论 | 落地阶段 |
| :--- | :--- | :--- | :--- |
| **L6** | DPI 单一缩放契约（方案 A） | 全部 CSS / Design Token 逻辑像素统一回归 **100% Windows 7 96-DPI 基准**，由 Wayland 合成器按显示器独立执行物理缩放（1080p@1× / 2K@1.25× / 4K@2×），彻底消除 1.5625× 双重放大与低分辨率裁切 | Wave 12 Phase 1 |
| **L7** | Wave 12 四阶段整改次序 | 首轮优先执行 **Phase 0 止血热修**（安全漏洞、必现崩溃、桌面锁死、数据丢失），再依次推进 Phase 1（DPI 方案 A + 主线程异步化 + 原生 GNOME API）、Phase 2（巨石拆解 + 单源 Token 编译）、Phase 3（测试金字塔重构 + CI + RPM 闭环） | Wave 12 Phase 0–3 |
| **L8** | 测试金字塔现代化 | 允许同步松绑锁死私有函数名与精确 CSS 字面量的脆性静态正则守卫，重构为面向行为契约与核心路径的真实运行时单元测试 | Wave 12 Phase 0–3 |
| **L9** | `wgestures-linux/` 顶层治理纳入 | 将 `wgestures-linux/` 正式纳入顶层 `README.md`、`DEVELOPMENT_CHARTER.md`、`AGENTS.md` 与 `.gitattributes` 治理体系，与 `potplayer-linux/` 并列为独立零反向耦合伴生子项目 | Wave 12 Phase 0（已落地） |

---

## L6：DPI 单一缩放契约（方案 A — 100% 96-DPI 逻辑基准）

### 背景（Context）
M8–M14 阶段为了在默认 `2560×1440 @ 1.0×` 物理桌面上直接匹配 Windows 7 2K@125% 视觉比例，将 `tokens/aero7-tokens.json`、GTK4/GTK3/Shell/GDM CSS 与 10 大原生应用窗口尺寸全部按 **125% 物理像素**硬编码为逻辑 `px`（例如任务栏 `50px`、关闭按钮 `56×24px`、标题栏切口 `53px`、资源管理器 `1160×740`）。与此同时，`install.sh` 启用了 Wayland `scale-monitor-framebuffer` 分数缩放，导致：
1. 在 `2560×1440 @ 1.25×` 下触发 **`1.25 × 1.25 = 1.5625×` 双重放大**；
2. 在 `1920×1080 @ 1×` 与 `1366×768` 下全局过大 25% 且默认窗口溢出工作区；
3. 在 `3840×2160 @ 2×` 下膨胀至 `2.5×`，且 `windowGlass.js` 硬编码像素带高在异构屏下与实际标题栏失配。

### 决策（Decision）
锁定 **方案 A（96-DPI 100% 逻辑基准 + 合成器托管缩放）**：
- `tokens/aero7-tokens.json` 与全套 GTK4 / GTK3 / GNOME Shell / LogonUI / 原生应用 CSS 的逻辑像素统一按 **100% Windows 7（96 DPI）** 标尺编写（如任务栏 `40px`、标题三联键 `27/27/45 × 19px`、外玻璃边框 `6px`、经典标题栏 `30px`、资源管理器顶栏 `62px`、锁屏大头像框 `190px`）。
- 1080p@1×、2K@1.25×、4K@2× 的视觉比例完全交由 Wayland / Mutter 按显示器 `scale_factor` 统一缩放；`displayMetrics.js` 与 `windowGlass.js` 仅消费每块显示器的逻辑尺寸与比例因子，不再重复叠加 1.25× 预烘焙常量。
- 该迁移涉及大范围像素标尺重校与双机 2K@125% 视觉回归，安排在 **Wave 12 Phase 1** 集中实施，不与 Phase 0 止血热修混改。

### 影响范围（Consequences）
- 历史 `tests/test_shell_compat_and_symmetry.py` / `test_m12..m14` 中硬编码 2K@125% 精确像素常数（如 `DIALOG_WIDTH = 628`、`50px` 等）将在 Phase 1 同步迁移至 100% 96-DPI 基准断言。
- 仍严格保持 ADR-0001 全部既有视觉锁定（Aero7 拟物毛玻璃 + 任务管理器 1:1 Win10 内部界面 + 无屏保 + 净室版权隔离）。

---

## L7 & L8：Wave 12 分阶段整改与测试金字塔现代化

### 背景（Context）
2026-12-14 全架构排查显示：全仓测试中 62.1% 为源码正则/字面量静态检查，未能拦截普通用户运行 `install.sh` 必崩、控制面板显示缩放解包崩溃、自启音效命令注入、Tar Slip、取消复制误删原文件、GNOME 49 选窗桌面锁死等 20 项 P0 缺陷，且过度锁定私有实现细节阻碍模块化拆解。

### 决策（Decision）
1. **先止血、后演进**：Wave 12 首轮聚焦 **Phase 0 止血热修**（覆盖 Aero7 核心、`potplayer-linux/` 与 `wgestures-linux/` 全部 P0 安全/崩溃/锁死/数据丢失项），随后按 Phase 1 → Phase 2 → Phase 3 推进性能异步化、DPI 方案 A、巨石拆解与单源 Token 编译。
2. **松绑脆性静态守卫**：允许调整或替换锁定内部方法名/精确 CSS 字面量的静态正则测试，以**行为契约测试 + 关键路径运行时单元测试**取代，保障后续大重构可安全推进。

---

## L9：`wgestures-linux/` 纳入顶层伴生治理体系

### 决策（Decision）
将 `wgestures-linux/`（98 文件，1:1 WGestures 1.8.5.0 复刻）正式纳入根目录 `README.md`、`docs/DEVELOPMENT_CHARTER.md`、`AGENTS.md` 与 `.gitattributes`（补齐 `*.c`/`*.h`/`Makefile`/`*.lua`/`*.rules`/`*.service*` Unix LF 规则），与 `potplayer-linux/` 并列管理为**零反向耦合独立伴生子项目**。
