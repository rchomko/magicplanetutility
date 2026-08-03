"""Playlist editor + Play / Export controls."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt

from .. import _settings
from PySide6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from ..playlist import Playlist, PlaylistItem
from ..video_convert import grab_first_frame
from .frame_size_row import FrameSizeRow
from .preview_widget import PreviewWidget
from .speed_control import SpeedControl
from .viewer import PlaylistViewer
from .workers import PlaylistExportWorker


IMG_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)"
VID_FILTER = "Videos (*.mp4 *.mov *.mkv *.avi *.webm)"
PL_FILTER  = "MagicPlanet playlist (*.mpplaylist *.json)"


class PlaylistTab(QWidget):
    def __init__(self, preview: PreviewWidget) -> None:
        super().__init__()
        self.preview = preview
        self.playlist = Playlist()
        self.worker: PlaylistExportWorker | None = None
        self.viewer: PlaylistViewer | None = None
        self._loading_editor = False         # guard against editor-change loops
        self._video_thumb_cache: dict[str, "object"] = {}  # path -> BGR ndarray

        # --- name row ---
        self.name_edit = QLineEdit("Untitled")
        self.name_edit.setMaximumWidth(280)
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Name:"))
        name_row.addWidget(self.name_edit, 1)
        name_row.addStretch(2)

        # --- list + reorder buttons ---
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_row_changed)

        self.add_img_btn = QPushButton("Add image…");  self.add_img_btn.clicked.connect(self._add_image)
        self.add_vid_btn = QPushButton("Add video…");  self.add_vid_btn.clicked.connect(self._add_video)
        self.remove_btn  = QPushButton("Remove");      self.remove_btn.clicked.connect(self._remove)
        self.up_btn      = QPushButton("Move up");     self.up_btn.clicked.connect(lambda: self._move(-1))
        self.down_btn    = QPushButton("Move down");   self.down_btn.clicked.connect(lambda: self._move(+1))
        self.load_btn    = QPushButton("Load…");       self.load_btn.clicked.connect(self._load)
        self.save_btn    = QPushButton("Save…");       self.save_btn.clicked.connect(self._save)

        list_buttons = QVBoxLayout()
        for b in (self.add_img_btn, self.add_vid_btn, self.remove_btn,
                  self.up_btn, self.down_btn):
            list_buttons.addWidget(b)
        list_buttons.addSpacing(12)
        list_buttons.addWidget(self.load_btn)
        list_buttons.addWidget(self.save_btn)
        list_buttons.addStretch(1)

        list_row = QHBoxLayout()
        list_row.addWidget(self.list, 1)
        bw = QWidget(); bw.setLayout(list_buttons); bw.setFixedWidth(140)
        list_row.addWidget(bw)

        # --- per-item editor (stills only) ---
        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.1, 3600.0); self.duration_spin.setDecimals(1)
        self.duration_spin.setSuffix(" sec"); self.duration_spin.setValue(5.0)
        self.duration_spin.valueChanged.connect(self._editor_changed)

        self.speed = SpeedControl()
        self.speed.valueChanged.connect(self._editor_changed)

        self.apply_all_btn = QPushButton("Apply duration / rotation to all items")
        self.apply_all_btn.setToolTip(
            "Copy this item's duration and rotation speed to every other still in the playlist."
        )
        self.apply_all_btn.clicked.connect(self._apply_to_all)

        editor = QGroupBox("Selected item")
        ef = QFormLayout(editor)
        ef.addRow("Duration:", self.duration_spin)
        ef.addRow("Rotation:", self.speed)
        ef.addRow("",          self.apply_all_btn)
        self.editor_box = editor

        # --- playback / export controls ---
        self.auto_cb = QCheckBox("Auto-advance"); self.auto_cb.setChecked(True)
        self.play_btn = QPushButton("Play"); self.play_btn.clicked.connect(self._play)
        self.fs_cb = QCheckBox("Fullscreen on play"); self.fs_cb.setChecked(False)

        self.size_row = FrameSizeRow()

        self.fps_spin = QSpinBox(); self.fps_spin.setRange(10, 120); self.fps_spin.setValue(30); self.fps_spin.setSuffix(" fps")
        self.crf_spin = QSpinBox(); self.crf_spin.setRange(0, 51); self.crf_spin.setValue(20)
        self.export_btn = QPushButton("Export to MP4…"); self.export_btn.clicked.connect(self._export)
        self.cancel_btn = QPushButton("Cancel"); self.cancel_btn.setEnabled(False); self.cancel_btn.clicked.connect(self._cancel)

        self.progress = QProgressBar()
        self.status = QLabel("")

        play_row = QHBoxLayout()
        play_row.addWidget(self.auto_cb); play_row.addWidget(self.fs_cb)
        play_row.addStretch(1); play_row.addWidget(self.play_btn)

        size_row_h = QHBoxLayout()
        size_row_h.addWidget(QLabel("Frame:")); size_row_h.addWidget(self.size_row, 1)

        export_row = QHBoxLayout()
        export_row.addWidget(QLabel("FPS:")); export_row.addWidget(self.fps_spin)
        export_row.addSpacing(8)
        export_row.addWidget(QLabel("CRF:")); export_row.addWidget(self.crf_spin)
        export_row.addStretch(1)
        export_row.addWidget(self.export_btn); export_row.addWidget(self.cancel_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(name_row)
        layout.addLayout(list_row, 1)
        layout.addWidget(editor)
        layout.addLayout(play_row)
        layout.addLayout(size_row_h)
        layout.addLayout(export_row)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)

        self._sync_editor_enabled()

    # ---------- preview ----------

    def _push_to_preview(self, item: PlaylistItem | None) -> None:
        """Show the given playlist item in the shared preview pane."""
        if item is None:
            self.preview.clear_preview("Empty playlist")
            return
        p = Path(item.path)
        if not p.is_file():
            self.preview.clear_preview(f"Missing file:\n{p}")
            return
        if item.kind == "still":
            self.preview.load_image(p)
        else:
            frame = self._video_thumb_cache.get(str(p))
            if frame is None:
                frame = grab_first_frame(p)
                if frame is not None:
                    self._video_thumb_cache[str(p)] = frame
            if frame is None:
                self.preview.clear_preview(f"Video preview unavailable:\n{p.name}")
            else:
                self.preview.load_image_from_array(frame, full_path=p)

    def showEvent(self, e) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(e)
        # When the user switches to the Playlist tab, refresh the preview
        # with whatever is currently selected.
        i = self.list.currentRow()
        if 0 <= i < len(self.playlist.items):
            self._push_to_preview(self.playlist.items[i])

    # ---------- list ops ----------

    def _add_image(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add planet disk image(s)", "", IMG_FILTER)
        for p in paths:
            self.playlist.items.append(PlaylistItem(path=p, kind="still", duration_s=5.0, speed_dps=0.0))
        self._refresh_list(select=len(self.playlist.items) - 1 if paths else None)

    def _add_video(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Add video(s)", "", VID_FILTER)
        for p in paths:
            self.playlist.items.append(PlaylistItem(path=p, kind="video"))
        self._refresh_list(select=len(self.playlist.items) - 1 if paths else None)

    def _remove(self) -> None:
        i = self.list.currentRow()
        if 0 <= i < len(self.playlist.items):
            # If the viewer is open it may be holding the file handle for this
            # item (especially videos under QMediaPlayer). Tear it down before
            # mutating the playlist so Windows releases the file lock.
            if self.viewer is not None:
                self.viewer.close()
                self.viewer = None
            del self.playlist.items[i]
            self._refresh_list(select=min(i, len(self.playlist.items) - 1))

    def _move(self, delta: int) -> None:
        i = self.list.currentRow()
        j = i + delta
        if not (0 <= i < len(self.playlist.items) and 0 <= j < len(self.playlist.items)):
            return
        self.playlist.items[i], self.playlist.items[j] = self.playlist.items[j], self.playlist.items[i]
        self._refresh_list(select=j)

    def _refresh_list(self, select: int | None = None) -> None:
        self.list.clear()
        for it in self.playlist.items:
            tag = "🖼" if it.kind == "still" else "🎞"  # purely visual hint
            suffix = ""
            if it.kind == "still":
                suffix = f"  ({it.duration_s:g}s"
                if it.speed_dps:
                    suffix += f", {it.speed_dps:g}°/s"
                suffix += ")"
            QListWidgetItem(f"{tag}  {it.display_name()}{suffix}", self.list)
        if select is not None and 0 <= select < self.list.count():
            self.list.setCurrentRow(select)

    # ---------- editor ----------

    def _on_row_changed(self, row: int) -> None:
        self._sync_editor_enabled()
        if 0 <= row < len(self.playlist.items):
            it = self.playlist.items[row]
            self._loading_editor = True
            try:
                self.duration_spin.setValue(it.duration_s)
                self.speed.setValue(it.speed_dps)
            finally:
                self._loading_editor = False
            self._push_to_preview(it)
        else:
            self._push_to_preview(None)

    def _editor_changed(self) -> None:
        if self._loading_editor:
            return
        i = self.list.currentRow()
        if not (0 <= i < len(self.playlist.items)):
            return
        it = self.playlist.items[i]
        if it.kind != "still":
            return
        it.duration_s = self.duration_spin.value()
        it.speed_dps = self.speed.value()
        self._refresh_list(select=i)

    def _sync_editor_enabled(self) -> None:
        i = self.list.currentRow()
        is_still = 0 <= i < len(self.playlist.items) and self.playlist.items[i].kind == "still"
        self.duration_spin.setEnabled(is_still)
        self.speed.setEnabled(is_still)
        # "Apply to all" only useful when editing a still and there are other stills.
        other_stills = sum(
            1 for j, x in enumerate(self.playlist.items)
            if j != i and x.kind == "still"
        )
        self.apply_all_btn.setEnabled(is_still and other_stills > 0)

    def _apply_to_all(self) -> None:
        """Copy the selected still's duration + rotation to every other still."""
        i = self.list.currentRow()
        if not (0 <= i < len(self.playlist.items)):
            return
        src = self.playlist.items[i]
        if src.kind != "still":
            return
        n = 0
        for j, it in enumerate(self.playlist.items):
            if j == i or it.kind != "still":
                continue
            it.duration_s = src.duration_s
            it.speed_dps = src.speed_dps
            n += 1
        self._refresh_list(select=i)
        self.status.setText(f"Applied rotation settings to {n} other still item(s).")

    # ---------- save/load ----------

    def _save(self) -> None:
        suggested = self.name_edit.text().strip() or "Untitled"
        suggested = Path(suggested).stem + ".mpplaylist"
        path, _ = QFileDialog.getSaveFileName(self, "Save playlist", suggested, PL_FILTER)
        if path:
            self.playlist.save(Path(path))
            self.name_edit.setText(Path(path).stem)
            self.status.setText(f"Saved {path}")
            _settings.put("last_playlist", path)

    def load_file(self, path: Path) -> bool:
        """Load a playlist from path. Returns True on success."""
        try:
            if self.viewer is not None:
                self.viewer.close()
                self.viewer = None
            self.playlist = Playlist.load(path)
            self.name_edit.setText(path.stem)
            self._refresh_list(select=0 if self.playlist.items else None)
            self.status.setText(f"Loaded {path}")
            _settings.put("last_playlist", str(path))
            return True
        except Exception as e:
            QMessageBox.critical(self, "Load failed", str(e))
            return False

    def _load(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load playlist", "", PL_FILTER)
        if path:
            self.load_file(Path(path))

    # ---------- play / export ----------

    def _play(self) -> None:
        if not self.playlist.items:
            QMessageBox.information(self, "Empty playlist", "Add some items first.")
            return
        # If a viewer is already open, tear it down first so it releases any
        # file handles before we open a new one on the same playlist.
        if self.viewer is not None:
            self.viewer.close()
            self.viewer = None
        self.viewer = PlaylistViewer(self.playlist, auto_advance=self.auto_cb.isChecked())
        self.viewer.closed.connect(self._on_viewer_closed)
        if self.fs_cb.isChecked():
            self.viewer.showFullScreen()
        else:
            self.viewer.resize(900, 900)
            self.viewer.show()
        self.viewer.start()

    def _on_viewer_closed(self) -> None:
        self.viewer = None

    def _export(self) -> None:
        if not self.playlist.items:
            QMessageBox.information(self, "Empty playlist", "Add some items first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export playlist to MP4", "", "MP4 (*.mp4)")
        if not path:
            return
        fw, fh = self.size_row.frame_size()
        self.worker = PlaylistExportWorker(
            self.playlist, Path(path), fw, fh,
            float(self.fps_spin.value()), self.crf_spin.value(), "medium",
        )
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_ok.connect(self._on_ok)
        self.worker.failed.connect(self._on_fail)
        self.export_btn.setEnabled(False); self.cancel_btn.setEnabled(True)
        self.status.setText("Exporting…")
        self.worker.start()

    def _cancel(self) -> None:
        if self.worker:
            self.worker.cancel()

    def _on_progress(self, done: int, total: int, label: str) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)
        self.status.setText(f"{done}/{total}  {label}")

    def _on_ok(self, dst: str) -> None:
        self.status.setText(f"Saved {dst}")
        self.export_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None

    def _on_fail(self, err: str) -> None:
        self.status.setText(f"Failed: {err}")
        self.export_btn.setEnabled(True); self.cancel_btn.setEnabled(False)
        self.worker = None
        QMessageBox.critical(self, "Export failed", err)
