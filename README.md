# MagicPlanet Projection Converter

[![tests](https://github.com/rchomko/magicplanetutility/actions/workflows/tests.yml/badge.svg)](https://github.com/rchomko/magicplanetutility/actions/workflows/tests.yml)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Platform: Windows](https://img.shields.io/badge/platform-Windows-lightgrey)

A desktop app that turns ordinary planet maps, videos and live satellite
imagery into content for the **MagicPlanet** spherical projector, the
rear-projected globe used in science museums, planetariums and classrooms.

![Equirectangular Earth map converted to a MagicPlanet disk](docs/images/2k_earth_daymap_before_after.jpg)

The globe can only show images in a special "fisheye" disk format. Almost
every planet map, NASA image and data visualization is published as a flat
2:1 equirectangular map instead, so getting new content onto the globe
usually means a slow, one-off conversion in specialist software. This tool
does it in one click, previews it live, and handles stills, video, spinning
animations, playlists and near-real-time Earth feeds.

### Why I built this

The legacy computer that ran our MagicPlanet's original proprietary
software had its hard drive fail, which left the globe with no way to load
new content. Rather than wait on a replacement, I wrote this tool from
scratch to do the same job (and more) on any modern Windows PC. I also used
the project to learn AI-assisted development with Claude Code, working from
the projection math up through a full desktop interface.

![Mercury, Venus, Earth, Mars, Jupiter, Saturn and Neptune as MagicPlanet disks](docs/images/planet_strip.jpg)

## Features

| | |
|---|---|
| **Single image & batch** | Convert one JPG/PNG/TIFF/WebP or a whole folder, with optional transparent background. |
| **Video** | Re-project an equirectangular video frame by frame through ffmpeg, keeping the audio. |
| **Rotate** | Turn a still planet into a smoothly spinning MP4 at a chosen speed and duration. |
| **Live feeds** | Pull current Earth imagery from NOAA GOES-East/West and NASA GIBS (true colour, land temperature, active fires), plus a rendered USGS earthquake map, re-projecting geostationary views onto the sphere. Custom URLs can be added. |
| **Playlist** | Sequence stills and videos, play them full screen on the globe, or export the show to one MP4. |
| **Live preview** | Yaw / pitch / roll sliders choose which point of the planet sits at the top of the globe, and every export uses them. |

## How it works

The MagicPlanet projects a 768×768 disk (letterboxed in a 1024×768 frame) up
through a fisheye lens onto the inside of the globe. The disk uses a
**full-sphere azimuthal-equidistant** projection:

- the disk **centre** is the north pole (top of the globe),
- the disk **edge** is the south pole,
- distance from the centre maps linearly to colatitude (0 to π), and
- angle around the centre maps to longitude.

For every output pixel, [`projection.py`](magicplanet/projection.py)
computes the matching point on a unit sphere, applies the user's
yaw/pitch/roll rotation matrix, converts that point back to latitude and
longitude, and looks up the source pixel. All of that is vectorised with
NumPy into a lookup table that is built **once** and then reused for every
frame through OpenCV's `cv2.remap`, which is what makes full-length video
conversion practical. The image is mirrored because the audience sees it
through the shell of the globe, from outside a rear projection.

Live geostationary satellite images (GOES) are a different
projection again; [`live_fetch.py`](magicplanet/live_fetch.py) inverts the
satellite's view geometry to get back to an equirectangular map first.

## Quick start

```powershell
git clone https://github.com/rchomko/magicplanetutility
cd magicplanetutility
pip install -r requirements.txt
python -m magicplanet
```

Video features need [ffmpeg](https://ffmpeg.org/) on your `PATH` (or
`ffmpeg.exe` next to the project folder). To build a standalone Windows
`.exe` that needs no Python, run `.\build_exe.ps1`; `.\package.ps1` also
zips it with a per-user installer.

Sample inputs are in [`rect_images/`](rect_images) and
[`examples/`](examples). The full walkthrough of every tab is in the
**[User Guide](docs/USER_GUIDE.md)**.

## Project layout

```
magicplanet/
  projection.py      core sphere math: remap tables, letterbox
  image_convert.py   single and batch image conversion
  video_convert.py   ffmpeg pipe: decode → remap → encode
  rotate_render.py   spinning-planet animation
  live_sources.py    built-in and custom live feed definitions
  live_fetch.py      downloads, geostationary re-projection, quake map
  playlist.py        playlist model and MP4 export
  gui/               PySide6 (Qt) interface, one module per tab;
                     long jobs run on worker threads so the UI stays responsive
tests/               pytest suite for the projection math
```

## Tests

```bash
pip install numpy opencv-python-headless pytest
pytest
```

The tests check the projection against known geometry (north pole at the
centre, south hemisphere at the rim, a 180° pitch swapping them, correct
disk area and letterboxing). They run automatically on every push through
GitHub Actions.

## Tech

Python · NumPy · OpenCV · PySide6 (Qt) · ffmpeg · Matplotlib · PyInstaller

## Image credits

Planet textures in `rect_images/` are from
[Solar System Scope](https://www.solarsystemscope.com/textures/) (CC BY 4.0).
Jupiter maps in `examples/` are from NASA/ESA Hubble, NASA Cassini and
Björn Jónsson. Live imagery comes from NOAA/NESDIS, NASA GIBS and the USGS.
