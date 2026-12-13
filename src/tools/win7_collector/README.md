# Windows 7 旗舰版系统图标与参考资源采集脚本

本目录提供一套**零第三方依赖**的 Windows 7 采集打包脚本，兼容原生 Windows 7 RTM / SP1（x64 与 x86，内置 PowerShell 2.0 + .NET 2.0/3.5 即可运行，无需安装 Python、7-Zip 或 .NET 4.5+）。

## 1. 在 Windows 7 旗舰版中运行

1. 将以下两个文件复制到 Windows 7 的任意文件夹（U 盘、桌面或虚拟机共享目录均可）：
   - `collect_win7_assets.bat`
   - `collect_win7_assets.ps1`
2. 双击运行 **`collect_win7_assets.bat`**（普通用户权限即可，无需管理员权限）。
3. 按提示选择采集模式（直接按回车默认选择 `[1] Standard`）：

| 选项 | 模式 | 大致压缩包体积 | 采集内容 |
|---|---|---|---|
| `[1]` | **Standard（推荐）** | ~45–70 MB | 核心系统图标库（`imageres.dll`、`shell32.dll`、`ddores.dll`、`wmploc.dll` 等）、开始按钮与导航栏资源（`explorer.exe`、`ExplorerFrame.dll`）、托盘白底图标（`ActionCenter.dll`、`pnidui.dll`、`SndVolSSO.dll`、`batmeter.dll`）、登录界面（`authui.dll`）、照片查看器（`PhotoViewer.dll`）、所有控制面板项（`*.cpl`）、Aero 视觉样式（`aero.msstyles`、`shellstyle.dll`、`*.theme`）、全部鼠标指针（`Cursors\*`）及注册表指针/DWM 配色导出、桌面小工具素材、默认用户头像、默认壁纸 `img0.jpg` 与登录背景 |
| `[2]` | **Full（完整参考包）** | ~120–200 MB | 包含 `[1]` 全部内容 + 全部内置主题壁纸（`Windows\Web\Wallpaper` 与 `Windows\Globalization\MCT\MCT-CN` 中国主题及壁纸）+ 全部系统音效（`Windows\Media\*.wav` 含全部主题子目录） |
| `[3]` | **Minimal（精简包）** | ~25–35 MB | 仅采集 `win_asset_converter.py` 所需核心文件 + `aero.msstyles` + `PhotoViewer.dll` + 全部鼠标指针 |
| `[4]` | **Standard + 字体** | ~50–75 MB | `[1]` + Segoe UI 字体参考（`segoeui*.ttf` / `seguisym.ttf`） |
| `[5]` | **Full + 字体（全量）** | ~125–205 MB | `[2]` 全部内容 + Segoe UI 字体参考 |

> 命令行非交互运行示例：
> ```bat
> collect_win7_assets.bat -Mode Standard -OutDir D:\Export
> collect_win7_assets.bat -Mode Full -IncludeFonts
> ```

运行结束后，脚本会在同目录（若同目录只读则自动回退到桌面）生成：
`win7-assets-<计算机名>-<时间戳>.zip`

## 2. 复制回本项目并生成可视图库

本仓库 `.gitignore` 已忽略 `*.zip`、`extracted/` 与 `local-assets/`，不会将 Windows 版权资源误提交到 Git。

将生成的 `.zip` 复制到 `GnomeTheme` 根目录后执行：

```powershell
# 1) 解包到 extracted/win7-ultimate/，并无损提取所有图标、位图、aero.msstyles 精灵与指针预览
#    生成离线可搜索参考网页：extracted/win7-reference/index.html
python src/tools/import_win7_pack.py win7-assets-XXXX.zip

# 1b) （可选）若有多个补充包（例如先导出了 Full 包、后补导出了字体包），可叠加合并解包：
python src/tools/import_win7_pack.py win7-assets-FONTS.zip --merge --no-catalog

# 2) （可选）若想保留全部图标分辨率（16/24/32/48/64/256px），加 --all-sizes：
python src/tools/import_win7_pack.py win7-assets-XXXX.zip --all-sizes

# 3) （可选）同时用这批原生 Win7 图标/开始按钮/导航栏/托盘/指针更新本地 BYOA (local-assets/)：
python src/tools/import_win7_pack.py win7-assets-XXXX.zip --apply-byoa
```

浏览器直接打开 `extracted/win7-reference/index.html` 即可按来源 DLL、资源类型、资源 ID 或尺寸筛选，并支持切换棋盘格 / Aero 蓝 / 深色 / 浅色预览背景，点击任意素材即可复制 `win_asset_converter.py` 映射条目。
