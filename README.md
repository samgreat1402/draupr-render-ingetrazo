# Draupr Render for IngeTrazo

`draupr_live.py` adds the **Draupr Render / Material Studio** panel to IngeTrazo. Materials are edited directly inside IngeTrazo with its own undoable history commands, so the standalone Draupr Render window is only a render viewer.

## Install

Install **Draupr Render** from **Extensions ▸ Manage extensions…** in IngeTrazo.

From the GitHub release, download `draupr_render-1.0.zip`, extract the `draupr_render` folder into `%APPDATA%\IngeTrazo\plugins\`, and restart IngeTrazo. You can also copy `draupr_live.py` into that folder.

After restart, open **Extensions → Draupr Render…**.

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
