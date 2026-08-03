"""Rotate tab: turn a static planet image into a spinning MP4."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QSpinBox, QVBoxLayout,
    QWidget,
)

from .frame_size_row import FrameSizeRow
from .preview_widget import PreviewWidget
from .speed_control import SpeedControl
from .workers import RotationWorker


PRESETS = ["ultrafast", "superfast", "veryfast", "faster", "fast",
           "medium", "slow", "slower", "veryslow"]


class RotateTab(QWidget):
    def __init__(self, preview: PreviewWidget) -> None:
        super().__init__()
        self.preview = preview
        self.worker: RotationWorker | None = None

        self.src_edit = QLineEdit(); self.src_edit.setReadOnly(True)
        self.src_btn = QPushButton("Choose…"); self.src_btn.clicked.connect(self._choose_src)
        self.dst_edit = QLineEdit(); self.dst_edit.setReadOnly(True)
        self.dst_btn = QPushButton("Save as…"); self.dst_btn.clicked.connect(self._choose_dst)

        self.size_row = FrameSizeRow()

        self.speed = SpeedControl()
        self.speed.setValue(20.0)   # 20 deg/s ≈ 18s per revolution

        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.5, 3600.0); self.duration_spin.setDecimals(1)
        self.duration_spin.setSuffix(" sec"); self.duration_spin.setValue(20.0)

        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(10, 120); self.fps_spin.setValue(30)
        self.fps_spin.setSuffix(" fps")

        self.crf_spin = QSpinBox(); self.crf_spin.setRange(0, 51); self.crf_spin.setValue(20)
        self.preset_combo = QComboBox(); self.preset_combo.addItems(PRESETS); self.preset_combo.setCurrentText("medium")

        self.go_btn = QPushButton("Render rotation video"); self.go_btn.clicked.connect(self._go)
        self.cancel_btn = QPushButton("Cancel"); self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)

        self.progress = QProgressBar()
        self.status = QLabel("")

        form = QFormLayout()
        form.addRow("Input:",    self._row(self.src_edit, self.src_btn))
        form.addRow("Output:",   self._row(self.dst_edit, self.dst_btn))
        form.addRow("Frame:",    self.size_row)
        form.addRow("Speed:",    self.speed)
        form.addRow("Duration:", self.duration_spin)
        form.addRow("FPS:",      self.fps_spin)
        form.addRow("CRF:",      self.crf_spin)
        form.addRow("Preset:",   self.preset_combo)

        btns = QHBoxLayout()
        btns.addWidget(self.go_btn); btns.addWidget(self.cancel_btn); btns.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addLayout(form); layout.addLayout(btns)
        layout.addWidget(self.progress); layout.addWidget(self.status)
        layout.addStretch(1)

        self.preview.source_loaded.connect(self._on_preview_loaded)

    def _row(self, edit, btn):
        h = QHBoxLayout(); h.addWidget(edit, 1); h.addWidget(btn); return h

    def _on_preview_loaded(self, path: Path) -> None:
        self.src_edit.setText(str(path))
        if not self.dst_edit.text():
            self.dst_edit.setText(str(path.with_name(path.stem + "_rotating.mp4")))

    def _choose_src(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open planet image", "",
            "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp)",
        )
        if path:
            self.src_edit.setText(path)
            self.preview.load_image(Path(path))
            if not self.dst_edit.text():
                p = Path(path)
                self.dst_edit.setText(str(p.with_name(p.stem + "_rotating.mp4")))

    def _choose_dst(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save rotation video as", self.dst_edit.text() or "", "MP4 (*.mp4)",
        )
        if path:
            self.dst_edit.setText(path)

    def _go(self) -> None:
        src = self.src_edit.text().strip()
        dst = self.dst_edit.text().strip()
        if not src or not dst:
            QMessageBox.warning(self, "Missing paths", "Choose both input and output.")
            return

        fw, fh = self.size_row.frame_size()
        self.worker = RotationWorker(
            Path(src), Path(dst), fw, fh,
            self.preview.current_orientation(),
            self.speed.value(),
            self.duration_spin.value(),
            float(self.fps_spin.value()),
            self.crf_spin.value(), self.preset_combo.currentText(),
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_ok)
        self.worker.failed.connect(self._on_fail)
        self.go_btn.setEnabled(False); self.cancel_btn.setEnabled(True)
        self.status.setText("Rendering…")
        self.worker.start()

    def _cancel(self) -> None:
        if self.worker:
            self.worker.cancel()

    def _on_progress(self, done: int, total: int, label: str) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)
        self.status.setText(f"{label}  frame {done}/{total} ({100*done/max(total,1):.1f}%)")

    def _on_ok(self, dst: str) -> None:
        self.status.setText(f"Saved {dst}")
        self.go_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None

    def _on_fail(self, err: str) -> None:
        self.status.setText(f"Failed: {err}")
        self.go_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None
        QMessageBox.critical(self, "Rotation render failed", err)
