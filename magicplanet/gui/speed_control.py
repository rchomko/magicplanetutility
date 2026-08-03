"""Reusable rotation-speed widget: slider + spinbox + CW/CCW toggle.

`value()` returns signed degrees-per-second (positive = counter-clockwise,
i.e. Earth-like rotation viewed from above the north pole; negative = CW).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDoubleSpinBox, QHBoxLayout, QPushButton, QSlider, QWidget,
)


DEFAULT_MAX_DPS = 360.0   # one revolution per second — plenty for show use


class SpeedControl(QWidget):
    """A slider + spinbox for magnitude, plus a CW/CCW toggle button.

    The two value fields are bidirectionally linked. The toggle shows the
    *current* direction (↺ CCW or ↻ CW) and clicking flips it.
    """

    valueChanged = Signal(float)   # signed deg/s

    def __init__(self, max_dps: float = DEFAULT_MAX_DPS, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._max = float(max_dps)
        self._sync = False           # guard against feedback loops

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, int(round(self._max)))
        self.slider.setSingleStep(1)
        self.slider.setPageStep(10)
        self.slider.valueChanged.connect(self._on_slider)

        self.spin = QDoubleSpinBox()
        self.spin.setRange(0.0, self._max)
        self.spin.setDecimals(1)
        self.spin.setSingleStep(1.0)
        self.spin.setSuffix(" °/s")
        self.spin.setFixedWidth(96)
        self.spin.valueChanged.connect(self._on_spin)

        self.dir_btn = QPushButton("↺ CCW")
        self.dir_btn.setCheckable(True)
        self.dir_btn.setFixedWidth(72)
        self.dir_btn.setToolTip(
            "Direction. CCW = west-to-east (Earth-like, viewed from above the north pole)."
        )
        self.dir_btn.toggled.connect(self._on_dir)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.spin)
        layout.addWidget(self.dir_btn)

    # ---- value API ----

    def value(self) -> float:
        """Signed deg/s. Negative means clockwise."""
        v = self.spin.value()
        return -v if self.dir_btn.isChecked() else v

    def setValue(self, dps: float) -> None:  # noqa: N802 (Qt-style)
        self._sync = True
        try:
            self.dir_btn.setChecked(dps < 0)
            self._update_dir_label()
            mag = min(abs(dps), self._max)
            self.spin.setValue(mag)
            self.slider.setValue(int(round(mag)))
        finally:
            self._sync = False
        self.valueChanged.emit(self.value())

    # ---- internal ----

    def _on_slider(self, v: int) -> None:
        if self._sync:
            return
        self._sync = True
        try:
            self.spin.setValue(float(v))
        finally:
            self._sync = False
        self.valueChanged.emit(self.value())

    def _on_spin(self, v: float) -> None:
        if self._sync:
            return
        self._sync = True
        try:
            self.slider.setValue(int(round(v)))
        finally:
            self._sync = False
        self.valueChanged.emit(self.value())

    def _on_dir(self, _checked: bool) -> None:
        self._update_dir_label()
        if not self._sync:
            self.valueChanged.emit(self.value())

    def _update_dir_label(self) -> None:
        self.dir_btn.setText("↻ CW" if self.dir_btn.isChecked() else "↺ CCW")
