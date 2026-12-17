# ADR-0005：Win7 原版 UI 原件优先（Win7-Asset-First）+ 严格 Git 零提交隔离架构

- **状态**：已批准并生效（Accepted & Active）
- **决策日期**：2026-12-17
- **修订关系**：正式取代 [ADR-0001](0001-architecture-and-design-locks.md) 中的 **L3（强制 100% 净室程序化 UI 回退）** 与 [DEVELOPMENT_CHARTER.md](../DEVELOPMENT_CHARTER.md) §1 / §3.1 中“每个 UI 元件必须提供高保真程序化替代美术”的历史红线；**继续永久保留并强化**：
  - **严格 Git 零提交隔离**（绝不向 Git 仓库或公开 Tarball/RPM 提交任何微软原版二进制、原版 UI 精灵、字体、指针、壁纸、音效或测试机凭据）；
  - **代码实现零复制**（本项目全部 Rust / Python / GJS / CSS / GLSL 代码仍由项目独立编写，以公开 Win7 DWM/UxTheme/User32/Shell 架构契约、本地 `aero.msstyles` 二进制数据结构与 Win7 SP1 实机可观测行为为对齐依据，绝不复制任何微软闭源源码）；
  - **ADR-0001 L1 / L2（任务管理器永久保持 Aero7 玻璃框 + Win10 六标签内部界面）/ L4（零第三方 pip 依赖 + 5 语言热切）/ L5（PotPlayer 边界）**、**ADR-0002 L7–L9（WGestures 边界）**、**ADR-0003 L10–L12（100% 整数物理缩放 + Win7 125% 逻辑几何 + 5 档清晰字号）**、**ADR-0004 L13–L16（双会话共存 + GTX 750 Ti 2 GiB 硬预算 + 方案 I 壳层）** 全部保持有效。
- **适用范围**：`src/tools/`、`src/scripts/`、`src/assets/`、`src/themes/`、`src/extension/`、`src/logon/`、`src/apps/`、`src/explorer/`、`src/taskmgr/`、`aero7-dwm/`、`packaging/`、`tests/`、`.gitignore`、`.agents/hooks/`、`.github/workflows/ci.yml`。

---

## 一、决策总览（新增永久设计锁 L17–L18，取代 L3 程序化美术锁）

| 编号 | 决策主题 | 锁定结论 | 自动化守卫 |
| :--- | :--- | :--- | :--- |
| **L17** | **Win7 原版 UI 原件优先（Win7-Asset-First）** | 全面通过纯 Python 零依赖本地编译器（`msstyles_compiler.py` + `win_asset_converter.py`）从用户本地 gitignored `extracted/win7-ultimate/` 编译并复用正版 Windows 7 UI 原件——涵盖 `aero.msstyles`（`STREAM/971` DWM 71 组 `ATLASRECT` 主图集 + 600 张 Win32/Shell 控件 9-Slice PNG + 二进制 `SIZINGMARGINS`/`CONTENTMARGINS`/`TMT_TRANSITIONDURATIONS`）、`explorer.exe`（125% `6802/6806/6810` Start Orb）、`authui.dll`（37+ 锁屏精灵）、`ExplorerFrame.dll`、`shellstyle.dll`、`PhotoViewer.dll`、`SnippingTool.exe`、`calc.exe`、`sidebar.exe` + `.Gadget`、`basebrd.dll`/`shellbrd.dll`、`SndVolSSO.dll`/`pnidui.dll`/`batmeter.dll`/`ActionCenter.dll`、`imageres.dll`/`shell32.dll`、13 套原版音效、3 档原版指针与 15 枚原版字体——统一汇入 gitignored `local-assets/` 并在 `build.py` 默认合入 `dist/` 驱动 `aero7-dwm`、GNOME 扩展、LogonUI、GTK4/GTK3 主题与 10 大原生应用。 | `msstyles_compiler.py`、`win_asset_converter.py`、`byoa_local_override.py`、运行时安全降级 |
| **L18** | **三重 Git 零泄漏强隔离 + 轻量 CI `--no-byoa` 骨架** | 放弃“高保真手绘程序化 UI 替代”的同时，将**“原版资产绝不入 Git”**加固为三重硬阻断：① `.gitignore` 显式封堵 `local-assets/`、`extracted/`、`dist/`、`os/`、`win7-assets/` 及全部微软原版二进制/媒体扩展名（`.dll/.exe/.msstyles/.mun/.cpl/.cur/.ani/.ico/.bmp/.ttf/.otf/.ttc/.wav/.gadget/.themepack/.cab` 与 `src/`/`aero7-dwm/` 下位图）；② `.agents/hooks/git_safety_guard.py` 在工具调用前阻断一切 `-f` 与受禁路径/扩展名暂存；③ `preflight.py`、`tests/test_cleanroom_build.py` 与 GitHub Actions CI 强制执行 `git ls-files` 全仓零违规扫描。同时保留轻量化 `build.py --no-byoa` 骨架模式，确保 CI 沙箱与单元测试无需本地原版资产即可全绿运行。 | `.gitignore`、`.agents/hooks/git_safety_guard.py`、`preflight.py`、`test_cleanroom_build.py`、`.github/workflows/ci.yml` |

---

## 二、背景与动因（Context）

1. **程序化近似的保真与维护双天花板**：截至 `v1.8.0` / `aero7-dwm v1.0.0`，仓库中已积累超过 **6,000 行**手写 GLSL SDF（窗框、投影、三联键）、Cairo 过程式绘图（任务栏瓷砖、开始菜单、小工具表盘、截图工具条、锁屏界面）与数千行多段 CSS 渐变去逼近 `aero.msstyles`、`authui.dll`、`PhotoViewer.dll`、`SnippingTool.exe`、`sidebar.exe` 等原版视觉样式。这不仅导致视觉细节（如尖头 5 边形滑块、滚动条三线握柄、125% Start Orb、DWM 真实外投影与光晕）与原版存在不可消除的差异，还带来巨额双端（Rust + JS + GTK4/3 CSS）维护税。
2. **本地原版资产库已就绪但长期闲置**：用户本地 gitignored `extracted/win7-ultimate/` 已包含完整的 Windows 7 Ultimate SP1 原版 PE 资源（`aero.msstyles` 601 图 + 257 类 `CMAP` + 3,337 条 `VARIANT` 元数据及 106 个核心系统 DLL/EXE），实测可用纯 Python 标准库零依赖完整解析提取，GPU 纹理总开销仅约 `~7.5 MiB`（完全符合 ADR-0004 L16 GTX 750 Ti 2 GiB 硬预算）。
3. **净室工程的真正边界在于代码独立性与 Git 仓库洁净**：只要所有原版 UI 原件严格隔离在 `.gitignore` 本地路径（不入 Git、不入公开发行包），且所有渲染引擎、窗口管理器与交互代码均为独立实现，既能获得 1:1 像素级 Windows 7 原版视觉原件，又能保持 Git 仓库轻量与合规。

---

## 三、架构约束与影响范围

1. **原版资产编译流水线**：
   - `src/tools/msstyles_compiler.py`（纯 Python stdlib）：直接解析 `aero.msstyles` 的 `CMAP`、`VARIANT`（`TMT_ATLASRECT`、`TMT_SIZINGMARGINS`、`TMT_CONTENTMARGINS`、`TMT_IMAGECOUNT`、`TMT_TRANSITIONDURATIONS`、`TMT_IMAGEFILE*`）、`STREAM/971` 与全部目标 `IMAGE` 精灵条，切片输出至 gitignored `local-assets/msstyles/` 与 `local-assets/atlas/`，并生成机器可读的 `msstyles_manifest.json`、`dwm_atlas_manifest.json` 及 GTK4/GTK3/St CSS `border-image` 叠加表。
   - `src/tools/win_asset_converter.py` + `byoa_local_override.py` + `src/scripts/build.py`：默认由 `build.py` 一次性自动完成全量本地原版资产合入 `dist/`（仅显式传 `--no-byoa` 时走轻量 CI 骨架）。
2. **部署与对称卸载**：
   - `src/scripts/install.sh` 统一将 `atlas/`、`msstyles/`、`logon/`、`byoa-dwm/` 部署至 `~/.local/share/aero7-glass/`（GDM 系统级路径部署至 `/usr/share/aero7-glass/`），并同步复制 `gtk-4.0/assets/` 至 `~/.config/gtk-4.0/assets/`、开启 `gtk-overlay-scrolling=0`；`uninstall.sh` 100% 对称清理。
3. **运行时安全退化**：
   - 任何消费原版精灵的组件（`aero7-dwm`、GNOME 扩展、`src/logon/`、10 大原生 GTK4 应用）在磁盘缺失本地原版资产时（如 CI 沙箱环境）必须安全降级到轻量基础几何/样式，严禁崩溃或抛出未捕获异常。
