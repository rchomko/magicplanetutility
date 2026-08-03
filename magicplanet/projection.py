"""Equirectangular -> full-sphere azimuthal-equidistant projection.

Output is a square frame containing an inscribed disk:
  - disk center  = the rotated north pole of the source sphere
  - disk edge    = the antipodal south pole (colatitude = pi)
  - radius r in [0,1] maps linearly to colatitude in [0, pi]
  - angle theta (atan2(dy,dx)) maps to longitude

A yaw/pitch/roll rotation is applied to the unit-sphere point before sampling
the source equirectangular image, so the user can re-orient which point of
the source ends up at the disk center.
"""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import cv2


@dataclass(frozen=True)
class Orientation:
    yaw_deg: float = 0.0     # rotation about Z (longitude shift)
    pitch_deg: float = 0.0   # rotation about Y (tilt forward/back)
    roll_deg: float = 0.0    # rotation about X (spin about view axis)


def _rotation_matrix(o: Orientation) -> np.ndarray:
    cy, sy = np.cos(np.radians(o.yaw_deg)),   np.sin(np.radians(o.yaw_deg))
    cp, sp = np.cos(np.radians(o.pitch_deg)), np.sin(np.radians(o.pitch_deg))
    cr, sr = np.cos(np.radians(o.roll_deg)),  np.sin(np.radians(o.roll_deg))
    Rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]], dtype=np.float32)
    Ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]], dtype=np.float32)
    Rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]], dtype=np.float32)
    return Rz @ Ry @ Rx


def build_remap(
    out_size: int,
    src_w: int,
    src_h: int,
    orientation: Orientation = Orientation(),
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build cv2.remap lookup tables and an in-disk mask.

    Returns (map_x, map_y, mask) — all shape (out_size, out_size). map_* are
    float32 source-pixel coordinates; mask is uint8 (255 inside disk, 0 outside).
    """
    N = out_size
    R = (N - 1) / 2.0

    # Output pixel grid, centered.
    ys, xs = np.mgrid[0:N, 0:N].astype(np.float32)
    dx = (R - xs) / R   # negated: disk is viewed from inside the sphere
    dy = (ys - R) / R
    r = np.sqrt(dx * dx + dy * dy)
    in_disk = r <= 1.0

    # Polar -> unit-sphere point with north pole (0,0,1) at disk center.
    theta = np.arctan2(dy, dx)              # azimuth in [-pi, pi]
    colat = r * np.pi                       # 0 at center, pi at edge
    sin_c = np.sin(colat)
    px = sin_c * np.cos(theta)
    py = sin_c * np.sin(theta)
    pz = np.cos(colat)

    # Apply user rotation: p' = R @ p
    M = _rotation_matrix(orientation)
    rx = M[0, 0] * px + M[0, 1] * py + M[0, 2] * pz
    ry = M[1, 0] * px + M[1, 1] * py + M[1, 2] * pz
    rz = M[2, 0] * px + M[2, 1] * py + M[2, 2] * pz

    # Unit sphere -> equirectangular (lon in [-pi, pi], lat in [-pi/2, pi/2]).
    lon = np.arctan2(ry, rx)
    lat = np.arcsin(np.clip(rz, -1.0, 1.0))

    map_x = ((lon + np.pi) / (2.0 * np.pi)) * src_w
    map_y = ((np.pi / 2.0 - lat) / np.pi) * src_h

    # Stamp out-of-disk pixels to an invalid coord so BORDER_CONSTANT fills black.
    map_x = np.where(in_disk, map_x, -1.0).astype(np.float32)
    map_y = np.where(in_disk, map_y, -1.0).astype(np.float32)
    mask = (in_disk.astype(np.uint8)) * 255
    return map_x, map_y, mask


def project(
    src_bgr: np.ndarray,
    out_size: int,
    orientation: Orientation = Orientation(),
    transparent: bool = False,
) -> np.ndarray:
    """Convenience wrapper: build map and remap a single image.

    For batch/video use, call build_remap once and reuse the maps.
    """
    h, w = src_bgr.shape[:2]
    map_x, map_y, mask = build_remap(out_size, w, h, orientation)
    out = cv2.remap(
        src_bgr, map_x, map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_WRAP,   # wrap horizontally for seamless longitude
    )
    if transparent:
        # Compose BGRA with alpha = mask.
        bgra = cv2.cvtColor(out, cv2.COLOR_BGR2BGRA)
        bgra[..., 3] = mask
        return bgra
    # Solid black outside disk.
    out[mask == 0] = 0
    return out


def remap_frame(
    src_bgr: np.ndarray,
    map_x: np.ndarray,
    map_y: np.ndarray,
    mask: np.ndarray,
) -> np.ndarray:
    """Apply a prebuilt remap to a frame; zero out-of-disk pixels."""
    out = cv2.remap(
        src_bgr, map_x, map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_WRAP,
    )
    out[mask == 0] = 0
    return out


# Native MagicPlanet projector frame: disk centered in a 4:3 raster.
MAGICPLANET_FRAME_W = 1024
MAGICPLANET_FRAME_H = 768


def letterbox(disk: np.ndarray, frame_w: int, frame_h: int) -> np.ndarray:
    """Center a square disk image inside a (frame_w x frame_h) black canvas.

    If disk is smaller or larger than the inscribed square (= min(w,h)),
    it is resized first. Single-channel and 3-channel inputs are supported.
    """
    s = min(frame_w, frame_h)
    h, w = disk.shape[:2]
    if (w, h) != (s, s):
        interp = cv2.INTER_AREA if w > s else cv2.INTER_LINEAR
        disk = cv2.resize(disk, (s, s), interpolation=interp)
    if disk.ndim == 2:
        canvas = np.zeros((frame_h, frame_w), dtype=disk.dtype)
    else:
        canvas = np.zeros((frame_h, frame_w, disk.shape[2]), dtype=disk.dtype)
    x = (frame_w - s) // 2
    y = (frame_h - s) // 2
    canvas[y:y + s, x:x + s] = disk
    return canvas
