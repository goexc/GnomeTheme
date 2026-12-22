# Aero7 Glass Suite 性能实测台账（Performance Benchmark Log）

> **治理约定**：
> 1. **主实测环境（2026-12-14 切换）**：已正式弃用 AlmaLinux 测试虚拟机，所有新增功能、视觉校准与性能优化均直接在 **局域网裸金属物理机（AlmaLinux 10.3 + NVIDIA GTX 750 Ti + `2560×1440 @ 74.6Hz`）** 完成实测并在此记录性能指标（原 VMware VM 基线保留为历史对照参考）。
> 2. **隐私与凭据隔离**：本文档入 Git 跟踪，**严禁**记录任何内网 IP、账号密码、本地绝对路径或生产宿主私有业务名称（机器连接信息统一由 gitignored `deploy.local.json` 管理）。

---

## 一、主基准环境画像（脱敏）

| 维度 | 主开发与实测环境：AlmaLinux 10.3 局域网裸金属物理机 | 历史归档对照：已停用 AlmaLinux VMware VM |
| :--- | :--- | :--- |
| **机器形态** | 裸金属物理机（无 Hypervisor） | VMware Workstation 虚拟化（已于 2026-12-14 停用） |
| **CPU / 内存** | `Intel Core i5-4460` (`4C/4T @ 3.20GHz`) / `7.7 GiB` 内存 | `4 vCPU` (`i7-8700K`) / `7.5 GiB` 可用内存 |
| **操作系统与内核** | AlmaLinux 10.3 (`6.12.0-264.25.1.el10_3.x86_64`) | AlmaLinux 10.3 (`6.12.0-264.24.1.el10_3.x86_64`) |
| **图形硬件与驱动** | `NVIDIA GeForce GTX 750 Ti` (`PCI 10de:1380`，**NVIDIA `580.178.04` 闭源 Maxwell 驱动**，`nvidia-drm modeset=Y fbdev=Y`，GLES 3.2 + Vulkan 1.4.312) | VMware SVGA II (`vmwgfx 2.21.0` + `Mesa 26.1.1` `SVGA3D; LLVM;`) |
| **桌面栈与显示** | `GNOME Shell 49.5` + `Mutter 49.4` + `GDM 47.0` + `GTK 4.16.7` + `Libadwaita 1.6.10` (Wayland `HDMI-A-1 2560×1440@74.6Hz`，`graphical.target`，Aero7 全量套件已部署) | `GNOME Shell 49.5` + `Mutter 49.4` + `GTK 4.16.7` + `Libadwaita 1.6.10` (Wayland `2560×1440@60Hz`) |

---

## 二、标准采集指标项（每次实测必录）

1. **渲染与同步能力**：`GL_RENDERER`、`DRM_IOCTL_WAIT_VBLANK`、`DRM_CAP_SYNCOBJ`、`EGL_KHR_swap_buffers_with_damage` / `EGL_KHR_partial_update`、显示分辨率与缩放比。
2. **Shell 着色器与日志健康度**：`journalctl` 中 `Over 50 separate fragment/vertex shaders / programs` 出现次数、`Invalid sequence for VSYNC` 告警、`Ignoring length property` CSS 告警、JS 未捕获异常与 disposed Actor 报错数。
3. **进程资源基线**：`gnome-shell` 空闲与高频交互期 `%CPU` / `RSS (MiB)`；原生 GTK4 应用（`aero7_explorer` 等）使用的 `GSK` 渲染后端（是否触发 `libvulkan_lvp.so` 探测）、冷启动耗时与 `RSS`。
4. **高频交互体感与帧稳定性**：
   - 开始菜单开关首帧延迟与淡入顺滑度；
   - 任务栏悬停 Hot-Track 横滑与 Aero Peek 切窗响应；
   - `2560×1440` 带毛玻璃标题栏窗口拖动/缩放帧流畅度；
   - `Super+Tab` Flip 3D 打开与滚轮/键盘切换流畅度；
   - 窗口打开/最小化/还原动效同步度（玻璃层有无闪现跳变）。
5. **双维度评判记分卡（[docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：
   - 对 `GNOME 49` 与 `aero7-dwm` 双会话分别独立出具机制分 `M (M1/M2/M3/M4)`、现实分 `R (R1/R2/R3/R4)`、木桶有效分 `Effective = min(M, R)`、P0 否决数 `Veto` 与评级 `Grade`。

---

## 三、历史实测记录（按时间倒序）

### [GDM `Other User` (`root`) 认证状态机根因修复（适配 GNOME Shell 49 `AuthServices` `REUSE_USERNAME` 软重置）] 2026-12-22
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` *(本次仅改动 `src/logon/` 与 `src/scripts/install.sh` GDM dconf 片段，`aero7-dwm` 零改动，沿用 100.0 基线)* | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **根因诊断与修复**：
  - **上游 GNOME Shell 49.5 机制根因实证**：对上游 `libshell-17.so` 内置 `gdm/authServicesLegacy.js`、`gdm/authServices.js` 与 `gdm/loginDialog.js` 源码实测分析确认：GDM 首次调用 `authPrompt.begin({ userName })` 时 `AuthServicesLegacy._selectedMechanism` 初始为 `null`，不立即启动 PAM 会话，而是先发出 `mechanisms-changed` → `LoginDialog._onMechanismsChanged()` 选中 `gdm-password` → `selectMechanism()` → `reset({ softReset: true })` → 触发 `'reset'` 信号并传入 `ResetType.REUSE_USERNAME (= 2)`。旧版 `src/logon/logonAuthPrompt.js` 的 `'reset'` 监听器忽略了 `resetType` 参数，无条件清空 `_pendingOtherUserPassword = null` 并置 `_gdmOtherUserMode = false`，在 PAM 真正下发密码提示前就把用户刚输入的密码丢弃并把表单打回单框密码输入态，造成“登录 `root` 后再次要求输入密码且最终提示密码错误”。
  - **代码修复与回归单测**（`src/logon/logonConstants.js`、`src/logon/logonAuthPrompt.js`、`src/logon/logonUserWall.js`、`src/scripts/install.sh`、`tests/test_win7_mech_r3_shell_logon.py`、`tests/test_win7_mech_logon_uxtheme.py`）：
    1. `logonConstants.js` 导出 `RESET_TYPE`（`PROVIDE_USERNAME: 0`、`DONT_PROVIDE_USERNAME: 1`、`REUSE_USERNAME: 2`）；
    2. `logonAuthPrompt.js` 的 `'reset'` 监听器改为按 `resetType` 分流：当收到 `RESET_TYPE.REUSE_USERNAME` 且存在 `_pendingOtherUserPassword !== null` 时，保留 `_pendingOtherUserPassword`、`_gdmOtherUserMode` 与 `'loading'` 过渡态，等待 PAM 就绪后的 `'prompted'` 信号一次性提交密码；当认证失败触发 `REUSE_USERNAME` 且仍处于 `_gdmOtherUserMode` 时，保留双框模式使点击错误提示 `[OK]` 后回到含原用户名的双输入表单并自动聚焦密码框；在 `syncAuthPromptState()` 中对挂起交接期保持 `'loading'` 防闪烁，在 `setAuthUiState()` 进入 `'error'`/`'welcome'` 时显式清理 `_pendingOtherUserPassword`；
    3. `logonUserWall.js` 加固 `submitOtherUserForm()`：若上游 PAM 已处于 `_queryingService` 密码提示态（`_entry === _passwordEntry`），对同用户直接提交密码（严禁误切至 `_textEntry` 把用户名当作密码提交）；若用户中途改名则先干净 `reset()` 再重启认证；
    4. `src/scripts/install.sh` 在写入 `/etc/dconf/db/gdm.d/99-aero7-glass` 时增加条件式 `[org/gnome/desktop/input-sources] sources=[('xkb', 'us')]` 兜底（注：裸金属实测证实 GNOME Shell 49 GDM 会直接读取 `systemd-localed` `X11 Layout`，该日志告警属无害信息且不影响含符号长密码的一次性登录）；
    5. 新增 Node.js 真运行时状态机回归测试 `test_13_gdm_other_user_gnome49_soft_reset_handoff_and_guard`（完整覆盖 GNOME 49 `REUSE_USERNAME` 软重置交接、错密码重试保留双框模式、PAM 已就绪直提防呆与全量 `PROVIDE_USERNAME` 清理 4 个场景）。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实机端到端验收**：
  - 预检与单测：`preflight.py --scope all --strict-i18n` **`0 err / 0 warn`**；`js_outline.py --check` **`34/34` OK**；LogonUI/GDM 4 组单测 **`47/47` 全部通过**。
  - 实时 GDM 物理机 `/dev/uinput` 全链路实测与 KMS 2K 无损抓图验证（`build/captures/verify_gdm_root/gdm_01..05.png`）：
    1. `gdm_01_wall.png` → `gdm_02_other_form.png`：`Esc` 进入 Win7 横向用户墙 → 选择 `Other User` 进入双输入表单，光标自动聚焦 `User name`；
    2. `gdm_03_wrong_pw_error.png`：输入 `root` + 错密码回车后 **`111ms`** 内由 `unix_chkpwd` 单次校验拒绝（零二次索要密码），立即呈现 Win7 `Other User` 错误页（`The user name or password is incorrect.` + `[OK]`）；
    3. `gdm_04_after_error_ok.png`：按回车确认 `[OK]` 后精准返回双输入 `Other User` 表单，完整保留 `root` 用户名且 1px 闪烁光标自动聚焦清空后的密码框；
    4. `gdm_05_root_logged_in.png`：直接键入正确 `root` 密码并回车，**`103ms`** 内 `gdm-password` 单次认证成功（零二次索要密码、零误报密码错误），呈现 Win7 `Welcome` 过渡并成功开启 `pam_unix(gdm-password:session): session opened for user root(uid=0)` 实时 GUI 会话；
    5. 验毕清理临时 `root` 测试会话并恢复 GDM 登录界，`coredumpctl` **`0`** 崩溃，全部宿主机受保护在线生产服务保持 `active` 零中断。

### [`aero7-dwm` SSD 窗口上/左侧 ~5mm 蓝白虚影根因修复（移除误用 `STREAM/971 part 34` 并启用四边平滑暗色解析投影）] 2026-12-20
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` *(本次仅改动 `aero7-dwm` SSD 阴影管线，GNOME Shell 零改动，沿用 100.0 基线)* | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **根因诊断与修复**：
  - **像素级根因实证**：对 Chrome 窗口外围逐像素差分及对图集 `dwm_atlas.png` 中 `STREAM/971 part 34`（`rect=[327, 0, 555, 350]`）实采 RGBA 证明：`part 34` 实际为**左上半透明白色高光遮罩**（上边 `(254,254,254,95)`、左边 `(254,254,254,99)`、中心/右边/底边均为全透明 `(0,0,0,0)`），并非暗色外阴影。旧代码 `push_dwm_atlas_shadow()` 将 `part 34` 渲染在非最大化 SSD 窗口外围 `(-24px, -18px)`（在 27" 2K 屏幕上恰好呈现约 5mm 蓝白虚影，RGB 较壁纸反亮 `+97/+79`）且同时置 `u_draw_shadow = 0.0` 抑制了着色器暗色阴影，导致右/下边无阴影。
  - **代码修复与单测**（`aero7-dwm/crates/aero7-dwm/src/render/mod.rs`、`render/shaders.rs`）：
    1. 移除 `push_dwm_atlas_shadow()` 及 `use_atlas_shadow` 分支，通过 `ssd_outer_shadow_pad()` 统一为所有非最大化 SSD 窗口（Google Chrome、Firefox、XWayland 应用等）启用 `AERO_GLASS_FRAME_TEX_SHADER` 的纯暗色双阶段解析阴影（`shCol = vec3(0.004, 0.012, 0.032)`，激活 `24px` / 非激活 `12px`）；
    2. 校准 `AERO_GLASS_FRAME_TEX_SHADER` 与 `AERO_FRAME_FALLBACK_PIXEL_SHADER` 的阴影扩散半径 `spread = max(u_shadow_pad - shOffset.y - 1.0, 1.0)`（`shOffset.y = mix(2.0, 4.0, u_focused)`），确保上/左/右/下四条外边在触及 `elem_rect` 边界前全部平滑衰减至精确 `0.0`，杜绝底边硬截断接缝；
    3. 新增 `eval_win7_ssd_drop_shadow_alpha` 及 2 项回归单测：`test_win7_ssd_analytic_shadow_dark_and_zero_at_quad_edges` 与 `test_ssd_outer_shadow_pad_always_uses_analytic_dark_shadow`。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实机端到端验收**：
  - 预检与单测：`dwm_preflight.py` 与 `preflight.py --scope all --strict-i18n` 双 **`0 err / 0 warn`**；Rust Workspace **`180/180` 全绿（0 警告：`163` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`）**；Release 二进制原子安装至 `/usr/local/bin/aero7-dwm`。
  - 隔离 VT3 KMS 2K 无损实拍逐像素差分验收（`07_desktop_bg.png` vs `08_chrome_zero_ghost.png` 与 `cropB_topleft/topright/botleft/botright.png`）：
    - **上外缘（`d=1..28`）**：`MAX_BRIGHTENING = 0`（旧版 `+97` 虚影归零），柔和暗影 `diff=(-1,-7,-12) → (0,0,0)`；
    - **左外缘（`d=1..28`）**：`MAX_BRIGHTENING = 0`（旧版 `+79` 虚影归零），平滑暗影 `diff=(-1,-21,-34) → (0,0,0)`；
    - **右外缘（`d=1..28`）**：`MAX_BRIGHTENING = 0`，与左侧像素级对称 `diff=(-3,-22,-34) → (0,0,0)`；
    - **下外缘（`d=1..28`）**：`MAX_BRIGHTENING = 0`，饱满 Win7 暗色底影 `diff=(-25,-52,-58) → (-5,-11,-13) → (0,0,0)` 且无硬截断；
    - 四角 2× 放大复检外框圆角、单胶囊 `_ □ ×` 水晶按钮与双层内蚀刻框均锐利无瑕；全程 `coredumpctl` **`0`** 崩溃，全部宿主机受保护在线生产服务保持 `active` 零中断。

### [`aero7-dwm` 通用 SSD 窗口毛玻璃/水晶按钮/双层蚀刻内框 1:1 精修与 Google Chrome 1:1 Win7 视觉校准（方案 A）] 2026-12-20
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` *(本次仅改动 `aero7-dwm` SSD 渲染器与宿主机用户级 Chrome 封装配置，GNOME Shell 零改动，沿用 100.0 基线)* | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **根因诊断与精修**：
  - **`aero7-dwm` SSD 外框精修**（`render/shaders.rs`、`render/mod.rs`、`render/title_text.rs`）：
    1. 在 `AERO_GLASS_FRAME_TEX_SHADER` 中为非最大化 SSD 窗口（`u_has_ssd > 0.5`）补齐与原生 Aero7 GTK4 窗口一致的轻透冰蓝玻璃釉层（`ssdTopCol`/`ssdBezelCol` 平滑过渡），消除此前 SSD 标题栏偏暗蓝、与原生 GTK4 窗体观感不一致的问题；
    2. 启用与 `tokens/aero7-tokens.json` 1:1 对齐的无缝单胶囊 Win7 水晶标题按钮（`_ □ ×`，珊瑚红关闭键 + 透亮天蓝最小化/最大化键 + 1px 共享分隔线），彻底消除 `STREAM/971` 三枚独立按钮贴图并排拼接导致的双线白缝/橙缝与中心发暗问题；
    3. 柔化 `title_text.rs` 亮玻璃文字白色光晕（`glow_gain 4.6→2.7`、`glow_cap 0.92→0.64`）并下调 `p=55` 叠加雾层透明度（`0.72→0.34`），消除标题文字背后过曝白团；
    4. 将 `AERO_GLASS_FRAME_TEX_SHADER` 与 `AERO_FRAME_FALLBACK_PIXEL_SHADER` 的客户区边界改用精确 `sdBox2D` 双层蚀刻细边（`1px` 深色蚀刻内框 + `1px` 白色微亮外高光，并经 `dist < -1.8 / -2.3` 裁切于外圆角之内），彻底消除底角黑色毛刺；新增回归单测 `test_ssd_frame_shader_seamless_caption_and_double_bevel_cavity`。
  - **Google Chrome `1:1` 缩放与 Win7 配色校准**（物理机用户配置）：
    - 用户封装 `~/.local/bin/google-chrome` 启用 `--ozone-platform-hint=auto --disable-features=Vulkan --force-device-scale-factor=1 --enable-wayland-ime --wayland-text-input-version=3`，消除 Chrome 读取 `text-scaling-factor=1.25` 导致的整窗与顶栏 1.25× 过度膨胀（恢复精准 `1400×960`）；
    - 配置 `Default/Preferences`：`custom_chrome_frame: false`（杜绝重复 `- □ ×` 按钮）、Win7 冰蓝主题配色（`color_scheme2=1`、`user_color2=-11104052`、`color_variant2=1`）与 2K 舒适网页默认缩放 `110%`。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实机端到端验收**：
  - 预检与单测：`dwm_preflight.py` 与 `preflight.py --scope all --strict-i18n` 双 **`0 err / 0 warn`**；Rust Workspace **`178/178` 全绿（0 警告：`161` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`）**；Release 二进制原子安装至 `/usr/local/bin/aero7-dwm`。
  - 隔离 VT3 KMS 实拍与放大像素复检（`build/captures/verify_chrome/05_chrome_planA_restored.png`、`07_chrome_planA_sidebyside.png`、`cropA_topleft/topright/botright.png`）：
    - 窗口尺寸精确收敛至 `1400×960`（`focused: true`），右上角 `_ □ ×` 水晶胶囊无缝无暗边且与同屏原生 `aero7-cmd` 完全一致，标题光晕自然通透，底角双层内蚀刻框与 8px 外圆角同心零毛刺，Chrome 冰蓝界面与 Win7 外框高度协调；
    - 全程 `coredumpctl` **`0`** 崩溃，全部宿主机受保护在线生产服务保持 `active` 零中断。

### [全新仿 Windows 7 `cmd.exe` 原生 GTK4/VTE 命令行窗口（`aero7-cmd` / `org.aero7.CommandPrompt`）双会话上线与 `aero7-dwm` 全入口接管] 2026-12-18
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **核心实现（零外部 pip 依赖，纯 stdlib + 系统 `GTK 4.16` + `Vte-3.91`）**：
  - `src/apps/cmd/cmd_core.py`、`src/apps/cmd/aero7_cmd.py`、`src/apps/cmd/cmd.css`、`src/apps/cmd/org.aero7.CommandPrompt.desktop.tmpl`：
    - 1:1 复刻 Windows 7 Ultimate `cmd.exe` 视觉与交互：继承 `Aero7AppWindow`（36px 毛玻璃标题栏 + 9px 四周透明边框 + `aero_dwm_v1` 真 GPU 毛玻璃 + 经典 `C:\_` 图标 + `_ □ ×` 水晶按钮，零标签栏/现代工具栏），内嵌纯黑 `#000000` 终端画布 + `#C0C0C0` 银灰文字 + 闪烁下划线光标 + Win7 17px 经典银灰竖向滚动条 + 经典 16 色调色板；
    - 启动首行动态读取 `/etc/os-release` 并通过 `vte.feed()` 注入精简仿 Win7 版本头（中文默认 `AlmaLinux OS [版本 10.3]`，5 语对齐，零污染 `~/.bashrc` 与 bash 历史记录，支持 `--no-banner` / `-c` / `-e` 自动跳过），随后拉起真实交互式 `/bin/bash` PTY；
    - 通过 `Aero7AppWindow.populate_system_menu_extras()` 扩展标题栏 `C:\_` 系统菜单（追加 `编辑 ▸` 复制/粘贴/全选/查找/清屏、`新建窗口 Ctrl+Shift+N`、`默认值`、`属性`）；
    - 内置 Win7 四标签 `“命令提示符”属性` 属性页（`选项 / 字体 / 布局 / 颜色`，16 色调色板使用 Cairo `DrawingArea` 精准直绘防 GTK 按钮主题覆盖，持久化至 `~/.config/aero7-cmd/prefs.json` 并实时生效）与 Win7 非模态查找框（`Vte.Regex`）、快速编辑右键复制/粘贴、`Shift+右键` 经典菜单及文件拖放自动引用转义；属性/查找模态弹窗声明 `skip_taskbar=True`，避免任务栏产生多余图标；
  - 双会话兼容与 `aero7-dwm` 全入口接管：
    - `src/scripts/install.sh` / `uninstall.sh` 对称注册/卸载 `aero7-cmd` 与 `org.aero7.CommandPrompt.desktop`；`src/extension/modules/windowGlass.js` 将 `CommandPrompt` / `aero7_cmd` 纳入 `CLASSIC_AERO7_HEADER_RE`（GNOME 49 下同样具备 36px 经典 Aero7 毛玻璃标题栏）；`src/apps/run/aero7_run.py`（`Win+R` `cmd` / `powershell` / `wt`）优先拉起 `aero7-cmd`；`src/explorer/fs_backend.py` 在 `aero7-dwm` 会话中优先拉起 `aero7-cmd --cwd`，在 GNOME 49 中保留既有 `ptyxis` 入口互不破坏；
    - `aero7-dwm`（`shell/start_menu.rs`、`shell/taskbar_state.rs`、`shell/superbar.rs`、`shell/icon_theme.rs`、`shell/i18n.rs`、`input.rs`、`state.rs`）：开始菜单固定项与 Jump List、任务栏默认固定快捷方式、桌面右键「在此处打开命令窗口(W)」与 `Win+Enter` 快捷键全面切换为 `aero7-cmd`；同步修复 `state.rs` 中 `LiveWindowInfo.app_id` 被 `custom_icon_name` 覆盖导致固定任务栏图标分裂的合成器根因（解耦 `app_id` 分组键与 `custom_icon_name` 图标渲染键，并补充回归单测 `test_custom_icon_name_never_splits_pinned_aero7_cmd_slot`）。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实机端到端验收**：
  - 预检与全套单测：`preflight.py --scope all --strict-i18n`（82 Python / 16 CSS / 32 i18n 字典）与 `dwm_preflight.py`（46 Rust / 14 GLSL）双 **`0 err / 0 warn`**；Python 全量单测 **`611/611` 全部通过（含新增 `tests/test_aero7_cmd.py` 6/6 与安装卸载 12 项对称性测试）**；Rust Workspace **`177/177` 全绿（`160` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`）**；
  - GNOME 49 兼容性核验：远端 GTK 4.16 实测 `16/16` CSS 文件 `0` 解析错误 `0` 警告、`16/16` 原生应用模块（含 `aero7_cmd` + `Vte-3.91`）全部成功导入、`desktop-file-validate` 零提示通过、`windowGlass.js` `CLASSIC_AERO7_HEADER_RE` 精确命中 `org.aero7.CommandPrompt`；
  - 隔离 VT3 KMS 6 场景 2K 无损实拍复验（`build/captures/verify_cmd/01..06`）：开始菜单与任务栏固定位均显示「命令提示符」`C:\_` 图标；左键点击任务栏固定位直接拉起 `org.aero7.CommandPrompt` 并无缝合并入原固定槽（零分裂）；`aero_dwm_v1` `9/9/36/9` 真毛玻璃生效，首行清晰呈现 `AlmaLinux OS [版本 10.3]` + 真实 `/bin/bash` 执行 `uname -r; echo AERO7_CMD_OK` 输出完整；点击左上角 `C:\_` 弹出统一中文系统菜单；点击「属性」弹出 4 标签属性页（`skip_taskbar=True` 任务栏零多余图标）且「颜色」页 16 色 Win7 调色板色彩精准锐利；全程零异常/零告警、`coredumpctl` **`0`** 崩溃、宿主机全部受保护在线生产服务保持 `active` 零中断。

### [`aero7-dwm` 开始菜单 Win7 Aero Glass 1:1 视觉重构与任务栏快捷方式悬停边框修正] 2026-12-18
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` *(本次仅改动 `aero7-dwm` Rust 合成器，GNOME Shell 零改动，沿用当日 5 场景 `8/8` 基线)* | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **缺陷 1：`aero7-dwm` 开始菜单整体视觉与 Win7 Aero Glass 失调（根因与 1:1 重构）**：
  - **根因**：
    1. 外边框与背景：`start_menu_rect` 悬空在 `x=2` 且复用通用四角圆角 `AERO_GLASS_PANEL_TEX_SHADER`，叠加了过亮白色斜向反光与顶部聚光带，致使右侧蓝玻璃栏亮度虚高至 `L=172..186`（比真 Win7 SP1 中腹 `L=75` 偏亮 `+110`），白色文字被冲淡；
    2. 左侧布局与头像框：搜索框独立漂浮于白卡外部；头像框命中 781B 占位图且未检索 AccountsService 用户向日葵头像；
    3. 关机分裂键与角标菜单：`start-power-*.png` 均为相同 `6×74` 淡白条带被强行 9 宫格拉伸，且主键与角标键存在 `2px` 断缝；角标电源菜单缺少 Win7 26px 左侧图标槽、双线竖缝、分组蚀刻分隔线、投影与天空蓝光泽悬停；
    4. 右侧菜单悬停：原实现采用不透明浅白蓝框叠加粗白描边，掩盖白字且缺乏 Win7 立体暗玻璃质感。
  - **重构与单测**：
    - `aero7-dwm/crates/aero7-dwm/src/shell/cairo_util.rs`：扩展零 `-devel` 依赖的 Cairo 线性/径向渐变、四角独立圆角与 `EVEN_ODD` 填充封装；
    - `aero7-dwm/crates/aero7-dwm/src/render/shaders.rs`、`render/mod.rs`、`render/shell_pass.rs`：升级 `AERO_GLASS_PANEL_TEX_SHADER` 支持 `u_corner_radii`（底缘任务栏对接边 `0px` 直角、顶角 `9px` 圆角、底边投影零下溢）与按真 Win7 SP1 `StartMenuComposited::StartPanelPriv` 标定的 U 型烟熏蓝灰玻璃曲线（`v=0.03 L≈137` / `v=0.47 L≈74` / `v=0.91 L≈146`），剔除奶白反光条纹，补充 `eval_win7_startmenu_glass_rgb` 及回归单测 `test_win7_startmenu_glass_matches_sp1_smoked_slate_oracle`；
    - `aero7-dwm/crates/aero7-dwm/src/shell/start_menu.rs`：贴左贴底（`x=0`）停靠；重绘统一左白卡 + 内置 `#EBF3FD→#DCE6F4` 凹陷搜索底栏 + 渐隐蚀刻分隔线；接入真实用户向日葵头像与原生 Cairo 双层水晶突出头像框（悬停右侧项平滑切换为悬浮 3D 图标）；1:1 移植 Win7 右侧栏 50% 地平线双层暗玻璃悬停胶囊、零间隙 4 态光学水晶分裂关机键（含悬停青光光晕、底部青绿径向光斑与 3px 亮|暗|亮分缝）及带投影/26px 左侧槽/蚀刻分组线/天蓝渐变悬停的经典 Win7 角标电源菜单；新增单测 `test_start_menu_win7_docking_seamless_split_and_power_popup_rows`。
- **缺陷 2：底部任务栏未运行固定快捷方式全程显示左右边框（根因与修复）**：
  - **根因**：`aero7-dwm/crates/aero7-dwm/src/shell/superbar.rs` 在未运行固定磁贴的 `else`（闲置）分支硬编码绘制了左右两条 `rgba(1,1,1,0.14)` 竖线。
  - **修复与单测**：移除闲置分支边框绘制，仅在 `ha > 0.01` 悬停时按 `pinned_tile_side_border_alpha(ha)` 从 `0.0` 平滑淡入上下渐隐的玻璃侧边线与跟随指针主色 Hot-Track 光斑；新增单测 `test_pinned_unrunning_tile_hides_side_borders_until_hovered`。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实机端到端验收**：
  - 预检与单测：`dwm_preflight.py` 与 `preflight.py --scope all --strict-i18n` 双 **`0 err / 0 warn`**；Rust Workspace **`176/176` 全绿（0 警告：`159` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`）**；Release thin-LTO 二进制零警告编出并原子更新安装至 `/usr/local/bin/aero7-dwm`。
  - 隔离 VT3 KMS 6 组 2K 实拍与像素量化对比（对照真实 Win7 SP1 2K 基准）：
    - 开始菜单右栏开放玻璃区纵向 8 采样带（`v=0.05..0.94`）：均值误差由修复前 **`+70.4 / 255`**（最高 `+110.3`）收敛至 **`Mean |ΔL| = 5.10 / 255`**（中腹 `v=0.45`: `71.0 vs 75.0`，`v=0.55`: `78.8 vs 75.7`，底段 `v=0.94`: `145.1 vs 146.4`）；外框贴左贴底、底角直角、真实向日葵头像水晶框、右侧暗玻璃悬停胶囊、关机键悬停青蓝光泽及角标经典电源菜单全部一次通过目检；
    - 底部任务栏闲置固定快捷方式：边线列亮度差由修复前 **`+21.8 / +22.0`** 清零至 **`-0.1 / +0.1`**（完全无闲置边框），悬停资源管理器快捷方式时仅当前项平滑显现渐隐侧边（`+76.5`）与金色光斑，邻项保持 `+0.0` 零干扰；
  - 全程 `coredumpctl` **`0`** 崩溃，全部宿主机受保护在线生产服务保持 `active` 零中断。

### [`aero7-dwm` CSD 窗口外缘缩放热区点击一致性修复与任务栏浸水无反光 Win7 SP1 光学重标定] 2026-12-18
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` *(本次仅改动 `aero7-dwm` Rust 合成器，GNOME Shell 零改动，沿用当日 5 场景 `8/8` 基线)* | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **缺陷 1：CSD 窗口外缘调整尺寸光标区左键无法缩放（根因与修复）**：
  - **根因**：GTK4 CSD 窗口（资源管理器 `org.aero7.Explorer`、控制面板 `org.aero7.ControlPanel` 等）将 `wl_surface` `input_region` 向可见窗口几何（`xdg_surface.set_window_geometry` 即 `geo.client`）外侧延伸约 `12px` 作为无形缩放热区；悬停于 `+1..+11px` 外缘时，`client_surface_under()` 经 `win.surface_under(rel, ALL)` 正确命中表面并驱动客户端显示双箭头缩放光标，但 `wm/focus.rs` `window_under_with_ssd()` 仅检测 `geo.client.contains(pt)` 返回 `None`，导致 `input.rs` `handle_pointer_button()` 落入空桌面分支、失焦并吞掉 `BTN_LEFT`，出现“仅单侧箭头触碰边框时左键拖不动”的失配。
  - **修复与单测**：
    - `aero7-dwm/crates/aero7-dwm/src/wm/focus.rs`：新增纯逻辑 `classify_csd_window_hit(geo.client, pt, hits_surface)`，在 `window_under_with_ssd()` 中对非 SSD 窗口同步检测 `win.surface_under(pt - window_surface_render_origin(loc, bbox.loc), WindowSurfaceType::ALL).is_some()`，确保鼠标移动/光标切换与点击命中达到 **100% 像素级一致**；新增单测 `test_csd_outer_resize_halo_classifies_as_client_area_for_click_parity`。
    - `aero7-dwm/crates/aero7-dwm/src/input.rs`：同步用 `client_surface_under(state, pt)` 守卫空桌面左键点击、右键桌面菜单与 `Ctrl+滚轮` 桌面缩放分支，防止越出父窗边界的未裁剪 XDG 弹出菜单或 layer-shell 表面被误判为空桌面。
- **缺陷 2：`aero7-dwm` 底部任务栏存在镜面反光/光照感，偏离 Win7 SP1 浸水通透质感（根因与修复）**：
  - **根因**：对本地 Win7 SP1 原版 `aero.msstyles` 节点 `TaskBar2Composited::TaskBar`（`IMAGE/845`，`1×3` px）与真实 Win7 SP1 2K 桌面实拍逐行测光核对，证实真 Win7 任务栏除 1px 顶部深色外边（`rgba(0,0,0,0.600)`）与 1px 内侧半透白细边（`rgba(255,255,255,0.400)`）外，整个 48px 主体采用**完全均匀的 `58/255`（`22.75%`）深色烟熏吸收层**，**无顶部高光聚光带、无斜向白色反光条纹**；而原 `AERO_TASKBAR_TEX_SHADER` 叠加了 `topSheen (0.19) + upperBand (0.05) + streaks (0.11/0.06)`，导致 `dy=5` 亮度虚高至 `L=158.7`（较真 Win7 `L=91.7` 偏亮 `+67`），主体均值高达 `L=126.7`，呈现“强光照玻璃反光感”。
  - **修复与单测**：重写 `aero7-dwm/crates/aero7-dwm/src/render/shaders.rs` 中 `AERO_TASKBAR_TEX_SHADER` 与 `AERO_TASKBAR_FALLBACK_PIXEL_SHADER`，实现能量归一化 4 参数 DWM 玻璃基底（`normGain = min(1.12, 1.017 / sumBal)`）+ 均匀 `22.75%` 浸水烟熏主体 + 精确 1px 深边/1px 透白内边，彻底剔除 `topSheen` / `upperBand` / `streaks`，并将程序化“显示桌面”竖条兜底收敛至 `u_draw_proc_orb > 0.5` 以免二次增亮 BYOA 贴图；新增 CPU 光学镜像函数 `eval_win7_taskbar_glass_rgb` 与真源回归单测 `test_win7_taskbar_submerged_glass_matches_sp1_oracle_without_specular_glare`。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实机端到端验收**：
  - 预检与单测：`dwm_preflight.py`（46 Rust + 14 GLSL）与 `preflight.py --scope all --strict-i18n` 双 **`0 err / 0 warn`**；Rust Workspace **`173/173` 全绿（0 警告：`156` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`）**；Release thin-LTO 二进制零警告编出并原子更新安装至 `/usr/local/bin/aero7-dwm`。
  - **隔离 VT3 KMS + 真实 `/dev/uinput` 绝对指针外缘缩放实测**：
    - 文件资源管理器（`org.aero7.Explorer`）：右外缘 `+5px` 拖拽 `w=1056 → 1236 (+180px)`、底外缘 `+5px` 拖拽 `h=788 → 888 (+100px)`、左外缘 `-5px` 拖拽 `x=76 → 36, w=1236 → 1276 (+40px)`，外侧 `+50px` 点击空桌面干净失焦（`focused: false`）；
    - 控制面板（`org.aero7.ControlPanel`）：平滑移至右外缘 **`+8px`** 与 **`+11px`**（实拍清晰可见水平双箭头缩放光标仅左侧箭头尖端搭在窗口边框上），左键拖拽分别精确拉宽 `w=1140 → 1260 (+120px)` 与 `w=1260 → 1340 (+80px)`；
  - **任务栏 2K 无损 `kmsgrab` 逐行光学实测（对照真实 Win7 SP1 2K 基准，`x=900..2100`）**：
    - 1px 顶部外深边：DWM `L=46.91` vs Win7 `47.54`（**`ΔL = -0.63`**）；
    - 1px 顶部内白边：DWM `L=172.32` vs Win7 `173.22`（**`ΔL = -0.90`**）；
    - 顶部 `dy=5` 实测：DWM `L=90.41` vs Win7 `91.69`（**`ΔL = -1.28`**，彻底消除此前 `+67` 强反光过曝）；
    - 主体均值（`dy=2..48`）：DWM `RGB=(34.8, 98.8, 148.9) L=88.81` vs Win7 `RGB=(39.3, 101.0, 149.1) L=91.35`（**`ΔL = -2.53`**，`dy=4..40` 逐行稳定在 `ΔL = -1.25..-1.58`，零聚光灯带、零斜向反光条纹）；
  - 全程 `coredumpctl` **`0`** 崩溃，全部宿主机受保护在线生产服务保持 `active` 零中断。

### [`aero7-dwm` 窗口缩放/拖拽后指针卡死（`ClickGrab` 泄漏）与控制面板「个性化」Aero 主题悬停拉长双缺陷修复] 2026-12-18
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` *(Shell/LogonUI 零改动，沿用当日 5 场景 `8/8` 基线 + 共享 GTK 4.16.7 CSS 实测零拉长)* | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **缺陷 1：控制面板「个性化」Aero 主题列表悬停拉长（根因与验证）**：
  - **根因**：`src/tools/msstyles_compiler.py` 第 13 节为 `flowboxchild:hover` / `listview > row:hover` / `gridview > child:hover` / `listbox > row:hover`（及 `:selected` 态）设置了 `border: 3px solid transparent;`，而常态 `flowboxchild` 仅 `1px` 边框（`+4px` 宽高跳变）；「个性化」页 `theme_flow` 为 `Gtk.FlowBox(SelectionMode.NONE, homogeneous=True)`，单个子项悬停即触发全行 7 列同步拉长（`+28px`）或换行且叠加双层悬停框。
  - **修复与单测**：在 `msstyles_compiler.py`（GTK4 与 GTK3 第 13 节）锁定基础态与交互态均为 `border: 1px solid transparent;`（保持 `border-image` 3px 切片向内绘制零布局跳变），并在 `src/apps/controlpanel/controlpanel.css` 与 `controlpanel_dialogs.css` 中将非选择式 `flowbox > flowboxchild` 包装层去边框/去背景；新增 CSS 规则解析回归测试 `test_listview_and_flowboxchild_hover_never_changes_border_width_or_stretches_theme_gallery`；重编本地 `msstyles` 并同步至物理机。
- **缺陷 2：`aero7-dwm` 左键拖边调宽后窗口内悬停无响应且无法二次调宽（根因与验证）**：
  - **根因**：GTK4 CSD 窗口（如控制面板）在左键按下边缘时，`handle_pointer_button` 先将 `BTN_LEFT Pressed` 派发给 Smithay `PointerHandle`（写入 `pressed_buttons` 并安装 `ClickGrab` 锁定旧窗口原点），客户端随后发出 `xdg_toplevel::resize_request`（`move_request` 同源）；原实现未替换 `ClickGrab` 也未向客户端派发 `wl_pointer::leave`，且松开 `BTN_LEFT` 时 `input.rs` 提前 `return` 吞掉释放事件，导致 Smithay `ClickGrab` 与 `pressed_buttons` 永久残留、GTK4 `GDK_BUTTON1_MASK` 隐式抓取永久卡死，进而阻断后续全部悬停交互与再次调整宽度。
  - **修复与单测**：在 `input.rs` 实现泛型 `CompositorInteractiveGrab<D>` 及 `capture_pointer_for_interactive_op` / `release_interactive_pointer_grab` / `unset_interactive_pointer_grab_if_active`，在 `protocols/handlers.rs`（校验 `pointer.has_grab(serial)`）、`wm/snap.rs`、`wm/layout.rs`、`xwayland.rs` 与 `input.rs` 全路径接入：开始拖拽/缩放即以 `Focus::Clear` 替换 `ClickGrab` 并下发 `wl_pointer::leave` + `frame`，松手即排空 `pressed_buttons`、`restore_focus = false` 解绑并立即以新窗口几何重算 `update_pointer_focus_and_motion`；新增基于真实 Smithay `Seat` + `PointerHandle` 的端到端状态机单测 `test_interactive_resize_pointer_grab_clears_click_grab_and_restores_hover_and_second_resize`。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）实机端到端验收**：
  - 预检与单测：`dwm_preflight.py` 与 `preflight.py --scope all --strict-i18n` 双 **`0 err / 0 warn`**；Rust Workspace **`171/171` 全绿（0 警告）**；根目录 Python **`605/605` 全绿**（5 仅限 Linux 跳过）；Release 二进制与主题/应用已同步安装。
  - 隔离 VT3 KMS + 真实 `/dev/uinput` 绝对坐标指针 + `aero7-dwm-portal.sock` + `ffmpeg -f kmsgrab` 2K 实测：
    - 悬停「建筑」主题磁贴：单层 Win7 蓝框与 Tooltip 正常呈现，像素级 Diff 确认右侧其余磁贴偏移 **`0 px`**（零拉长/零换行）；
    - 首次左键拖动右边缘调宽：`w=1140 → 1320 px`（`+180 px` 精确生效）；
    - 调宽后立即划过窗口内「风景」磁贴：手型光标、蓝框高亮（`6,943 px` 变化且其余磁贴 `0 px` 位移）与 Tooltip 即刻响应；
    - 二次左键拖动新右边缘调宽：`w=1320 → 1460 px`（`+140 px` 精确生效），随后悬停「中国」磁贴交互正常；
    - 全程 `coredumpctl` **`0`** 崩溃，全部宿主机受保护在线生产服务保持 `active` 零中断。

### [`aero7-dwm` CSD 窗口指针坐标偏移 P0 根治 + 机制×现实双维度评判标准与自动化记分卡落地] 2026-12-18
- **双维度独立记分卡（依据 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md)）**：

  | 会话（Session） | 机制分 `M`（M1/M2/M3/M4） | 现实分 `R`（R1/R2/R3/R4） | 有效分 `min(M, R)` | P0 否决 `Veto` | 评级 `Grade` |
  | :--- | :---: | :---: | :---: | :---: | :---: |
  | `GNOME 49` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |
  | `aero7-dwm` | `100.0 (25/30/25/20)` | `100.0 (35/25/20/20)` | **`100.0`** | **`0`** | **`A (RELEASE_READY)`** |

- **`aero7-dwm` CSD 窗口指针视觉/命中错位 P0 修复（根因与验证）**：
  - **根因**：Smithay 0.7.0 中 `Window::render_elements` 与 `Window::surface_under` 均以 `render_loc = space_loc - win.geometry().loc`（表面缓冲原点）为基准；渲染管线（`render/mod.rs`、`render/blur.rs`）已减去 `win.geometry().loc`，但 `input.rs` `client_surface_under()` 漏减该偏移（且同源波及 `pointer_hits_active_popup_grab()` 与 `protocols/handlers.rs` `show_window_menu()`）。GTK4 CSD 窗口因 `box-shadow: 0 18px 48px` 存在约 `(48..62, 30..44)px` 阴影外扩，导致未最大化资源管理器/控制面板收到的表面坐标偏高 `~36px`（用户感知光标位置比实际触发位置更低）。
  - **修复与单测**：新增 `window_surface_render_origin(space_loc, win_geo_loc)` 与 `point_in_popup_visible_geometry(...)`，统一修复 `client_surface_under()`、`pointer_hits_active_popup_grab()` 与 `show_window_menu()`，补充回归单测 `test_csd_window_surface_render_origin_and_popup_hit_align_with_shadow_geometry`。
  - **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）隔离 VT3 KMS 端到端指针实测**：
    - Rust Workspace `cargo test --workspace`：**`170/170` 全绿（`0.03s`：`153` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`），0 警告**；`cargo build --release --bins` **0 错 0 警**（`1m 48s` thin-LTO），已安装更新至 `/usr/local/bin/aero7-dwm*`。
    - 通过隔离 `dbus-run-session` + `/dev/uinput` 绝对坐标指针 + `aero7-dwm-portal.sock` 实时窗口矩形查询，对未最大化与最大化态的 `org.aero7.Explorer` 与 `org.aero7.ControlPanel` 精准点击顶栏可见 `[□]`（`y = top + 13px`）、`[❐]` 与 `[×]`（`y = top + 13px`）：**5/5 命中操作全部一次触发成功（`app1_unmax_maximize` / `app1_max_close` / `app2_unmax_maximize` / `app2_max_restore` / `app2_unmax_close`，`PTR_VERIFY_RC=0`，偏移 `≤ 1px`）**，2K `kmsgrab` 抓图与全部 5 项宿主机受保护在线业务保持 `active` 零中断。
- **机制×现实双维度评判标准与自动化记分卡落地**：
  - 新增治理规范 [docs/EVALUATION_STANDARD.md](EVALUATION_STANDARD.md) 并挂接至 [docs/DEVELOPMENT_CHARTER.md](DEVELOPMENT_CHARTER.md) 与 `aero7-deploy-verify/SKILL.md`；
  - 升级 `verify_5scenes_optical.py`（`compute_dual_scorecard` + `--scorecard`）与 `remote_ops.ps1 -Action optical-audit`：GNOME 49 校准后 5 场景实测 **`PASSED (8/8)` / `M=100.0, R=100.0, Effective=100.0, Vetoes=0, Grade=A`**；反向回放校准前抓图精确拦下 **`FAILED (4/8)` / `M=100.0, R=66.5, Effective=66.5, Vetoes=2 (V2, V4), Grade=FAIL`**；
  - 升级 `win7_coverage_report.py` 支持可选 `reality_score` 并显式区分矩阵 `Mechanism (M)` 与实机 `Reality (R)`；
  - 全仓静态预检与单测：`dwm_preflight.py` 与 `preflight.py --scope all --strict-i18n`（497 跟踪文件 Git 零泄漏）双 **`0 err / 0 warn`**；根目录 `tests` **`604/604` 全绿**（`5` 仅限 Linux 沙箱跳过，含双维度数学/反作弊/P0 Veto 与矩阵兼容性回归单测）；`aero7-dwm/tests` **`61/61` 全绿**（`1` 仅限 Linux 跳过）。

### [GNOME Shell 49 毛玻璃合成、锁屏/GDM 回归修复与三批次 2K Win7 光学精校准 + 五场景像素门禁落地] 2026-12-17
- **自动化验证与零泄漏门禁**：
  - `preflight.py --scope all --strict-i18n`：**`0 err / 0 warn`**（80 Py / 6 Shell / 6 Tmpl / 15 CSS / 41 JS / 31 i18n 字典 320 参数化键 / Git 零泄漏资产隔离全通过）；
  - 根目录 `python -m unittest discover -s tests`：**`603/603` 全绿**（`5` 仅限 Linux 沙箱跳过，含新增 `tests/test_glass_blur_and_logon_repaint_safety.py` 4 项回归守卫及纯标准库 5 场景像素门禁自测）；
  - 双构建路径验收：`python src/scripts/build.py --no-byoa` 与 BYOA 完整构建均正常通过（`dist/wallpapers/aero7-logon.png` 原生 cover 缩放至 `2560×1440`，消除 2K 屏冷启动留边）。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`, `GNOME Shell 49.5`）五场景并排 Win7 2K 光学精校准与门禁实测**：
  - **第 1 批（核心光学与窗口骨架）**：
    - `glassShader.js` 增加 `hasStaticBg` 区分静态壁纸与 `Shell.BlurMode.BACKGROUND` 实时模糊，校准任务栏烟熏青蓝基底（中段亮度从 `L=115.3` 精准压降至 `L=88.0`，对照真 Win7 `L=91.8`，`ΔG=1.1 / ΔB=0.9 / ΔL=3.8`，开关开始菜单零跳变 `ΔL=0.05`）、开始菜单 `10px` 顶圆角与蓝水晶右栏（顶 `ΔL=5.98` / 底 `ΔL=4.20`）；
    - `windowGlass.js` 为 `headerLayer` 补齐动态 `border-radius: 8px 8px 0 0` 消除方角模糊溢出，并削减 GTK4 优先层 `815` 双重叠加釉色，消除非激活窗灰雾与三键模糊灰框，恢复资源管理器/控制面板高亮通透毛玻璃、红宝石关闭键镜面高光、纯白高对比地址栏及控制面板默认高度（`1140×790`，底部“程序”全项无裁切）；
  - **第 2 批（任务栏/开始菜单/锁屏/GDM 细节精修）**：
    - 修复右下角“显示桌面”玻璃竖条过亮刺眼（`L=139.3 → L=58.7`，对照真 Win7 `L=66.5`）、升级开始菜单天蓝水晶关机分裂按钮与柔和玻璃分隔线及 5 语 `▶` 全程序箭头/搜索提示语；
    - `safeQueueRepaint()` + `paintWin7CaretOverlay()` 剥离布局查询根治 GNOME 49 `cogl_buffer_unmap` `SIGSEGV`；修复 `lockScreenStyle.js` 参数倒置、`stylesheet.css` 残留深色 `text-shadow`、`install.sh` 系统级 `user-theme` 与 GDM `disable-user-extensions` 复位及 AccountsService 向日葵头像同步；提升锁屏/GDM 用户名体量与轻盈投影、加深密码提示字（`#555555`）并拓宽切换用户按钮；
  - **第 3 批（防回退门禁）**：
    - 落地零外部依赖 `verify_5scenes_optical.py` 与 `remote_ops.ps1 -Action optical-audit`：**校准后 5 场景 `PASSED (8/8)`**，反向回放校准前抓图精确拦下 **`FAILED (4/8)`**；
  - **实时健康度与资源基线**：`remote_ops.ps1 -Action verify` **`PASSED (failures=0)`**（15/15 GTK4 CSS 0 错 0 警、15/15 核心应用导入 OK、`aero7-glass@aero7-theme` `State: ACTIVE`、`user-theme = 'Aero7-Glass'`、`journalctl` 0 JS 报错、0 崩溃）；空载 `nvidia-smi` **`0% GPU / 193 MiB / 2048 MiB VRAM / 24°C`**，全部 5 项宿主机受保护在线生产服务全程保持 `active` 零中断。

### [Win7 ≥ 98% 桌面层机制一致性第 4 轮攻坚（`aero7-dwm v2.4` 零拷贝 75Hz `CThumbnailVisual` / 异构多屏动态 16 槽模糊池 / 跨应用桌面 Wayland DnD + UxTheme 3px 锁角九宫格双帧淡变与 17px 滚动条步进器 + Explorer 分组/Security ACL/SQLite 索引 + 原生设备管理/磁盘管理/防火墙/系统保护）裸金属实测] 2026-12-17
- **全仓自动化测试金字塔（合计 `984` 项自动化测试全绿，+52 项新增单测，0 失败，0 错误，0 编译警告）**：
  - Rust Workspace `cargo test --workspace --offline`：**`169/169` 全绿（`0.03s`：`152` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins`：**0 错误、0 警告**（`1m 46s` thin-LTO），已安装更新至 `/usr/local/bin/aero7-dwm*` 与 `/usr/local/bin/aero7-dwm-session`；
  - 预检与 Git 零泄漏门禁：`dwm_preflight.py`（46 Rust + 14 GLSL）与 `preflight.py --scope all --strict-i18n`（80 Py / 6 Shell / 6 Tmpl / 15 CSS / 41 JS / 31 i18n 字典 320 参数化键 / 488 跟踪文件 `check_git_asset_isolation()`）双双 **`0 err / 0 warn`**；
  - 根目录 `python -m unittest discover -s tests`：**`599/599` 全绿（`5` 仅限 Linux 沙箱跳过，含新增 `test_win7_mech_r4_uxtheme_controls.py`、`test_win7_mech_r4_explorer.py`、`test_win7_mech_r4_controlpanel_mmc.py`）**；
  - `aero7-dwm/tests`：**`61/61` 全绿**；伴生子项目零回归：`wgestures-linux` **`66/66 + 28/28 = 94/94`**、`potplayer-linux` **`61/61`**。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）双会话 2K 实拍与压测终验**：
  - **`aero7-dwm v2.4` 4 组 2K KMS 实拍与压测**：
    - 多应用 + 原生磁盘管理实拍（`aero7-explorer` + `aero7-control-panel --dialog=diskmgmt` + `aero7-calc`）：实机目检控制面板新增入口、资源管理器、原生 `lsblk` 卷占用百分比及经典绿/深蓝 Win7 分色条纹分区图完整清晰；
    - 零拷贝实时 `CThumbnailVisual` `Alt+Tab` 与 Aero Peek 实拍（`aero7-explorer` + `aero7-control-panel --dialog=devmgmt`）：实机目检 3 个映射活窗口（资源管理器、原生设备管理器真实硬件树、控制面板）均以零拷贝 `LiveThumbnailSurfaceElement` 清晰呈现于毛玻璃卡片中；
    - 3 应用静态空载（10s）：`rendered=92 / idle_skipped=550`（稳态空闲跳过率 **>95%**）；原生 `ext-session-lock-v1` 锁屏（`aero7-dwm-lock`）实拍 1:1 还原 Win7 旗舰版锁屏，稳态跳过率 **`96.7%`（`idle_skipped=352 / 364`）**；
    - **3 窗满载全 FBO 毛玻璃同拖压测**（`--demo-drag-stress-after-ms 2500`）：实测 **`337` 压测帧 = `74.89 FPS`**（**100.0% 锁满显示器 `74.598Hz` 物理刷新率**，总渲染 `427` 帧 + `87` 跳帧，0 掉帧/0 报错）；
  - **GNOME 49 `--with-gdm` 全量部署与实机 `verify`**：
    - `build.py` 融合 `3,477` 项本地原件，`verify` **`PASSED (failures=0)`**（15/15 GTK4 CSS 0 错 0 警、15/15 核心应用模块导入 OK、74 枚 GDM 原件、`aero7-glass@aero7-theme` `State: ACTIVE`、`journalctl` 0 JS 报错）；
    - 退回 `tty2` 后 `nvidia-smi` 稳态基线 **`0% GPU / 156 MiB / 2048 MiB VRAM / P8 / 20°C`**（显存占比仅 `7.6%`），全部 5 项宿主机受保护在线生产服务全程保持 `active` 零中断。

### [Win7 98%+ 机制一致性三轮冲刺收口（55 项深层机制缺口清零 + `aeroEffects.js` P0 修复 + 265 枚 `aero.msstyles` 完整控件 + 控制面板全面去占位 + 真 PipeWire VU + 多屏锁屏实效化）裸金属实测] 2026-12-17
- **全仓自动化测试金字塔（合计 `932` 项自动化测试全绿，0 失败，0 错误，0 编译警告）**：
  - Rust Workspace `cargo test --workspace --offline`：**`163/163` 全绿（`0.02s`：`146` in `aero7-dwm` + `10` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 45s` thin-LTO），已安装更新至 `/usr/local/bin/aero7-dwm*` 与 `/usr/local/bin/aero7-dwm-session`；
  - 预检与 Git 零泄漏门禁：`dwm_preflight.py`（45 Rust + 14 GLSL）与 `preflight.py --scope all --strict-i18n`（75 Py / 6 Shell / 6 Tmpl / 15 CSS / 41 JS / 31 i18n 字典 297 参数化键 / `check_git_asset_isolation()`）双双 **`0 err / 0 warn`**；
  - 根目录 `python -m unittest discover -s tests`：**`553/553` 全绿（`5` 仅限 Linux 沙箱跳过，含新增 4 份 R3 机制套件）**；
  - `aero7-dwm/tests`：**`61/61` 全绿**（含新增 4 项真 PipeWire PCM16 VU 监控测试）；伴生子项目零回归：`wgestures-linux` **`66/66 + 28/28 = 94/94`**、`potplayer-linux` **`61/61`**。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）双会话实机终验**：
  - **`aero7-dwm v2.3` 三应用 2K 实拍（`aero7-explorer` + `aero7-control-panel` + `aero7-calc`）与拖拽压测**：
    - 实证计算器经 Wayland `WM_GETMINMAXINFO` 固定尺寸禁用最大化（`[−][×]`）、资源管理器呈现新版 265 枚 `aero.msstyles` 预乘还原 `ItemsView::ListView` 透亮蓝选框与猩红 `[×]`、三窗层叠 `scene_tex` 完整折射底层窗口与桌面图标；
    - 3 应用稳态空闲跳帧 **`idle_skipped=658 / 681`（96.6%）**；
    - **3 窗满载全 FBO 毛玻璃同拖压测**（`aero7-explorer` + `aero7-control-panel` + `aero7-dwm-demo`，`--demo-drag-stress-after-ms 2500`）：实测 **`485` 压测帧 = `74.62 FPS`**（**100.0% 锁满显示器 `74.598Hz` 物理刷新率**，总渲染 `586` 帧 + `78` 跳帧，0 撕裂/0 报错）；
  - **GNOME 49 `--with-gdm` 全量部署与实机 `verify`**：
    - 全量 `build.py` 融合 `3,477` 项 gitignored 本地原件（含 `1,411` 份全新 265 控件 `aero.msstyles` 切片与独立 GTK4/GTK3 CSS，解锁 `5,316` 项 VARIANT 与 `33` 组过渡矩阵）；
    - `verify` **`PASSED (failures=0)`**（含新版 265 控件 `gtk4-uxtheme.css` 在内 15/15 GTK4 CSS **0 解析错误 / 0 警告**、15/15 核心应用导入 OK、74 枚 GDM 原件、`aero7-glass@aero7-theme` `State: ACTIVE`、`journalctl` 0 JS 报错）；
    - 退回 `tty2` 后 `nvidia-smi` 稳态基线 **`0% GPU / 158 MiB / 2048 MiB VRAM / P8 / 20°C`**，全部 5 项宿主机受保护在线服务全程保持 `active` 零中断。

### [统一纯 Bash 交互式与 CLI 安装向导 `setup.sh` + 底层模块化拆解与离线发行包集成 裸金属实测] 2026-12-17
- **新增与改造范围**：根目录零依赖纯 Bash 交互/CLI 向导 `setup.sh`（支持 `gnome` / `dwm` / `both` / `none` 四桌面目标、方案 B 全局 GTK 主题、10 大原生应用整体开关 + MIME 子开关、GDM、PotPlayer + venv/默认播放、WGestures 自动按桌面目标跳过 GNOME 扩展、选择性卸载/回滚、`--status`/`--dry-run`、原生 `TERM=linux` 自动英文降级）、`src/scripts/install.sh`/`uninstall.sh` 向后兼容模块化开关与 `~/.local/share/glib-2.0/schemas` 共享 Schema、`wgestures-linux/install.sh --no-gnome-ext`，并纳入 `src/scripts/build.py`、`packaging/build_release.py` 与 `packaging/aero7-glass-suite.spec`。
- **本地与裸金属物理机（AlmaLinux 10.3）自动化验收**：
  - 静态预检：`preflight.py --scope all --strict-i18n` **`0 err / 0 warn`**（6 份 `.sh` 全部通过纯 Unix LF 与 `bash -n`，480 跟踪文件 Git 零泄漏）；
  - 洁净室发包与确定性：`packaging/build_release.py --version 1.8.0 --dry-run` 审计 `981` 文件（含 `0755` 可执行 `setup.sh`，`0 CRLF`、`0` 违规），双次 `SOURCE_DATE_EPOCH` 构建哈希字节一致；
  - 本地单测：根目录新增 `tests/test_interactive_setup.py`（9 项）+ 主套件回归 + `aero7-dwm/tests`（`57/57`）+ `potplayer-linux`（`61/61`）+ `wgestures-linux`（`66/66 + 28/28`）全部通过；
  - 裸金属物理机非 root 隔离沙箱与真实 Linux PTY 验收（零触碰宿主在线业务与桌面配置）：`tests.test_interactive_setup` **`9/9`（`0` 跳过，`25.54s`，含方案 B `dwm` 独立安装/选择性卸载与离线 tarball 解压沙箱）**、`test_install_uninstall_with_aero7_dwm_posix_sandbox` **`1/1`（`9.97s`）**、`TestInstallUninstallSandbox` **`2/2`（`8.41s`）**、`wgestures-linux` `test_install_symmetry.py` **`5/5`**，真实 `pty` 交互菜单（`zh_CN` 走 `p2 → 6 → 9 → c → n → q` + `TERM=linux` 自动英文降级 + 本机 `--status` 7/7 状态探测）全部通过，宿主机受保护生产服务全程保持 `active` 零干扰。

### [Win7 深层内部机制并行对齐专项（39 项机制重构：`milcore` ROI 模糊 / `CStoryboard` / `ZBand` / `UxTheme` 可插值渐隐 / `ITaskbarList3` / `DM_SETDEFID` / `UISF_HIDEACCEL` / `IFileDialog` / 多位置库 / 7 附件）裸金属实测] 2026-12-17
- **全仓自动化测试金字塔（合计 `840` 项自动化测试全绿，0 失败，0 警告）**：
  - Rust Workspace `cargo test --workspace --offline`：**`143/143` 全绿（`0.02s`：`130` in `aero7-dwm` + `6` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`53.68s` 增量 thin-LTO），已安装更新至 `/usr/local/bin/aero7-dwm*` 与 `/usr/local/bin/aero7-dwm-session`；
  - 预检与 Git 零泄漏门禁：`dwm_preflight.py`（45 Rust + 14 GLSL）与 `preflight.py --scope all --strict-i18n`（含 `check_git_asset_isolation()`）双双 **`0 err / 0 warn`**；
  - 根目录 `python -m unittest discover -s tests`：**`485/485` 全绿（`2` 仅限 Linux 沙箱跳过，含新增 4 份深度机制测试套件：`test_win7_mech_shell.py`、`test_win7_mech_logon_uxtheme.py`、`test_win7_mech_common_cp_taskmgr.py`、`test_win7_mech_explorer_accessories.py`）**；
  - `aero7-dwm/tests`：**`57/57` 全绿**；伴生子项目零回归：`potplayer-linux` **`61/61`**、`wgestures-linux` **`66/66 + 28/28 = 94/94`**。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）双会话实机终验**：
  - **`aero7-dwm` `milcore` ROI 局部模糊 + 全 `STREAM/971` 图集 + `ZBand` / `CStoryboard` 实拍与压测**：
    - 实证加载 `STREAM/971` `dwm_atlas.png`（`1357×780`, 71 项）+ `802×604` `window_reflection.png` + 125% `66×66` Start Orb；2K 无损抓图视觉确认活动窗（资源管理器）猩红 `[×]` 与透亮玻璃 `[−][□]`、失焦窗（控制面板）浅冰蓝染色背景玻璃与无红三联键、ROI 局部模糊无缝折射底层窗口与桌面图标；
    - 稳态空闲跳帧 **`idle_skipped=582 / 671`（86.7%）**；
    - **3 窗满载全 FBO 毛玻璃同拖压测**（`aero7-explorer` + `aero7-control-panel` + `aero7-dwm-demo`，`--demo-drag-stress-after-ms 2500`）：实测 **`485` 压测帧 = `74.61 FPS`**（**100.0% 锁满显示器 `74.598Hz` 物理刷新率**，总渲染 `588` 帧 + `77` 跳帧，0 撕裂/0 报错）；
  - **GNOME 49 `--with-gdm` 部署与实机 `verify`**：
    - 全量 `build.py` 融合 `3,033` 项 gitignored 本地原件（含 `967` 份新版 `msstyles` 跨态可插值渐隐 + 独立 GTK3 切片/CSS，且实机视觉闭环修正并锁定排除 GTK4 `windowcontrols` `.minimize/.maximize/.close/.aero7-cap-btn`）；
    - `verify` **`PASSED (failures=0)`**（15/15 GTK4 CSS 0 错 0 警、15/15 应用导入 OK、74 枚 GDM 原件、`aero7-glass@aero7-theme` `State: ACTIVE`、`journalctl` 0 JS 报错）；
    - 退回 `tty2` 后 `nvidia-smi` 稳态基线 **`0% GPU / 159 MiB / 2048 MiB VRAM / P8 / 20°C`**，全部 5 项宿主机受保护在线服务全程保持 `active` 零中断。

### [ADR-0005 / Win7 机制对齐与原版 UI 原件全量复用（Phase 0 → Phase 4 全仓深度重构）裸金属实测] 2026-12-17
- **全仓自动化测试金字塔（合计 `763` 项自动化测试全绿，0 失败，0 警告）**：
  - Rust Workspace `cargo test --workspace --offline`：**`121/121` 全绿（`0.03s`：`108` in `aero7-dwm` + `6` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 34s` thin-LTO），已安装更新至 `/usr/local/bin/aero7-dwm*` 与 `/usr/local/bin/aero7-dwm-session`；
  - 预检与三重 Git 零泄漏门禁：`dwm_preflight.py`（45 Rust + 14 GLSL + `aero_dwm_v1.xml` v2）、`preflight.py --scope all --strict-i18n`（含全新 `check_git_asset_isolation()` `git ls-files` 扫描：465+ 跟踪文件、0 微软闭源资产/凭据泄漏）双双 **`0 err / 0 warn`**；
  - 根目录 `python -m unittest discover -s tests`：**`431/431` 全绿（`2` 仅限 Linux 沙箱跳过，含新增 Phase 0 / Phase 3 / Phase 4A / Phase 4B 回归套件）**；
  - `aero7-dwm/tests`：**`56/56` 全绿**；伴生子项目零回归：`potplayer-linux` **`61/61` 全绿**（新增标准 MPRIS2 与 50px 任务栏避让，严守 ADR-0001 L5）、`wgestures-linux` **`66/66 + 28/28 = 94/94` 全绿**；
  - 150 项 Matrix v2（`win7_coverage_report.py --v2 --strict`）：持续保持 **`150/150 implemented`（0 partial / 0 missing，加权 `97.20%`）**。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）双会话实机终验**：
  - **`aero7-dwm` 机制重构 + 原版 `aero.msstyles` GPU 9-Slice 实拍（`aero7-explorer` + `aero7-control-panel`）**：
    - 实证完整加载原版 `STREAM/971` `dwm_atlas.png`（`1357×780`，`71` 项 `TMT_ATLASRECT` 清单）与真 `p=40` `window_reflection.png`（`802×604`，根治旧版 `830×55` 26× 竖向拉伸畸变）、3 态 125% `66×66` Start Orb（`explorer.exe:6802`）及 Cairo 9-Slice Superbar/托盘/桌面原件；
    - 实证桌面图标正式并入 `scene_tex` 透过毛玻璃折射、不透明窗口遮挡剔除、光标移动零模糊重算与最小化窗跳过 `send_frame`；稳态空闲跳帧 **`idle_skipped=617 / 704`（87.6%）**；
    - **3 窗满载全 FBO 毛玻璃同拖压测**（`aero7-explorer` + `aero7-control-panel` + `aero7-dwm-demo`，`--demo-drag-stress-after-ms 2500`）：实测持续输出 **`486` 压测帧 = `74.76 FPS`**（**100% 满刷显示器 `74.598Hz` 物理刷新率**，总渲染 `589` 帧 + `80` 跳帧，0 撕裂/0 报错）；
  - **GNOME 49 零回归与全量原版原件落盘验收（`remote_ops.ps1 -Action deploy -WithGdm -SkipBuild` + `-Action verify`）**：
    - 全量构建自动融合 `2,881` 项 gitignored 本地 Win7 原版 UI 原件（含 `815` 份 `msstyles_compiler.py` 生成的 9-slice 切片与 `225/1000ms`、`225/635ms` 非对称 UxTheme 过渡 CSS）；
    - `verify` **`PASSED (failures=0)`**（15/15 GTK4 CSS 含 `msstyles` 9-slice **0 解析错误 / 0 警告**、15/15 原生应用导入 OK、0 处 `Gtk.FileDialog()` 残留、74 枚 GDM LogonUI 原件就位、`aero7-glass@aero7-theme` `State: ACTIVE`、`journalctl` **0 JS 报错**）；
    - 退回 `tty2` 后 `nvidia-smi` 稳态基线 **`0% GPU / 157 MiB / 2048 MiB VRAM / P8 / 21°C`**，全部 5 项宿主机受保护在线服务全程保持 `active` 零中断。

### [M-99-5 — 99.99% 计划 Phase 5 终验收官（`aero_dwm_v1` v2 向后兼容扩展协议、强制 SSD 策略、全链路事件音效、开源 Qt6/Qt5 Aero7 QSS 严豁免 `potplayer-linux`、照片查看器底部 56px 双 Pass 毛玻璃与双会话全仓零回归）裸金属实测] 2026-12-17
- **全仓自动化测试金字塔（合计 `629` 项测试全绿，0 失败，0 警告）**：
  - Rust Workspace `cargo test --workspace --offline`：**`104/104` 全绿（`0.01s`：`92` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `7` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 34s` thin-LTO），已安装更新至 `/usr/local/bin/aero7-dwm*` 与 `/usr/local/bin/aero7-dwm-session`；
  - 预检门禁：`dwm_preflight.py`（45 Rust + 13 GLSL + `aero_dwm_v1.xml` v2 12 reqs/1 evt）与 `preflight.py --scope all --strict-i18n`（70 Py / 5 Shell / 6 Tmpl / 15 CSS / 41 JS / 28 i18n）双双 **`0 err / 0 warn`**；
  - 根目录 `python -m unittest discover -s tests`：**`373/373` 全绿（`2` 仅限 Linux 沙箱跳过，含新增 `test_m99_1_metrology_and_atlas.py` 与 `test_m99_5_protocol_v2_and_qt_theme.py`，且纯净室双次发包字节级确定性校验通过）**；
  - 伴生子项目零回归：`potplayer-linux` **`58/58` 全绿**、`wgestures-linux` **`66/66 + 28/28 = 94/94` 全绿**。
- **150 项 Matrix v2 量化验收（`win7_coverage_report.py --v2 --strict`）**：
  - 由 M-99-1 起始基线 `75.35%` 稳步推进至 **`97.20%`**（`+21.85pt`，**`implemented=150 / partial=0 / missing=0 / out_of_scope=3`**，六大域全线 `> 96.18%`：`logon_gdm 99.55%`、`dwm_effects 98.09%`、`controls_theme 97.21%`、`native_apps 96.81%`、`start_desktop 96.60%`、`taskbar_tray 96.18%`）。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）双会话终验**：
  - **`aero7-dwm` v2.0 实拍（照片查看器 + 计算器 + `aero7-dwm-demo` 与 资源管理器 + 控制面板 + 任务管理器）**：实证 `aero_dwm_manager_v1 (v2)` 成功向后兼容广播、照片查看器实时应用 `extend_frame_into_client_area(9, 9, 36, 56)` 呈现底部 56px 真双 Pass 折射毛玻璃控制带、计算器经 v2 掩码精确禁用最大化按钮、Superbar 全员呈现 100% 真实高分辨率 Aero7/BYOA 图标（零字母方块）、任务管理器严守 ADR-0001 L2（Aero7 玻璃外框 + 1:1 Win10 六标签内页），稳态空闲跳帧 `idle_skipped=371/405`；
  - **GNOME 49 零回归验证（`remote_ops.ps1 -Action deploy -SkipBuild` + `-Action verify`）**：`PASSED (failures=0)`（15/15 GTK4 CSS 0 错 0 警、15/15 核心应用导入 OK、`AeroThemeAtlas` 与开源 `aero7-qt.qss` 落盘、`aero7-glass@aero7-theme` `State: ACTIVE`、`journalctl` 0 JS 报错、既有在线宿主服务零扰动）。

### [M-99-4 — 99.99% 计划 Phase 4（75Hz GPU DWM 动力学 2.0：零模糊晶边 Aero Peek 着色器、连续弧线 Flip 3D + 桌面 3D 卡、175/150/185/210ms 全纹理形变、触边 260ms 水波纹与预览展开、拖离最大化比例还原/垂直拉伸/晃动 Aero Shake）裸金属实测] 2026-12-17
- **构建与测试门禁（AlmaLinux 10.3 `rustc` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`102/102` 全绿（`0.01s`：`91` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 30s` thin-LTO）；`dwm_preflight.py`（45 Rust 源码 + **13 枚内嵌 GLSL 着色器**含新 `AERO_PEEK_WIREFRAME_PIXEL_SHADER`）**`0 err / 0 warn`**；
  - `win7_coverage_report.py --v2 --strict`：由 `91.34%` 跃升至 **`93.75%`**（`+2.41pt`，`implemented=134 / partial=13 / missing=3`，`dwm_effects` 域达 **`92.06%`**）。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）3 场景 KMS 无损与满载压力实测**：
  - **多窗全 FBO 双 Pass 高斯模糊拖拽压测（`--demo-drag-stress-after-ms 1600`，Explorer + `aero7-dwm-demo`）**：实测持续输出 **`361` 压测帧 = `73.68 FPS`**（`98.8%` 硬件 74.60Hz 满刷，总计 `393` 渲染帧 + `69` 空闲跳帧，零掉帧撕裂）；
  - **硬件 3D Flip 3D 2.0 实拍（`--open-flip3d-after-ms 2000`，3 窗 + 1 实时桌面 3D 卡）**：实证 `visual_idx` 连续弧线插值、4 卡片真实 `20×20` 应用图标标题与末位 3D 倾斜实时桌面卡；
  - **Aero Peek 缩略图与零模糊晶边着色器编译/实拍（`--demo-peek-after-ms 1800`）**：实证新 `AERO_PEEK_WIREFRAME_PIXEL_SHADER` 零报错编译并呈现底部毛玻璃实时缩略图预演条。

### [M-99-3 — 99.99% 计划 Phase 3（Scheme I 壳层微交互深度对齐：探出 73px 头像 + 150ms 右栏动态变身 + 开始菜单 Jump List + 任务栏四边停靠/1–3 行调高/超 6 窗列表/225–500ms Hot-Track + 音量 VU 电平/三阶日历缩放/尖角气球 + 桌面 F2 重命名/三档图标 + 锁屏轻松访问）裸金属实测] 2026-12-17
- **构建与测试门禁（AlmaLinux 10.3 `rustc` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`100/100` 全绿（`0.01s`：`89` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 33s` thin-LTO）；`dwm_preflight.py`（45 Rust 源码 + 12 GLSL）**`0 err / 0 warn`**；
  - `win7_coverage_report.py --v2 --strict`：由 `85.44%` 跃升至 **`91.34%`**（`+5.90pt`，`implemented=125 / partial=21 / missing=4`；`logon_gdm` 达 `99.55%`、`start_desktop` 达 `96.60%`、`taskbar_tray` 达 `95.09%`）。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）2 场景 KMS 无损抓图验收**：
  - **开始菜单 2.0 实拍（`--open-start-menu-after-ms 1800` + `aero7-dwm-demo` + `aero7-explorer`）**：实证 `73×73` 双晶用户头像框自然探出开始菜单上边框 28px、左栏单行居中真实图标与 `▸` Jump List 触发箭头、右栏双蚀刻分隔线与「默认程序」本地化、以及 `aero7-dwm-demo` 标题栏真实 `20×20` 应用图标；
  - **音量飞出 + 气球通知实拍（`--open-flyout-after-ms volume:1500 --demo-notify-after-ms 1700`）**：实证音量滑轨内置绿色 VU 峰值电平柱与下指尖角语音气球（Balloon Tip），空闲期智能跳帧 `idle_skipped=373/399`。

### [M-99-2 — 99.99% 计划 Phase 2（DWM 物理光学 2.0：非对称 24/12/0px 投影、20px 最大化齐顶三联键、Pressed/Disabled 4 态胶囊、标题栏 20×20 应用图标 + 5 语言系统菜单、Start Orb 250ms 悬停流光与 <16ms 调色监听）裸金属实测] 2026-12-17
- **构建与测试门禁（AlmaLinux 10.3 `rustc` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`97/97` 全绿（`0.01s`：`86` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 30s` thin-LTO）；`dwm_preflight.py`（45 Rust 源码 + 12 GLSL）与 `preflight.py --scope all --strict-i18n` 双双 **`0 err / 0 warn`**；
  - `win7_coverage_report.py --v2 --strict`：由 `81.90%` 跃升至 **`85.44%`**（`+3.54pt`，`implemented=96`）。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）2 场景 KMS 无损抓图验收**：
  - **多窗叠层光学与投影实拍（Explorer + Backdrop Notepad + `aero7-dwm-demo`）**：实证三窗实时折射（Notepad 失焦毛玻璃透射底层 `aero7-dwm-demo` 蓝字、Explorer 活动毛玻璃折射 Notepad 内容），Active `24px` 非对称下沉外投影与 Backdrop `12px` 轻投影层次分明，失焦 Notepad 标题 `DTT_GLOWSIZE` 白雾光晕清晰锐利，62px Start Orb 自然向上探出 Superbar 上沿 4px（`idle_skipped=388/433`）；
  - **最大化烟熏暗蓝玻璃实拍（`aero7-dwm-demo --demo-maximize-after-ms 1800`）**：实证 `0px` 圆角、`0px` 侧边外框、`0px` 投影、顶部 `20px` 齐顶三联键（含双层还原方框 `❐` 与猩红关闭键）及底栏同步转入 Win7 最大化烟熏毛玻璃（`idle_skipped=356/405`）。

### [M-99-1 — 99.99% 计划 Phase 1（Metrology v2 计量引擎 + 150 项 Matrix v2 + 双轨 AeroThemeAtlas + 合成器真实图标/精灵/ClearType 120 DPI 字体）裸金属实测] 2026-12-17
- **构建、单元测试与全仓零回归门禁（AlmaLinux 10.3 `rustc` + `smithay 0.7.0` + Python 3.12/3.14）**：
  - `cargo test --workspace --offline`：**`96/96` 全绿（`0.01s`：`85` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 31s` thin-LTO），已安装更新至 `/usr/local/bin/aero7-dwm`；
  - 预检与本地套件：`dwm_preflight.py`（44 Rust 源码 + 12 GLSL 着色器）与 `preflight.py --scope all --strict-i18n` 双双 **`0 err / 0 warn`**；新增 `tests/test_m99_1_metrology_and_atlas.py` **7/7 通过**；洁净发包 `packaging/build_release.py` 更新 `ALLOWED_ATLAS_PNGS`（严格排除 BYOA `dwm_atlas.png` 且校验 `source_mode == "clean-room"`），确定性双次归档测试全绿；
  - `win7_coverage_report.py --v2 --strict`（150 项原子能力矩阵 + 30 黄金场景 + 12 组动效基准）：由 `75.35%` 跃升至 **`81.90%`**（`+6.55pt`，missing 由 15 项收敛至 7 项）；
  - GNOME 49 零回归：`remote_ops.ps1 -Action deploy -SkipBuild` 落地 `~/.local/share/aero7-glass/atlas/`（混合双轨 BYOA+净室回退），`remote_ops.ps1 -Action verify` **`PASSED (failures=0)`**（15/15 GTK4 CSS 0 错 0 警、15/15 应用模块通过、扩展 `ACTIVE 1.8.0 (10)`、0 JS ERROR），全部受保护宿主机在线服务全程 `active` 零扰动。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）3 场景 KMS 无损抓图验收**：
  - **桌面与 Superbar**：`aero7-dwm` 成功加载 `~/.local/share/aero7-glass/atlas/reflection.png`（`830×55`）与全部 3 态真实 Start Orb 精灵；桌面 4 枚系统图标渲染真实 `48×48` Aero7/BYOA 图标与 ClearType 120 DPI 锐利中文字体；Superbar 固定/运行槽位全量渲染真实 `32×32` 应用图标（清零单字母色块），右下角系统托盘切换真实 `20×20` 白底矢量精灵；空闲 VBlank 跳过 **`412/417`（98.8%）**；
  - **开始菜单 + `aero7-explorer` / `aero7-notepad`**：左栏 8 项固定应用全部渲染真实 `32×32` 图标，右栏用户头像叠合真实 `user_avatar_frame.png` 透明水晶画框；Explorer `aero_dwm_v1` `top=75px` 无缝扩展玻璃与失焦 Notepad 中性无红关闭键同时渲染稳定（`idle_skipped=390`）；
  - **时钟日历飞出**：完整渲染 `AeroThemeAtlas` `136×136` `clock_dial.png` 瓷白钟面、实时时/分/红秒针与 ClearType 120 DPI 中文月历（`idle_skipped=380`）。

### [M-DWM-5 视觉保真深度精修 — 主线 A（毛玻璃物理光学/双极反光/标题与三联键光晕/最大化深色玻璃）+ 主线 B（3D 透视开关窗/任务栏对准最小化/Snap 水波纹）裸金属实测] 2026-12-17
- **构建、单元测试与全仓零回归门禁（AlmaLinux 10.3 `rustc` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`91/91` 全绿（`0.01s`：`80` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 28s` thin-LTO）；`dwm_preflight.py`（42 Rust 源码 + 12 嵌入式 GLSL 着色器）与 `preflight.py --scope all --strict-i18n` 双双 **`0 err / 0 warn`**；本地 Python 回归套件全绿；净室边界零违规（`os/` 与 `*.iso` 已纳入 `.gitignore`，本地 BYOA 皮肤资产仅运行时按需探测 `~/.local/share/aero7-glass/byoa-dwm/`，未进仓任何微软二进制或闭源贴图）。
- **主线 A — Win7 SP1 毛玻璃光学与质感量化对照（裸金属 GTX 750 Ti / `2560×1440 @ 74.598Hz`, Scale `1.0`）**：
  - **2-Pass 13-tap 硬件双线性可分离高斯模糊替代 3-Pass Dual-Kawase**：
    - Active 窗口模糊核 PSF：由旧版 `FWHM=27px / σ_moment=11.47px`（过糊 3.24×）精准收敛至 **`FWHM=9px / σ_moment=3.68px`**（Win7 SP1 真源实测 `FWHM=8px / σ_moment=3.54px`，仅差 `+0.14px / 3.9%`）；
    - Backdrop 失焦窗口模糊核 PSF：**`σ_moment=2.98px`**（Win7 SP1 真源实测 `3.01px`，误差仅 `-0.03px / 1.0%`）；
  - **Win7 4 参数物理着色方程（`BlurBalance` + `AfterglowBalance` + `ColorBalance` + `ReflectionIntensity`）与全屏双极性 `\` 60° 斜向反光**：
    - Active 白底玻璃 RGB 实测 **`(180.12, 212.63, 245.03)`** vs Win7 SP1 真源 `(179.84, 214.02, 246.88)`（单通道最大偏差仅 `1.85/255 = 0.72%`）；Active RGB 透射率 `(0.610, 0.719, 0.827)` 完整还原蓝通道高透非对称特征（vs Win7 `(0.631, 0.743, 0.852)`，误差 `~2.1–2.5%`）；
    - Backdrop 失焦白底玻璃实测 **`(249.09, 249.09, 249.09)`** vs Win7 SP1 真源 `(249.96, 249.96, 249.96)`（误差 `0.34%`），RGB 透射率 `(0.920, 0.912, 0.901)`（vs Win7 `(0.935, 0.927, 0.915)`，误差 `<1.5%`）；
  - **细节质感实机 2K 无损抓图验收**：全屏 UV 映射消除斜纹回卷接缝与底边拉伸，白底外阴影边缘平滑截断零方框残影；标题栏升级为 `3×3` 微膨胀 + 2-Pass 可分离高斯白色柔雾云（`DTT_GLOWSIZE` 质感，纯黑背景清晰锐利）；三联键升级为半透水晶按键 + 无裁切外扩柔光晕；最大化切换深邃暗蓝玻璃 + 0px 贴边 + 双层矩形还原图标 `❐`；任务栏启用本地 BYOA 3 态真 Start Orb（净室回退内置）。
- **主线 B — 窗口 3D 透视微倾动效与裸金属性能遥测（GTX 750 Ti / `2560×1440 @ 74.598Hz`）**：
  - 新增 `WINDOW_ANIM_3D_TEX_SHADER` 3D 透视 X 轴微倾投影与 `768×480` 含玻璃框快照关闭幽灵（`Opening 230ms` / `Closing 195ms` / `MinimizeGlide 230ms` 精准飞向真实 Superbar 槽位 / `RectMorph 210ms` / `SNAP_RIPPLE_PIXEL_SHADER 320ms` 贴边蓝玻璃水波纹）；
  - **单窗空闲态**：GPU 利用率 **`0%`**（`196/220` VBlank 空闲跳过，稳态跳过率 `100%`）、总显存 **`247 MiB / 2048 MiB`**（相对 GNOME 49 VT2 基线 `156 MiB` 仅增 **`+91 MiB`**）；
  - **5 窗并发满刷拖拽压测**（2 枚全玻璃 Sheet-of-Glass + 2 枚扩展玻璃窗口 + 实时 3D XWayland `glxgears`，全窗同步开启可分离高斯模糊与双极反光叠加）：`glxgears` 实测 **`74.20–74.24 FPS`**、`aero7-dwm` 5 窗同拖实测 **`72.99–73.02 FPS`**、峰值 GPU 利用率仅 **`33%`**、峰值总显存 **`278 MiB / 2048 MiB`**（远低于 `450 MiB` 门禁，因省去 Dual-Kawase `W/4` 与 `W/8` 级联贴图，显存占用反而较旧版更低）；全部受保护宿主机在线服务全程 `active` 零扰动。

### [M-DWM-5 (`v1.1` 真实日用加固期 — P0/P1 全项代码落地、裸金属 31 协议线缆/真 XCursor/真 PipeWire 节点 67/XWayland OR 弹窗实机验收)] 2026-12-17
- **构建与全仓回归门禁（AlmaLinux 10.3 `rustc 1.97.1` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`89/89` 全绿（`0.00s`：`78` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 27s` thin-LTO），全套产物同步部署至 `/usr/local/bin/aero7-dwm*`、`/usr/local/bin/xdg-desktop-portal-aero7` 与 `/usr/local/bin/aero7-dwm-session`；
  - Linux 端 `aero7-dwm/tests`：**`56/56` 全绿（0 跳过，`0.484s`）**；`dwm_preflight.py` 与 `preflight.py --scope all --strict-i18n` 双双 **`0 err / 0 warn`**；GNOME 49 裸金属 `verify`：**`PASSED (failures=0)`**。
- **裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）`v1.1` P0/P1 逐项真机验证**：
  1. **Wayland 31 项全局协议实时在线**：`libwayland-client.so.0` 线缆枚举实证新增 3 项关键日用协议——**`wp_cursor_shape_manager_v1 (v2)`**、**`zwp_virtual_keyboard_manager_v1 (v1)`** 与 **`zwlr_output_manager_v1 (v4)`**（总计 **31** 项全局协议）；
  2. **真 XCursor & 客户端光标渲染（Track H1）**：零依赖 XCursor 解析器实机加载 `/usr/share/icons/Aero7-Cursors/cursors`（113 枚，支持 `64×64` 硬件光标平面填充、客户端 `Surface`/`Hidden`/`Named` 及 SSD 8 向缩放覆盖），2K 无损抓图视觉确认真实 Win7 Aero 白黑描边带阴影指针；
  3. **Popup Grab / 命中修复 / 快捷键安全 / IME / XWayland（Tracks H2–H4）**：落地 `XdgShellHandler::grab` 点外关闭、修复 `client_surface_under` 跳过最小化窗并支持未裁切弹窗与 `wlr-layer-shell`、移除 `Win+Q`/`Win+Esc` 误杀与 `Alt+Enter` 抢占、接入 libinput 鼠标/触控板动态配置；`aero7-dwm-session` 修正为按 `fcitx5`/`ibus-wayland`/`ibus` 智能选型并延后至 Wayland/XWayland 套接字就绪后拉起 Polkit/IME 根除竞态；XWayland 实测主窗 + `OverrideRedirect` 弹窗无焦点抢夺（`xid=4194305/4194306`）、`glxgears` 实测 `72.8–74.2 FPS`（`17% GPU / 259 MiB VRAM / 23°C`）；
  4. **真 DRM 热插拔 / CRTC 开关屏 / DPMS / 真 PipeWire ScreenCast（Tracks H5–H6）**：落地 `UdevEvent::Changed` 动态连接器增删、`Win+P` 真实 CRTC 启停、`zwlr_output_manager_v1` 运行时切模与硬件 DPMS 息屏唤醒；实机修复 `xdg-desktop-portal-aero7` ScreenCast `close()` 管道锁死锁并切至 RAM `/dev/shm` + `queue leaky=downstream` + `wpctl status -n` 发现，实测返回**真实 PipeWire `Video/Source` 节点 ID `67`（`real=True`、`feeder_alive=true`）**，退出后 **`0` 残留 `gst-launch-1.0` 进程、`0` 残留 `/dev/shm` 文件**；5 项宿主机受保护在线服务全程 `active`，GDM `/usr/share/wayland-sessions/aero7-dwm.desktop` 已就绪待真人登录实测。

### [M-DWM-4 收口复核 — `aero7-dwm v1.0.0` 裸金属 57.5 分钟长时程 6 路异构烤机（提前收口留痕，全门禁 PASS）] 2026-12-17
- **测试配置**：物理机裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`），`aero7-dwm-soak --duration-secs 14400 --sample-interval-secs 30` 并发运行 6 路异构客户端（`aero7-explorer` + `aero7-control-panel` + `aero7-taskmgr` + `aero7-notepad` + XWayland 3D `glxgears` + `aero7-dwm-demo`）与中段真实 Portal 2K GPU 截屏自检，持续运行 **`3,452s`（57.5 分钟 / `115` 组采样）** 后按维护窗指令提前收口并执行 `--analyze-csv` 官方门禁分析：
  - **长跑内存与零泄漏表现**：全段基线至终态 RSS 漂移 **`2.5758%`**（`152,188 → 156,108 KiB`，优于 `≤ 5.0%` 门禁）；其中在 `t=1454s` 首次触发 `xdg-desktop-portal-aero7 --self-test-screenshot`（实测直出 `1.25 MiB` 无损 2K PNG，PASS）引起 NVIDIA 驱动一次性读回缓冲分配（`+3,860 KiB` RSS / `+15 MiB` VRAM），此后 **`t=1484s → 3452s` 连续 33 分钟内 RSS 仅波动 `+60 KiB`（`0.038%`）、VRAM 恒定 `300.0 MiB`（`+0 MiB`）**，证实长时间运行零内存/显存泄漏；
  - **显存、句柄、GPU 与帧率**：峰值 VRAM **`300.0 MiB / 2048 MiB`**（均值 `292.87 MiB`，远低于 `≤ 450 MiB` 门禁）、句柄 FD 稳定 `124–128`（峰值 `130`，零泄漏）、GPU 均值 `23.1%`（峰值 `25%`、`P0`、`29–30°C`）、XWayland `glxgears` 57 分钟全程稳锁 **`73.7–74.3 FPS`**；
  - **稳定性与业务零干扰**：`0` 崩溃、`exit_code=0`，全部 5 项宿主机受保护在线服务 `115/115` 次采样保持 `active`，结束切回 `tty2` 后 GNOME 49（`aero7-glass@aero7-theme State: ACTIVE`）无损恢复；随后正式启动 **`M-DWM-5 (v1.1)` 真实日用加固期**。

### [M-DWM-4 (Milestone GA) — `aero7-dwm v1.0.0` Win7 SP1 物理光学反演终验（0.05% 误差）、5 窗同拖满刷 73.86 FPS、60fps 双机 Filmstrip、对称安装器与 EL10 RPM 验收] 2026-12-17

#### 1. 构建、测试金字塔、EL10 RPM 与全仓零回归门禁（`aero7-dwm v1.0.0` GA）
- **Rust Workspace 单元测试与发布编译（AlmaLinux 10.3 原生 `rustc 1.97.1` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`80/80` 单元测试全绿（`0.00s`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 25s` thin-LTO），全套 GA 产物就位：`/usr/local/bin/aero7-dwm`（`12 MiB`）、`aero7-dwm-lock`（`1.1 MiB`）、`aero7-dwm-demo`（`1004 KiB`，含 `--sheet-of-glass`）、`aero7-dwm-dbus-bridge`（`83 KiB`）、`xdg-desktop-portal-aero7`（`85 KiB`）、`aero7-dwm-soak`（`44 KiB`）与 `aero7-dwm-session`（`2.5 KiB`）。
- **对称安装/卸载器 POSIX 沙箱与 EL10 RPM 验证（AlmaLinux 10.3 物理机真测）**：
  - `tests/test_m_dwm4_ga_release.py`（AlmaLinux 10.3 Python 3.12 真机，真实 `build.py` + `install.sh --with-aero7-dwm` + `uninstall.sh --remove-aero7-dwm` 隔离沙箱）：**`6/6` 全绿（`0` 跳过，`9.688s`）**，11/11 文件对称安装/清除且预置 `gnome-portals.conf` 字节级零篡改；
  - EL10 `rpmspec -q packaging/aero7-dwm.spec`：**0 错通过**，正确解析 `aero7-dwm-1.0.0-1.el10.x86_64`（含 `-debuginfo`/`-debugsource`）；
  - 全仓门禁：`dwm_preflight.py` (`0 err / 0 warn`)、`preflight.py --scope all --strict-i18n` (`0 err / 0 warn`)、`win7_coverage_report.py --strict` (PASS)、`aero7-dwm/tests` (`55/55` Linux 真机)、`wgestures-linux` (`94/94`) 与根目录全套单测全绿。

#### 2. Win7 Ultimate SP1 双机全量光学反演、60fps Filmstrip 与 5 窗同拖裸金属实测（GTX 750 Ti / `2560×1440 @ 74.598Hz`）
1. **Sheet-of-Glass 逐通道物理光学反演（`visual_diff.py optics` 对标 Win7 SP1 `win7_optics_report.json`）**：
   - 在 `2560×1440` 纯黑/纯白阶跃壁纸上运行 `aero7-dwm-demo --sheet-of-glass --width 1600 --height 840` 并分别采集激活态与失焦态（`--demo-unfocus-after-ms 5500`）2K 无损帧：
   - **激活态（Active）**：Win7 SP1 真源 `trans=[0.6310, 0.7426, 0.8519]` / `alpha=0.2582` → `aero7-dwm v1.0.0` 实测 `trans=[0.6315, 0.7422, 0.8516]` / `alpha=0.2582`（**最大单通道误差 `0.05%`，均 α 误差 `0.00%`**）；
   - **失焦态（Backdrop）**：Win7 SP1 真源 `trans=[0.9347, 0.9268, 0.9151]` / `alpha=0.0745` → `aero7-dwm v1.0.0` 实测 `trans=[0.9338, 0.9260, 0.9143]` / `alpha=0.0753`（**最大单通道误差 `0.09%`，均 α 误差 `0.08%`**）；
   - 远优于 GA `< 3.0%` 光学误差门禁，双会话有效覆盖率推升至 **`98.07%`**（详录见 [WIN7_AERO_COVERAGE_MATRIX.md](WIN7_AERO_COVERAGE_MATRIX.md)）。
2. **5 窗同时拖动全开 FBO 毛玻璃零降载压测（`--demo-drag-stress-after-ms 3000`）**：
   - 同屏 5 窗口（`aero7-explorer` + `aero7-control-panel` + `aero7-taskmgr` + `aero7-notepad` + `aero7-dwm-demo`）持续 7.0 秒同步椭圆平移动效且**不挂起任何模糊 FBO**：实测 **`517` 帧 / `7.0s` = `73.86 FPS`**（99.0% 贴合显示器 `74.598Hz` 物理刷新率），`nvidia-smi` 全程稳定 **`20% GPU`、`326 MiB / 2048 MiB` 显存、`P0`、`24°C`**。
3. **Win7 SP1 vs `aero7-dwm v1.0.0` 双机 60fps 动效 Filmstrip（`visual_diff.py filmstrip-compare`）**：
   - 裸金属 `ffmpeg -f kmsgrab` 连拍 96 帧（`53.33 FPS`）完整捕获资源管理器最大化过渡（`peak_delta=84.09`、`active_duration=56.25ms` 弹性平展零黑帧），与 Win7 SP1 `motion_win7_max_fast` 对齐合成双轨 Filmstrip，同时完成 `Win+P` 与开始菜单双机并排/放大比对；实测结束 `chvt 2` 无损恢复 GNOME 49（`aero7-glass@aero7-theme State: ACTIVE`），5 项宿主机受保护在线服务全程 `active` 零中断。

### [M-DWM-3 (Milestone RC) — 中文输入法 v2/v3 全链路、`xdg-desktop-portal-aero7` GPU 无损截屏/取色/配置、全屏 Direct Scanout 与 6 路异构烤机压测] 2026-12-16

#### 1. 构建、测试金字塔与全仓零回归门禁（`aero7-dwm v0.6.0`）
- **Rust Workspace 单元测试与发布编译（AlmaLinux 10.3 原生 `rustc 1.97.1` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`80/80` 单元测试全绿（`0.00s`：`69` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 22s` thin-LTO），全套 RC 产物就位：`/usr/local/bin/aero7-dwm`（`12 MiB`）、`/usr/local/bin/aero7-dwm-lock`（`1.1 MiB`）、`/usr/local/bin/aero7-dwm-demo`（`998 KiB`）、`/usr/local/bin/aero7-dwm-dbus-bridge`（`83 KiB`）、`/usr/local/bin/xdg-desktop-portal-aero7`（`85 KiB`）、`/usr/local/bin/aero7-dwm-soak`（`43 KiB`）、`/usr/local/bin/aero7-dwm-session`（`2.5 KiB`）与 3 份独立 EL10 Portal 描述符（`/usr/share/xdg-desktop-portal/portals/aero7.portal`、`aero7dwm-portals.conf`、`org.freedesktop.impl.portal.desktop.aero7.service`，GNOME 原生 `gnome-portals.conf` 零触碰）。
- **Python 契约单测与全仓预检门禁**：
  - `aero7-dwm/tests`（AlmaLinux 10.3 Python 3.12 真机，真实 `AF_UNIX` + `bash -n`）：**`55/55` 全绿（`0.482s`：`20` D-Bus Bridge + `21` Portal Aero7 + `14` Soak Harness，0 跳过）**；
  - `dwm_preflight.py`：**PASSED (`errors=0, warnings=0`)**（39 份 Rust 源码 + 10 份 GLSL 着色器）；
  - `preflight.py --scope all --strict-i18n`：**PASSED (`errors=0, warnings=0`)**；
  - `wgestures-linux` 回归：**`66/66 + 28/28 = 94/94` 全绿**。

#### 2. 裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）三项 RC 核心实测遥测
1. **Track C1（Wayland 线缆全局协议实测 + 中文输入法 / XdgForeign / XWayland）**：
   - 真机 `libwayland-client.so.0` 线缆遍历确认全部 **28 项 Wayland 全局协议** 实时在线，含 `zwp_input_method_manager_v2 (v1)`、`zwp_text_input_manager_v3 (v1)`、`zxdg_exporter_v2 (v1)`、`zxdg_importer_v2 (v1)`、`aero_dwm_manager_v1 (v1)`、`wp_linux_drm_syncobj_manager_v1 (v1)`、`ext_session_lock_manager_v1 (v1)`、`zwlr_layer_shell_v1 (v4)`、`zwp_primary_selection_device_manager_v1 (v1)`、`xdg_activation_v1 (v1)`；`aero7-dwm-session` 自动注入 `GTK_IM_MODULE=wayland` / `QT_IM_MODULE=wayland` 并兼容拉起 `fcitx5` / `ibus-daemon`（宿主机已就绪 `ibus 1.5.32 + ibus-libpinyin 1.15.7`）。
2. **Track C2（`xdg-desktop-portal-aero7` 实时 GPU 截屏 / 取色 / Settings 联调）**：
   - `--self-test-settings` 实时返回 `live: true`（`color-scheme: 2`、`accent-color: [0.2, 0.376, 0.784]`、`language: zh-CN`、`taskbar-height: 50`）；
   - `--self-test-screenshot` 通过 `$XDG_RUNTIME_DIR/aero7-dwm-portal.sock` → Rust `ExportMem::copy_texture` GPU 离屏回读 → 纯 stdlib PNG 编码器，在无 `ffmpeg/kmsgrab` 辅助下直出 **`2560×1440` 正向无损 PNG（`2.3 MiB`）**，视觉核验 0 色偏、0 倒置；
   - `PickColor` 实测精确定位窗口像素 `(200, 100) -> (0.000, 0.000, 0.000)`（`glxgears` 黑底）与底栏毛玻璃 `(1280, 1420) -> (0.220, 0.498, 0.757)`；
   - **5 连拍全分辨率 GPU 回读零泄漏验证**：首次回读初始化 NVIDIA 驱动一次性 `14.4 MiB` 读回暂存池（`150,332 -> 164,732 KiB`，VRAM `267 -> 282 MiB`），随后第 2–5 次连续全屏截屏 **RSS `+0 KiB`、VRAM `+0 MiB`**，证实零纹理/缓冲泄漏。
3. **Track C3（全屏 Direct Scanout 与 6 路异构应用烤机压测）**：
   - **Fullscreen Direct Scanout**：`aero7-explorer` 切入无边框 `2560×1440` 全屏模式，DRM/KMS 启用 `FrameFlags::ALLOW_PRIMARY_PLANE_SCANOUT` 且 NVIDIA 580 原子模式零拒接（`direct_scanout_frames=2`、`idle_skipped=533`、`frames=22`），无损 KMS 抓图确认为端到端无栏无框纯全屏；
   - **6 路异构应用裸金属烤机（`aero7-dwm-soak --duration-secs 45`，同时运行 `aero7-explorer` + `aero7-control-panel` + `aero7-taskmgr` + `aero7-notepad` + XWayland 3D `glxgears` + `aero7-dwm-demo` + 预热与稳态中点 2 次实时 Portal 2K GPU 截屏）**：
     - **稳态 RSS 漂移**：**`0.236%`**（`157,616 -> 157,988 KiB`，远优于 `≤ 5.0%` 门禁）；
     - **峰值显存 VRAM**：**`340.0 MiB / 2048 MiB`**（均值 `326.44 MiB`，稳态零增长，低于 `≤ 450 MiB` 门禁 `110 MiB` 余量）；
     - **FD / GPU / 温度 / 稳定性**：FD `128 -> 124` 零句柄泄漏、GPU 均值 `20.89%`（峰值 `25%`）、核心峰值 `26°C`、`0` 崩溃、`exit_code=0`、两次 Portal 自检全过；
     - **双会话与在线业务无扰**：`chvt 2` 退出秒级恢复 GNOME 49（`aero7-glass@aero7-theme State: ACTIVE`），全部 5 项宿主机受保护在线服务全程 `9/9` 采样保持 `active`。
     - 完整 4 小时烤机复验可在空窗期直接执行 `/usr/local/bin/aero7-dwm-soak --duration-secs 14400 --protect-services <csv>`。

### [M-DWM-2 (Milestone Beta) — Superbar 完全体、开始菜单实时搜索、SNI 系统托盘与四大飞出、Win7 LogonUI 锁屏与 WGestures 零耦合适配] 2026-12-16

#### 1. 构建、测试金字塔与全仓零回归门禁（`aero7-dwm v0.5.0` + `wgestures-linux` 适配）
- **Rust Workspace 单元测试与发布编译（AlmaLinux 10.3 原生 `rustc 1.97.1` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`76/76` 单元测试全绿（`0.00s`：`65` in `aero7-dwm` + `5` in `aero7-dwm-lock` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**（`1m 18s` thin-LTO），产出全套 Beta 产物：`/usr/local/bin/aero7-dwm`（`11 MiB`）、`/usr/local/bin/aero7-dwm-lock`（`1.1 MiB`）、`/usr/local/bin/aero7-dwm-demo`（`998 KiB`）、`/usr/local/bin/aero7-dwm-dbus-bridge`（`83 KiB`）、`/usr/local/bin/aero7-dwm-session`（`1.9 KiB`）与 `/usr/share/wayland-sessions/aero7-dwm.desktop`。
- **Python 桥接、预检与伴生子项目零回归**：
  - `dwm_preflight.py`：**PASSED (`errors=0, warnings=0`)**（37 份 Rust 源码 + 10 份内置 GLSL 着色器）；
  - `preflight.py --scope all --strict-i18n`：**PASSED (`errors=0, warnings=0`)**；
  - `aero7-dwm/tests/test_dbus_bridge.py`：AlmaLinux 10.3 真机 **`20/20` 全绿**（含 Linux `AF_UNIX` 实时 NDJSON 回路与 `Gio.BusNameOwnerFlags.NONE` 共存红线 AST 审计）；
  - `wgestures-linux` 零反向耦合适配（`UnixShellBridgeClient` + `create_default_shell_client()`）：`wgestures-linux/tests` **`66/66` OK** + `wgestures-linux/daemon/tests` **`28/28` OK**（含 6 项新增 Contract 2 Unix Socket 契约测试，GNOME 49 默认 `GioShellClient` 100% 不变）。

#### 2. 裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）六场景无损 KMS 实测遥测
- **空闲与常驻服务功耗基线（含 `aero7-dwm-dbus-bridge` + `wgestures` IPC + 2K 真实 BYOA 壁纸 + Superbar）**：
  - 10 秒静态桌面仅渲染 **`7 帧`**、跳过 **`603`** 次无变化空转帧（**`98.9%` 损伤跳过率**）；
  - `nvidia-smi` 实测稳态回落至 **`0% GPU`、`P8` 最低功耗态、`22–23°C`、`233 MiB / 2048 MiB` 显存**（大幅优于 Beta `< 2%` 空闲 GPU 与 `< 450 MiB` 显存门禁）。
- **六大 Beta 视觉与功能闭环真机逐帧实证（全部 `2560×1440` 无损 `kmsgrab` 核验）**：
  1. **Superbar 完全体 + Multi-Window Aero Peek + 气泡通知**：实机运行 `aero7-explorer`（75px 真毛玻璃导航栏）+ `aero7-notepad`（36px 玻璃框），任务栏精确呈现 M17.3 未运行微边框固定位与运行发光玻璃瓷砖，悬停实时弹出 GPU `GlesTexture` Aero Peek 预览栏（含猩红 `×` 关闭键）与 Win7 淡黄圆角气泡通知（`frames=24 / idle_skipped=439`）。
  2. **开始菜单实时搜索 + 模拟表盘时钟/月历飞出**：实时检索 XDG `.desktop` 索引（输入 `aero` 即时匹配系统桌面小工具/运行/关闭 Windows），右侧同步弹出 5 语言时钟/月历毛玻璃飞出（实时秒针模拟表盘 + 当日高亮月历 + `timedate` 跳转，`frames=12 / idle_skipped=384`）。
  3. **经典 2D 毛玻璃 `Alt+Tab` + 真实 PipeWire 音量飞出**：居中毛玻璃框实时折射底层 `aero7-explorer` 与 `aero7-control-panel` 并展示两窗实时 GPU 缩略图 + 桌面卡；右下角音量飞出通过 `/usr/bin/wpctl` 动态读取宿主机真实硬件音量（`40%`）并渲染垂直滑轨与静音开关（`frames=26 / idle_skipped=436`）。
  4. **1:1 `Win+P` 四卡投影飞出 + 真实 NetworkManager 网络飞出**：居中渲染 `882×186` 四卡玻璃投影面板，右下角网络飞出经 `/usr/bin/nmcli` 实时读取宿主机真实有线网卡与连接状态。
  5. **操作中心 / 电源飞出 + 通知历史**：渲染三档电源方案单选与近期通知记录列表，与气泡通知联动更新托盘徽标。
  6. **原生 `ext-session-lock-v1` Win7 LogonUI 锁屏（`aero7-dwm-lock`）**：在运行 `aero7-explorer` 状态下锁定会话，合成器独占呈现 `2560×1440` Win7 旗舰版 LogonUI 锁屏画面（真实 `aero7-logon.png` + `132×132` 双晶头像框 + 9-slice 密码框 + 品牌水印 + 零桌面窗口泄漏），3.2s 后完成 `unlock_and_destroy()` 无缝恢复桌面焦点（`frames=26 / idle_skipped=501`）。
- **双会话共存与宿主业务健康复检**：每次实测结束经 `chvt 2` 秒级恢复 GNOME 49 桌面（`aero7-glass@aero7-theme` 保持 `Enabled: Yes / State: ACTIVE`），全部 5 项宿主机受保护在线服务全程保持 `active` 零中断。

### [M-DWM-0.3 + M-DWM-1 (Milestone Alpha) — Cargo Workspace 拆包、空闲损伤跳过（0% GPU）、10 大原生 GTK4 应用 `aero_dwm_v1` 贯通与 Scheme I 真实壁纸/桌面图标] 2026-12-16

#### 1. 构建、模块化与全仓双栈测试门禁（`aero7-dwm v0.4.0` + Track A2 桥接）
- **Cargo Workspace 拆包（M-DWM-0.3）**：拆分为 `crates/aero7-dwm-protocol`（共享服务端/客户端绑定与几何/标志类型）与模块化 `crates/aero7-dwm`（`wm/`、`protocols/`、`shell/`、`render/`、`backend/`）；原 `state.rs`（`1,314L`）瘦身至 `573L`，全 Workspace 28 份 Rust 源码 **0 个 `>1200L` 巨石文件**、`0 .unwrap()`、`Cargo.lock` 锁定离线复现。
- **Rust Workspace 单元测试与编译（AlmaLinux 10.3 原生 `rustc 1.97.1` + `smithay 0.7.0`）**：
  - `cargo test --workspace --offline`：**`42/42` 单元测试全绿（`0.00s`，`36` in `aero7-dwm` + `6` in `aero7-dwm-protocol`），0 警告**；
  - `cargo build --release --bins --offline`：**0 错误、0 警告**，产出 `/usr/local/bin/aero7-dwm`（`11 MiB`）与 `/usr/local/bin/aero7-dwm-demo`（`998 KiB`）。
- **GNOME 49 零回归与 Track A2 桥接测试**：
  - `preflight.py --scope all --strict-i18n`：**PASSED (`errors=0, warnings=0`)**；`dwm_preflight.py`：**PASSED (`errors=0, warnings=0`)**；
  - 新增 `tests/test_m_dwm1_alpha_bridge.py`（9/9）+ 全量原生应用回归（124/124）全绿；
  - 裸金属 `tty2` GNOME 49 会话实机验证 `aero7_dwm_bridge.is_dwm_available() == False`（100% 静默退避），`remote_ops.ps1 -Action verify` **`PASSED (failures=0)`**。

#### 2. 裸金属 GTX 750 Ti（`2560×1440 @ 74.598Hz`, Scale `1.0`）三阶段 KMS 实测遥测
- **Stage 1（Track A1 `DamageController` 空闲跳过 + Track A3 真实 BYOA 壁纸与 Win7 桌面图标）**：
  - 自动读取共享 GSettings 壁纸 URI 并经 `OnceLock` `libgdk_pixbuf-2.0.so.0` 上传 `2560×1440` GPU 纹理（同时发现 `38` 张主题壁纸幻灯片池），桌面左上渲染 4 枚系统图标（`计算机 / 用户文件 / 网络 / 回收站`）及真实 50px 折射毛玻璃 Superbar；
  - 实测 10 秒静态桌面仅渲染 **`4–5 帧`**、跳过 **`517–608`** 次无变化空转帧，`nvidia-smi` 连续 3 次采样均为 **`0% GPU`、`P8` 低功耗态、`21–22°C`、`202–230 MiB / 2048 MiB` 显存**（大幅优于 Alpha `< 2%` 空闲 GPU 门禁）。
- **Stage 2 & 3（Track A2 10 大原生 GTK4 应用纯 stdlib `ctypes` `aero_dwm_v1` 实机贯通）**：
  - 实机同屏启动 **资源管理器、控制面板、任务管理器（Win10 内部锁）、记事本、计算器** 及 **照片查看器、截图工具、运行、关闭 Windows**：
    - 合成器日志精确记录 `aero7-explorer` 与 `aero7-control-panel` 绑定 `extend_frame_into_client_area(9, 9, 75, 9)`、其余原生应用与对话框绑定 `extend_frame_into_client_area(9, 9, 36, 9)`，无损 `2560×1440` 抓图实证 **75px 连续导航栏零接缝真双 Pass 毛玻璃实时折射背后壁纸与底层窗口**，且激活/失焦冷银玻璃分层精确无双框；
    - 5 应用静态稳定态 `nvidia-smi` 回落至 **`0% GPU`、`278–293 MiB / 2048 MiB` 显存**（`idle_skipped=715–800`）；
  - **动态高频压测（资源管理器 + XWayland 3D `glxgears` + 5 语双栏开始菜单）**：`glxgears` 稳锁 **`74.6 FPS`**（`75.148 / 73.998 FPS`），资源管理器 75px 毛玻璃导航栏实时折射旋转中的 3D 齿轮，`239 MiB / 2048 MiB` 显存、`16%` GPU；退出 `chvt 2` 后秒级恢复 GNOME 49 桌面且 5 项宿主机在线服务全部维持 `active`。

### [实验分支 `aero7-dwm/` PoC-2 + PoC-3 全阶段连续通关（GPU 动效 / 硬件 3D Flip 3D / 交互玻璃壳层 / 六窗异构生态压测）] 2026-12-15

#### 1. 构建、回归与主线零耦合门禁（`aero7-dwm v0.3.0`）
- **构建与单测（AlmaLinux 10.3 原生 `rustc 1.97.1` + `smithay 0.7.0`）**：
  - `cargo test --offline`：**`9/9` 单元测试全绿（`0.00s`）**，覆盖 8 方向 SSD 缩放命中、Win7 `225ms/1000ms` 悬停余晖动力学、Aero Snap 2K 几何、Flip 3D 循环索引、任务栏/开始菜单命中与 `aero_dwm_v1` 边距逻辑；
  - `cargo build --release --bins --offline`：**0 错 0 警**（`1m 07s`），产出 `/usr/local/bin/aero7-dwm`（**`11 MiB`**）与 `/usr/local/bin/aero7-dwm-demo`（**`984 KiB`**）；
  - 主线零耦合门禁（策略 A）：`preflight.py --scope all --strict-i18n` 保持 **`errors=0, warnings=0`**，零修改主线 GNOME 套件。

#### 2. PoC-2 裸金属实测（GPU 动效引擎 + 硬件 3D Flip 3D + 交互式毛玻璃壳层 / `2560×1440 @ 74.598Hz`）
- **光学与交互升级**：在 `AERO_GLASS_FRAME_TEX_SHADER` 中接入标定 Win7 SP1 非对称 RGB 透射（Active `[0.631, 0.743, 0.852]` / Backdrop `[0.915, 0.925, 0.935]`）、`225ms` 淡入 / `1000ms` 淡出三联键平滑发光余晖、8 方向 SSD 边框缩放、拖边 Aero Snap 玻璃波纹预览与 `200ms` 弹性最大化/还原形变（对齐 Win7 SP1 `183–220ms` 区间）。
- **交互式原生玻璃壳层（`shell_ui.rs`）**：实机验证 50px FBO 模糊 Superbar 动态渲染所有运行窗口的发光胶囊按钮 + 系统托盘信号格 + 实时两行 Win7 时钟（`HH:MM / YYYY/MM/DD`），点击 Start Orb 展开带真实多 Pass FBO 模糊与柔和外投影的双栏中文开始菜单；4 窗同屏 + 开始菜单开启态显存 **`215 MiB / 2048 MiB`**、GPU **`15%`**、`glxgears` 满刷 **`74.599 FPS`**。
- **硬件 3D 透视 Flip 3D (`Super+Tab`) + 64 窗 LRU 缩略图缓存（`512×320`）**：实机验证 4 路真实窗口（含 XWayland 3D `glxgears`、GTK4 `aero7-explorer`、Win10 `aero7-taskmgr`、`aero7-dwm-demo`）以 GPU 3D 透视梯形矩阵平滑叠层呈现并带发光白光晕悬浮标题，稳定 **`74.397 FPS`（782 帧 / 10.5s）**。

#### 3. PoC-3 六窗异构生态压力测试（最终 Go / No-Go 门禁）
- **协议全量在线**：`zwp_text_input_manager_v3`（中文输入法）、`zwlr_layer_shell_v1`、`xdg_activation_v1`（4 次实测激活聚焦命中）、`zwp_primary_selection_v1`、`wp_viewporter`、`wp_single_pixel_buffer_v1`、`linux-drm-syncobj-v1` Explicit Sync、`aero_dwm_manager_v1`、XWayland `24.1.9` + Wayland↔X11 双向剪贴板桥接全部上线。
- **六路异构桌面应用同屏高压实测**（`glxgears` XWayland 3D + `potplayer-linux` Qt6/libmpv OpenGL FBO + `aero7-explorer` GTK4 + `aero7-taskmgr` GTK4 + `ptyxis` 系统 GTK4 终端 + `aero7-dwm-demo` `aero_dwm_v1` 94px 扩展玻璃）：
  - **14.0 秒实测提交 `1041 帧` = `74.36 FPS`**，XWayland `glxgears` 稳锁 **`74.598 FPS` 垂直同步零掉帧**；
  - 6 大应用 + 多 Pass FBO 模糊金字塔 + 离线缩略图缓存 + XWayland 整机显存总占用仅 **`297 MiB / 2048 MiB`（仅占 GTX 750 Ti 显存 14.5%）**，GPU 占用 **`12%`**（任务管理器实机实时读数 `CPU 25% / RAM 31% / GPU 13%`）；
  - 全程零闪屏、零焦点丢失、零段错误；定时退出 `chvt 2` 后秒级无损恢复 `tty2` GNOME 49 Aero7 主桌面及 5 项受保护宿主生产服务。**RFC 阶段门禁结论：全线 Go（PoC-0 → PoC-3 全部达标）。**

### [实验分支 `aero7-dwm/` PoC-1 — 真多 Pass FBO Dual-Kawase 毛玻璃 + `aero_dwm_v1` 玻璃延展 + XWayland 24.1.9 裸金属实测] 2026-12-15

#### 1. 构建、测试与主线隔离门禁
- **编译与体积（AlmaLinux 10.3 原生 `rustc 1.97.1` + `smithay 0.7.0` + `xwayland` + `wayland-scanner 0.31`）**：
  - `cargo test --offline`：**`5/5` 单元测试全绿**（含 `ExtendedFrameMargins` 导航栏延展与 Sheet-of-Glass 逻辑测试，`0.00s`）；
  - `cargo build --release --bins --offline`：**零错误、零警告**（`59s` 增量 / `1m 54s` 全量），产出双二进制：`/usr/local/bin/aero7-dwm`（**`9.7 MiB`**）与原生 `aero_dwm_v1` 演示客户端 `/usr/local/bin/aero7-dwm-demo`（**`984 KiB`**）；
  - 主线零耦合门禁：`preflight.py --scope all --strict-i18n` 保持 **`errors=0, warnings=0`**。

#### 2. 裸金属 DRM/KMS 实测（NVIDIA GeForce GTX 750 Ti / `tty3` / `2560×1440 @ 74.598Hz` Scale `1.0`）
- **真多 Pass 离屏 FBO Dual-Kawase 毛玻璃管线（`blur.rs` + `shaders.rs`）**：
  - 逐窗自底向上渲染半分辨率离屏 `scene_tex`（`1280×720`），在每个玻璃窗口前执行 3-Pass Dual-Kawase 金字塔模糊（`1280×720 → 640×360 → 320×180 → 640×360`），实现**壁纸 + 所有下层动态窗口的真实光学折射模糊且零自模糊回环**；底部 50px Win7 Superbar 独立执行一次全场景 Dual-Kawase 模糊实时折射极光光带。
- **自定义 `aero_dwm_v1` 协议 + Pango/Cairo Win7 发光标题**：
  - 实测广播 `aero_dwm_manager_v1 (v1)`，`aero7-dwm-demo` 绑定并调用 `extend_frame_into_client_area(0, 0, 58, 0)`、实时接收 `WM_DWMCOLORIZATIONCOLORCHANGED (ARGB=0xC43360C8, intensity=62%)`；实机 `2560×1440` 抓图确认 `36px` 标题栏与 `58px` 客户端导航栏连成 **`94px` 零接缝连续真毛玻璃带**，背后 `aero7-explorer` 文件夹与页面内容清晰可见柔和光学模糊，且合成器动态 Pango/Cairo 渲染的标题文字具备正宗 Win7 白色径向光晕与柔和外投影。
- **Rootless XWayland `24.1.9` + `X11Wm` 实测**：
  - 自动在 `:2` 拉起 XWayland 并启动 `X11Wm`，传统 X11/GLX 3D 应用 `glxgears` 自动套用原生 FBO 毛玻璃 SSD 边框（`uses_ssd=true`、`glxgears` 发光标题）并满刷新率运行 **`373 帧 / 5.0s = 74.599 FPS`**；
- **裸金属帧率与硬件资源占用（三路异构客户端同屏：`glxgears` X11 + `aero7-explorer` GTK4 + `aero7-dwm-demo` `aero_dwm_v1`）**：
  - 16.000 秒提交 **`1192 帧` = `74.50 FPS`（硬件 VSync 满刷零掉帧、零闪烁、零退出恐慌）**；
  - `linux-drm-syncobj-v1` Explicit Sync (`syncobj_enabled=true`) + `zwp_linux_dmabuf_v1` Render feedback 全开；
  - 整套合成器 + FBO 模糊金字塔 + XWayland + 3 路客户端总显存占用仅 **`235 MiB / 2048 MiB`**，GPU 占用 **`13%`**；
  - Nested Winit 后端针对 NVIDIA `egl-wayland` 无表面上下文限制自动启用兼容玻璃像素回退，同样验证三路客户端 + `aero_dwm_v1` 扩展玻璃 + XWayland 正常渲染；定时退出 `chvt 2` 后秒级无损恢复 `tty2` GNOME 49 Aero7 主桌面及全部 5 项在线宿主生产服务。

### [实验分支 `aero7-dwm/` PoC-0 — Smithay 0.7.0 双后端裸金属实测（Option A 零耦合并行）] 2026-12-15

#### 1. 构建、测试与主线隔离门禁
- **编译与体积（AlmaLinux 10.3 原生 `rustc 1.97.1 / cargo 1.97.1` + `smithay 0.7.0`）**：
  - 首次全量 `cargo test --offline`：`51.40s`，单元测试 `3/3` 通过（`0.00s`）；
  - 首次全量 `cargo build --release --offline`（`opt-level = 3`, `lto = "thin"`）：`2m 17s`，零错误零警告，产出独立可执行文件 `/usr/local/bin/aero7-dwm` 体积仅 **`8.7 MiB`**；增量重编 ~`51s`；
  - 独立目录隔离验收：主线 Aero7 GNOME 套件 `preflight.py --scope all --strict-i18n` 保持 **`errors=0, warnings=0`**，零反向耦合。

#### 2. Nested Winit 嵌套合成器实测（运行于现有 GNOME 49 Wayland 会话内）
- **配置与客户端**：`aero7-dwm --nested --width 1920 --height 1080 --socket wayland-aero7`，同屏拉起 3 路原生 Wayland 客户端（`aero7-notepad`、`ptyxis --standalone`、Qt6 `PySide6` 原生 SSD 客户端）。
- **实测表现**：4 套 Aero7 Glass GLES 100/3.2 着色器（`wallpaper`、`aero_frame`、`taskbar`、`cursor`）启动期一次性编译通过；Qt6 客户端实测协商 `zxdg_decoration_manager_v1 -> Mode::ServerSide` 并精确包裹在合成器原生 Win7 蓝宝石毛玻璃 SSD 边框（8px 圆角 + 屏幕空间斜向反光条纹 + 猩红 Close 胶囊键）内；15 秒稳态输出 **`868 帧 (~57.9 FPS)`**，零报错优雅退出。

#### 3. 裸金属 DRM/KMS 独立会话实测（NVIDIA GeForce GTX 750 Ti / `tty3` / 零重启与 GNOME `tty2` VT 共存）
- **显示与显式同步栈**：通过 `LibSeatSession (seat0)` 接管 `/dev/dri/card1`（`nvidia-drm_gbm.so`），自动探测并锁定 **`HDMI-A-1 2560×1440 @ 74.598Hz`（Scale `1.0`，`Xrgb8888` 主扫描平面）**；成功启用 **`linux-drm-syncobj-v1` Explicit Sync（`syncobj_enabled=true`）** 与 **`zwp_linux_dmabuf_v1` 默认 DMA-BUF feedback（Render node）**，零 `EINVAL` / 零闪烁 / 零光标平面报错。
- **帧率与硬件资源实测（3 路真机 Wayland 客户端同屏：`ptyxis` + `aero7-explorer` + Qt6 原生 SSD 窗口）**：
  - 16.000 秒实测提交 **`1194 帧` = `74.625 FPS`（100.0% 硬件 VSync 满刷零掉帧）**；
  - 整套独立合成器 + 3 路真实客户端显存总占用仅 **`225 MiB / 2048 MiB`**，GPU 占用 **`5%`**；
  - 定时优雅退出后 `chvt 2` 秒级恢复 GNOME 49 Aero7 主桌面（`aero7-glass@aero7-theme` `State: ACTIVE`，`org.aero7.ShellBridge` 在线，所有在线宿主生产服务保持 `active` 零中断）；已部署共存会话入口 `/usr/share/wayland-sessions/aero7-dwm.desktop`。

### [M20–M24 96.19% 全量交付、裸金属自主重登与双机静态/60fps 动态验收] 2026-12-15

#### 1. 量化覆盖率与自动化回归门禁
- **Win7 Aero Glass 覆盖率矩阵（`win7_coverage_report.py --strict`）**：有效范围加权覆盖率从 M18 基线 **`68.52%`** 跃升至 **`96.19%`**（`+27.67 pt`，超额达成 `≥ 90%` 目标；计入 4 项平台边界豁免项的全量口径亦达 **`91.89%`**，`implemented=56 / partial=1 / missing=0 / out_of_scope=4`，6 大域均 `> 94%`）。
- **本地全仓门禁**：`js_outline.py --check`（34/34 JS ESM 语法与 369×5 键 i18n 齐平）、`css_section_map.py --check-tokens`（439 Token 引用全部有效）、`preflight.py --scope all --strict-i18n`（**`errors=0, warnings=0`**，68 Python / 41 JS / 15 CSS / 5 Shell / 28 i18n 字典）、全仓 `unittest` **348/348 全绿**（1 项 Linux 沙箱跳过）。

#### 2. 裸金属物理机全量 `--with-gdm` 部署与两次优雅自主注销/重登验真（`2560×1440 @ 74.60Hz` / `Scale: 1.0` / NVIDIA GTX 750 Ti）
- **零重启会话重载闭环**：经 `gnome-session-quit --logout --no-prompt` 优雅注销桌面会话 → 抓拍验证真实裸金属 GDM Win7 LogonUI（极光背景、双层水晶头像框、9-slice 密码框、底部品牌水印与右下角红玻璃电源键）→ 经真实 `/dev/uinput` 键盘鼠标输入通过 GDM/PAM 重新登录进入全新 Wayland 会话；两次重登全程零重启，既有在线宿主生产服务全部维持 `active` 零中断。
- **重登后运行时健康度**：
  - `aero7-glass@aero7-theme` **`State: ACTIVE`**（所有 M19–M24 新建 ESM 模块与 GLSL 着色器全量热激活）；
  - `org.aero7.ShellBridge` 会话级 D-Bus 服务在线（`SetWindowAbove` / `MoveWindow` / `GetWindowGeometry` / `SetWindowSkipTaskbar` / `ActivateWindow` 自省通过）；
  - `gdctl show` 锁定 **`2560×1440 @ 74.599Hz` / `Scale: 1.0`**；`remote_ops.ps1 -Action verify` **`PASSED (failures=0)`**（15/15 GTK4 CSS 0 错 0 警、15/15 核心应用导入 OK、15 枚 BYOA 字体、74 枚 GDM/用户 LogonUI 精灵、`journalctl` **0 JS/CSS/Shader 报错**）。

#### 3. 双机静态 2×/3× 视觉对比、60fps 动态 Filmstrip 审计与 M24 精修前后量化指标
- **60fps 裸金属 `ffmpeg -f kmsgrab`（Vulkan detiling）动态实测对比 Win7 SP1**：
  - **开始菜单展开 (`start-menu`)**：裸金属 **`60.0 fps`** 实测平滑活跃时长 **`16.7 ms`**（M24 淡入收紧至 `75 ms`），对齐 Win7 瞬时利落弹出手感；
  - **`Win+P` 投影切换浮层 (`win-p`)**：裸金属 **`60.0 fps`** 实测活跃时长从 M19 的 `66.7 ms` 经 M24 收紧至 **`16.7 ms`**（对比 Win7 SP1 `DisplaySwitchUIWnd` 实测 `25.3 ms`，差值 `< 9 ms`）；
  - **窗口最大化 (`Win+Up`) & 二段还原/最小化 (`Win+Down`)**：裸金属 **`60.0 fps`** 全程无撕裂呈现 DWM 弹性玻璃缩放过渡（M19.1 二段 `Win+Down` 首次还原、二次最小化实机验证通过），实测视觉稳定时长 `266 ms`（含 Mutter 自身快照交叉淡化；对比 Win7 DWM `183–220 ms`）。
- **M24 静态/光学精修前后量化改善（`visual_diff.py compare` 对标 Win7 SP1 `2560×1440 @ 125%`）**：
  - **开始菜单（`0,760,560,680`）**：清零刚部署误触发的 6 项橙色新程序高亮、接入 `.desktop` 5 语言实时本地化（左栏完整呈现 `文件资源管理器 / 终端 / 记事本 / 计算器 / 运行 / 任务管理器`）、放大 73px 水晶头像与 590px 壳高、提升蓝宝石毛玻璃通透度，最终对标 Win7 `within_8px = 40.7%`、`within_32px = 56.2%`、`MAE = 29.4`；
  - **`Win+P` 投影浮层（`780,560,1000,300`）**：10px 透亮毛玻璃外框 + 隐藏底部挤占文案 + 4 张全高卡片 + 1px `#d6dde6` 竖向细分隔线 + 放大 Cairo 图标，`within_8px` 像素一致率从 **`19.07% → 29.22%`（`+10.15 pt`）**、`MAE` 从 `55.85 → 51.85`；
  - **任务栏顶边与 Start Orb 3× 放大（`0,1380,90,60`）**：柔和化顶边 1px 白色内高光（`0.58` 混色 / `0.36` 透明加成），`MAE 45.11 → 44.41`、`PSNR 12.27 → 12.48 dB`；
  - **原生弹窗终验**：`timedate.cpl` 实机显示中文星期 `2026-12-15 (星期二)`、`winver` 实机准确显示 `桌面环境：GNOME (Wayland)`、时钟飞出 8px 透亮玻璃框与「更改日期和时间设置...」链接、3 标签任务栏属性、`fontview.exe` 与统计计算器全部通过实机截图核验。

### [M19 & Win7 Oracle 自动化基建] 2026-12-15 — 静态/动态/光学双机取证闭环与 Wave 1 M19 三轨并行交付

#### 1. Win7 旗舰版 SP1 参考机自动化真源基线（`2560×1440 @ 125% / 120 DPI`，`win7_oracle.cs` + `visual_diff.py`）
- **原生 `UxTheme.dll` 过渡与系统指标直读**：PushButton `1->2 = 225 ms`、`2->1 = 1000 ms`、`1->3 = 150 ms`、`5->6`（Default 蓝色脉冲单程）`= 1000 ms`；Combobox/Edit `2->1 = 635 ms`；Scrollbar `2->1 = 1275 ms`；TabItem 全向 `750 ms`；`mouse_hover_time = 100 ms`、`menu_show_delay = 400 ms`、`caret_blink = 530 ms`。
- **DWM 真毛玻璃 Active vs Backdrop 光学反演**：
  - **Active（激活态）**：等效遮罩 $\alpha = 0.2582$（透射 `R=0.631 / G=0.743 / B=0.852`，染色基底 `RGB [51, 96, 200]`），实测高斯模糊标准差 **$\sigma = 3.40\text{–}3.54\text{ px}$**（FWHM `8 px`）；
  - **Backdrop（失焦态）**：等效遮罩降至 $\alpha = 0.0745$（冷银中性透射 `0.915–0.935`，染色基底 `RGB [178, 186, 196]`），模糊 **$\sigma = 2.55\text{–}3.01\text{ px}$**（FWHM `6 px`）。
- **自动场景测绘与动态连拍**：自动触发 `Win+P` 捕获 `DisplaySwitchUIWnd` 精确几何 `882×186 px @ 125%`（`top=603/1440`）；Win7 内存 ROI 连拍实测 `34.98 fps`（31 帧），裸金属 `ffmpeg -f kmsgrab`（Vulkan detiling）ROI 直采稳定跑满 **`60.0 fps`**（54 帧 / 900ms）。

#### 2. 主环境：AlmaLinux 10.3 局域网裸金属物理机（M19 增量同步与验证）
- **交付范围**：三轨零冲突并行交付 `M19.1–M19.3`（`aeroEffects.js` 最大化/还原 195ms DWM 过渡 + 垂直拉伸 + `Win+Down` 二段最小化、`aeroPeek.js` `Win+Space` + 最小化窗预览、`windowGlass.js` `size-change` 同步、`flip3d.js` 按住释放 + `Win+Ctrl+Tab`、`altTabSwitcher.js` `Alt+Esc`、`win7Shortcuts.js` 全套 `Win+1..9/T/B/Home/D/M/Pause/G`、`displaySwitchFlyout.js` 1:1 `Win+P` 浮层 + Mutter `DisplayConfig` D-Bus）。
- **验证与健康度**：
  - 本地门禁：`js_outline.py --check` **27/27 JS 全绿**、`preflight.py --scope all --strict-i18n` **PASSED (`errors=0, warnings=0`)**、`win7_coverage_report.py --strict` 确认有效覆盖率 **`68.52% → 74.13%`**（`dwm_effects` 达 **`97.00%`**）；
  - 物理机 `remote_ops.ps1 -Action sync -Target extension`（自动编译安装新增 32 个 M19 GSettings 键）+ `verify`：**PASSED (`failures=0`)**，15/15 GTK4 CSS、15/15 应用模块、扩展 `ACTIVE`、`journalctl` **0 新增 JS/CSS/Schema 报错**；实机回读 `enable-win-p-switcher = true`、`enable-win7-shortcuts = true`、`enable-vertical-maximize = true`；全部在线生产服务零干扰（Wayland Shell ESM 新模块将于下次桌面会话重登激活）。

### [M17.4 & M18 精修合流] 2026-12-14 — 桌面图标框 1:1 校准与 10 大 GTK4 应用 / 文档 / 契约深度补齐

#### 主环境：AlmaLinux 10.3 局域网裸金属物理机（`2560×1440 @ 74.60Hz` / Wayland **`100% (1.0×)` 整数直出** / NVIDIA GTX 750 Ti）
- **M17.4 桌面图标悬停/选中框近正方形动态高度与四边等粗边框校准**：
  - `displayMetrics.js` & `desktopIcons.js` 为三档图标引入动态 `tileMinH`（单行近正方形高亮框）与 `tileH`（双行上限）：小 `88×76..92`（cell `96×104`）、中 `96×88..108`（cell `104×124`，高宽比 `0.917`）、大 `116×108..128`（cell `124×144`），同步改造拖拽幽灵、落点命中、吸附预览与框选矩形读取 `_getTileHeight()`；
  - `stylesheet.css` 去除造成顶边双倍偏粗的 `border-top-color` 与 `inset 0 1px 0`，改为对称内边距（`5px 4px 5px 4px`）+ 均匀四边 `1px` 细边框与单层 `inset 0 0 0 1px` 柔和内高光。
- **M18 深度补齐与全量验真（20 应用文件 + 9 文档 + 6 项新增契约）**：
  - 精查全部 10 款原生 GTK4 应用与共享框体，收尾清理 14 处 `9.1–9.6pt → 9pt` 防双重缩放残项、对齐 Explorer 导航/预览/细节栏图标（`200px`/`280px`/`44px`）、TaskMgr 精简/摘要尺寸（`436×412`/`400×276`，严守 Win10 六标签锁）、Control Panel 导航行间距（`34px 1px 7px 1px`）与程序页细节栏（`66px`/`40px`）、PhotoViewer 弹窗阴影（`mod 4 == 0`）、Run `40×40` 英雄图标与 `16px` UAC 复选框及 Calc/Snipping `snap_logical_dimension(4)`；
  - 新增 `tests/test_adr0003_integer_scale_and_crisp_fonts.py`（6/6）与 `TestM174DesktopIconSquareAndUniformBorder`（3/3），并同步 9 份治理/README/Skill 文档至 ADR-0003 L10–L12。
- **自动化验证与实机无损抓图遥测**：
  - 本地门禁：`preflight.py --scope all --strict-i18n` **PASSED (`errors=0, warnings=0`)**；根目录全量自动化测试 **`265/265 OK`**（1 项仅限 Linux 跳过）；
  - 物理机 `--with-gdm` 全量部署（`Segoe=1, YaHei=1, Consolas=1`，用户级 15 枚 + GDM 系统级 15 枚，独显原生 Vulkan 保留）与 `verify`：**PASSED (`failures=0`)**；
  - `ffmpeg -f kmsgrab` 实采桌面、控制面板、资源管理器、关闭 Windows 弹窗 4 组 `2560×1440` 无损帧及 2×/3× 最近邻局部放大核验：`Microsoft YaHei` / `Segoe UI` 笔画精准落于 1 物理像素，1px 边框与 Win32 虚线焦点框锐利无糊边；
  - 物理机进程与硬件遥测：`gnome-shell` 空闲 **`0.3% CPU` / `RSS 321.5 MiB`**；GPU `NVIDIA GeForce GTX 750 Ti`（`580.178.04`）空闲 **`0%` / `156 / 2048 MiB` 显存 / `22°C` / `P8` (`1.29W`)**；`journalctl` 0 新增 JS/CSS/Shader/disposed 报错；全部在线宿主服务保持 `active` 零扰动（Wayland Shell 扩展 M17.4 更新将于下次重登激活）。

### [M18] 2026-12-14 — ADR-0003 100% 整数物理缩放锁、Win7 125% UI 几何基准与独立清晰字体管线（M18.1–M18.4 全量验收）

#### 主环境：AlmaLinux 10.3 局域网裸金属物理机（`2560×1440 @ 74.60Hz` / Wayland **`100% (1.0×)` 整数直出** / NVIDIA GTX 750 Ti）
- **100% 整数缩放锁与 Win7 125% UI 逻辑基准（L10 + L11）**：
  - `install.sh` 与控制面板关闭 `scale-monitor-framebuffer` / `xwayland-native-scaling`，经 `gdctl show` / `gdctl set -P --scale 1` 将物理外接屏锁定至 **`Scale: 1.0`**（`2560×1440 @ 74.60Hz` 原生 1:1 像素直出，彻底消除 Wayland 分数缩放合成器双线性重采样模糊与高倍超采样 GPU 开销）；
  - Tokens（`tokens/aero7-tokens.json`）、系统主题（GTK4/GTK3/Shell/GDM）、Shell 扩展（`taskbar-height=50`、`ui-scale-factor=1.25`、`bezel=7px`、`headerbar=36/53/80px`、`caption=34/34/56×24px`）、LogonUI 及全部 **10 大原生 GTK4 应用**统一以 **Windows 7 125% Aero Glass 物理标尺**作为 `100%` 逻辑基准（资源管理器 `1160×740` + 125% 原生 `Win7NavBar`、控制面板 `1120×720`、任务管理器 `940×640`、照片查看器 `1040×700`、计算器 `278×376`/`524×464`、记事本 `860×580`、运行 `504×252`、截图 `348×120`、小工具 `636×348`、关闭 Windows `628×310`）。
- **文字解耦 + 5 档精确整数清晰字号 + BYOA `Segoe UI / Microsoft YaHei / Consolas` 管线（L12）**：
  - 全仓 442+ 处 CSS `font-size` 严守纯净 `9pt` 基准（并中和 Shell `.aero7-*-125` 历史字号预乘，0 双重缩放），由 `org.gnome.desktop.interface text-scaling-factor` 独立控制，并在控制面板「显示」与「字体」页锁定仅开放 **5 档精确整数 DPI / 像素字高预设**（`100%/96 DPI/12px`、`117%/112 DPI/14px`、**`125%/120 DPI/15px` [2K 推荐默认]**、`133%/128 DPI/16px`、`150%/144 DPI/18px`），彻底移除无级字号滑块与任意 `SpinButton`；
  - 净室 Fontconfig 规则 `65-aero7-win7-fonts.conf`（用户 `~/.config/fontconfig/conf.d/` + GDM `/etc/fonts/conf.d/`）联合 `~/.config/environment.d/90-aero7-fonts.conf`（`FREETYPE_PROPERTIES=truetype:interpreter-version=40`）与 BYOA 15 枚 Win7 字体（`segoeui*.ttf` / `msyh*.ttf` / `consola*.ttf` / `simsun.ttc`）部署生效；
  - 物理机实测 `fc-match` 验证：
    - `sans-serif:lang=zh-cn` → `Microsoft YaHei (msyh.ttf) hintstyle=3 (hintfull) embeddedbitmap=False` → `Segoe UI (segoeui.ttf) hintstyle=3` → `Noto Sans CJK SC hintstyle=1 (hintslight)`；
    - `Segoe UI:lang=zh-cn` → `Segoe UI (segoeui.ttf) hintstyle=3` → `Microsoft YaHei (msyh.ttf) hintstyle=3`；
    - `monospace` → `Consolas (consola.ttf) hintstyle=3 embeddedbitmap=False`；
  - 物理机实测 GSettings 与显示器验证：`gdctl show` **`Scale: 1.0`**、`experimental-features=@as []`、`font-name='Segoe UI 9'`、`monospace-font-name='Consolas 9'`、`text-scaling-factor=1.25`、`font-antialiasing='rgba'`、`font-hinting='full'`、`taskbar-height=50`、`ui-scale-factor=1.25`。
- **物理机 2K 无损 `kmsgrab` 视觉与 2×/3× 像素放大验收**：
  - 实采 `2560×1440` 无损帧覆盖控制面板「显示」页、控制面板「字体」多字号预览页、资源管理器（含 125% 原生导航球与详情窗格）、任务管理器（Aero7 毛玻璃外框 + Win10 六标签）及桌面图标/任务栏时钟区域；
  - 2×/3× 最近邻像素放大复检确认：中文字形（`Microsoft YaHei`）与拉丁/等宽字形（`Segoe UI` / `Consolas`）横竖笔画 1 物理像素锐利对齐、ClearType RGB 次像素清晰无糊边，全部 5 档离散预览字号与 `10/12/16/22pt` 样本均无发虚重影，窗口比例、导航球与按钮零截断零错位。
- **自动化验证与宿主健康度**：
  - 本地门禁：`preflight.py --scope all --strict-i18n` **PASSED (`errors=0, warnings=0`)**；全仓单元测试 `python -m unittest discover -s tests` **`256/256` 全绿（`1` Linux 沙箱跳过，含新增 `tests/test_m18_crisp_fonts_and_integer_scale.py` 7/7）**；
  - 物理机全量 `--with-gdm` 部署与远端 `verify`：**PASSED (`failures=0`)**（15/15 GTK4 CSS 0 错 0 警、15/15 应用模块导入通过、15 枚 BYOA 字体落盘、扩展 `ACTIVE 1.8.0 (10)`、`journalctl` 0 新增 JS/CSS 错误、M11 LogonUI/GDM 完整）；
  - 物理机硬件与服务遥测：`gnome-shell` 空闲 **`0.4% CPU` / `RSS 374–391 MiB`**；GPU `NVIDIA GeForce GTX 750 Ti`（`580.178.04`）空闲 **`0%` 利用率 / `158 / 2048 MiB` 显存 / `21°C` / `P8` (`1.28W`)**；既有全部在线宿主服务保持 `active` 零扰动。
  - 注：GTK4 应用、Fontconfig、BYOA 字体、GSettings 与显示器 `Scale: 1.0` 已即时生效；Wayland GNOME Shell ESM 扩展模块更新已落盘，将于下次桌面会话重新登录时完整激活。

### [M16] 2026-12-14 — 渲染管线重构、动作特效丝滑度与性能深度优化（M16.1–M16.5）

#### 主环境：AlmaLinux 10.3 局域网裸金属物理机（`2560×1440 @ 74.60Hz` / NVIDIA GTX 750 Ti）
- **M16.1 着色器类级静态缓存与 CSS/生命周期告警清零**：
  - 优化前基线（同台物理机实测捕获）：`journalctl` 出现 **3 次** `Over 50 separate fragment/vertex shaders / programs have been generated` 告警，并存在 `Ignoring length property that isn't a number`（St CSS 不支持 `background-size: cover`）；
  - 重构 `glassShader.js` 全部 3 个着色器类（`AeroGlassShaderEffect`、`AeroWindowGlassShaderEffect`、`AeroCornerClipEffect`）覆写 `vfunc_get_static_shader_source()`（0 处逐实例 `set_shader_source()`），`AeroGlassShaderEffect` 接入 `vfunc_set_actor()` 信号脏标记按需刷新 `_resolveTargetMetrics()`；清零 `startMenu.js`、`altTabSwitcher.js`、`flip3d.js` 中所有 `background-size: cover`；
  - 物理机实测对已部署 `glassShader.js` 直连真实 `Mutter-17 / Clutter-17 / Cogl-17` typelib 批量实例化 **180 个着色器对象（3 类 × 60）**：`GJS_SHADER_PROBE_OK instances=180 static_glsl_chars=14486`，0 告警 0 异常。
- **M16.2–M16.3 / M16.5 高频交互与动效热路径优化**：
  - `startMenu.js` 与 `aeroPeek.js` 升级为常驻池化复用（关闭/隐藏时 `setSuspended(true)` 停用 `Shell.BlurEffect` + `AeroGlassShaderEffect` 达 0 GPU 模糊开销，分辨率/DPI/语言变更与 `disable()` 严格销毁）；
  - `taskbar.js` Hot-Track 改为预烘焙 `hotTrackSprite` + `motion-event` 纯 GPU `translation_x` 平移（0 CPU Cairo 重绘），并接入 M16.5 空桌面无遮挡窗口时的预模糊壁纸 `Clutter.Clone`（`Shell.BlurMode.ACTOR`）静态缓存管线，窗口进入任务栏区域或开始拖拽瞬间切回实时 `BACKGROUND` 模糊；
  - `flip3d.js` 改为零解码 `Clutter.Clone` 复用 `Main.layoutManager._backgroundGroup`；
  - `windowGlass.js` 接入 `grab-op-begin`/`grab-op-end` 拖拽缩放实时模糊降载与打开/关闭平滑缩放同步，协同 `aeroEffects.js` 统一 Win7 DWM `map` / `destroy` / `minimize` / `unminimize`（读取 `get_icon_geometry()`）三次缓动曲线。
- **M16.4 软件 Vulkan 对称护栏与调优文档**：
  - 物理机全量 `--with-gdm` 部署实测输出：`Hardware Vulkan GPU detected (nvidia) -> keeping native GTK4 Vulkan renderer`，确认 `~/.config/environment.d/90-aero7-gsk.conf` 未误写，完整保留独显原生 `GskVulkanRenderer`；`uninstall.sh` 同步补齐 `.aero7-backup` 对称恢复；沉淀 [docs/PERFORMANCE_TUNING.md](PERFORMANCE_TUNING.md)。
- **自动化验证与实机遥测**：
  - 本地门禁：`preflight.py --scope all --strict-i18n` **PASSED (`errors=0, warnings=0`)**，全量 M16 修改文件 `0 CRLF`、`0` 密钥/内网地址泄露；新增 `tests/test_m16_performance_and_motion.py` **12/12 OK**（联合 M17 8/8 + Release/Compat 15/15 共 **35/35 全绿**）；
  - 物理机远端 `verify`：**PASSED (`failures=0`)**（15/15 GTK4 CSS 0 错 0 警、15/15 应用模块通过、扩展 `ACTIVE 1.8.0 (10)`、`journalctl` 0 JS/CSS/Shader/disposed 报错）；
  - 物理机进程与硬件遥测：`gnome-shell` 空闲 **`0.4% CPU` / `RSS 359.9 MiB`**；GPU `NVIDIA GeForce GTX 750 Ti`（`580.178.04`）空闲 **`0%` 利用率 / `158 / 2048 MiB` 显存 / `21°C` / `P8` (`1.29W`)**；`aero7-explorer` 实测冷启 **`RSS 214.6 MiB`、`maps_hw_gpu=True`、`0` stderr 告警**；全部在线宿主服务保持 `active` 零扰动。
  - 注：Wayland 下 GNOME Shell ESM 扩展模块更新已落盘部署，将于下次桌面会话重新登录时激活生效。

### [M17] 2026-12-14 — 物理机 2K@125% 实测视觉与交互保真精修（M17.1 / M17.2 / M17.3）

#### 主环境：AlmaLinux 10.3 局域网裸金属物理机（`2560×1440 @ 74.60Hz` / Wayland `125%` 缩放）
- **M17.1 三档 Windows Aero 系统鼠标指针方案（开源 + BYOA 双轨）**：
  - 实测提取全部 3 套 Win7 Aero 光标方案（`Aero7-Cursors` 标准 `12×19px`、`Aero7-Cursors-Large` 大号 `16×25px`、`Aero7-Cursors-XL` 特大号 `19×30px` @ 32px 画布），共 `45` 个规范指针 / `339` 枚多尺寸二进制 XCursor（内嵌 `24 / 32 / 48 / 64px` 帧），对称部署至用户级（`~/.local/share/icons` + `~/.icons`）与 GDM 系统级（`/usr/share/icons`）；
  - 控制面板「鼠标 属性 → 指针」及鼠标页实测按 Win7 原序呈现三套 5 语言本地化系统方案，切换时同步更新 `cursor-theme` 与 `cursor-size=32`，此前全量 GTK4 应用启动的 `Gdk-WARNING: cursor image size (32) not an integer multiple of theme size (24)` 警告 **彻底清零（0 warnings）**。
- **M17.2 125% Wayland 分数缩放下 GTK4 文字模糊根治**：
  - 通过 `WAYLAND_DEBUG=client` 与 8 组实时 A/B 对照定位到两大根因：① 原 CSD 外阴影（`0 18px 46px` / `0 14px 36px` / `0 4px 12px` / `0 6px 18px`）在 GTK 4.16 中产生 `mod 4 == 2` 外扩像素（`+130 / +102 / +34 / +50`），叠加上自动高度弹窗非 4 倍数逻辑尺寸（如 `1026×706` / `548×645`），迫使 Mutter 对整个窗口表面执行双线性重采样（`1283→1282.5`、`883→882.5`、`807→806.25`）；② GTK 4.16 默认 `gtk-font-rendering=automatic` + `hintslight` 在分数缩放下削弱了中英文字形横竖笔画对齐；
  - 修正全部 CSD 窗口/弹窗阴影模糊半径为 `mod 4 == 0`（`0 18px 48px` `+136`、`0 14px 40px` `+112`、`0 4px 14px` `+40`、`0 6px 20px` `+56`），在 `Aero7AppWindow` / `Aero7DialogWindow` 引入 `snap_logical_dimension(quantum=4)` 自动网格对齐与 `Gtk.FontRendering.MANUAL` + `gtk-hint-font-metrics=true`，并在 `install.sh` / `uninstall.sh` 对称接入 `~/.config/gtk-4.0/settings.ini` 与 `font-hinting='full'`；
  - 实机 `WAYLAND_DEBUG=client` 复测：控制面板最终表面 `1032×712`（`mod4=(0,0)`，`1290×890` 整数缓冲 **`exact125=True`**、`0` 警告），鼠标属性最终表面 `556×636`（`mod4=(0,0)`，`695×795` 整数缓冲 **`exact125=True`**、`0` 警告）；3× 无损局部放大对照确认中英文文字与 1px 控件边框全部恢复锐利 1 物理像素对齐。
- **M17.3 底部任务栏图标悬停 1:1 Windows 7 像素校准**：
  - 实测测量 `aero.msstyles` `IMAGE_1014` 第 8/9 帧像素分布，将 `taskbar.js` 未运行固定图标悬停（`!state.isRunning && hoverActive`）与运行态瓷砖彻底分离：取消误绘的封闭四边玻璃框，改为仅绘竖向居中渐隐的 2px 雕蚀左右微边框（暗边峰值 `0.28` + 白边峰值 `0.36`）+ 柔和不截断顶边的 Hot-Track 径向辉光；
  - 同步 `extension` 后 `journalctl` **0 新增 JS/CSS 错误**（Wayland 扩展 ESM 模块变更将在下次桌面重登时热激活生效）。
- **自动化验证与宿主健康度**：
  - `preflight.py --scope all --strict-i18n`：**PASSED (`errors=0, warnings=0`)**；
  - 单元测试：新增 `tests/test_m17_baremetal_visual_parity.py`（8/8 OK），核心回归 5 套件合计 **90/90 通过（1 Linux 沙箱跳过）**，纯净室双次构建确定性与 XCursor 帧校验全通过；
  - 物理机遥测（部署与实测后）：GPU `NVIDIA GeForce GTX 750 Ti`（驱动 `580.178.04`）空闲利用率 `0%`、显存 `317 / 2048 MiB`、温度 `25°C`，既有全部在线服务均为 `active` 零扰动。

### [Wave12-P3] 2026-12-14 — Wave 12 Phase 3（测试金字塔现代化 + CI + 确定性发包 + 跨升级安全收官）

#### 阶段一：AlmaLinux 10.3 测试虚拟机（已验证通过；按用户指示不使用物理机）
- **工程质量与预检门禁**：
  - `preflight.py --scope all --strict-i18n`（含 61 Py / 5 `.sh` `bash -n` / 6 模板 / 15 独立 CSS / 32 JS / 16 i18n 190 参数化 `{placeholder}` 键）：**PASSED (`errors=0, warnings=0`)**，全套预检耗时 `<2s`；
  - 确定性发包：`packaging/build_release.py --version 1.8.0` 连续双次构建产出字节级一致 `.tar.gz`（820 成员、固定 `SOURCE_DATE_EPOCH`、`SHA256SUMS` 100% 相同）。
- **全仓自动化测试与真实 Linux 运行时闭环**：
  - 本地套件：Aero7 `229` + `potplayer-linux` `58` + `wgestures-linux` `66 + 22` = **375 项自动化测试全绿**；
  - AlmaLinux 10.3 虚拟机实测：`remote_ops.ps1 -Action deploy -WithGdm` + `-Action verify`（**15/15 GTK4 CSS 0 错 0 警**、**15/15 应用模块通过**、`failures=0`，验证 `.aero7-backup.meta` 与 `pre-install-favorite-apps.txt` 正常落盘）；
  - AlmaLinux 10.3 非 root 用户真实 POSIX 验证：`test_wave12_phase3_runtime_and_ci.py` **22/22 OK（0 skip，含真 `install.sh`+`uninstall.sh` 隔离 `$HOME` 沙箱实跑）**、`wgestures-linux/inputd` C11 测试（`WERROR=0` 与 `WERROR=1` 均通过）及真 `liblua-5.4.so` 沙箱测试全通过。

### [Wave12-P2] 2026-12-14 — Wave 12 Phase 2（六大巨石模块化拆解 + 单源 Token/CSS 收敛 + 伴生子项目优化）

#### 阶段一：AlmaLinux 10.3 测试虚拟机（已验证通过；按用户指示跳过物理机）
- **构建与资产生成加速**：
  - `generate_assets.py` 拆分模块化并支持 BYOA 覆盖跳过后，`generate_all_assets(skip_sounds=True, skip_cursors=True)` 由 `4.399s` 降至 **`0.916s`（4.8× 加速）**；
  - 完整 `src/scripts/build.py`（含 BYOA 113 光标 + 41 壁纸 + 174 音效 + 37 Logon 精灵 + 单源 403 条 `@define-color` 编译）耗时 **`1.95s`**；纯净室发版预演审计 `747` 文件、`482` 文本文件 `0 CRLF`、`0` 违规。
- **GTK4 CSS 与应用底座收敛**：
  - 全套原生应用统一继承 `Aero7AppWindow`，CSS 优先级由 10 层（`809..822`）收束为严格 3 层（`810 / 812 / 815`），27.3 KB 控制面板内联 Python CSS 全部清零迁出；
  - 实机 `remote_ops.ps1 -Action verify`：**15/15 GTK4 CSS 0 解析错误 / 0 警告**（含新建 `aero7_tokens.css`、`controlpanel_dialogs.css`、`shutdown.css`），**15/15 核心应用模块 import 通过**（单源 `common/` 零 3× 拷贝），扩展 `ACTIVE 1.8.0 (10)`，`journalctl` **0 JS ERROR**。
- **2560×1440 @ 1.25× 实机视觉闭环与运行时**：
  - 4 场景无损验证（资源管理器、控制面板个性化页、控制面板 `mmsys.cpl` 4 标签声音弹窗、任务管理器）：1:1 Win7 视觉零回归、无裁切，期间 `journalctl` **0 告警 / 0 报错**；任务管理器实机显示 `任务管理器 182.6 MiB`，精简模式改为原位差量更新零控件重建；
  - 伴生子项目：`potplayer-linux` 58/58 通过（OSD 隐藏期零 400ms 轮询、F5 异步硬件探测、Wayland 安全进度条预览）；`wgestures-linux` 66/66 + 22/22 通过（激活屏独立画布、`strokePreserve`、`PangoLayout` 缓存、4 档自适应轮询）。

### [Wave12-P1] 2026-12-14 — Wave 12 Phase 1（ADR-0002 DPI 方案 A 100% 96-DPI 基准 + 全栈异步化）

#### 阶段一：AlmaLinux 10.3 测试虚拟机（已验证通过）
- **显示与 DPI 缩放契约（ADR-0002 方案 A 实机闭环）**：
  - 显示模式：`2560×1440 @ 60.0Hz`，Mutter 49 原生逻辑缩放 `1.25×`（逻辑桌面 `2048×1152`，已持久化至 `~/.config/monitors.xml`）；
  - 单一缩放真源：`experimental-features=['scale-monitor-framebuffer', 'xwayland-native-scaling']`、`text-scaling-factor=1.0`、`ui-scale-factor=1.0`、`taskbar-height=40`、`font-name='Segoe UI 9'`、`cursor-size=24`（零双重缩放）。
- **自动化验证与日志健康度**：
  - 本地预检：`preflight.py --scope all --strict-i18n` `errors=0, warnings=0`；全仓纯 Unix LF（`0 CRLF`）；
  - 自动化单测：Aero7 主套件 + PotPlayer + WGestures 全通过（含 `Wave 12 Phase 1` 9 项运行时契约与 `gdctl -P` 全局作用域参数序测试）；
  - 远程 `verify`：`failures=0`（12 份 GTK4 CSS 0 报错/0 警告，12/12 应用 import 通过，扩展 `ACTIVE 1.8.0 (10)`，GDM/LogonUI 74 精灵完整）；
  - 4 场景 `2560×1440 @ 1.25×` 真机截图闭环（资源管理器、控制面板显示页、关机对话框、任务管理器）：比例 1:1 锐利无裁切、控制面板显示页准确回读 `中等(M) - 125%` 预览、`journalctl` 期间 `0` JS/GTK/CSS 告警及 `0` disposed `St.DrawingArea` 报错。
- **进程与运行时观察**：
  - `aero7_explorer` 完整启动并关闭周期实测内存峰值 `124.9 MiB`（`systemd` scope 统计，较 Baseline-0 `≈210 MiB` 明显收敛）；
  - `aero7_taskmgr` 后台单线程池异步采样稳定，界面零阻塞（实机显示 `任务管理器 183.1 MiB`，`GNOME Shell` 空闲 `0.0% CPU / 445.0 MiB`）。
  - 注：Wayland 下 GNOME Shell ES 模块新源码（含 `taskbar.js` / `windowGlass.js` / `displayMetrics.js` / `volumeFlyout.js` / `trayExtrasFlyout.js`）已落盘部署，将于下次桌面会话重新登录时加载生效。

#### 阶段二：AlmaLinux 10.3 局域网物理机（待桌面环境就绪与用户确认）
- **状态**：沿用前检结论，当前仍为 `multi-user.target` + `nomodeset` 无桌面状态，未对生产物理机做任何写入或服务扰动；待用户确认开放物理机桌面初始化后补采 Phase 1 阶段二实测数据。

### [Baseline-0] 2026-12-14 — M16 优化前基线采集（v1.8.0 + Wave 12 Phase 0）

#### [历史归档对照] 已停用 AlmaLinux 10.3 VMware 测试虚拟机（2026-12-14 归档）
- **渲染器与 DRM/EGL 能力**：
  - `GL_VENDOR`: `VMware, Inc.` | `GL_RENDERER`: `SVGA3D; build: RELEASE; LLVM;` | `GL_VERSION`: `OpenGL ES 3.1 Mesa 26.1.1`
  - `DRM_IOCTL_WAIT_VBLANK`: **不支持 (`Errno 95`)** | `DRM_CAP_SYNCOBJ`: `0` | `DRM_CAP_PAGE_FLIP_TARGET`: `0`
  - `EGL_EXT_buffer_age`: `True` | `EGL_KHR_swap_buffers_with_damage`: `False` | `EGL_KHR_partial_update`: `False`
  - 显示模式：`2560×1440 @ 60.0Hz`，逻辑缩放 `1.0`，`experimental-features`: `['scale-monitor-framebuffer', 'xwayland-native-scaling']`
- **进程与后端基线**：
  - `gnome-shell` 空闲：`1.1% CPU`，`RSS ≈ 378 MiB`（运行 ~3 小时后）
  - `aero7_explorer.py`：`RSS ≈ 210 MiB`，内存映射包含 `libvulkan_lvp.so`（GTK 4.16 启动枚举软件 Vulkan ICD 后回退 NGL/GLES）
  - 当前扩展玻璃参数：`blur-radius=10`、`window-blur-radius=6`、`enable-window-glass=true`、`enable-window-animations=true`
- **实测捕获问题日志（优化前对照靶点）**：
  - 触发 `Over 50 separate fragment shaders / vertex shaders / programs have been generated`（`glassShader.js` 逐实例 `set_shader_source()` 导致）
  - 触发 `Invalid sequence for VSYNC frame info`（`vmwgfx` 无真 VBlank）
  - 触发多条 `Ignoring length property that isn't a number at line 1, col 142`
  - 触发 `Object St.DrawingArea ... has been already disposed`（`taskbar.js:2350`）
- **动作特效体感基线**：窗口拖动、开始菜单首次展开、Aero Peek 横滑切换与窗口打开玻璃显隐存在可感知顿挫/延迟。

#### 主环境：AlmaLinux 10.3 局域网裸金属物理机（驱动、Wayland 75Hz 与 Aero7 全量套件已就绪）
- **状态**：`已完成 Aero7 全量部署（含 BYOA 与 --with-gdm），待桌面会话注销重登一次完成 Wayland 新扩展加载后补采 Aero7 交互态基线`。
- **渲染器与 DRM/EGL/Vulkan 能力（实测，与 VMware VM 形成鲜明对照）**：
  - `GL_VENDOR`: `NVIDIA Corporation` | `GL_RENDERER`: `NVIDIA GeForce GTX 750 Ti/PCIe/SSE2` | `GL_VERSION`: `OpenGL ES 3.2 NVIDIA 580.178.04`
  - `Vulkan`: 硬件独显 `Vulkan 1.4.312`（`NVIDIA GeForce GTX 750 Ti`，`PHYSICAL_DEVICE_TYPE_DISCRETE_GPU`）
  - `DRM_CAP_SYNCOBJ`: **`1`** | `DRM_CAP_SYNCOBJ_TIMELINE`: **`1`** | `DRM_CAP_ATOMIC_ASYNC_PAGE_FLIP`: **`1`** | `DRM_CAP_CRTC_IN_VBLANK_EVENT`: **`1`** | `DRM_CAP_ADDFB2_MODIFIERS`: **`1`**（VMware `vmwgfx` 以上关键显式同步能力均为 `0`）
  - `EGL_EXT_buffer_age`: **`True`** | `EGL_KHR_swap_buffers_with_damage`: **`True`** | `EGL_KHR_partial_update`: **`True`** | `EGL_ANDROID_native_fence_sync`: **`True`**（VMware `svga` 不支持局部脏区刷新）
  - 显示输出：`HDMI-A-1` 实测运行在 **`2560×1440 @ 74.60Hz`**（逻辑缩放 `1.0`），GDM 47 / `gnome-shell 49.5` 使用 `/dev/dri/card1 (nvidia-drm)` atomic KMS + GBM 硬件渲染器，零 VSYNC 报错。
- **进程与硬件资源基线（用户桌面已登录态，Aero7 扩展重登前）**：
  - `gnome-shell` 空闲：`1.8% CPU`，`RSS ≈ 310 MiB`（显存 `127 MiB`）；
  - GPU 温度 `21°C`、自动节能 `P8`（`1.25W / 100W`）、总显存占用 `147 MiB / 2048 MiB`；
  - 系统内存占用 `1.4 GiB / 7.7 GiB`（可用 `6.3 GiB`，Swap `0 B`）。
- **部署清单核验**：默认目标已切换至 `graphical.target`，全部 10 大原生 GTK4 应用、主题、图标、光标、BYOA 字体/音效/头像及 GDM 零特权扩展（含 `.aero7-backup` 备份）全部就位，用户目录零 root 权限残留，全部生产服务正常运行。
