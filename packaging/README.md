# Aero7 Glass Suite — 发行打包、离线包与 AlmaLinux 10 RPM 指南

本目录包含 **Aero7 Glass Suite** 面向 **AlmaLinux 10 / EL10（GNOME 47–49 / Wayland）** 的 100% 开源净室（Clean-Room）发行打包工具链：

- `packaging/build_release.py`：纯 Python 标准库（零第三方依赖）隔离构建与校验脚本，生成离线发行包 `aero7-glass-suite-<version>-almalinux10.tar.gz` 与 `SHA256SUMS`。
- `packaging/aero7-glass-suite.spec`：面向 AlmaLinux 10 / EL10 的标准 `noarch` RPM Spec，将全部纯开源产物安装到 `/usr/share/aero7-glass-suite/`，并提供用户态一键初始化封装 `/usr/bin/aero7-glass-setup` 与对称无损回滚封装 `/usr/bin/aero7-glass-rollback`，**绝不破坏任何系统原始文件**。

---

## 一、版权净室红线声明（Clean-Room Guarantee）

`packaging/build_release.py` 在执行时强制遵守以下安全与合规约束：

1. **强制跳过 `local-assets/`**：调用 `src/scripts/build.py --no-local-cursors --out <tmp>` 在临时目录完成隔离构建，绝不读取 `local-assets/`、`extracted/` 或本地 `dist/`。
2. **二次自动净室扫描**：归档前自动审计整个临时构建树，确保：
   - **零版权二进制/素材**：禁止任何 `.dll` / `.exe` / `.msstyles` / `.ttf` / `.otf` / `.cur` / `.ani` / `.ico` / `.bmp` / BYOA 字体或提取 PNG；
   - **零凭据与测试机信息**：禁止 `AGENTS.md`、`deploy.local.*`、`.env*`、`*.key`、`*.pem` 及私钥/私网地址泄露；
   - **零 CRLF 换行**：所有脚本、CSS、JS、Python、XML、JSON、SVG、`.theme` 与文档严格为 Unix LF（`\n`）；
   - **开源资产全完备**：验证 15/15 组二进制 XCursor 指针（含 12 帧加载环及全部别名）、29/29 个开源水晶立体声 WAV 音效、8 张开源 128×128 用户头像、4 套已编译主题 + GDM 叠加层、Shell 扩展及全部 9 大原生 GTK4 应用。

> 若终端用户希望在本地叠加个人合法拥有的 Windows 7 素材（BYOA），请通过源码仓库中的 `src/tools/import_win7_pack.py` 与 `src/tools/byoa_local_override.py` 仅在本地执行，切勿混入公共发行包或 RPM。

---

## 二、构建离线发行包（Tarball + SHA256SUMS）

在项目根目录（Windows、macOS 或 Linux 均支持，仅需 Python 3.10+ 标准库）：

```bash
# 1. 仅执行隔离构建与净室校验（不落盘归档，适合 CI / 发版预演）
python3 packaging/build_release.py --version 1.0.0 --out build/release --dry-run

# 2. 正式生成离线发行包与 SHA256SUMS
python3 packaging/build_release.py --version 1.0.0 --out build/release
```

生成产物：

- `build/release/aero7-glass-suite-1.0.0-almalinux10.tar.gz`
- `build/release/SHA256SUMS`

---

## 三、离线发行包安装、升级与卸载（AlmaLinux 10）

### 1. 安装运行时系统依赖（零 pip 依赖）

```bash
sudo dnf install -y \
  gnome-shell python3-gobject gtk4 libadwaita librsvg2-tools \
  glib2 NetworkManager wireplumber \
  gnome-shell-extension-user-theme libcanberra-gtk3 pipewire-utils
```

### 2. 校验完整性并解压安装

```bash
# 校验 SHA-256
sha256sum -c SHA256SUMS

# 解压并进入目录
tar -xzf aero7-glass-suite-1.0.0-almalinux10.tar.gz
cd aero7-glass-suite-1.0.0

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
- **完全卸载并还原 AlmaLinux 10 默认桌面**：

```bash
# 纯用户态卸载
bash ./uninstall.sh

# 若曾启用 GDM 叠加层（和/或 PotPlayer 视频 MIME 联动），执行对称完整回滚：
sudo bash ./uninstall.sh --user "$USER" --restore-gdm
# 如需同时还原视频默认打开方式（不卸载 potplayer-linux 本体）：
sudo bash ./uninstall.sh --user "$USER" --restore-gdm --restore-potplayer-mime
```

---

## 四、构建与安装 AlmaLinux 10（EL10）`noarch` RPM

### 1. 准备 `rpmbuild` 环境（在 AlmaLinux 10 构建机上）

```bash
sudo dnf install -y rpm-build rpmdevtools glib2
rpmdev-setuptree
```

### 2. 生成纯开源源码归档并构建 RPM

```bash
# 在仓库根目录生成纯开源发行归档
python3 packaging/build_release.py --version 1.0.0 --out ~/rpmbuild/SOURCES

# 构建 noarch RPM 与 SRPM
rpmbuild -ba packaging/aero7-glass-suite.spec
```

构建完成后产出：

- 二进制包：`~/rpmbuild/RPMS/noarch/aero7-glass-suite-1.0.0-1.el10.noarch.rpm`
- 源码包：`~/rpmbuild/SRPMS/aero7-glass-suite-1.0.0-1.el10.src.rpm`

### 3. 安装 RPM 并激活用户桌面

```bash
# 1. 安装 RPM（仅写入 /usr/share/aero7-glass-suite/ 与 /usr/bin/aero7-glass-{setup,rollback}，不改动任何系统原文件）
sudo dnf install -y ~/rpmbuild/RPMS/noarch/aero7-glass-suite-1.0.0-1.el10.noarch.rpm

# 2. 以当前桌面用户激活 Aero7 Glass Suite
aero7-glass-setup

# （可选）启用 GDM 登录界面叠加层
sudo aero7-glass-setup --user "$USER" --with-gdm
```

### 4. 安全回滚与卸载 RPM

```bash
# 1. 先执行对称回滚（还原用户主题/扩展/MIME/GSettings 及可选 GDM 备份）
aero7-glass-rollback
# 若启用过 GDM 叠加层：
# sudo aero7-glass-rollback --user "$USER" --restore-gdm

# 2. 卸载 RPM 包
sudo dnf remove -y aero7-glass-suite
```
