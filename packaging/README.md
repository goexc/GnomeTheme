# Aero7 Glass Suite — 发行打包、离线包与跨发行版 EL10 / Fedora RPM & COPR 指南

本目录包含 **Aero7 Glass Suite** 面向 **AlmaLinux 10 / Rocky Linux 10 / CentOS Stream 10（EL10）** 与 **Fedora 41–43（GNOME 47–49 / Wayland）** 的 100% 开源净室（Clean-Room）发行打包工具链：

- `packaging/build_release.py`：纯 Python 标准库（零第三方依赖）隔离构建与校验脚本，生成离线发行包 `aero7-glass-suite-<version>-almalinux10.tar.gz` 与 `SHA256SUMS`。
- `packaging/aero7-glass-suite.spec`：兼容 EL10（AlmaLinux 10 / Rocky 10 / CentOS Stream 10）与 Fedora 41–43 的参数化 `noarch` RPM Spec（支持 `--define "aero7_version 1.8.0"` 与 `%if 0%{?fedora}` / `%if 0%{?rhel}` 条件依赖），将全部纯开源产物安装到 `/usr/share/aero7-glass-suite/`，并提供用户态一键初始化封装 `/usr/bin/aero7-glass-setup` 与对称无损回滚封装 `/usr/bin/aero7-glass-rollback`，**绝不破坏任何系统原始文件**。
- `packaging/build_rpm.sh`：纯 Bash 一键 RPM / SRPM 构建脚本，自动先调用 `packaging/build_release.py` 生成纯净室源码归档，支持 `--srpm`（仅产出可上传 Fedora COPR 的 `.src.rpm`）与 `--rpm`（本地 `rpmbuild -ba`）。

---

## 一、版权净室红线声明（Clean-Room Guarantee）

`packaging/build_release.py` 在执行时强制遵守以下安全与合规约束：

1. **强制跳过 `local-assets/`**：调用 `src/scripts/build.py --no-local-cursors --out <tmp>` 在临时目录完成隔离构建，绝不读取 `local-assets/`、`extracted/` 或本地 `dist/`。
2. **二次自动净室扫描**：归档前自动审计整个临时构建树，确保：
   - **零版权二进制/素材**：禁止任何 `.dll` / `.exe` / `.msstyles` / `.ttf` / `.otf` / `.cur` / `.ani` / `.ico` / `.bmp` / BYOA 字体或提取 PNG（包括可选 BYOA 品牌横幅 `shutdown-banner.png`）；
   - **零凭据与测试机信息**：禁止 `AGENTS.md`、`deploy.local.*`、`.env*`、`*.key`、`*.pem` 及私钥/私网地址泄露；
   - **零 CRLF 换行**：所有脚本、CSS、JS、Python、XML、JSON、SVG、`.theme` 与文档严格为 Unix LF（`\n`）；
   - **开源资产全完备**：验证 15/15 组二进制 XCursor 指针（含 12 帧加载环及全部别名）、29/29 个开源水晶立体声 WAV 音效、8 张开源 128×128 用户头像、4 套已编译主题 + GDM 叠加层、Shell 扩展及全套原生 GTK4 应用。

> 若终端用户希望在本地叠加个人合法拥有的 Windows 7 素材（BYOA），请通过源码仓库中的 `src/tools/import_win7_pack.py` 与 `src/tools/byoa_local_override.py` 仅在本地执行，切勿混入公共发行包、SRPM 或 COPR 仓库。

---

## 二、构建离线发行包（Tarball + SHA256SUMS）

在项目根目录（Windows、macOS 或 Linux 均支持，仅需 Python 3.10+ 标准库）：

```bash
# 1. 仅执行隔离构建与净室校验（不落盘归档，适合 CI / 发版预演）
python3 packaging/build_release.py --version 1.8.0 --out build/release --dry-run

# 2. 正式生成离线发行包与 SHA256SUMS
python3 packaging/build_release.py --version 1.8.0 --out build/release
```

生成产物：

- `build/release/aero7-glass-suite-1.8.0-almalinux10.tar.gz`
- `build/release/SHA256SUMS`

---

## 三、离线发行包安装、升级与卸载（EL10 / Fedora 41–43）

### 1. 安装运行时系统依赖（零 pip 依赖）

```bash
# AlmaLinux 10 / Rocky Linux 10 / CentOS Stream 10 / Fedora 41-43 通用基础依赖
sudo dnf install -y \
  gnome-shell python3-gobject python3-cairo gtk4 libadwaita librsvg2-tools \
  glib2 NetworkManager wireplumber \
  gnome-shell-extension-user-theme libcanberra-gtk3 pipewire-utils
```

### 2. 校验完整性并解压安装

```bash
# 校验 SHA-256
sha256sum -c SHA256SUMS

# 解压并进入目录
tar -xzf aero7-glass-suite-1.8.0-almalinux10.tar.gz
cd aero7-glass-suite-1.8.0

# 方式 0：交互式终端向导（推荐，纯 Bash 零外部依赖，可按需勾选主题、10 大原生应用、GDM 等模块；完整说明见随包 SETUP_GUIDE.md / docs/SETUP_GUIDE.md）
bash ./setup.sh

# 方式 A：纯用户态安装（推荐，零系统文件改动）
bash ./install.sh

# 方式 B：安装用户态套件 + 启用 GDM 登录界面玻璃叠加层（首次注入自动创建不可变 .aero7-backup）
sudo bash ./install.sh --user "$USER" --with-gdm

# 方式 C：若已单独安装 potplayer-linux，可选联动默认视频 MIME 关联
bash ./install.sh --with-potplayer-mime
```

安装完成后，**注销并重新登录 GNOME Wayland 会话**，即可加载完整 Aero7 Glass 桌面与原生应用。

### 3. 升级与完整无损回滚

- **原地升级**：下载新版本离线包，直接重新执行 `bash ./install.sh`（或加 `--with-gdm`，原有不可变 `.aero7-backup` 不会被覆盖），重新登录生效。
- **完全卸载并还原发行版默认 GNOME 桌面**：

```bash
# 纯用户态卸载
bash ./uninstall.sh

# 若曾启用 GDM 叠加层（和/或 PotPlayer 视频 MIME 联动），执行对称完整回滚：
sudo bash ./uninstall.sh --user "$USER" --restore-gdm
# 如需同时还原视频默认打开方式（不卸载 potplayer-linux 本体）：
sudo bash ./uninstall.sh --user "$USER" --restore-gdm --restore-potplayer-mime
```

---

## 四、一键构建跨发行版 `noarch` RPM（AlmaLinux 10 / Rocky 10 / CentOS Stream 10 / Fedora 41–43）

### 1. 准备 `rpmbuild` 环境

```bash
sudo dnf install -y rpm-build rpmdevtools glib2
```

### 2. 使用 `packaging/build_rpm.sh` 一键构建（推荐）

`packaging/build_rpm.sh` 会在隔离的 `build/rpmbuild/` 目录中自动先调用 `packaging/build_release.py` 生成纯净室源码包，再调用 `rpmbuild`：

```bash
# 本地构建二进制 noarch RPM 与 SRPM（默认 --rpm，版本号可按需参数化指定）
bash packaging/build_rpm.sh --rpm --version 1.8.0

# 如需仅生成干净的 .src.rpm（用于上传 Fedora COPR 或 Mock 多 chroot 构建）：
bash packaging/build_rpm.sh --srpm --version 1.8.0

# 可选指定发行号或 dist 标签（例如 .el10 / .fc42 / .fc43）：
bash packaging/build_rpm.sh --rpm --version 1.8.0 --release 1 --dist .el10
```

产出目录默认位于 `build/rpm/`（已加入 `.gitignore`）：

- 二进制包：`build/rpm/aero7-glass-suite-1.8.0-1.<dist>.noarch.rpm`
- 源码包：`build/rpm/aero7-glass-suite-1.8.0-1.<dist>.src.rpm`
- 校验清单：`build/rpm/SHA256SUMS.rpm`

### 3. 手动 `rpmbuild` 方式（高级 / CI）

```bash
rpmdev-setuptree
python3 packaging/build_release.py --version 1.8.0 --out ~/rpmbuild/SOURCES
rpmbuild -ba \
  --define "aero7_version 1.8.0" \
  --define "aero7_release 1" \
  packaging/aero7-glass-suite.spec
```

### 4. 安装 RPM、激活与安全回滚

```bash
# 1. 安装 RPM（仅写入 /usr/share/aero7-glass-suite/ 与 /usr/bin/aero7-glass-{setup,rollback}，不改动任何系统原文件）
sudo dnf install -y build/rpm/aero7-glass-suite-1.8.0-1.*.noarch.rpm

# 2. 以当前桌面用户激活 Aero7 Glass Suite
aero7-glass-setup

# （可选）启用 GDM 登录界面叠加层
sudo aero7-glass-setup --user "$USER" --with-gdm

# 3. 安全回滚并卸载 RPM
aero7-glass-rollback
# 若启用过 GDM 叠加层：sudo aero7-glass-rollback --user "$USER" --restore-gdm
sudo dnf remove -y aero7-glass-suite
```

---

## 五、Fedora COPR 多发行版仓库提交流程（EL10 + Fedora 41–43）

因为 `aero7-glass-suite` 为纯 `noarch` 且 100% 净室开源，一份 `.src.rpm` 即可在 **Fedora COPR** 上同步构建并托管 **AlmaLinux 10 / Rocky Linux 10 / CentOS Stream 10（`epel-10`）** 与 **Fedora 41 / 42 / 43** 软件源。

### 1. 配置 `copr-cli` 与 API Token

```bash
sudo dnf install -y copr-cli rpm-build glib2
```

登录 [https://copr.fedorainfracloud.org/api/](https://copr.fedorainfracloud.org/api/) 获取个人 API Token，保存至 `~/.config/copr`（权限 `0600`）。

### 2. 创建跨发行版 COPR 项目（启用 EL10 与 Fedora 41–43 chroot）

```bash
copr-cli create aero7-glass-suite \
  --chroot epel-10-x86_64 \
  --chroot epel-10-aarch64 \
  --chroot fedora-41-x86_64 \
  --chroot fedora-42-x86_64 \
  --chroot fedora-43-x86_64 \
  --description "100% clean-room open-source Windows 7 Aero Glass desktop suite for GNOME 47-49" \
  --instructions "sudo dnf copr enable <owner>/aero7-glass-suite && sudo dnf install -y aero7-glass-suite && aero7-glass-setup"
```

### 3. 生成纯净室 SRPM 并提交构建

```bash
# 1. 生成纯开源 .src.rpm（自动执行净室二次审计，绝不混入 local-assets/）
bash packaging/build_rpm.sh --srpm --version 1.8.0

# 2. 通过 copr-cli 上传构建（也可在 COPR Web UI -> New Build -> Upload SRPM 手动提交）
copr-cli build <owner>/aero7-glass-suite build/rpm/aero7-glass-suite-1.8.0-1*.src.rpm
```

### 4. 终端用户通过 COPR 一键安装

```bash
sudo dnf copr enable <owner>/aero7-glass-suite
sudo dnf install -y aero7-glass-suite
aero7-glass-setup
```

---

## 六、aero7-dwm v1.0.0 双会话安装与 EL10 RPM 打包

自 **v1.0.0 GA** 起，仓库内置的独立 Windows 7 DWM 风格 Wayland 合成器 **`aero7-dwm`**（Rust / Smithay 0.7 + GLES 3.2 Dual-Kawase 真毛玻璃）支持与原生 GNOME 47–49 双会话共存，并提供源码双会话安装器开关与 EL10 / Fedora 架构原生二进制 RPM Spec（`packaging/aero7-dwm.spec`）。

### 1. 双会话一键安装与对称无损回滚

```bash
# 同时安装 Aero7 Glass Suite 与 aero7-dwm 双会话（GDM 会话齿轮菜单可选 "Aero7 DWM (Win7 Glass)"）
sudo bash ./install.sh --user "$USER" --with-aero7-dwm

# 支持自定义安装前缀与系统描述符目录（适用于隔离沙箱测试，非默认系统路径无需覆盖宿主）
bash ./install.sh --user "$USER" --with-aero7-dwm \
  --aero7-dwm-prefix /tmp/aero7-dwm-prefix \
  --aero7-dwm-sysdir /tmp/aero7-dwm-sysdir

# 对称无损回滚：完整移除 aero7-dwm 二进制、辅助脚本、会话项与隔离 Portal 描述符
sudo bash ./uninstall.sh --user "$USER" --remove-aero7-dwm
```

### 2. 使用 `packaging/aero7-dwm.spec` 构建 EL10 / Fedora 原生二进制 RPM

`aero7-dwm` 为 Rust 原生编译产物（非 `noarch`），构建前先安装开发依赖并将 `aero7-dwm/` 归档至 `~/rpmbuild/SOURCES/`：

```bash
# 1. 安装 Rust 工具链与 Wayland / DRM / Smithay / PAM 开发依赖
sudo dnf install -y rpm-build rpmdevtools cargo rust gcc pam-devel python3 \
  'pkgconfig(wayland-server)' 'pkgconfig(wayland-client)' 'pkgconfig(wayland-protocols)' \
  'pkgconfig(libudev)' 'pkgconfig(libinput)' 'pkgconfig(libseat)' 'pkgconfig(gbm)' \
  'pkgconfig(egl)' 'pkgconfig(glesv2)' 'pkgconfig(xkbcommon)' 'pkgconfig(pixman-1)' \
  'pkgconfig(libdrm)'

# 2. 准备纯开源源码归档（如离线环境已 vendor 依赖，保持 .cargo/config.toml 即可自动 --offline 构建）
rpmdev-setuptree
git archive --format=tar.gz --prefix=aero7-dwm-1.0.0/ HEAD:aero7-dwm \
  -o ~/rpmbuild/SOURCES/aero7-dwm-1.0.0.tar.gz

# 3. 构建原生二进制 RPM 与 SRPM（自动运行 cargo test 与 Python 单元测试，并重写 FHS /usr/bin 路径）
rpmbuild -ba \
  --define "dwm_version 1.0.0" \
  --define "dwm_release 1" \
  packaging/aero7-dwm.spec
```

### 3. 与原版 GNOME 47–49 的零冲突共存保证

- **Portal 严格隔离**：`aero7-dwm` 仅安装专属的 `aero7.portal`（`UseIn=Aero7DWM`）、`aero7dwm-portals.conf`（`default=gtk`）与 `org.freedesktop.impl.portal.desktop.aero7.service`，**绝不触碰或占有 `gnome-portals.conf`、`gnome.portal` 或原版 GNOME 会话文件**；
- **GDM 双会话并存**：通过独立的 `/usr/share/wayland-sessions/aero7-dwm.desktop`（`DesktopNames=Aero7DWM`）注册，随时可在 GDM 登录界面与 GNOME 47–49 无缝切换；
- **100% 净室开源**：零微软二进制、字体或受版权保护素材。

