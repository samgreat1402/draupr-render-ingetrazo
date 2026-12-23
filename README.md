# Draupr Render for IngeTrazo

`draupr_live.py` adds the **Draupr Render / Material Studio** panel to IngeTrazo. Materials are edited directly inside IngeTrazo with its own undoable history commands, so the standalone Draupr Render window is only a render viewer.

## Install

### Full installer (desktop renderer + all bundled assets + IngeTrazo plugin)

1. Download `Draupr_Render-1.0-win64.zip` from the [v1.0 release](https://github.com/samgreat1402/draupr-render-ingetrazo/releases/tag/v1.0).
2. Extract the whole ZIP folder.
3. Run `Install Draupr Render.bat`.

The installer puts the desktop app in `%LOCALAPPDATA%\Programs\DrauprRenderer`, adds all bundled shaders, AI presets, sample scenes, AI worker scripts, docs and licences, adds a Start Menu shortcut, and copies the IngeTrazo plugin to `%APPDATA%\IngeTrazo\plugins\draupr_live.py`. Restart IngeTrazo, open **Extensions → Draupr Render…**, then click **OPEN DRAUPR RENDER**.

### IngeTrazo extension manager

Install **Draupr Render** from **Extensions ▸ Manage extensions…** in IngeTrazo (after the catalog entry is approved). That installs the Material Studio panel. The desktop renderer comes from the full installer above.

## Screenshots

Material Studio panel in IngeTrazo:

![Material Studio panel in IngeTrazo](screenshots/material-studio.webp)

Draupr Render window with the environment panorama:

![Draupr Render window](screenshots/render-window.webp)

## Panel

- **Surface**: finish, base colour, opacity, and all render channels (roughness, metallic, transmission, IOR, emission, coat, sheen, translucency, and more).
- **Maps**: base colour picture, normal, roughness, metallic, opacity cut-out, and the emission map.
- **Mapping**: tile width, height and turn for the material, plus U/V offsets for the standalone render.
- **Library**: 25 built-in presets, the user's own `custom-presets.json` library in `%LOCALAPPDATA%\DrauprRenderer\material-library`, saving the current material as a preset, and Poly Haven / AmbientCG materials. The source switch filters by All sources, Poly Haven, or AmbientCG. Result cards and the preview show rendered material spheres.
- **Apply**: with faces or groups selected, Apply paints the selected items with the library material. With no selection, Apply arms the paint bucket so you can click faces to paint.
- **Open Draupr Render**: starts `draupr_shell_app.exe` with `--scene scene.glb --watch-scene --ingetrazo-session <folder>`.

## Session files

The session folder receives `scene.glb`, `camera.txt`, `lights.json`, `selection.json` and `materials.json`. `materials.json` carries each named material's colour, textures, finish, render channels, maps, emission texture and standalone offset. The standalone shell applies it after loading or reloading the scene.

Emission texture selection is stored in the project's `plugin_data["draupr"]` so it travels with the document; the IngeTrazo core `Material.maps` keeps normal, roughness, metallic and opacity only.

Set `DRAUPR_STANDALONE` to use a different standalone executable path.

## Licence

MIT. See `LICENSE`.
