"""Batch folder conversion tab."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from .preview_widget import PreviewWidget
from .workers import BatchImageWorker


class BatchTab(QWidget):
    def __init__(self, preview: PreviewWidget) -> None:
        super().__init__()
        self.preview = preview
        self.worker: BatchImageWorker | None = None

        self.src_edit = QLineEdit(); self.src_edit.setReadOnly(True)
        self.src_btn = QPushButton("Choose…"); self.src_btn.clicked.connect(self._choose_src)
        self.dst_edit = QLineEdit(); self.dst_edit.setReadOnly(True)
        self.dst_btn = QPushButton("Choose…"); self.dst_btn.clicked.connect(self._choose_dst)

        self.size_spin = QSpinBox(); self.size_spin.setRange(128, 8192)
        self.size_spin.setSingleStep(64); self.size_spin.setValue(1024)
        self.size_spin.setSuffix(" px (square)")
        self.transparent_cb = QCheckBox("Transparent background outside disk (PNG only)")

        self.go_btn = QPushButton("Convert folder")
        self.go_btn.clicked.connect(self._go)
        self.cancel_btn = QPushButton("Cancel"); self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel)

        self.progress = QProgressBar()
        self.status = QLabel("")

        form = QFormLayout()
        form.addRow("Input folder:",  self._row(self.src_edit, self.src_btn))
        form.addRow("Output folder:", self._row(self.dst_edit, self.dst_btn))
        form.addRow("Output size:",   self.size_spin)
        form.addRow("",               self.transparent_cb)

        btns = QHBoxLayout()
        btns.addWidget(self.go_btn); btns.addWidget(self.cancel_btn); btns.addStretch(1)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addLayout(btns)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addStretch(1)

    def _row(self, edit, btn):
        h = QHBoxLayout(); h.addWidget(edit, 1); h.addWidget(btn); return h

    def _choose_src(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose folder of equirectangular images")
        if path:
            self.src_edit.setText(path)
            if not self.dst_edit.text():
                self.dst_edit.setText(str(Path(path).parent / (Path(path).name + "_planet")))

    def _choose_dst(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Choose output folder")
        if path:
            self.dst_edit.setText(path)

    def _go(self) -> None:
        src = self.src_edit.text().strip()
        dst = self.dst_edit.text().strip()
        if not src or not dst:
            QMessageBox.warning(self, "Missing paths", "Choose both an input and an output folder.")
            return
        if Path(src) == Path(dst):
            QMessageBox.warning(self, "Same folder", "Output folder must differ from input folder.")
            return

        self.worker = BatchImageWorker(
            Path(src), Path(dst), self.size_spin.value(),
            self.preview.current_orientation(),
            self.transparent_cb.isChecked(),
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_ok)
        self.worker.failed.connect(self._on_fail)
        self.go_btn.setEnabled(False); self.cancel_btn.setEnabled(True)
        self.status.setText("Starting…")
        self.worker.start()

    def _cancel(self) -> None:
        if self.worker:
            self.worker.cancel()

    def _on_progress(self, done: int, total: int, label: str) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)
        self.status.setText(f"{done}/{total}  {label}")

    def _on_ok(self, msg: str) -> None:
        self.status.setText(msg)
        self.go_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None

    def _on_fail(self, err: str) -> None:
        self.status.setText(f"Failed: {err}")
        self.go_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None
        QMessageBox.critical(self, "Batch failed", err)
