"""Read-only folder navigation; document ownership and saving stay in MainWindow."""

import os
from pathlib import Path

from PySide6.QtCore import QDir, QModelIndex, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileSystemModel,
    QLabel,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)


class DocumentTree(QTreeView):
    """Activate only on double-click or Enter, regardless of desktop single-click settings."""

    file_requested = Signal(QModelIndex)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.doubleClicked.connect(self.file_requested.emit)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.file_requested.emit(self.currentIndex())
            event.accept()
        else:
            super().keyPressEvent(event)


class FileBrowser(QWidget):
    """Show one browsing root without changing or loading the editor document."""

    file_requested = Signal(str)
    open_folder_requested = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.root_path: Path | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.folder_label = QLabel(self)
        self.folder_label.setObjectName("folderName")
        self.folder_label.setWordWrap(True)
        layout.addWidget(self.folder_label)
        self.open_button = QPushButton("Open Folder", self)
        self.open_button.setObjectName("openFolderButton")
        self.open_button.clicked.connect(self.open_folder_requested.emit)
        layout.addWidget(self.open_button)
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)
        # No CaseSensitive filter: uppercase document extensions should also appear.
        self.model.setNameFilters(["*.md", "*.markdown", "*.txt"])
        self.model.setNameFilterDisables(False)
        self.tree = DocumentTree(self)
        self.tree.setAccessibleName("Documents folder tree")
        self.tree.setModel(self.model)
        self.tree.setHeaderHidden(True)
        for column in range(1, self.model.columnCount()):
            self.tree.hideColumn(column)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.NoDragDrop)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.tree.file_requested.connect(self._activate)
        layout.addWidget(self.tree, 1)
        self.close_folder()

    def open_folder(self, path: Path) -> None:
        """Validate before replacing the root; propagate failures to the window's dialog."""
        path = path.absolute()
        # Iteration checks readability without recursively scanning or loading file contents.
        with os.scandir(path):
            pass
        index = self.model.setRootPath(str(path))
        self.tree.setRootIndex(index)
        self.root_path = path
        self.folder_label.setText(path.name or str(path))
        self.folder_label.setToolTip(str(path))
        self.open_button.hide()
        self.tree.show()

    def close_folder(self) -> None:
        self.root_path = None
        self.tree.clearSelection()
        self.tree.setCurrentIndex(QModelIndex())
        self.tree.hide()
        self.model.setRootPath("")
        self.folder_label.setText("No folder open")
        self.folder_label.setToolTip("")
        self.open_button.show()

    def select_document(self, path: Path | None) -> None:
        """Reflect the active file only when it is visible beneath this browsing root."""
        self.tree.clearSelection()
        self.tree.setCurrentIndex(QModelIndex())
        if path is None or self.root_path is None:
            return
        path = path.absolute()
        if not path.is_relative_to(self.root_path):
            return
        index = self.model.index(str(path))
        if index.isValid() and not self.tree.visualRect(index).isEmpty():
            self.tree.setCurrentIndex(index)

    def _activate(self, index: QModelIndex) -> None:
        if not index.isValid() or self.model.isDir(index):
            return
        path = self.model.filePath(index)
        if Path(path).suffix.lower() in (".md", ".markdown", ".txt"):
            self.file_requested.emit(path)
