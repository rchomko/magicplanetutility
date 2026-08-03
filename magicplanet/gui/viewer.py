"""Fullscreen-capable live viewer for playlist playback.

Stills are rotated in 2D via QTransform at ~60 fps. Videos play through
QMediaPlayer + QVideoWidget. The two display widgets stack and toggle
visibility per playlist item.
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QPainter, QPixmap, QKeySequence, QShortcut
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QLabel, QStackedWidget, QVBoxLayout, QWidget,
)

from ..playlist import Playlist, PlaylistItem


class _StillView(QLabel):
    """Shows a single disk image, rotating it about center."""

    def __init__(self) -> None:
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("background: black;")
        self._pixmap: QPixmap | None = None
        self._angle = 0.0

    def set_pixmap(self, pm: QPixmap) -> None:
        self._pixmap = pm
        self._angle = 0.0
        self._repaint()

    def set_angle(self, deg: float) -> None:
        self._angle = deg
        self._repaint()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._repaint()

    def _repaint(self) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            self.clear()
            return
        side = min(self.width(), self.height())
        if side <= 0:
            return
        # Paint into a fixed side×side canvas so the rotated disk doesn't
        # grow its bounding box by √2 at 45° (which made the planet appear
        # to dilate). The disk's content sits inside an inscribed circle,
        # so rotating about center within the same square is loss-free.
        scaled = self._pixmap.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        canvas = QPixmap(side, side)
        canvas.fill(Qt.black)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.translate(side / 2.0, side / 2.0)
        if self._angle:
            painter.rotate(self._angle)
        painter.translate(-scaled.width() / 2.0, -scaled.height() / 2.0)
        painter.drawPixmap(0, 0, scaled)
        painter.end()
        self.setPixmap(canvas)


class PlaylistViewer(QWidget):
    """Owns the playback loop. Press Esc to exit, Space to pause, ←/→ to skip."""

    closed = Signal()

    TICK_MS = 33  # ~30 fps repaint of still rotation

    def __init__(self, playlist: Playlist, auto_advance: bool = True) -> None:
        super().__init__()
        self.setWindowTitle("MagicPlanet Viewer")
        self.setStyleSheet("background: black;")

        self.playlist = playlist
        self.auto_advance = auto_advance
        self.index = 0
        self.paused = False

        self.still_view = _StillView()
        self.video_widget = QVideoWidget()
        self.video_widget.setStyleSheet("background: black;")

        self.stack = QStackedWidget()
        self.stack.addWidget(self.still_view)
        self.stack.addWidget(self.video_widget)

        self.status = QLabel("")
        self.status.setStyleSheet("color: #888; background: black; padding: 4px;")
        self.status.setAlignment(Qt.AlignCenter)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.status)

        self.media = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.media.setAudioOutput(self.audio)
        self.media.setVideoOutput(self.video_widget)
        self.media.mediaStatusChanged.connect(self._on_media_status)

        self.tick = QTimer(self)
        self.tick.setInterval(self.TICK_MS)
        self.tick.timeout.connect(self._on_tick)

        # Per-still state.
        self._item_start_t = 0.0
        self._current_pixmap: QPixmap | None = None
        self._current_speed_dps = 0.0
        self._current_duration_s = 5.0

        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.close)
        QShortcut(QKeySequence(Qt.Key_Space),  self, activated=self.toggle_pause)
        QShortcut(QKeySequence(Qt.Key_Right),  self, activated=self.next_item)
        QShortcut(QKeySequence(Qt.Key_Left),   self, activated=self.prev_item)
        QShortcut(QKeySequence("F"),           self, activated=self.toggle_fullscreen)

    # ---- playback control ----

    def start(self) -> None:
        if not self.playlist.items:
            self.status.setText("Empty playlist")
            return
        self._load_index(0)

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        if self.paused:
            self.tick.stop(); self.media.pause()
        else:
            self._item_start_t = time.monotonic() - self._paused_offset
            self.tick.start(); self.media.play()

    def next_item(self) -> None:
        if self.index + 1 < len(self.playlist.items):
            self._load_index(self.index + 1)
        elif self.auto_advance:
            self._load_index(0)
        else:
            self.close()

    def prev_item(self) -> None:
        self._load_index(max(0, self.index - 1))

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ---- internals ----

    def _load_index(self, i: int) -> None:
        self.index = i
        item = self.playlist.items[i]
        self.status.setText(
            f"{i+1}/{len(self.playlist.items)}  {item.display_name()}   "
            f"[Space=pause  ←/→=skip  F=fullscreen  Esc=exit]"
        )
        self.tick.stop()
        self._release_media()
        self._paused_offset = 0.0

        if item.kind == "still":
            pm = QPixmap(item.path)
            if pm.isNull():
                self.status.setText(f"Could not load {item.path}")
                QTimer.singleShot(1000, self.next_item)
                return
            self._current_pixmap = pm
            self._current_speed_dps = item.speed_dps
            self._current_duration_s = max(0.1, item.duration_s)
            self.still_view.set_pixmap(pm)
            self.stack.setCurrentWidget(self.still_view)
            self._item_start_t = time.monotonic()
            if not self.paused:
                self.tick.start()
        else:
            self._current_pixmap = None
            self.stack.setCurrentWidget(self.video_widget)
            self.media.setSource(QUrl.fromLocalFile(item.path))
            if not self.paused:
                self.media.play()

    def _on_tick(self) -> None:
        if self._current_pixmap is None:
            return
        t = time.monotonic() - self._item_start_t
        self._paused_offset = t
        if self._current_speed_dps != 0.0:
            self.still_view.set_angle(self._current_speed_dps * t)
        if self.auto_advance and t >= self._current_duration_s:
            self.next_item()

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.EndOfMedia and self.auto_advance:
            self.next_item()

    def stop_and_release(self) -> None:
        """Public: stop playback and release any file handles held by QMediaPlayer."""
        self.tick.stop()
        self._release_media()
        self._current_pixmap = None
        self.still_view.clear()

    def _release_media(self) -> None:
        """Stop playback and detach the media source so Windows releases the file lock.
        QMediaPlayer.stop() alone keeps the file open on Windows MediaFoundation."""
        self.media.stop()
        self.media.setSource(QUrl())

    def closeEvent(self, e) -> None:
        self.stop_and_release()
        self.closed.emit()
        super().closeEvent(e)
