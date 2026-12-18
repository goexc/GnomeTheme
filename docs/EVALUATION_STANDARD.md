# Aero7 Glass Suite 双维度评判标准（机制维度 `M` × 现实维度 `R` + P0 否决）

> **生效日期**：2026-12-18  
> **适用范围**：本仓库所有桌面会话（`GNOME 49` 主线会话与 `aero7-dwm` 自研 Wayland 合成器会话）、GTK4/GTK3 主题、10 大原生应用、锁屏与 GDM LogonUI 的开发自检、里程碑评审与裸金属实机验收。  
> **配套文档**：[DEVELOPMENT_CHARTER.md](DEVELOPMENT_CHARTER.md)、[PERFORMANCE_LOG.md](PERFORMANCE_LOG.md)、[WIN7_AERO_COVERAGE_MATRIX.md](WIN7_AERO_COVERAGE_MATRIX.md)、[ADR-0003](adr/0003-integer-100-scale-win7-125-ui-and-decoupled-crisp-fonts.md)、[ADR-0004](adr/0004-aero7-dwm-dual-session-and-protocol-bridge.md)、[ADR-0005](adr/0005-win7-original-ui-asset-reuse-and-git-isolation.md)。

---

## 一、设立背景与四条核心公理

在多轮 Windows 7 深层机制重构中，仅依赖单元测试数量与静态能力矩阵覆盖率曾导致「单测全绿、矩阵标称 97%+，但 GNOME 49 真机出现毛玻璃发白、打开开始菜单任务栏亮度跳变、锁屏 `SIGSEGV` 回退 Adwaita」或「`aero7-dwm` 窗口视觉渲染正常，但 GTK4 CSD 窗口鼠标视觉坐标与点击命中错位」等严重偏差。

为彻底消除“纸面高分、真机翻车”的度量盲区，本项目确立以下 **4 条不可违背的评判公理**：

1. **机制与现实解耦计分**：强制拆分为 **机制维度（Mechanism, `M`, 0–100）** 与 **现实维度（Reality, `R`, 0–100）** 两个正交分数，严禁将代码/单测覆盖率与实机像素/体感混为单一平均分。
2. **木桶封顶原则（Bucket Cap）**：任何交付的有效综合分定义为
   $$\text{Effective} = \min(M,\; R)$$
   绝不允许用高机制分去“拉高”崩坏的真实视觉体验，也不允许用硬编码截图把戏掩盖脆弱的系统机制。
3. **P0 一票否决（Zero-Tolerance Veto）**：设置 6 项 P0 红线（`V1`–`V6`）。只要触发任意 `1` 项（`Veto > 0`），无论 `M` 或 `R` 多高，本轮验收强制判 **`FAIL`**，必须优先归零后方可放行。
4. **双会话独立记账（严禁跨会话替代）**：`GNOME 49` 与 `aero7-dwm` 拥有完全不同的合成管线（Mutter/Clutter/Cogl vs Rust/Smithay/GLES 3.2），两者**必须分别独立出具 `(M, R, Effective, Veto, Grade)` 记分卡**。严禁用 `aero7-dwm` 的实机截图或光学反演数据替代 `GNOME 49` 验收，反之亦然。

---

## 二、机制维度（Mechanism, `M`, 0–100 分）

评估实现是否在底层架构、宿主管线语义、全状态机与系统治理上真正站得住脚。

| 子项 | 权重 | 核心判据 | 典型失分 / 违规示例 |
| :--- | :---: | :--- | :--- |
| **M1 宿主管线语义等价** | **25** | 严格遵循目标宿主渲染/合成/输入管线的真实语义（GNOME 49：`Shell.BlurMode.BACKGROUND` 预乘语义、`St.DrawingArea` repaint 禁布局查询；`aero7-dwm`：Smithay `render_loc = space_loc - win.geometry().loc` 对齐、真双 Pass FBO 与 Explicit Sync），确保公式在真实运行时等价于 Win7 机制而非纸面抄录。 | 对 `Shell.BlurMode.BACKGROUND` 2% 触发层做无条件去预乘导致实心发白；`client_surface_under` 漏减 `win.geometry().loc` 导致 CSD 窗口命中错位。 |
| **M2 全状态机与边界行为** | **30** | 覆盖 Active / Backdrop / Hover / Pressed / Disabled / Maximized / Minimized / Popup / Multi-monitor / 5 语言等完整状态迁移，并由**行为级/数学级/状态机级**自动化测试验证（`cargo test --workspace`、Python 状态与光学测试、安装卸载沙箱测试）。 | 仅测试默认激活态、遗漏失焦 `:backdrop` 或带阴影 popup 命中边界、未覆盖中文/日文/韩文参数化文案。 |
| **M3 系统集成与零破坏** | **25** | `disable()` 信号/定时器/Actor 零泄漏；`install.sh` 与 `uninstall.sh` 100% 对称；GDM 与系统级 Schema 自愈；裸金属宿主受保护在线业务全程 `active` 零干扰；空闲与交互态资源（CPU/VRAM/FD）零泄漏。 | 安装写入遗留脏 `dconf` 状态导致 GDM 停用扩展；未清理临时进程或触发 `cogl_buffer_unmap` 崩溃。 |
| **M4 规范与资产隔离** | **20** | `preflight.py --scope all --strict-i18n` 与 `dwm_preflight.py` 双双 `0 err / 0 warn`；严守 ADR-0003（`100%` 整数缩放 + Win7 125% UI 几何 + 纯净 `9pt` 5 档清晰字号）、ADR-0005 三重 Git 零泄漏门禁、`--no-byoa` 降级不崩溃及纯 Unix LF 换行。 | CSS 混写预乘字号破坏 5 档清晰字体；原版资产或凭据误入跟踪；`--no-byoa` 缺资产崩溃。 |

### 反作弊（Anti-Gaming）硬规则
- **纯源码正则/字符串存在性测试封顶**：若某模块的自动化测试仅校验源码文本包含特定关键字/常量（如单纯 `assertIn` / 正则匹配），而缺乏对渲染方程、坐标变换、状态迁移或真实像素/行为输出的可执行验证，则该模块的 `M1 + M2` 得分**最高封顶为 40%（`22 / 55` 分）**。

---

## 三、现实维度（Reality, `R`, 0–100 分）

评估在**裸金属物理机（AlmaLinux 10.3 + NVIDIA GTX 750 Ti + `2560×1440 @ 100%`）**上、人眼与像素级测量工具真实看到的最终体验。所有 `R` 项必须基于真实无损抓图（`ffmpeg -f kmsgrab`）或真机遥测，严禁凭代码推演打分。

| 子项 | 权重 | 核心量化判据（对照真实 Win7 Ultimate SP1 2K 参考机） |
| :--- | :---: | :--- |
| **R1 光学与玻璃质感** | **35** | **GNOME 49**：任务栏烟熏基底与真 Win7 `|ΔL| ≤ 10.0` 且 `|ΔB| ≤ 18.0`；开始菜单蓝水晶右栏上下区 `|ΔL| ≤ 12.0` 且 `B > R`；显示桌面竖条 `|ΔL| ≤ 12.0`；窗口标题栏真折射毛玻璃 `105 ≤ L ≤ 228`、`B ≥ R + 15`、`std ≥ 3.0`。<br>**`aero7-dwm`**：Sheet-of-Glass Active/Backdrop RGB 透射反演单通道误差 `< 3.0%`、模糊核 PSF `σ` 误差 `< 10%`、斜向反光与非对称投影清晰自然。 |
| **R2 几何排版、控件与输入精度** | **25** | 窗口外框/标题栏/三联键圆角裁切零方角溢出；默认窗口尺寸完整容纳内容零裁切（如控制面板底部“程序”全显）；**鼠标光标视觉热点与实际命中控件偏差 `≤ 1px`**（覆盖 CSD 阴影窗、SSD 窗与带阴影 Popup）；5 语言文案清晰无重叠、无乱码、无原始 key 泄漏。 |
| **R3 动态交互与流畅度** | **20** | 打开/关闭开始菜单或飞出面板时，任务栏亮度零跳变（`|ΔL| ≤ 2.0` 且 `max|ΔRGB| ≤ 3.0`）；拖拽/缩放/动效无撕裂卡顿（`aero7-dwm` 多窗满载贴近 74.6Hz 物理刷新率）；稳态空闲 GPU `0%`、空闲跳帧合规、VRAM 无持续增长。 |
| **R4 五场景闭环健康度** | **20** | 裸金属五核心场景（①桌面与任务栏、②开始菜单、③资源管理器与控制面板双窗、④用户锁屏、⑤GDM 登录）全部原生 `2560×1440` 无损抓图通过 `verify_5scenes_optical.py`（或 `aero7-dwm` 对等实机套件）；`verify` `failures = 0`；`journalctl` 0 新增扩展/合成器错误；`coredumpctl` 0 新增崩溃。 |

---

## 四、P0 一票否决清单（Veto, 触发任意 1 项即 `FAIL`）

| 编号 | 否决项 | 触发条件（任一成立即否决） |
| :---: | :--- | :--- |
| **V1** | **崩溃或默认界面回退** | 发生 `gnome-shell` / `aero7-dwm` / 核心应用崩溃（`SIGSEGV` 等），或锁屏/GDM 退化为默认深灰 Adwaita 界面。 |
| **V2** | **假毛玻璃 / 糊白 / 死灰雾** | 窗口标题栏、任务栏或开始菜单玻璃区退化为不透明白块/灰雾，或完全丢失背景模糊透射。 |
| **V3** | **跨状态壳层光学跳变** | 开始菜单/飞出面板开关导致任务栏或壳层区域亮度突变 `|ΔL| > 2.0` 或 `max|ΔRGB| > 3.0`。 |
| **V4** | **显性 UI 故障或指针命中错位** | 出现原始 i18n key / 语言代码泄漏、密码框脏阴影、壁纸黑边留白（letterbox）、主内容裁切，或**指针视觉位置与实际触发位置偏差 `> 2px`**。 |
| **V5** | **跨会话张冠李戴 / 纸面代实测** | 使用 `aero7-dwm` 的实机证据替代 `GNOME 49` 验收（或反之），或涉及视觉/交互变更却未做裸金属真机抓图/实测即宣称达标。 |
| **V6** | **宿主业务受损或资产泄漏** | 中断物理机受保护在线服务（`nginx` / `postgresql` / `photogallery@*` / `frpc-photogallery`），破坏安装卸载对称性，或将原版 Win7 资产/凭据提交进 Git。 |

---

## 五、四象限评级矩阵与放行门禁

| 评级 | 判定条件 | 处理动作 |
| :---: | :--- | :--- |
| **A（Release Ready）** | `Veto == 0` 且 `M ≥ 85` 且 `R ≥ 85`（`Effective ≥ 85`） | 允许里程碑收口与版本发布。 |
| **B（Acceptable w/ Debt）** | `Veto == 0` 且 `70 ≤ Effective < 85` | 允许合入主分支，但必须在 `PERFORMANCE_LOG.md` 显式列出短板子项及下一批次收敛计划。 |
| **TRAP（高 M 低 R 陷阱）** | `Veto == 0` 且 `M ≥ 80` 且 `R < 70` | **禁止放行**。停止堆叠新功能或纯正则单测，立即转入裸金属实拍对标与光学/几何/交互校准。 |
| **FRAGILE（低 M 高 R 换皮）** | `Veto == 0` 且 `R ≥ 80` 且 `M < 70` | **禁止放行**。补齐宿主管线语义、失焦/多语状态机、对称回滚与防回归单测。 |
| **FAIL（红灯打回）** | `Veto > 0` 或 `Effective < 70` | **强制打回**，优先清零全部 P0 Veto 并补齐短板维度。 |

---

## 六、自动化度量工具链与台账记录规范

1. **GNOME 49 五场景光学门禁 + 双维度记分卡**：
   ```powershell
   # 1. 运行标准 5 场景像素审计并生成双维度记分卡 JSON
   powershell -NoProfile -ExecutionPolicy Bypass -File .agents/skills/aero7-deploy-verify/scripts/remote_ops.ps1 -Action optical-audit -OutPath build/captures/audit_5scenes

   # 2. 也可直接调用脚本并传入机制侧遥测，输出完整 (M, R, Effective, Veto, Grade)
   python .agents/skills/aero7-deploy-verify/scripts/verify_5scenes_optical.py `
     --desktop build/captures/audit_5scenes/b2_01_desktop.png `
     --startmenu build/captures/audit_5scenes/b2_02_startmenu.png `
     --windows build/captures/audit_5scenes/b2_03_both_windows.png `
     --lockscreen build/captures/audit_5scenes/b2_04_lockscreen.png `
     --gdm build/captures/audit_5scenes/b2_05_gdm.png `
     --win7-desktop build/captures/audit_5scenes/win7_01_desktop.png `
     --win7-startmenu build/captures/audit_5scenes/win7_02_startmenu.png `
     --scorecard --session gnome49 `
     --preflight-passed --tests-passed --verify-passed --coredumps 0
   ```
2. **能力覆盖矩阵的双维警示（`win7_coverage_report.py`）**：
   - 矩阵项（`docs/win7_aero_matrix*.json`）中的传统 `score` 明确标注为**机制实现度（`Mechanism`）**，不再等价于真机视觉达标率；
   - 支持可选字段 `reality_score`（`0.0–1.0`），报告器同步输出 `mechanism_coverage_pct`、`reality_coverage_pct` 与 `effective_dual_pct = min(M, R)`，未录真机验证项时显式提示 `Reality unverified`。
3. **`docs/PERFORMANCE_LOG.md` 强制记账模板**：
   每次功能交付或视觉/性能专项收口后，必须在 [docs/PERFORMANCE_LOG.md](PERFORMANCE_LOG.md) 中附上双会话独立记分表：

   | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
   | :--- | :---: | :---: | :---: | :---: | :---: |
   | `GNOME 49` | `xx (m1/m2/m3/m4)` | `xx (r1/r2/r3/r4)` | `xx` | `0` | `A / B / FAIL` |
   | `aero7-dwm` | `xx (m1/m2/m3/m4)` | `xx (r1/r2/r3/r4)` | `xx` | `0` | `A / B / FAIL` |
