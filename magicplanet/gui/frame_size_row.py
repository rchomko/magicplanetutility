"""Reusable Width/Height row defaulting to 1024x768 (MagicPlanet native)."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QSpinBox, QWidget

from ..projection import MAGICPLANET_FRAME_H, MAGICPLANET_FRAME_W


PRESETS = [
    ("MagicPlanet 1024×768", 1024, 768),
    ("Square 1024",          1024, 1024),
    ("HD 1280×720",          1280, 720),
    ("FHD 1920×1080",        1920, 1080),
    ("Custom…",              0, 0),
]


class FrameSizeRow(QWidget):
    """Width + Height spinboxes side-by-side with a preset selector."""

    def __init__(self) -> None:
        super().__init__()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(64, 7680); self.width_spin.setSingleStep(16)
        self.width_spin.setValue(MAGICPLANET_FRAME_W); self.width_spin.setSuffix(" w")

        self.height_spin = QSpinBox()
        self.height_spin.setRange(64, 4320); self.height_spin.setSingleStep(16)
        self.height_spin.setValue(MAGICPLANET_FRAME_H); self.height_spin.setSuffix(" h")

        self.preset = QComboBox()
        for label, _w, _h in PRESETS:
            self.preset.addItem(label)
        self.preset.currentIndexChanged.connect(self._on_preset)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.preset)
        layout.addSpacing(8)
        layout.addWidget(self.width_spin)
        layout.addWidget(QLabel("×"))
        layout.addWidget(self.height_spin)
        layout.addStretch(1)

    def _on_preset(self, i: int) -> None:
        _label, w, h = PRESETS[i]
        if w and h:
            self.width_spin.blockSignals(True); self.height_spin.blockSignals(True)
            self.width_spin.setValue(w)
            self.height_spin.setValue(h)
            self.width_spin.blockSignals(False); self.height_spin.blockSignals(False)

    def frame_size(self) -> tuple[int, int]:
        return self.width_spin.value(), self.height_spin.value()
