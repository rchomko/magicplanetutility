# MagicPlanet Projection Converter — User Guide

Converts equirectangular (panoramic 2:1) images and videos into the
azimuthal-equidistant disk format required by the MagicPlanet spherical
projector.  Output is a 1024×768 letterboxed frame with a 768×768 planet disk.

---

## Running the app

### Option A — From source (development)

Requires Python and the project dependencies installed.

```powershell
# from the magicplanet/ project folder
python -m magicplanet
```

---

### Option B — Batch file launcher (Python required, no SmartScreen issues)

`MagicPlanet.bat` lives in the `MagicPlanet/` parent folder. Double-click it
to launch the app. It checks for Python and all required packages before
starting, and prints clear instructions if anything is missing.

**Required Python packages** (install once):

```
pip install PySide6 numpy opencv-python matplotlib requests
```

Or from the project folder:

```
pip install -r magicplanet\requirements.txt
```

If a package is missing, the batch file will tell you exactly which ones and
give you the install command.

> A console window briefly appears behind the GUI when launched this way —
> that is normal and can be ignored.

---

### Option C — Windows standalone executable (recommended for regular use)

Build the `.exe` once; after that anyone can run it without Python installed.

> **Windows Smart App Control note:** Windows 11's Smart App Control may block
> unsigned executables with no bypass option. If that happens, use the batch
> file launcher (Option B) instead, or disable Smart App Control in
> Settings → Privacy & Security → Windows Security → App & browser control.

#### Step 1 — Build the executable

Open PowerShell, navigate to the `magicplanet/` project folder, and run:

```powershell
.\build_exe.ps1
```

PyInstaller is installed automatically if it isn't already.  The script
bundles `ffmpeg.exe` and `ffprobe.exe` from the parent folder alongside the
app so the final package is fully self-contained.

Build output lands in:

```
magicplanet\dist\MagicPlanet\
```

That folder contains `MagicPlanet.exe` plus supporting files — keep them
together; the `.exe` will not run if moved out of the folder on its own.

> **Optional flags**
> - `.\build_exe.ps1 -OneFile` — produces a single `MagicPlanet.exe` with no
>   extra files. Easier to share but slower to start (it unpacks on every
>   launch).
> - `.\build_exe.ps1 -Clean` — deletes the previous `build/` and `dist/`
>   folders before rebuilding. Use this if a previous build looks stale.

#### Step 2 — Run the executable

Double-click `dist\MagicPlanet\MagicPlanet.exe`, or run it from PowerShell:

```powershell
.\dist\MagicPlanet\MagicPlanet.exe
```

#### Step 3 — Share or deploy

Copy the entire `dist\MagicPlanet\` folder to any Windows machine (or a USB
drive / shared folder).  No Python, no ffmpeg install needed — everything is
bundled inside.

If you built with `-OneFile`, you only need to copy the single
`dist\MagicPlanet.exe` file.

---

## Interface overview

The window is split into two panels:

- **Left — Preview pane**: shows a live preview of the projected planet disk.
  Drag the Yaw / Pitch / Roll sliders to aim the "north pole" of the disk before
  converting. Click **Reset orientation** to return to centre.
- **Right — Tabs**: choose which kind of conversion to run.

---

## Tabs

### Single image

Convert one equirectangular image to a planet disk image.

1. Click **Choose…** next to *Input image* and pick a JPG, PNG, TIFF, or WebP.
2. Adjust orientation sliders in the preview pane if needed.
3. Click **Save as…** to pick the output file name (PNG or JPEG).
4. Set *Output size* (default 1024 px square; for the MagicPlanet letterbox
   output use the Video or Rotate tabs instead).
5. Tick **Transparent background** to get a transparent circle on a PNG.
6. Click **Convert**.

The output file is named `<original>_planet.png` by default.

---

### Batch folder

Convert an entire folder of equirectangular images at once.

1. Click **Choose…** next to *Input folder*.
2. Click **Choose…** next to *Output folder* (must be a different folder).
3. Set size and transparency options as with Single image.
4. Click **Convert folder**.

Progress shows `done / total  current filename`. Click **Cancel** to stop early.

---

### Video

Convert an equirectangular video to a letterboxed 1024×768 planet disk video.
Audio is preserved.

1. Click **Choose…** next to *Input* and pick an MP4, MOV, MKV, AVI, or WebM.
2. Adjust orientation in the preview if needed.
3. Click **Save as…** to name the output MP4.
4. Set *Frame* size (default 1024×768).
5. Adjust *CRF* (quality; lower = better, larger file; default 20) and
   *Preset* (encoding speed; `medium` is a good balance).
6. Click **Convert video**.

Output is named `<original>_planet.mp4` by default.

---

### Rotate

Turn a static planet disk image (already projected) into a smoothly spinning
MP4.

1. Click **Choose…** next to *Input* and pick a planet disk image, **or** load
   an equirectangular in the preview pane — the path is filled in automatically.
2. Set *Frame* size (default 1024×768).
3. Set *Speed* — degrees per second the planet spins (default 20°/s ≈ one full
   rotation every 18 seconds).
4. Set *Duration* — total video length in seconds.
5. Set *FPS*, *CRF*, and *Preset* as needed.
6. Click **Render rotation video**.

---

### Live feeds

Fetch the latest satellite imagery of Earth and project it live.

1. Pick a source from the dropdown (e.g. NASA Blue Marble, GOES-East, GOES-West,
   Himawari).
2. Click **Fetch Now** to download and preview the current image.
3. Tick **Auto-refresh** and set an interval (minutes) to keep it updating
   automatically.
4. Adjust orientation in the preview pane to align the poles.
5. Click **Save fetched image as equirectangular…** to save the raw download,
   then switch to the *Single image* tab to convert it.

**Custom sources** — click **Add…** to register any URL that returns a JPG or
PNG.  Set projection to *equirectangular* or *geostationary* (and enter the
satellite longitude for geostationary).

---

### Playlist

Assemble a sequence of planet disk images and videos, preview it in a window,
and export it to a single MP4.

**Building a playlist**

1. Click **Add image…** to add one or more already-converted planet disk images.
2. Click **Add video…** to add converted planet disk videos.
3. Select an item in the list and use **Move up / Move down** to reorder.
4. For still images, set *Duration* (how long to show it) and *Rotation*
   (spin speed in °/s, or 0 for static).  
   Click **Apply duration / rotation to all items** to copy the current
   settings to every other still in the playlist.
5. Click **Remove** to delete the selected item.

**Saving and loading**

- **Save…** — writes a `.mpplaylist` file (JSON).  The last-used playlist is
  automatically re-opened next time you launch the app.
- **Load…** — opens a saved `.mpplaylist` file.

**Playing**

- Tick **Auto-advance** to move through items automatically.
- Tick **Fullscreen on play** to open the viewer without window chrome.
- Click **Play** to open the viewer window.

**Exporting to MP4**

1. Set *Frame* size (default 1024×768), *FPS*, and *CRF*.
2. Click **Export to MP4…** and choose a save location.

---

## Tips

- **Orientation sliders** affect every export tab — set them once in the preview
  pane and all conversions will use those angles.
- **CRF 18–22** is visually lossless for most content; CRF 28+ saves space but
  shows compression artefacts on fast motion.
- **Preset** controls encode speed vs. file size; `fast` is fine for previews,
  `slow` gives the best compression for final output.
- The MagicPlanet native frame is **1024×768**. Keep that size unless you have a
  reason to change it.
- Converted files land next to the originals (suffix `_planet`) unless you
  choose a different path.
