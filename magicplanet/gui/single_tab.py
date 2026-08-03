"""Single-image conversion tab."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from .preview_widget import PreviewWidget
from .workers import SingleImageWorker


class SingleTab(QWidget):
    def __init__(self, preview: PreviewWidget) -> None:
        super().__init__()
        self.preview = preview
        self.worker: SingleImageWorker | None = None

        self.src_edit = QLineEdit(); self.src_edit.setReadOnly(True)
        self.src_btn = QPushButton("Choose…"); self.src_btn.clicked.connect(self._choose_src)

        self.dst_edit = QLineEdit(); self.dst_edit.setReadOnly(True)
        self.dst_btn = QPushButton("Save as…"); self.dst_btn.clicked.connect(self._choose_dst)

        self.size_spin = QSpinBox(); self.size_spin.setRange(128, 8192)
        self.size_spin.setSingleStep(64); self.size_spin.setValue(1024)
        self.size_spin.setSuffix(" px (square)")

        self.transparent_cb = QCheckBox("Transparent background outside disk (PNG only)")

        self.go_btn = QPushButton("Convert")
        self.go_btn.clicked.connect(self._go)
        self.cancel_btn = QPushButton("Cancel"); self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)

        self.progress = QProgressBar()
        self.status = QLabel("")

        form = QFormLayout()
        form.addRow("Input image:", self._row(self.src_edit, self.src_btn))
        form.addRow("Output file:", self._row(self.dst_edit, self.dst_btn))
        form.addRow("Output size:", self.size_spin)
        form.addRow("", self.transparent_cb)

        btns = QHBoxLayout()
        btns.addWidget(self.go_btn); btns.addWidget(self.cancel_btn); btns.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(btns)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addStretch(1)

        # Sync src field when preview loads.
        self.preview.source_loaded.connect(self._on_preview_loaded)

    def _row(self, edit: QLineEdit, btn: QPushButton) -> QHBoxLayout:
        h = QHBoxLayout(); h.addWidget(edit, 1); h.addWidget(btn); return h

    def _on_preview_loaded(self, path: Path) -> None:
        self.src_edit.setText(str(path))
        if not self.dst_edit.text():
            self.dst_edit.setText(str(path.with_name(path.stem + "_planet.png")))

    def _choose_src(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open equirectangular image", "",
            "Images (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp)",
        )
        if not path:
            return
        self.src_edit.setText(path)
        self.preview.load_image(Path(path))
        if not self.dst_edit.text():
            p = Path(path)
            self.dst_edit.setText(str(p.with_name(p.stem + "_planet.png")))

    def _choose_dst(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Save converted image as", self.dst_edit.text() or "",
            "PNG (*.png);;JPEG (*.jpg *.jpeg)",
        )
        if path:
            self.dst_edit.setText(path)

    def _go(self) -> None:
        src = self.src_edit.text().strip()
        dst = self.dst_edit.text().strip()
        if not src or not dst:
            QMessageBox.warning(self, "Missing paths", "Choose both an input image and an output file.")
            return

        self.worker = SingleImageWorker(
            Path(src), Path(dst), self.size_spin.value(),
            self.preview.current_orientation(),
            self.transparent_cb.isChecked(),
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_ok)
        self.worker.failed.connect(self._on_fail)
        self.go_btn.setEnabled(False); self.cancel_btn.setEnabled(True)
        self.status.setText("Converting…")
        self.worker.start()

    def _cancel(self) -> None:
        if self.worker:
            self.worker.cancel()

    def _on_progress(self, done: int, total: int, label: str) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)
        self.status.setText(f"{label}")

    def _on_ok(self, dst: str) -> None:
        self.status.setText(f"Saved {dst}")
        self.go_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None

    def _on_fail(self, err: str) -> None:
        self.status.setText(f"Failed: {err}")
        self.go_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None
        QMessageBox.critical(self, "Conversion failed", err)
