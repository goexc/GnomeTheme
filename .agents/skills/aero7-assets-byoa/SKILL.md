---
name: aero7-assets-byoa
description: >-
  Manage procedural SVG icons, Start Orbs, wallpapers, binary XCursors (src/assets/),
  Win7 Ultimate local reference lookups (extracted/win7-reference/catalog.json), and legal
  BYOA asset conversion/override pipelines (src/tools/win_asset_converter.py, byoa_local_override.py).
  Do NOT use for CSS-only tweaks, GNOME Shell JS logic, or potplayer-linux.
---

# Aero7 Procedural Assets, Win7 Reference & BYOA Pipeline

Maintains the dual-track architecture:
- **Track A (Git, 100% open-source)**: `src/assets/generate_assets.py`, `aero7_icons_studio.py`, `icon-manifest.json`.
- **Track B (Gitignored local BYOA)**: `extracted/win7-ultimate/` -> `src/tools/win_asset_converter.py` -> `local-assets/` -> `src/tools/byoa_local_override.py` -> `dist/`.

## Token-Saving Workflow

1. **NEVER `read_file` on `catalog.json`** (2.36 MB / 93,010 lines). Always query via CLI:
   ```powershell
   python .agents/skills/aero7-assets-byoa/scripts/query_win7_catalog.py --summary
   python .agents/skills/aero7-assets-byoa/scripts/query_win7_catalog.py --dll explorer.exe --kind bitmap --limit 15 --abs-preview
   python .agents/skills/aero7-assets-byoa/scripts/query_win7_catalog.py --dll aero.msstyles --min-size 64 --limit 20 --abs-preview
   ```
   Only pass the specific returned preview `.png` path to `read_file` when visual inspection is needed.
2. **Consult local inventory & DLL ID reference when needed**:
   - Full Win7 Ultimate SP1 664-file / 6,791-asset inventory, key DLL IDs, and rebuild commands: [win7-reference-inventory.md](./references/win7-reference-inventory.md)
3. **Refresh BYOA & build cleanly**:
   ```powershell
   python src/tools/win_asset_converter.py --source extracted/win7-ultimate
   python src/scripts/build.py
   python src/tools/byoa_local_override.py
   ```

## Non-Negotiable Invariants

- **Strict Copyright & Git Hygiene**:
  - `src/` MUST stay 100% original open-source code/SVG. Use `extracted/` strictly as visual/pixel/metric reference or runtime local BYOA input.
  - NEVER copy proprietary DLLs/PNGs/WAVs/fonts/cursors from `extracted/` or `local-assets/` into `src/`, and NEVER `git add -f` any gitignored asset archive or folder.
- **Zero External Dependencies in Converters**: `win_asset_converter.py`, `byoa_local_override.py`, and `generate_assets.py` MUST stay pure Python 3 stdlib (no Pillow/cairosvg requirements).
- **BYOA SVG Shadowing & `index.theme`**:
  - When native multi-size PNGs (`16..64` Fixed + `256` Scalable) override an icon, `byoa_local_override.py` removes the colliding `scalable/<cat>/<name>.svg` and regenerates LF `index.theme` so GTK4/Shell renders the native PNG without SVG shadowing.
  - Any new icon name or alias MUST be registered in `src/assets/icon-manifest.json` so both procedural SVG and BYOA PNG tracks stay aligned.
- **Dual-Path Nav-Bar Sprites**: `local-assets/ui/nav-bar/` is merged into BOTH `dist/explorer/assets/nav-bar/` and `dist/apps/common/assets/nav-bar/`.
