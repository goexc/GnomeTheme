# PotPlayer for Linux (PySide6 + libmpv / GStreamer + 极简无边框 UI)

一款独立运行的 Linux 桌面端 **PotPlayer** 高度复刻版播放器，采用 **Qt6 / PySide6** 构建，**极简无边框深色 UI 设计**，内置 **`libmpv` OpenGL 零拷贝主引擎 + `GStreamer` 自动回退双内核**，不依赖任何桌面主题套件即可独立部署运行。

## 核心特性与 PotPlayer 运行机制复刻

### 1. 双内核音视频解码与渲染架构 (`src/potplayer/engine/`)
- **主引擎 `libmpv` (`mpv_backend.py` + `libmpv_ctypes.py`)**：
  - 零第三方 Python 包装依赖，直接通过 `ctypes` 绑定系统 `libmpv.so.2` / `libmpv.so.1`
  - 使用 `QOpenGLWidget` + `mpv_render_context` OpenGL FBO 零拷贝渲染，原生兼容 **Wayland (EGL)** 与 **X11 (GLX)**
  - 自动处理 `LC_NUMERIC=C` 初始化约束与高分屏 DPI 缩放
  - 完整支持硬件解码实时切换（`auto-safe` / `auto-copy` / `vaapi` / `nvdec` / `no`）、逐帧步进（`D` / `F`）、ASS/SRT/PGS **双字幕（主字幕 + 次字幕）**、画面色彩调节、Pan & Scan、10 段图形音频均衡器、动态音量规格化（`dynaudnorm`）、人声增强/消除、声道互换、200% 软件音量增益与音高保持倍速
- **自动回退引擎 `GStreamer 1.0` (`gst_backend.py`)**：
  - 当系统未安装 `libmpv` 时自动无缝切换至 GStreamer `playbin`（内建 `videobalance` + `equalizer-10bands` + `scaletempo` + `appsink` 渲染管线）
  - 如连 GStreamer GI 均未安装，仍支持 `PySide6.QtMultimedia` 次级回退
- **进度条实时缩略图预览与连拍概览图 (`thumbnails.py`)**：
  - 鼠标悬停进度条时后台异步调用 `ffmpeg` 解码缓存帧并弹出 PotPlayer 风格缩略图 + 精确时间戳 + 章节名称卡片
  - `Alt+N` 一键生成带元数据页眉的 4×4 缩略图连拍概览图（Storyboard）

### 2. 极简无边框尖锐边角沉浸式 UI (`src/potplayer/ui/`)
- **全窗口沉浸式无边框与尖锐直角 (`frameless_window.py` + `video_area.py`)**：
  - 全界面严格采用 `0px` 尖锐直角设计，无厚重边框，视频画面占满整个软件窗口（支持 8 边隐形系统缩放）
  - 播放视频时自动隐藏底栏，实现无任何按钮遮挡的全窗口沉浸播放；鼠标移入窗口时**顶部保持完全纯净（不显示标题栏及任何顶部控件）**，仅在底部浮现 20% 高度的极简控件栏
- **底部 20% 高度三区极简悬浮控件栏 (`control_bar.py` + `seekbar.py`)**：
  - 高度随窗口动态占 `20%`，顶部为全宽尖锐直角精确进度条（含章节刻度、A-B 循环高亮、书签标记、悬停缩略图预览）与时间码
  - **左侧区域**：全屏、截屏、录屏（原生 `libmpv` 流录制）、设置 (`F5`)、控制面板 (`F7`)
  - **居中区域**：是否循环播放、是否随机播放、上一曲、**放大尺寸的主播放/暂停按钮**、下一曲、静音与 `0–200%` 音量控制
  - **右侧区域**：最小化、最大化/还原、关闭窗口；拖动视频区或底栏空白处即可移动窗口，右键弹出完整 PotPlayer 菜单

### 3. PotPlayer 灵魂级运行机制 (`src/potplayer/core/`)
- **单实例 / 多实例切换 (`ipc.py`)**：默认单实例，从文件管理器双击新视频通过本地 Socket 自动唤醒并载入已有窗口；支持 `--new-instance` 或 `F5` 允许启动多实例
- **同目录相似文件自动按自然序载入 (`playlist.py`)**：打开单集（如 `Show_S01E03.mkv`）自动发现同目录相似剧集并按 `1, 2, ..., 10` 自然排序加入播放列表（可在 `F5` 设为仅打开选中项或全部媒体文件）
- **原生 `.dpl` (`DAUMPLAYLIST`) 与 `.m3u8` / `.pls` 播放列表读写 + 多专辑标签页 (`F6`)**
- **单文件断点续播与书签持久化 (`resume_store.py`)**：自动记忆播放进度，跳过开头 5 秒与末尾 96% 已看完文件；`P` 添加书签，`H` 打开书签管理器
- **完整右键多级级联菜单 + `F7` 四标签控制面板 + `F5` 树状选项设置 + `Ctrl+F1` 属性详情 + `F12` 老板键与系统托盘**
- **5 语言实时切换**：简体中文、繁體中文、English、日本語、한국어

## 安装与运行

### 1. 安装依赖

**AlmaLinux 10 / RHEL / Fedora（推荐启用 EPEL + RPM Fusion）**：
```bash
sudo dnf install python3 mpv-libs ffmpeg gstreamer1-plugins-good gstreamer1-plugins-bad-free
pip install --user PySide6
```

**Ubuntu / Debian**：
```bash
sudo apt install python3 python3-venv libmpv2 ffmpeg gstreamer1.0-plugins-good gstreamer1.0-plugins-bad python3-gi
pip install --user PySide6
```

**Arch Linux**：
```bash
sudo pacman -S python pyside6 mpv ffmpeg gst-plugins-good gst-plugins-bad python-gobject
```

### 2. 一键安装到用户目录

```bash
cd potplayer-linux
# 使用系统已装 PySide6：
bash install.sh

# 或自动创建独立虚拟环境并安装 PySide6，同时注册默认视频关联：
bash install.sh --venv --set-default
```

### 3. 命令行参数

```bash
potplayer-linux [视频/文件夹/URL/播放列表...]
potplayer-linux --diagnostics            # 查看 libmpv / GStreamer / QtMultimedia 检测状态
potplayer-linux --backend gstreamer ...  # 强制指定解码内核 (auto|mpv|gstreamer|qt)
potplayer-linux --frame borderless ...   # 指定窗口样式 (minimal|borderless)
potplayer-linux --new-instance ...       # 强制新建独立窗口
potplayer-linux --enqueue ...            # 追加到当前播放列表而非替换
potplayer-linux --fullscreen ...         # 全屏启动
```

## 常用默认快捷键（与原版 PotPlayer 一致）

| 快捷键 | 功能 | 快捷键 | 功能 |
| :--- | :--- | :--- | :--- |
| `Space` / 左键单击 | 播放 / 暂停 | `Enter` / 双击 | 全屏切换 |
| `Left` / `Right` | 后退 / 前进 5 秒 | `Ctrl` / `Shift` / `Alt` + 左右 | ±30 秒 / ±1 分 / ±5 分 |
| `D` / `F` | 上一帧 / 下一帧 (逐帧) | `Z` / `X` / `C` | 恢复或切换倍速 / -0.1x / +0.1x |
| `[` / `]` / `\` | A-B 循环起点 / 终点 / 取消 | `G` | 跳转到指定时间 |
| `Up` / `Down` / 滚轮 | 音量 ±5% (最高 200%) | `M` | 静音 |
| `Alt+H` / `Alt+L` / `Alt+O` | 字幕开关 / 切换 / 外挂 | `<` / `>` / `/` | 字幕同步 -0.5s / +0.5s / 重置 |
| `Shift+E` / `Shift+N` | 声音均衡器 / 音量规格化 | `Alt+A` | 切换音轨 |
| `Q` / `W E R T Y U I O` | 画面色彩重置 / 亮度对比度饱和度色调 | `小键盘 1-9` | Pan & Scan 缩放拉伸平移 |
| `Ctrl+E` / `Ctrl+Alt+E` | 截存源画面 / 含字幕实画面 | `Ctrl+C` / `Alt+N` | 复制帧到剪贴板 / 4×4 连拍图 |
| `P` / `H` | 添加书签 / 管理书签 | `1` / `2` / `3` / `4` | 0.5x / 1x / 1.5x / 2x 窗口尺寸 |
| `F5` / `F6` / `F7` | 选项 / 播放列表 / 控制面板 | `Tab` / `Ctrl+F1` | 简短播放信息 / 属性详情 |
| `Shift+Enter` / `Ctrl+T` | 无边框模式 / 置顶循环 | `F12` | 老板键 (静音暂停并隐藏) |

## 卸载

```bash
bash uninstall.sh                 # 保留个人配置与播放记录
bash uninstall.sh --purge-config  # 连同配置与缓存一起清除
```
