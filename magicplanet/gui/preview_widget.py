"""Live preview pane with yaw/pitch/roll sliders.

The source image is downsampled once on load so slider drags re-project a
small image in <10 ms even for 8K inputs. The full-resolution conversion
happens only in the export tabs.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QFileDialog, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QSlider, QVBoxLayout, QWidget,
)

from ..image_convert import _imread_unicode, fit_to_square
from ..projection import Orientation, build_remap, remap_frame


PREVIEW_SRC_WIDTH = 1024     # downsample source to this width for preview
PREVIEW_OUT_SIZE = 600       # disk preview render size in px
PREVIEW_MIN_SIDE = 320       # smallest the preview pane can shrink to


def _bgr_to_qpixmap(bgr: np.ndarray) -> QPixmap:
    h, w = bgr.shape[:2]
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    img = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(img)


class PreviewWidget(QWidget):
    """Emits `orientation_changed(Orientation)` when sliders move.

    Holds the currently-loaded source image (downsampled) and re-renders on
    every slider change.
    """

    orientation_changed = Signal(object)  # Orientation
    source_loaded = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._src_full_path: Path | None = None
        self._src_small: np.ndarray | None = None  # BGR
        self._is_equirect: bool = True             # else: source is a disk image
        self._cached_pixmap: QPixmap | None = None # native-size render, scaled per repaint

        self.preview_label = QLabel("Load an equirectangular image to preview")
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setMinimumSize(PREVIEW_MIN_SIDE, PREVIEW_MIN_SIDE)
        self.preview_label.setStyleSheet("background: #111; color: #aaa;")

        self.load_btn = QPushButton("Load equirectangular image...")
        self.load_btn.clicked.connect(self._on_load_clicked)

        self.yaw_slider, self.yaw_value     = self._make_slider(-180, 180, 0)
        self.pitch_slider, self.pitch_value = self._make_slider(-90, 90, 0)
        self.roll_slider, self.roll_value   = self._make_slider(-180, 180, 0)
        self.reset_btn = QPushButton("Reset orientation")
        self.reset_btn.clicked.connect(self._reset)

        controls = QGroupBox("Orientation")
        cl = QVBoxLayout(controls)
        cl.addLayout(self._labelled("Yaw",   self.yaw_slider,   self.yaw_value))
        cl.addLayout(self._labelled("Pitch", self.pitch_slider, self.pitch_value))
        cl.addLayout(self._labelled("Roll",  self.roll_slider,  self.roll_value))
        cl.addWidget(self.reset_btn)

        right = QVBoxLayout()
        right.addWidget(self.load_btn)
        right.addWidget(controls)
        right.addStretch(1)

        layout = QHBoxLayout(self)
        layout.addWidget(self.preview_label, 1)
        right_w = QWidget(); right_w.setLayout(right)
        right_w.setMaximumWidth(280)
        layout.addWidget(right_w)

    def _make_slider(self, lo: int, hi: int, init: int) -> tuple[QSlider, QLabel]:
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setValue(init)
        s.valueChanged.connect(self._on_changed)
        v = QLabel(f"{init}°")
        v.setFixedWidth(40)
        return s, v

    def _labelled(self, name: str, slider: QSlider, value: QLabel):
        row = QHBoxLayout()
        lab = QLabel(name); lab.setFixedWidth(40)
        row.addWidget(lab)
        row.addWidget(slider, 1)
        row.addWidget(value)
        return row

    def _reset(self) -> None:
        for s in (self.yaw_slider, self.pitch_slider, self.roll_slider):
            s.blockSignals(True); s.setValue(0); s.blockSignals(False)
        self._on_changed()

    def current_orientation(self) -> Orientation:
        return Orientation(
            yaw_deg=float(self.yaw_slider.value()),
            pitch_deg=float(self.pitch_slider.value()),
            roll_deg=float(self.roll_slider.value()),
        )

    def current_source(self) -> Path | None:
        return self._src_full_path

    def _on_load_clicked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open equirectangular image", "",
            "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp)",
        )
        if not path:
            return
        self.load_image(Path(path))

    def load_image(self, path: Path) -> None:
        img = _imread_unicode(path)
        if img is None:
            self.preview_label.setText(f"Could not read:\n{path}")
            return
        self._set_source_array(img, full_path=path)
        self.source_loaded.emit(path)

    def load_image_from_array(self, img: np.ndarray, full_path: Path | None = None) -> None:
        """Feed a BGR numpy array directly (for video thumbnails etc.)."""
        self._set_source_array(img, full_path=full_path)

    def clear_preview(self, message: str = "") -> None:
        """Drop any loaded source and show an optional placeholder message."""
        self._src_small = None
        self._src_full_path = None
        self._cached_pixmap = None
        self.preview_label.clear()
        if message:
            self.preview_label.setText(message)

    def _set_source_array(self, img: np.ndarray, full_path: Path | None) -> None:
        h, w = img.shape[:2]
        # ~2:1 aspect -> equirectangular source (will be projected via the
        # current orientation). Anything else -> already-projected disk image
        # (possibly letterboxed), shown as-is.
        self._is_equirect = (w / max(h, 1)) > 1.5
        if self._is_equirect:
            if w > PREVIEW_SRC_WIDTH:
                new_h = max(1, int(round(h * PREVIEW_SRC_WIDTH / w)))
                img = cv2.resize(img, (PREVIEW_SRC_WIDTH, new_h), interpolation=cv2.INTER_AREA)
            self._src_small = img
        else:
            # Center-crop letterboxed disks back to their inscribed square so
            # the preview shows the planet, not the black side bars.
            self._src_small = fit_to_square(img, PREVIEW_OUT_SIZE)
        self._src_full_path = full_path
        self._sync_sliders_enabled()
        self._on_changed()

    def _sync_sliders_enabled(self) -> None:
        # Orientation sliders only make sense for an equirect source; a disk is
        # already projected so we can't re-aim the pole.
        for s in (self.yaw_slider, self.pitch_slider, self.roll_slider):
            s.setEnabled(self._is_equirect)

    def _on_changed(self) -> None:
        self.yaw_value.setText(f"{self.yaw_slider.value()}°")
        self.pitch_value.setText(f"{self.pitch_slider.value()}°")
        self.roll_value.setText(f"{self.roll_slider.value()}°")
        self.orientation_changed.emit(self.current_orientation())
        self._render()

    def _render(self) -> None:
        if self._src_small is None:
            return
        if self._is_equirect:
            h, w = self._src_small.shape[:2]
            mx, my, mask = build_remap(PREVIEW_OUT_SIZE, w, h, self.current_orientation())
            out = remap_frame(self._src_small, mx, my, mask)
        else:
            out = self._src_small
        self._cached_pixmap = _bgr_to_qpixmap(out)
        self._refresh_pixmap()

    def _refresh_pixmap(self) -> None:
        """Scale the cached render to fit the label without distortion."""
        if self._cached_pixmap is None:
            return
        size = self.preview_label.size()
        if size.width() <= 0 or size.height() <= 0:
            return
        scaled = self._cached_pixmap.scaled(
            size, Qt.KeepAspectRatio, Qt.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)

    def resizeEvent(self, e) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(e)
        self._refresh_pixmap()
