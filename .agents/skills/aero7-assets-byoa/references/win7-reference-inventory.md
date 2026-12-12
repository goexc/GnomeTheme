# Windows 7 Ultimate SP1 Reference Library & BYOA Inventory

> All files under `extracted/`, `local-assets/`, `dist/`, and `*.zip` are **gitignored** and MUST NEVER be committed or copied into `src/`.

## 1. Local Reference Sources (Microsoft Windows 7 Ultimate SP1 64-bit, `6.1.7601`, `zh-CN`)

- **Raw collector archives (repo root, gitignored)**:
  - `win7-assets-<host>-<timestamp>.zip` (Option 2 `Full`: 656 files — PE icon/UI libs, Aero theme, 162 cursors, 37 user avatars, 32 wallpapers/logon backgrounds, 303 `.wav` system sounds)
  - `win7-assets-<host>-<timestamp>.zip` (Option 4 `Standard + Fonts`: 8 native Segoe UI fonts `segoeui*.ttf`, `segoesc*.ttf`, `seguisym.ttf`)
- **Merged unpacked Win7 source**: `extracted/win7-ultimate/` (664 files; `Windows/Fonts/` merged from Option 4 into Option 2):
  - **107 PE binaries**:
    - `Windows/explorer.exe` (3-state native Start Orb bitmaps `#6801`, `#6805`, `#6809`)
    - Core icon/UI libraries: `imageres.dll`, `shell32.dll`, `ExplorerFrame.dll` (nav-bar sprites), `ddores.dll`, `wmploc.dll`, `authui.dll` (logon UI), `PhotoViewer.dll` (glass toolbar)
    - Tray libraries: `ActionCenter.dll`, `pnidui.dll`, `SndVolSSO.dll`, `batmeter.dll`, `stobject.dll`
    - 19 Control Panel `*.cpl`, 25 built-in apps (`calc.exe`, `notepad.exe`, `mspaint.exe`, `sidebar.exe`, etc.), 4 Branding libraries
  - **Aero Visual Styles**: `Windows/Resources/Themes/Aero/aero.msstyles`, `shellstyle.dll`, `*.theme`
  - **Cursors & Registry**: `Windows/Cursors/` (162 `.cur/.ani`) + `Registry/*.reg` (cursor schemes, DWM Aero colorization)
  - **Visuals, Audio & Fonts**: `ProgramData/Microsoft/User Account Pictures/` (37 avatars), `Windows/Web/Wallpaper/` (31 wallpapers incl. `img0.jpg` + OOBE logon background), `Windows/Media/` (303 `.wav`), `Windows/Fonts/` (8 Segoe UI `.ttf`)
- **Extracted visual reference browser & catalog**:
  - `extracted/win7-reference/index.html` (offline browsable gallery — **6,791 items**: 2,345 icons, 3,617 `aero.msstyles`/UI PNG sprites, 598 bitmaps, 162 cursor previews, 37 avatars, 32 wallpapers)
  - `extracted/win7-reference/catalog.json` (2.36 MB / 93,010 lines — **query strictly via `scripts/query_win7_catalog.py`**)

## 2. BYOA Directory Override Mapping (`src/tools/byoa_local_override.py`)

| Source under `local-assets/` | Merged Destination under `dist/` | Special Handling |
| :--- | :--- | :--- |
| `icons/Aero7-Glass/` | `icons/Aero7-Glass/` | Deletes shadowed `scalable/<cat>/<name>.svg` and regenerates LF `index.theme` (Fixed 16..64 first, 256 Scalable second, remaining SVGs last) |
| `cursors/Aero7-Cursors/` | `cursors/Aero7-Cursors/` | Replaces procedural `cursors/` directory wholesale |
| `start-orb/` | `extension/aero7-glass@aero7-theme/assets/` | `start-orb-normal/hover/active.{svg,png}` |
| `tray/` | `extension/aero7-glass@aero7-theme/assets/` | White-glyph tray icons |
| `ui/nav-bar/` | `explorer/assets/nav-bar/` AND `apps/common/assets/nav-bar/` | ExplorerFrame aqua Back/Forward/Reload sprites |
| `wallpapers/` | `wallpapers/` | `aero7-desktop.png`, `aero7-logon.png` (preserved by `install.sh` without `rsvg-convert` overwrite) |
| `fonts/` | `fonts/` | Installed to `~/.local/share/fonts` |

## 3. Standard Asset Commands

```powershell
# 1. Regenerate local-assets/ from unpacked Win7 Ultimate SP1 source
python src/tools/win_asset_converter.py --source extracted/win7-ultimate

# 1b. Refresh cursors only from host Windows cursor scheme
python src/tools/win_asset_converter.py --cursors-only --cursor-scheme "Windows 默认(大)(系统方案)"

# 2. Rebuild visual reference gallery/catalog (optional --all-sizes / --all-bitmaps)
python src/tools/import_win7_pack.py extracted/win7-ultimate

# 3. Build dist/ and overlay local BYOA assets
python src/scripts/build.py
python src/tools/byoa_local_override.py
```
