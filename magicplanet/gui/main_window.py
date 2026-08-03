"""Top-level MagicPlanet window."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QMainWindow, QScrollArea, QSplitter, QTabWidget, QWidget

from .. import _settings

from .batch_tab import BatchTab
from .live_tab import LiveTab
from .playlist_tab import PlaylistTab
from .preview_widget import PreviewWidget
from .rotate_tab import RotateTab
from .single_tab import SingleTab
from .video_tab import VideoTab


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("MagicPlanet Projection Converter")
        self._size_to_screen()

        self.preview = PreviewWidget()
        self._playlist_tab = PlaylistTab(self.preview)
        tabs = QTabWidget()
        tabs.addTab(self._scroll(SingleTab(self.preview)),        "Single image")
        tabs.addTab(self._scroll(BatchTab(self.preview)),         "Batch folder")
        tabs.addTab(self._scroll(VideoTab(self.preview)),         "Video")
        tabs.addTab(self._scroll(RotateTab(self.preview)),        "Rotate")
        tabs.addTab(self._scroll(LiveTab(self.preview)),          "Live feeds")
        self._playlist_tab_index = tabs.count()
        tabs.addTab(self._scroll(self._playlist_tab),             "Playlist")
        tabs.setMinimumSize(0, 0)
        self._tabs = tabs

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.preview)
        splitter.addWidget(tabs)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setChildrenCollapsible(False)

        self.setCentralWidget(splitter)
        self.statusBar().showMessage("Ready")
        self._restore_last_playlist()

    def _restore_last_playlist(self) -> None:
        last = _settings.get("last_playlist")
        if last:
            p = Path(last)
            if p.is_file() and self._playlist_tab.load_file(p):
                self._tabs.setCurrentIndex(self._playlist_tab_index)

    def _scroll(self, w: QWidget) -> QScrollArea:
        """Wrap a tab page in a scroll area so the window can shrink below
        the tab's natural minimum width without clipping controls."""
        area = QScrollArea()
        area.setWidget(w)
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.NoFrame)
        return area

    def _size_to_screen(self) -> None:
        """Pick an initial size that fits inside the available screen area."""
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None
        if avail is None:
            self.resize(1100, 700)
            return
        # 90% of available, capped so we don't open absurdly large on big monitors.
        w = min(int(avail.width() * 0.9), 1400)
        h = min(int(avail.height() * 0.9), 900)
        # And never larger than the screen itself.
        w = min(w, avail.width())
        h = min(h, avail.height())
        self.resize(w, h)
        self.move(avail.center().x() - w // 2, avail.center().y() - h // 2)
