# Draupr Render for IngeTrazo

Draupr Render adds the **Material Studio** panel and the **Draupr Render** standalone viewer to IngeTrazo.

- **Material Studio** (inside IngeTrazo): edit finishes, maps and mapping; find Poly Haven and AmbientCG materials; paint them on selected faces. It edits the document's materials with IngeTrazo's own undoable history commands.
- **Draupr Render viewer**: the standalone window (`draupr_shell_app.exe`). It shows the same scene, camera, lights and materials. The Material Studio writes a session folder, and the viewer renders it.

**The Draupr Render viewer (`draupr_shell_app.exe`) is Windows only.** The Material Studio panel runs inside IngeTrazo. The **Open Draupr Render** button needs the Windows viewer.

## Download the viewer (`draupr_shell_app.exe`)

The viewer is not part of this Python package and is not in the IngeTrazo catalog. Get it from the release page:

- Release: [latest release](https://github.com/samgreat1402/draupr-render-ingetrazo/releases/latest)
- Direct download: [Draupr_Render-1.5-win64.zip](https://github.com/samgreat1402/draupr-render-ingetrazo/releases/latest/download/Draupr_Render-1.5-win64.zip)
- Author: Sam Moradi ([github.com/samgreat1402](https://github.com/samgreat1402))
- Licence: MIT (viewer, installer and plugin). Bundled third-party components keep their own licences (OpenImageDenoise, TBB); see `licenses/` in the ZIP.
- Platform: Windows 64-bit only.

The ZIP holds `draupr_shell_app.exe`, the Vulkan viewport worker, shaders, denoiser DLLs and the IngeTrazo plugin.

## Install

### 1. Material Studio panel (IngeTrazo extension manager)

Open **Extensions ▸ Manage extensions…** in IngeTrazo, find **Draupr Render** and click **Install**. Restart IngeTrazo, then open **Extensions ▸ Draupr Render…** (or **Draupr Materials…**).

Manual install (when the manager is not available): copy the whole `draupr_render` folder to `%APPDATA%\IngeTrazo\plugins\` and restart IngeTrazo. Do not copy `draupr_live.py` by hand: the extension manager installs the `draupr_render` package folder.

### 2. Draupr Render viewer (Windows)

1. Download `Draupr_Render-1.5-win64.zip` from the [latest release](https://github.com/samgreat1402/draupr-render-ingetrazo/releases/latest).
2. Extract the whole ZIP folder.
3. Run `Install Draupr Render.bat`.

The installer puts the viewer in `%LOCALAPPDATA%\Programs\DrauprRenderer`, adds a Start Menu shortcut, and installs the `draupr_render` extension package in `%APPDATA%\IngeTrazo\plugins\`. Restart IngeTrazo, open **Extensions ▸ Draupr Render…**, then click **OPEN DRAUPR RENDER**.

If `draupr_shell_app.exe` is missing, the panel opens a popup with the full note and a clickable download link. Set `DRAUPR_STANDALONE` to use a viewer in another path.

## Screenshots

Material Studio panel in IngeTrazo:

![Material Studio panel in IngeTrazo](screenshots/material-studio.webp)

Draupr Render window with the environment panorama:

![Draupr Render window](screenshots/render-window.webp)

## Panel

- **Surface**: finish, base colour, opacity, and all render channels (roughness, metallic, transmission, IOR, emission, coat, sheen, translucency, and more).
- **Maps**: base colour picture, normal, roughness, metallic, opacity cut-out, and the emission map. The **Auto emission from normal** option makes an emission map from the normal map: flat areas stay dark and slopes glow. It updates when the normal map changes. The emission colour tints the light.
- **Mapping**: tile width, height and turn for the material, plus U/V offsets for the standalone render.
- **Library**: 25 built-in presets, the user's own `custom-presets.json` library in `%LOCALAPPDATA%\DrauprRenderer\material-library`, saving the current material as a preset, and Poly Haven / AmbientCG materials. The source switch filters by All sources, Poly Haven, or AmbientCG. Result cards and the preview show rendered material spheres.
- **Apply**: with faces or groups selected, Apply paints the selected items with the library material. With no selection, Apply arms the paint bucket so you can click faces to paint.
- **Open Draupr Render**: starts `draupr_shell_app.exe` with `--scene scene.glb --watch-scene --ingetrazo-session <folder>` (Windows only).

## Session files

The session folder receives `scene.glb`, `camera.txt`, `lights.json`, `selection.json` and `materials.json`. `materials.json` carries each named material's colour, textures, finish, render channels, maps, emission texture and standalone offset. The standalone shell applies it after loading or reloading the scene. It matches names after glTF export (spaces become `_`).

Emission texture selection is stored in the project's `plugin_data["draupr"]` so it travels with the document; the IngeTrazo core `Material.maps` keeps normal, roughness, metallic and opacity only.

## Licence

MIT. See `LICENSE`.

## Português (resumo)

**Draupr Render** adiciona o painel **Material Studio** ao IngeTrazo e o visualizador autónomo **Draupr Render** (`draupr_shell_app.exe`).

- **Material Studio (dentro do IngeTrazo):** edita acabamentos, mapas e mapeamento; procura materiais Poly Haven e AmbientCG; pinta-os nas faces selecionadas.
- **Visualizador Draupr Render:** janela autónoma que mostra a mesma cena, câmara, luzes e materiais. **É só para Windows (64 bits).**
- **Download do visualizador:** [última versão](https://github.com/samgreat1402/draupr-render-ingetrazo/releases/latest) (ficheiro `Draupr_Render-1.5-win64.zip`). Autor: Sam Moradi (samgreat1402). Licença: MIT (visualizador, instalador e plugin). Componentes de terceiros (OpenImageDenoise, TBB) mantêm as suas licenças.
- **Instalação do painel:** IngeTrazo ▸ Extensões ▸ Gerir extensões… ▸ Draupr Render ▸ Instalar. Instalação manual: copia a pasta `draupr_render` para `%APPDATA%\IngeTrazo\plugins\` e reinicia o IngeTrazo (não copies `draupr_live.py` à mão).
- **Instalação do visualizador:** descarrega o ZIP, extrai tudo e executa `Install Draupr Render.bat`. Instala o visualizador em `%LOCALAPPDATA%\Programs\DrauprRenderer` e o painel em `%APPDATA%\IngeTrazo\plugins\`.
- **Licença:** MIT. Ver `LICENSE`.
