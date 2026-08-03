"""Render a rotating planet disk to an MP4.

For a disk already centered on its rotational pole, spinning the planet is
mathematically identical to 2D-rotating the disk image about its center
(meridians are radial lines in the projection). We exploit that: project
once with the user's chosen orientation, then 2D-rotate per frame.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from .ffmpeg_path import find_ffmpeg
from .image_convert import _imread_unicode, fit_to_square
from .projection import (
    MAGICPLANET_FRAME_H, MAGICPLANET_FRAME_W, Orientation, build_remap,
    letterbox, remap_frame,
)


def _rotate_2d(disk: np.ndarray, angle_deg: float) -> np.ndarray:
    h, w = disk.shape[:2]
    center = (w / 2.0, h / 2.0)
    M = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    return cv2.warpAffine(
        disk, M, (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0),
    )


def prepare_disk(
    src: Path,
    out_size: int,
    orientation: Orientation = Orientation(),
) -> np.ndarray:
    """Load src image and either project (if equirect) or resize (if disk).

    Heuristic: equirectangular images have ~2:1 aspect, disks are ~1:1.
    """
    img = _imread_unicode(src)
    if img is None:
        raise IOError(f"Could not read {src}")
    h, w = img.shape[:2]
    aspect = w / max(h, 1)
    if aspect > 1.5:
        # Equirectangular -> project.
        mx, my, mask = build_remap(out_size, w, h, orientation)
        return remap_frame(img, mx, my, mask)
    # Disk (or letterboxed disk frame) -> center-crop to square, then resize.
    # Stretching a non-square input would turn the circular disk into an
    # ellipse that visibly oscillates ("dilates") when rotated.
    return fit_to_square(img, out_size)


def render_rotation_to_frames(
    disk: np.ndarray,
    speed_dps: float,
    duration_s: float,
    fps: float,
):
    """Generator yielding rotated BGR frames."""
    total_frames = max(1, int(round(duration_s * fps)))
    for i in range(total_frames):
        t = i / fps
        yield _rotate_2d(disk, -speed_dps * t)


def export_rotation_video(
    src: Path,
    dst: Path,
    speed_dps: float,
    duration_s: float,
    fps: float = 30.0,
    frame_w: int = MAGICPLANET_FRAME_W,
    frame_h: int = MAGICPLANET_FRAME_H,
    orientation: Orientation = Orientation(),
    crf: int = 20,
    preset: str = "medium",
    progress: Callable[[int, int], bool] | None = None,
) -> None:
    """Render a static planet image as a rotating MP4.

    Output frame is frame_w x frame_h with the spinning disk centered.
    Default 1024x768 matches the MagicPlanet projector's native format.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg.exe not found.")

    disk_size = min(frame_w, frame_h)
    disk = prepare_disk(src, disk_size, orientation)
    total = max(1, int(round(duration_s * fps)))

    dst.parent.mkdir(parents=True, exist_ok=True)
    encode_cmd = [
        ffmpeg, "-y", "-v", "error", "-nostdin",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{frame_w}x{frame_h}", "-r", f"{fps:.6f}",
        "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-preset", preset, "-crf", str(crf),
        "-movflags", "+faststart",
        str(dst),
    ]
    enc = subprocess.Popen(encode_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert enc.stdin is not None

    cancelled = False
    try:
        for i in range(total):
            angle = -speed_dps * (i / fps)
            spun = _rotate_2d(disk, angle)
            frame = letterbox(spun, frame_w, frame_h)
            try:
                enc.stdin.write(frame.tobytes())
            except BrokenPipeError:
                break
            if progress and not progress(i + 1, total):
                cancelled = True
                break
    finally:
        try:
            if enc.stdin and not enc.stdin.closed:
                enc.stdin.close()
        except Exception:
            pass
        if cancelled:
            enc.kill()
        rc = enc.wait()

    if cancelled:
        dst.unlink(missing_ok=True)
        raise RuntimeError("Cancelled by user")
    if rc != 0:
        err = enc.stderr.read().decode("utf-8", "replace") if enc.stderr else ""
        dst.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg encode failed (rc={rc}): {err}")
