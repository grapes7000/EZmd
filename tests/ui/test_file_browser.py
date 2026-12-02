"""Folder navigation and actual-edit-only protection for the single active document."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from pytestqt.qtbot import QtBot

from ezmd.ui.main_window import MainWindow
from ezmd.ui.visual_profiles import PROFILES, THEMES


@pytest.fixture
def window(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> Iterator[MainWindow]:
    widget = MainWindow()
    qtbot.addWidget(widget, before_close_func=lambda w: w.editor.document().setModified(False))
    widget.show()

    def unexpected_prompt(*_args: object) -> QMessageBox.StandardButton:
        pytest.fail("An unchanged document must not show an unsaved-change prompt")

    monkeypatch.setattr(QMessageBox, "warning", unexpected_prompt)
    yield widget


@pytest.fixture
def documents(tmp_path: Path) -> tuple[Path, Path]:
    first, second = tmp_path / "first.md", tmp_path / "second.txt"
    first.write_text("Original", encoding="utf-8")
    second.write_text("Second", encoding="utf-8")
    return first, second


def choose(monkeypatch: pytest.MonkeyPatch, button: QMessageBox.StandardButton) -> list[str]:
    prompts: list[str] = []

    def respond(
        _parent: object, _title: str, message: str, *_args: object
    ) -> QMessageBox.StandardButton:
        prompts.append(message)
        return button

    monkeypatch.setattr(QMessageBox, "warning", respond)
    return prompts


def errors(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    messages: list[str] = []

    def capture(_parent: object, _title: str, message: str) -> None:
        messages.append(message)

    monkeypatch.setattr(QMessageBox, "critical", capture)
    return messages


def show_folder(window: MainWindow, qtbot: QtBot, root: Path) -> None:
    browser = window.file_browser
    browser.open_folder(root)
    qtbot.waitUntil(lambda: browser.model.rowCount(browser.tree.rootIndex()) > 0)


def test_tree_filters_and_mouse_keyboard_activation(
    window: MainWindow, qtbot: QtBot, documents: tuple[Path, Path]
) -> None:
    first, second = documents
    root = first.parent
    (root / "Nested").mkdir()
    nested = root / "Nested" / "note.MARKDOWN"
    nested.write_text("Nested text", encoding="utf-8")
    (root / "empty").mkdir()
    (root / "upper.MD").write_text("Upper", encoding="utf-8")
    (root / "ignore.png").write_bytes(b"not a document")
    (root / ".hidden.md").write_text("Hidden", encoding="utf-8")
    show_folder(window, qtbot, root)
    browser, tree = window.file_browser, window.file_browser.tree

    def names() -> list[str]:
        return [
            browser.model.fileName(browser.model.index(row, 0, tree.rootIndex()))
            for row in range(browser.model.rowCount(tree.rootIndex()))
        ]

    qtbot.waitUntil(lambda: len(names()) == 5)
    assert set(names()) == {"Nested", "empty", "first.md", "second.txt", "upper.MD"}
    # QFileSystemModel publishes entries before its queued directory-first sort finishes.
    qtbot.waitUntil(lambda: set(names()[:2]) == {"Nested", "empty"})
    index = browser.model.index(str(first))
    QTest.mouseClick(
        tree.viewport(), Qt.MouseButton.LeftButton, pos=tree.visualRect(index).center()
    )
    assert window.current_path is None
    QTest.mouseDClick(
        tree.viewport(), Qt.MouseButton.LeftButton, pos=tree.visualRect(index).center()
    )
    assert window.current_path == first
    tree.setCurrentIndex(browser.model.index(str(second)))
    QTest.keyClick(tree, Qt.Key.Key_Return)
    assert window.current_path == second
    directory = browser.model.index(str(nested.parent))
    tree.setCurrentIndex(directory)
    QTest.keyClick(tree, Qt.Key.Key_Right)
    qtbot.waitUntil(lambda: browser.model.rowCount(directory) == 1)
    assert window.current_path == second
    tree.setCurrentIndex(browser.model.index(str(nested)))
    QTest.keyClick(tree, Qt.Key.Key_Return)
    assert window.current_path == nested
    assert window.editor.toPlainText() == "Nested text"
    assert not window.editor.document().isModified()
    assert not window.editor.document().isUndoAvailable()


@pytest.mark.parametrize("extension", [".md", ".txt"])
def test_view_changes_and_typing_mode_do_not_prompt(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, extension: str
) -> None:
    first, second = tmp_path / f"first{extension}", tmp_path / "next.txt"
    first.write_text("Some original text", encoding="utf-8")
    second.write_text("Next", encoding="utf-8")
    assert window.open_path(first)
    show_folder(window, qtbot, tmp_path)
    cursor = window.editor.textCursor()
    cursor.setPosition(2)
    cursor.setPosition(8, QTextCursor.MoveMode.KeepAnchor)
    window.editor.setTextCursor(cursor)
    window.editor.copy()
    window.editor.verticalScrollBar().setValue(0)
    for name in THEMES:
        window.theme_actions[name].trigger()
    for name in PROFILES:
        window.profile_actions[name].trigger()
    window.sidebar_collapse_button.click()
    window.sidebar_expand_button.click()
    window.show_sidebar_action.trigger()
    window.show_sidebar_action.trigger()
    cursor.clearSelection()
    window.editor.setTextCursor(cursor)
    window.bold_action.trigger()  # Only affects subsequently typed characters.
    assert not window.editor.document().isModified()
    assert window.open_path(second)


@pytest.mark.parametrize("edit", ["text", "format", "heading", "list", "quote"])
def test_real_edits_prompt_once_and_cancel_preserves_state(
    window: MainWindow, documents: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, edit: str
) -> None:
    first, second = documents
    assert window.open_path(first)
    if edit == "text":
        QTest.keyClicks(window.editor, "Draft")
    elif edit == "format":
        window.editor.selectAll()
        window.bold_action.trigger()
    elif edit == "heading":
        window.style_selector.setCurrentIndex(1)
    elif edit == "list":
        window.bullet_action.trigger()
    else:
        window.quote_action.trigger()
    document = window.editor.document()
    assert document.isModified()
    before = (
        document.toHtml(),
        window.editor.textCursor().anchor(),
        window.editor.textCursor().position(),
    )
    prompts = choose(monkeypatch, QMessageBox.StandardButton.Cancel)
    assert not window.open_path(second)
    assert len(prompts) == 1 and first.name in prompts[0]
    assert window.current_path == first
    assert window.editor.document() is document
    assert before == (
        document.toHtml(),
        window.editor.textCursor().anchor(),
        window.editor.textCursor().position(),
    )
    assert document.isModified() and document.isUndoAvailable()
    window.editor.undo()
    assert not document.isModified()
    window.editor.redo()
    assert document.isModified()


def test_undo_to_saved_checkpoint_is_clean_and_redo_is_dirty(
    window: MainWindow, documents: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = documents
    assert window.open_path(first)
    QTest.keyClicks(window.editor, "Saved")
    assert window.save_document()
    QTest.keyClicks(window.editor, "Draft")
    window.editor.undo()
    assert not window.editor.document().isModified()
    window.editor.redo()
    prompts = choose(monkeypatch, QMessageBox.StandardButton.Cancel)
    assert not window.open_path(second)
    assert len(prompts) == 1
    window.editor.undo()
    assert window.open_path(second)
    assert len(prompts) == 1


@pytest.mark.parametrize("save", [True, False])
def test_save_or_discard_then_switch(
    window: MainWindow, documents: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, save: bool
) -> None:
    first, second = documents
    assert window.open_path(first)
    window.editor.selectAll()
    window.bold_action.trigger()
    edited = window.editor.toPlainText()
    choose(
        monkeypatch, QMessageBox.StandardButton.Save if save else QMessageBox.StandardButton.Discard
    )
    assert window.open_path(second)
    assert window.open_path(first)
    assert window.editor.toPlainText() == edited
    window.editor.selectAll()
    assert window.bold_action.isChecked() == save
    if not save:
        assert first.read_text(encoding="utf-8") == "Original"


@pytest.mark.parametrize("failure", ["write", "verification", "untitled_cancel"])
def test_failed_save_blocks_switch(
    window: MainWindow, documents: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    first, second = documents
    if failure != "untitled_cancel":
        assert window.open_path(first)
    QTest.keyClicks(window.editor, "Draft")
    old_path = window.current_path
    before = window.editor.document().toHtml()
    choose(monkeypatch, QMessageBox.StandardButton.Save)
    messages = errors(monkeypatch)
    if failure == "write":

        def fail_write(*_args: object) -> None:
            raise OSError("Destination unavailable")

        monkeypatch.setattr("ezmd.ui.main_window.write_text", fail_write)
    elif failure == "verification":

        def lossy(_document: QTextDocument) -> str:
            return "Lost"

        monkeypatch.setattr("ezmd.ui.main_window.markdown_whitespace.serialize", lossy)
    else:

        def cancel_save(*_args: object) -> tuple[str, str]:
            return "", ""

        monkeypatch.setattr(QFileDialog, "getSaveFileName", cancel_save)
    assert not window.open_path(second)
    assert window.current_path == old_path
    assert window.editor.document().toHtml() == before
    assert window.editor.document().isModified()
    assert first.read_text(encoding="utf-8") == "Original"
    assert bool(messages) == (failure != "untitled_cancel")


@pytest.mark.parametrize("save", [True, False])
@pytest.mark.parametrize("failure", ["missing", "utf8", "parse"])
def test_failed_destination_keeps_old_document(
    window: MainWindow,
    documents: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    save: bool,
    failure: str,
) -> None:
    first, second = documents
    assert window.open_path(first)
    QTest.keyClicks(window.editor, "Draft")
    before = window.editor.toPlainText()
    choose(
        monkeypatch, QMessageBox.StandardButton.Save if save else QMessageBox.StandardButton.Discard
    )
    messages = errors(monkeypatch)
    if failure == "missing":
        second.unlink()
    elif failure == "utf8":
        second.write_bytes(b"\xff")
    else:
        second = second.with_suffix(".md")
        second.write_text("Other", encoding="utf-8")
        original = QTextDocument.setMarkdown

        def fail_parse(doc: QTextDocument, text: str) -> None:
            if text == "Other":
                raise ValueError("Parse failure")
            original(doc, text)

        monkeypatch.setattr(QTextDocument, "setMarkdown", fail_parse)
    assert not window.open_path(second)
    assert messages
    assert window.current_path == first
    assert window.editor.toPlainText() == before
    assert window.editor.document().isModified() != save
    assert window.editor.document().isUndoAvailable()


def test_same_file_and_alias_never_reload(window: MainWindow, documents: tuple[Path, Path]) -> None:
    first, _ = documents
    assert window.open_path(first)
    QTest.keyClicks(window.editor, "Draft")
    document = window.editor.document()
    assert window.open_path(first)
    assert window.editor.document() is document and document.isModified()
    alias = first.parent / "alias.md"
    try:
        alias.symlink_to(first)
    except OSError:
        pytest.skip("Symlinks unavailable")
    assert window.open_path(alias)
    assert window.editor.document() is document and document.isModified()


def test_folder_actions_and_close_document(
    window: MainWindow, qtbot: QtBot, documents: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, _ = documents
    assert window.open_path(first)
    QTest.keyClicks(window.editor, "Draft")
    document = window.editor.document()
    folder_choice = str(first.parent)

    def pick_folder(*_args: object) -> str:
        return folder_choice

    monkeypatch.setattr(QFileDialog, "getExistingDirectory", pick_folder)
    window.sidebar_collapse_button.click()
    window.show_sidebar_action.setChecked(False)
    window.open_folder_action.trigger()
    assert window.file_browser.isVisible()
    assert window.close_folder_action.isEnabled()
    assert document.isModified()
    folder_choice = ""
    window.open_folder_action.trigger()
    assert window.file_browser.root_path == first.parent
    messages = errors(monkeypatch)
    folder_choice = str(first.parent / "missing")
    window.open_folder_action.trigger()
    assert messages and window.file_browser.root_path == first.parent
    window.close_folder_action.trigger()
    assert window.file_browser.root_path is None
    assert not window.close_folder_action.isEnabled()
    assert window.editor.document() is document and document.isModified()
    show_folder(window, qtbot, first.parent)
    choose(monkeypatch, QMessageBox.StandardButton.Cancel)
    window.close_document_action.trigger()
    assert window.current_path == first
    choose(monkeypatch, QMessageBox.StandardButton.Discard)
    window.close_document_action.trigger()
    assert window.current_path is None and window.editor.toPlainText() == ""
    assert window.file_browser.root_path == first.parent
    assert not window.editor.document().isModified()


@pytest.mark.parametrize("dismiss", ["cancel", "escape", "close"])
def test_real_modal_dialog_blocks_reentrant_navigation(
    qtbot: QtBot, tmp_path: Path, dismiss: str
) -> None:
    widget = MainWindow()
    qtbot.addWidget(widget, before_close_func=lambda w: w.editor.document().setModified(False))
    widget.show()
    target = tmp_path / "target.txt"
    target.write_text("Target", encoding="utf-8")
    QTest.keyClicks(widget.editor, "Keep this")

    def dismiss_dialog() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QMessageBox)
        assert not widget.open_path(target)
        widget.new_document()
        assert widget.editor.toPlainText() == "Keep this"
        assert not widget.close()
        if dismiss == "escape":
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
        elif dismiss == "close":
            dialog.close()
        else:
            button = dialog.button(QMessageBox.StandardButton.Cancel)
            assert button is not None
            button.click()

    QTimer.singleShot(0, dismiss_dialog)
    assert not widget.open_path(target)
    assert widget.current_path is None
    assert widget.editor.toPlainText() == "Keep this"
    assert widget.editor.document().isModified()


def test_repeated_open_releases_old_documents(
    window: MainWindow, documents: tuple[Path, Path]
) -> None:
    first, second = documents
    for _ in range(4):
        assert window.open_path(first)
        assert window.open_path(second)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert len(window.editor.findChildren(QTextDocument)) == 1


def test_cancel_restores_active_tree_selection(
    window: MainWindow, qtbot: QtBot, documents: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = documents
    show_folder(window, qtbot, first.parent)
    assert window.open_path(first)
    QTest.keyClicks(window.editor, "Draft")
    browser = window.file_browser
    browser.tree.setCurrentIndex(browser.model.index(str(second)))
    choose(monkeypatch, QMessageBox.StandardButton.Cancel)
    QTest.keyClick(browser.tree, Qt.Key.Key_Return)
    assert browser.model.filePath(browser.tree.currentIndex()) == str(first)
    assert window.current_path == first
    window.sidebar_collapse_button.click()
    assert browser.isHidden()
    window.sidebar_expand_button.click()
    assert browser.isVisible()
    assert window.editor.document().isModified()


def test_external_tree_updates_do_not_reload_active_document(
    window: MainWindow, qtbot: QtBot, documents: tuple[Path, Path]
) -> None:
    first, second = documents
    show_folder(window, qtbot, first.parent)
    assert window.open_path(first)
    QTest.keyClicks(window.editor, "Draft")
    before = window.editor.toPlainText()
    first.write_text("External edit", encoding="utf-8")
    added = first.parent / "added.txt"
    added.write_text("New", encoding="utf-8")
    browser = window.file_browser
    qtbot.waitUntil(lambda: browser.model.rowCount(browser.tree.rootIndex()) == 3)
    assert window.editor.toPlainText() == before
    for path in (first, second, added):
        path.unlink()
    qtbot.waitUntil(lambda: browser.model.rowCount(browser.tree.rootIndex()) == 0)
    first.parent.rmdir()
    assert window.editor.toPlainText() == before
    assert window.current_path == first and window.editor.document().isModified()


def test_empty_root_replacement_and_outside_file(
    window: MainWindow, qtbot: QtBot, documents: tuple[Path, Path]
) -> None:
    first, second = documents
    show_folder(window, qtbot, first.parent)
    empty = first.parent / "empty"
    empty.mkdir()
    window.file_browser.open_folder(empty)
    assert window.file_browser.root_path == empty
    assert window.file_browser.tree.isVisible()
    assert window.file_browser.model.rowCount(window.file_browser.tree.rootIndex()) == 0
    assert window.open_path(second)
    assert window.file_browser.root_path == empty
    assert not window.file_browser.tree.currentIndex().isValid()


def test_untitled_save_then_open_and_close_saved_document(
    window: MainWindow, documents: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = documents
    target = first.parent / "saved.md"

    def pick_save(*_args: object) -> tuple[str, str]:
        return str(target), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", pick_save)
    QTest.keyClicks(window.editor, "Untitled draft")
    choose(monkeypatch, QMessageBox.StandardButton.Save)
    assert window.open_path(second)
    assert target.read_text(encoding="utf-8").strip() == "Untitled draft"
    QTest.keyClicks(window.editor, "Edited")
    window.close_document_action.trigger()
    assert "Edited" in second.read_text(encoding="utf-8")
    assert window.current_path is None and not window.editor.document().isModified()
