"""Video conversion: equirectangular video -> full-sphere azimuthal video.

Pipeline:
  ffmpeg (decode to rawvideo bgr24) -> python (cv2.remap) -> ffmpeg (encode H.264)

Uses the same projection.build_remap as the image path so output matches
pixel-for-pixel. Audio from the source is muxed into the final file in a
second ffmpeg pass.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .ffmpeg_path import find_ffmpeg
from .projection import (
    MAGICPLANET_FRAME_H, MAGICPLANET_FRAME_W, Orientation, build_remap,
    letterbox, remap_frame,
)


@dataclass
class VideoInfo:
    width: int
    height: int
    fps: float
    nb_frames: int          # 0 if unknown
    duration_s: float       # 0 if unknown
    has_audio: bool


def _ffprobe(ffmpeg: str, src: Path) -> VideoInfo:
    """Use ffprobe (sibling of ffmpeg) to read stream info."""
    ffprobe = str(Path(ffmpeg).with_name("ffprobe.exe"))
    if not Path(ffprobe).is_file():
        ffprobe = "ffprobe"  # fall back to PATH

    cmd = [
        ffprobe, "-v", "error", "-print_format", "json",
        "-show_streams", "-show_format", str(src),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)

    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if v is None:
        raise RuntimeError(f"No video stream in {src}")
    has_audio = any(s["codec_type"] == "audio" for s in data["streams"])

    w = int(v["width"]); h = int(v["height"])
    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den) if float(den) else 0.0
    nb = int(v.get("nb_frames") or 0)
    dur = float(data.get("format", {}).get("duration") or 0.0)
    if nb == 0 and dur > 0 and fps > 0:
        nb = int(round(dur * fps))
    return VideoInfo(w, h, fps, nb, dur, has_audio)


def grab_first_frame(src: Path) -> "np.ndarray | None":
    """Decode the first frame of `src` to BGR via ffmpeg. None on failure.

    Used for playlist preview thumbnails — keeps behavior consistent across
    codecs that opencv-python's VideoCapture may not handle on Windows.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    cmd = [
        ffmpeg, "-v", "error", "-nostdin",
        "-i", str(src), "-frames:v", "1",
        "-f", "image2pipe", "-vcodec", "png", "-",
    ]
    try:
        data = subprocess.check_output(cmd)
    except subprocess.CalledProcessError:
        return None
    arr = np.frombuffer(data, dtype=np.uint8)
    if arr.size == 0:
        return None
    import cv2
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def convert_video(
    src: Path,
    dst: Path,
    frame_w: int = MAGICPLANET_FRAME_W,
    frame_h: int = MAGICPLANET_FRAME_H,
    orientation: Orientation = Orientation(),
    crf: int = 20,
    preset: str = "medium",
    progress: Callable[[int, int], bool] | None = None,
) -> None:
    """Convert an equirectangular video to an azimuthal-fisheye video.

    Output is `frame_w x frame_h` with a centered disk of diameter
    min(frame_w, frame_h). Default 1024x768 matches MagicPlanet projector.
    progress(done_frames, total_frames) -> keep_going. Total may be 0 if unknown.
    Raises on failure. dst is overwritten.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg.exe not found. Set MAGICPLANET_FFMPEG or place ffmpeg.exe in the project root.")

    info = _ffprobe(ffmpeg, src)
    disk_size = min(frame_w, frame_h)
    map_x, map_y, mask = build_remap(disk_size, info.width, info.height, orientation)

    dst.parent.mkdir(parents=True, exist_ok=True)
    # Stage 1: produce a video-only file at <dst>.tmp.mp4
    tmp_video = dst.with_suffix(dst.suffix + ".tmpv.mp4")

    decode_cmd = [
        ffmpeg, "-v", "error", "-nostdin",
        "-i", str(src),
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-",
    ]
    encode_cmd = [
        ffmpeg, "-y", "-v", "error", "-nostdin",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{frame_w}x{frame_h}",
        "-r", f"{info.fps:.6f}" if info.fps > 0 else "30",
        "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-preset", preset, "-crf", str(crf),
        "-movflags", "+faststart",
        str(tmp_video),
    ]

    frame_bytes = info.width * info.height * 3
    decoded = subprocess.Popen(decode_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    encoder = subprocess.Popen(encode_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert decoded.stdout is not None and encoder.stdin is not None

    frames_done = 0
    cancelled = False
    try:
        while True:
            raw = decoded.stdout.read(frame_bytes)
            if not raw or len(raw) < frame_bytes:
                break
            frame = np.frombuffer(raw, dtype=np.uint8).reshape(info.height, info.width, 3)
            disk = remap_frame(frame, map_x, map_y, mask)
            out = letterbox(disk, frame_w, frame_h)
            try:
                encoder.stdin.write(out.tobytes())
            except BrokenPipeError:
                break
            frames_done += 1
            if progress is not None and not progress(frames_done, info.nb_frames):
                cancelled = True
                break
    finally:
        try:
            if encoder.stdin and not encoder.stdin.closed:
                encoder.stdin.close()
        except Exception:
            pass
        if cancelled:
            decoded.kill()
            encoder.kill()
        decoded.wait()
        enc_rc = encoder.wait()

    if cancelled:
        tmp_video.unlink(missing_ok=True)
        raise RuntimeError("Cancelled by user")
    if enc_rc != 0:
        err = encoder.stderr.read().decode("utf-8", "replace") if encoder.stderr else ""
        tmp_video.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg encode failed (rc={enc_rc}): {err}")

    # Stage 2: mux audio from source (if any) into final dst.
    if info.has_audio:
        mux_cmd = [
            ffmpeg, "-y", "-v", "error", "-nostdin",
            "-i", str(tmp_video),
            "-i", str(src),
            "-map", "0:v:0", "-map", "1:a:0?",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(dst),
        ]
        mux = subprocess.run(mux_cmd, capture_output=True, text=True, check=False)
        tmp_video.unlink(missing_ok=True)
        if mux.returncode != 0:
            raise RuntimeError(f"ffmpeg mux failed: {mux.stderr.strip()}")
    else:
        tmp_video.replace(dst)
