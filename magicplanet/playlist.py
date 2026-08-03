"""Playlist data model + MP4 export.

A playlist is an ordered list of items. Each item is either:
  - kind="still": a disk PNG/JPG, displayed for `duration_s` seconds while
    spinning at `speed_dps` degrees/second (0 = no rotation)
  - kind="video": an MP4/MOV played for its full duration

Stored as JSON. The MP4 export pipes still segments through ffmpeg and uses
the concat demuxer to splice them with video segments.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Callable, Literal

import cv2

from .ffmpeg_path import find_ffmpeg
from .image_convert import _imread_unicode, fit_to_square
from .projection import MAGICPLANET_FRAME_H, MAGICPLANET_FRAME_W, letterbox
from .rotate_render import _rotate_2d


ItemKind = Literal["still", "video"]


@dataclass
class PlaylistItem:
    path: str
    kind: ItemKind
    duration_s: float = 5.0   # stills only; videos use their native duration
    speed_dps: float = 0.0    # stills only; degrees/sec, sign = direction

    def display_name(self) -> str:
        return Path(self.path).name


@dataclass
class Playlist:
    items: list[PlaylistItem] = field(default_factory=list)

    # ---- persistence ----

    def to_json(self) -> str:
        return json.dumps({"items": [asdict(i) for i in self.items]}, indent=2)

    @classmethod
    def from_json(cls, text: str) -> "Playlist":
        data = json.loads(text)
        return cls(items=[PlaylistItem(**i) for i in data.get("items", [])])

    def save(self, path: Path) -> None:
        path.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Playlist":
        return cls.from_json(path.read_text(encoding="utf-8"))


def _probe_video_dims(ffmpeg: str, path: Path) -> tuple[int, int, float]:
    """Return (w, h, fps) for a video file."""
    ffprobe = str(Path(ffmpeg).with_name("ffprobe.exe"))
    if not Path(ffprobe).is_file():
        ffprobe = "ffprobe"
    cmd = [ffprobe, "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height,avg_frame_rate",
           "-of", "default=nw=1:nk=1", str(path)]
    out = subprocess.check_output(cmd, text=True).strip().splitlines()
    w, h = int(out[0]), int(out[1])
    num, den = out[2].split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    return w, h, fps


def export_playlist_video(
    playlist: Playlist,
    dst: Path,
    frame_w: int = MAGICPLANET_FRAME_W,
    frame_h: int = MAGICPLANET_FRAME_H,
    fps: float = 30.0,
    crf: int = 20,
    preset: str = "medium",
    progress: Callable[[int, int, str], bool] | None = None,
) -> None:
    """Render the playlist as a single MP4.

    All segments are normalized to frame_w x frame_h at `fps` with the disk
    centered. Video items are re-encoded with the same scale + sar to allow
    clean concat. Default 1024x768 matches the MagicPlanet projector.
    progress(done_items, total_items, label) -> keep_going.
    """
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg.exe not found.")
    if not playlist.items:
        raise RuntimeError("Playlist is empty.")

    dst.parent.mkdir(parents=True, exist_ok=True)
    total = len(playlist.items)

    with tempfile.TemporaryDirectory(prefix="mp_playlist_") as tdir:
        tmp = Path(tdir)
        segment_paths: list[Path] = []
        cancelled = False

        for i, item in enumerate(playlist.items):
            label = item.display_name()
            seg = tmp / f"seg_{i:04d}.mp4"

            if item.kind == "still":
                _render_still_segment(
                    ffmpeg, Path(item.path), seg, frame_w, frame_h, fps,
                    item.duration_s, item.speed_dps, crf, preset,
                )
            else:
                _render_video_segment(
                    ffmpeg, Path(item.path), seg, frame_w, frame_h, fps, crf, preset,
                )
            segment_paths.append(seg)

            if progress is not None and not progress(i + 1, total, label):
                cancelled = True
                break

        if cancelled:
            raise RuntimeError("Cancelled by user")

        # ffmpeg concat demuxer: paths in a list file, -c copy.
        concat_list = tmp / "concat.txt"
        with concat_list.open("w", encoding="utf-8") as f:
            for p in segment_paths:
                escaped = str(p).replace("\\", "/").replace("'", "'\\''")
                f.write(f"file '{escaped}'\n")

        cmd = [
            ffmpeg, "-y", "-v", "error", "-nostdin",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-c", "copy",
            "-movflags", "+faststart",
            str(dst),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg concat failed: {proc.stderr.strip()}")


def _render_still_segment(
    ffmpeg: str, src: Path, dst: Path, frame_w: int, frame_h: int, fps: float,
    duration_s: float, speed_dps: float, crf: int, preset: str,
) -> None:
    """Pipe rotated frames of a still image to ffmpeg for one segment.

    The image is fit into a centered square of size min(frame_w, frame_h)
    and rotated about that center, then letterboxed into frame_w x frame_h.
    """
    img = _imread_unicode(src)
    if img is None:
        raise IOError(f"Could not read {src}")
    disk_size = min(frame_w, frame_h)
    # Center-crop to the inscribed square before resizing so a letterboxed
    # 1024x768 disk frame doesn't get squished into an ellipse.
    img = fit_to_square(img, disk_size)

    total_frames = max(1, int(round(duration_s * fps)))
    cmd = [
        ffmpeg, "-y", "-v", "error", "-nostdin",
        "-f", "rawvideo", "-pix_fmt", "bgr24",
        "-s", f"{frame_w}x{frame_h}", "-r", f"{fps:.6f}",
        "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-preset", preset, "-crf", str(crf),
        str(dst),
    ]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert enc.stdin is not None
    try:
        for k in range(total_frames):
            angle = speed_dps * (k / fps)
            spun = _rotate_2d(img, angle) if speed_dps != 0.0 else img
            frame = letterbox(spun, frame_w, frame_h)
            enc.stdin.write(frame.tobytes())
    finally:
        try:
            if not enc.stdin.closed:
                enc.stdin.close()
        except Exception:
            pass
        rc = enc.wait()
    if rc != 0:
        err = enc.stderr.read().decode("utf-8", "replace") if enc.stderr else ""
        raise RuntimeError(f"still segment encode failed: {err}")


def _render_video_segment(
    ffmpeg: str, src: Path, dst: Path, frame_w: int, frame_h: int, fps: float,
    crf: int, preset: str,
) -> None:
    """Re-encode a video to the playlist's canonical frame size + fps."""
    vf = (
        f"scale={frame_w}:{frame_h}:force_original_aspect_ratio=decrease,"
        f"pad={frame_w}:{frame_h}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"setsar=1,fps={fps:.6f}"
    )
    cmd = [
        ffmpeg, "-y", "-v", "error", "-nostdin",
        "-i", str(src),
        "-vf", vf,
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-preset", preset, "-crf", str(crf),
        "-an",                         # drop audio for clean concat
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"video segment encode failed: {proc.stderr.strip()}")
