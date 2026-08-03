"""Live data feed tab — fetch, auto-refresh, and project global imagery."""

from __future__ import annotations

import datetime
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from ..live_sources import (
    BUILTIN_SOURCES, LiveSource, load_custom_sources, save_custom_sources,
)
from .preview_widget import PreviewWidget
from .workers import LiveFetchWorker


# ── Add / Edit source dialog ─────────────────────────────────────────────────

class _SourceDialog(QDialog):
    """Dialog for adding or editing a custom live source."""

    PROJ_LABELS = ["equirectangular", "geostationary"]

    def __init__(self, parent: QWidget, source: LiveSource | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add live source" if source is None else "Edit live source")
        self.setMinimumWidth(480)

        self.name_edit = QLineEdit(source.name if source else "")
        self.url_edit  = QLineEdit(source.url  if source else "")
        self.url_edit.setPlaceholderText(
            "URL — use {date} for GIBS date substitution (YYYY-MM-DD)"
        )

        self.proj_combo = QComboBox()
        self.proj_combo.addItems(self.PROJ_LABELS)
        if source:
            idx = self.PROJ_LABELS.index(source.input_proj) if source.input_proj in self.PROJ_LABELS else 0
            self.proj_combo.setCurrentIndex(idx)
        self.proj_combo.currentIndexChanged.connect(self._sync_satlon)

        self.satlon_spin = QDoubleSpinBox()
        self.satlon_spin.setRange(-180.0, 180.0)
        self.satlon_spin.setDecimals(1)
        self.satlon_spin.setSuffix("°")
        self.satlon_spin.setToolTip(
            "Satellite longitude. GOES-East = −75, GOES-West = −137, Himawari = 140.7"
        )
        if source:
            self.satlon_spin.setValue(source.sat_lon_deg)

        self.satlon_row = QWidget()
        sl = QFormLayout(self.satlon_row)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addRow("Satellite longitude:", self.satlon_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        form = QFormLayout()
        form.addRow("Name:", self.name_edit)
        form.addRow("URL:", self.url_edit)
        form.addRow("Projection:", self.proj_combo)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.satlon_row)
        layout.addWidget(buttons)

        self._sync_satlon()

    def _sync_satlon(self) -> None:
        self.satlon_row.setVisible(self.proj_combo.currentText() == "geostationary")

    def result_source(self) -> LiveSource:
        return LiveSource(
            name=self.name_edit.text().strip() or "Unnamed",
            url=self.url_edit.text().strip(),
            input_proj=self.proj_combo.currentText(),
            sat_lon_deg=self.satlon_spin.value(),
            builtin=False,
        )


# ── Main tab ─────────────────────────────────────────────────────────────────

class LiveTab(QWidget):
    def __init__(self, preview: PreviewWidget) -> None:
        super().__init__()
        self.preview = preview
        self._custom: list[LiveSource] = load_custom_sources()
        self._worker: LiveFetchWorker | None = None
        self._last_equirect: np.ndarray | None = None  # last fetched raw frame
        self._last_time: datetime.datetime | None = None

        # ── source selector — combo on its own full-width line ──
        self.source_combo = QComboBox()
        # AdjustToMinimumContentsLength lets the combo shrink; it shows "…"
        # when the selected item doesn't fit, instead of forcing the widget wide.
        self.source_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.source_combo.setMinimumContentsLength(0)
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)

        self.add_btn    = QPushButton("Add…");  self.add_btn.clicked.connect(self._add_source)
        self.edit_btn   = QPushButton("Edit…"); self.edit_btn.clicked.connect(self._edit_source)
        self.remove_btn = QPushButton("Remove");self.remove_btn.clicked.connect(self._remove_source)

        manage_row = QHBoxLayout()
        manage_row.addWidget(self.add_btn)
        manage_row.addWidget(self.edit_btn)
        manage_row.addWidget(self.remove_btn)
        manage_row.addStretch(1)

        # ── info labels ──
        self.url_label  = QLabel()
        self.url_label.setWordWrap(True)
        self.url_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.proj_label = QLabel()

        info_form = QFormLayout()
        info_form.addRow("URL:",        self.url_label)
        info_form.addRow("Projection:", self.proj_label)

        # ── refresh controls ──
        self.interval_spin = QSpinBox()
        self.interval_spin.setRange(1, 120)
        self.interval_spin.setValue(10)
        self.interval_spin.setSuffix(" min")
        self.interval_spin.setFixedWidth(80)

        self.auto_cb = QCheckBox("Auto-refresh")
        self.auto_cb.toggled.connect(self._on_auto_toggled)

        self.fetch_btn = QPushButton("Fetch Now")
        self.fetch_btn.clicked.connect(self._fetch)

        refresh_row = QHBoxLayout()
        refresh_row.addWidget(QLabel("Refresh every:"))
        refresh_row.addWidget(self.interval_spin)
        refresh_row.addSpacing(8)
        refresh_row.addWidget(self.auto_cb)
        refresh_row.addStretch(1)

        # ── status ──
        self.status_label = QLabel("Not fetched yet")
        self.status_label.setWordWrap(True)

        # ── save button ──
        self.save_btn = QPushButton("Save fetched image as equirectangular…")
        self.save_btn.clicked.connect(self._save)
        self.save_btn.setEnabled(False)

        # ── assemble — everything stacked vertically, no horizontal overflow ──
        grp = QGroupBox("Live source")
        gl = QVBoxLayout(grp)
        gl.addWidget(self.source_combo)   # combo owns its full row
        gl.addLayout(manage_row)          # manage buttons below it
        gl.addLayout(info_form)
        gl.addLayout(refresh_row)
        gl.addWidget(self.fetch_btn)      # full-width fetch button

        layout = QVBoxLayout(self)
        layout.addWidget(grp)
        layout.addWidget(self.status_label)
        layout.addWidget(self.save_btn)
        layout.addStretch(1)

        # ── timer ──
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._fetch)

        self._rebuild_combo()

    # ── source list management ────────────────────────────────────────────────

    def _all_sources(self) -> list[LiveSource]:
        return BUILTIN_SOURCES + self._custom

    def _rebuild_combo(self, select_name: str | None = None) -> None:
        self.source_combo.blockSignals(True)
        prev = select_name or self.source_combo.currentText()
        self.source_combo.clear()
        for s in self._all_sources():
            self.source_combo.addItem(s.name)
        # Try to restore previous selection
        idx = self.source_combo.findText(prev)
        self.source_combo.setCurrentIndex(max(0, idx))
        self.source_combo.blockSignals(False)
        self._on_source_changed()

    def _current_source(self) -> LiveSource | None:
        idx = self.source_combo.currentIndex()
        sources = self._all_sources()
        return sources[idx] if 0 <= idx < len(sources) else None

    def _on_source_changed(self) -> None:
        s = self._current_source()
        if s is None:
            return
        # Truncate URL for display
        url_display = s.url if len(s.url) <= 80 else s.url[:77] + "…"
        self.url_label.setText(url_display)
        proj = s.input_proj
        if proj == "geostationary":
            proj += f"  (satellite lon {s.sat_lon_deg:+.1f}°)"
        self.proj_label.setText(proj)
        self.edit_btn.setEnabled(not s.builtin)
        self.remove_btn.setEnabled(not s.builtin)

    def _add_source(self) -> None:
        dlg = _SourceDialog(self)
        if dlg.exec() == QDialog.Accepted:
            new = dlg.result_source()
            self._custom.append(new)
            save_custom_sources(self._custom)
            self._rebuild_combo(select_name=new.name)

    def _edit_source(self) -> None:
        s = self._current_source()
        if s is None or s.builtin:
            return
        dlg = _SourceDialog(self, source=s)
        if dlg.exec() == QDialog.Accepted:
            edited = dlg.result_source()
            idx = self._custom.index(s)
            self._custom[idx] = edited
            save_custom_sources(self._custom)
            self._rebuild_combo(select_name=edited.name)

    def _remove_source(self) -> None:
        s = self._current_source()
        if s is None or s.builtin:
            return
        if QMessageBox.question(
            self, "Remove source", f"Remove \"{s.name}\"?",
            QMessageBox.Yes | QMessageBox.No,
        ) == QMessageBox.Yes:
            self._custom.remove(s)
            save_custom_sources(self._custom)
            self._rebuild_combo()

    # ── fetching ──────────────────────────────────────────────────────────────

    def _fetch(self) -> None:
        if self._worker and self._worker.isRunning():
            return   # skip if previous fetch still in progress
        s = self._current_source()
        if s is None:
            return
        self.fetch_btn.setEnabled(False)
        self.status_label.setText(f"Fetching {s.name}…")
        self._worker = LiveFetchWorker(s)
        self._worker.fetched.connect(self._on_fetched)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_fetched(self, img: np.ndarray) -> None:
        self._last_equirect = img
        self._last_time = datetime.datetime.now()
        h, w = img.shape[:2]
        self.status_label.setText(
            f"Last fetched: {self._last_time.strftime('%H:%M:%S')}  "
            f"({w}×{h}  →  equirectangular)"
        )
        self.fetch_btn.setEnabled(True)
        self.save_btn.setEnabled(True)
        # Push to preview as equirectangular so the orientation sliders work
        self.preview.load_image_from_array(img)
        self._worker = None

    def _on_failed(self, err: str) -> None:
        self.status_label.setText(f"Fetch failed: {err}")
        self.fetch_btn.setEnabled(True)
        self._worker = None

    # ── auto-refresh timer ───────────────────────────────────────────────────

    def _on_auto_toggled(self, checked: bool) -> None:
        if checked:
            ms = self.interval_spin.value() * 60 * 1000
            self._timer.start(ms)
            self._fetch()   # immediate fetch on enable
        else:
            self._timer.stop()

    # Re-arm the timer whenever interval changes while auto is on
    def showEvent(self, e) -> None:  # noqa: N802
        super().showEvent(e)
        self.interval_spin.valueChanged.connect(self._rearm_timer)

    def _rearm_timer(self, _: int) -> None:
        if self._timer.isActive():
            self._timer.setInterval(self.interval_spin.value() * 60 * 1000)

    # ── save ─────────────────────────────────────────────────────────────────

    def _save(self) -> None:
        if self._last_equirect is None:
            return
        s = self._current_source()
        default_name = (s.name.split("—")[0].strip().replace(" ", "_") if s else "live")
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        suggested = f"{default_name}_{ts}.jpg"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save equirectangular image", suggested,
            "JPEG (*.jpg *.jpeg);;PNG (*.png)",
        )
        if path:
            cv2.imwrite(path, self._last_equirect)
            self.status_label.setText(f"Saved {path}")
