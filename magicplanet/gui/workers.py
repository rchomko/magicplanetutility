"""QThread workers for background image/batch/video conversion and live fetching."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QThread, Signal

from ..image_convert import convert_batch, convert_image
from ..live_fetch import fetch_as_equirect
from ..live_sources import LiveSource
from ..playlist import Playlist, export_playlist_video
from ..projection import Orientation
from ..rotate_render import export_rotation_video
from ..video_convert import convert_video


class _Cancellable(QThread):
    progress = Signal(int, int, str)   # done, total, current label
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True


class SingleImageWorker(_Cancellable):
    def __init__(self, src: Path, dst: Path, out_size: int,
                 orientation: Orientation, transparent: bool) -> None:
        super().__init__()
        self.src, self.dst = src, dst
        self.out_size = out_size
        self.orientation = orientation
        self.transparent = transparent

    def run(self) -> None:
        try:
            self.progress.emit(0, 1, self.src.name)
            convert_image(self.src, self.dst, self.out_size, self.orientation, self.transparent)
            self.progress.emit(1, 1, self.src.name)
            self.finished_ok.emit(str(self.dst))
        except Exception as e:
            self.failed.emit(str(e))


class BatchImageWorker(_Cancellable):
    def __init__(self, src_dir: Path, dst_dir: Path, out_size: int,
                 orientation: Orientation, transparent: bool) -> None:
        super().__init__()
        self.src_dir, self.dst_dir = src_dir, dst_dir
        self.out_size = out_size
        self.orientation = orientation
        self.transparent = transparent

    def run(self) -> None:
        try:
            def cb(done: int, total: int, current: Path) -> bool:
                self.progress.emit(done, total, current.name)
                return not self._cancel
            n = convert_batch(self.src_dir, self.dst_dir, self.out_size,
                              self.orientation, self.transparent, progress=cb)
            self.finished_ok.emit(f"Converted {n} images to {self.dst_dir}")
        except Exception as e:
            self.failed.emit(str(e))


class RotationWorker(_Cancellable):
    def __init__(self, src: Path, dst: Path, frame_w: int, frame_h: int,
                 orientation: Orientation,
                 speed_dps: float, duration_s: float, fps: float,
                 crf: int, preset: str) -> None:
        super().__init__()
        self.src, self.dst = src, dst
        self.frame_w, self.frame_h = frame_w, frame_h
        self.orientation = orientation
        self.speed_dps, self.duration_s, self.fps = speed_dps, duration_s, fps
        self.crf, self.preset = crf, preset

    def run(self) -> None:
        try:
            def cb(done: int, total: int) -> bool:
                self.progress.emit(done, total, self.src.name)
                return not self._cancel
            export_rotation_video(
                self.src, self.dst,
                self.speed_dps, self.duration_s, self.fps,
                self.frame_w, self.frame_h,
                self.orientation, self.crf, self.preset, progress=cb,
            )
            self.finished_ok.emit(str(self.dst))
        except Exception as e:
            self.failed.emit(str(e))


class PlaylistExportWorker(_Cancellable):
    def __init__(self, playlist: Playlist, dst: Path,
                 frame_w: int, frame_h: int,
                 fps: float, crf: int, preset: str) -> None:
        super().__init__()
        self.playlist = playlist
        self.dst = dst
        self.frame_w, self.frame_h = frame_w, frame_h
        self.fps = fps
        self.crf, self.preset = crf, preset

    def run(self) -> None:
        try:
            def cb(done: int, total: int, label: str) -> bool:
                self.progress.emit(done, total, label)
                return not self._cancel
            export_playlist_video(
                self.playlist, self.dst,
                self.frame_w, self.frame_h,
                self.fps, self.crf, self.preset, progress=cb,
            )
            self.finished_ok.emit(str(self.dst))
        except Exception as e:
            self.failed.emit(str(e))


class LiveFetchWorker(QThread):
    """Fetch one frame from a live source in the background."""
    fetched = Signal(object)   # BGR equirectangular np.ndarray
    failed  = Signal(str)

    def __init__(self, source: LiveSource) -> None:
        super().__init__()
        self.source = source

    def run(self) -> None:
        try:
            img: np.ndarray = fetch_as_equirect(self.source)
            self.fetched.emit(img)
        except Exception as e:
            self.failed.emit(str(e))


class VideoWorker(_Cancellable):
    def __init__(self, src: Path, dst: Path, frame_w: int, frame_h: int,
                 orientation: Orientation, crf: int, preset: str) -> None:
        super().__init__()
        self.src, self.dst = src, dst
        self.frame_w, self.frame_h = frame_w, frame_h
        self.orientation = orientation
        self.crf, self.preset = crf, preset

    def run(self) -> None:
        try:
            def cb(done: int, total: int) -> bool:
                self.progress.emit(done, total, self.src.name)
                return not self._cancel
            convert_video(self.src, self.dst, self.frame_w, self.frame_h,
                          self.orientation,
                          crf=self.crf, preset=self.preset, progress=cb)
            self.finished_ok.emit(str(self.dst))
        except Exception as e:
            self.failed.emit(str(e))
