# Build 04.03 plan — Folder tree with one active document

Status: owner-approved implementation is present locally; owner manual acceptance and
cross-platform validation are pending.
This is a focused slice under Build 04, not approval for tabs or a general workspace framework.

## Outcome

The user can open a folder, browse its document tree, and activate a file in the existing visual
editor. Only one document is active. Replacing or closing an edited document requires an explicit
Save, Discard, or Cancel decision. Cursor movement, selection, scrolling, and other view state do
not count as document edits.

## Existing foundation

- MainWindow already owns one editor, current_path, safe Open/Save, and unsaved-change protection.
- _confirm_unsaved_changes already checks QTextDocument.isModified and returns false if Save fails
  or its filename dialog is cancelled.
- The sidebar already resizes, collapses to a rail, hides, and follows the active theme/profile.
- Open currently combines its file picker with loading. Tree activation needs the same loading
  behavior without opening a second picker.
- Markdown conversion, verification, whitespace preservation, and safe writes remain unchanged.

## Interaction contract

### Opening and browsing folders

1. Add File > Open Folder and an Open Folder button in the sidebar's initial empty state.
2. Choosing a folder shows its name above the tree, with its full path available as a tooltip.
3. Show subfolders and .md, .markdown, and .txt documents, including uppercase extensions.
   Hide unrelated files and hidden filesystem entries in this first slice. Keep empty folders visible.
4. Show a single filename column with native folder/file icons. Sort directories first, then names
   ascending. Do not show size, type, or modification-time columns.
5. Single-click selects a row. Double-click or Enter activates a file. Folder arrows and standard
   keyboard navigation expand/collapse folders without opening documents.
6. Opening, replacing, or closing the browsing folder does not replace the active document, so it
   never prompts about unsaved edits. Cancelled folder selection leaves everything unchanged.
7. File > Close Folder clears only the browser. Disable it when no folder is open.
8. An empty folder remains a valid root. Unavailable roots produce a normal error and preserve the
   previous root. A folder deleted externally must not discard the active editor document.
9. The tree is navigation-only: no inline rename, delete, move, drag/drop, or new-file operations.
10. Use Qt's normal filesystem updates. Tree refreshes never reload or replace the active document.

Opening a folder should reveal/expand the sidebar so the result is visible. Subsequent collapsing,
hiding, theme changes, and resizing preserve the root, expanded folders, and active document.
Folder state is session-only; restoring it across application launches is outside this slice.

### Opening and closing documents

- Activating a supported file requests a switch through one MainWindow entry point.
- Activating the current file is a no-op: no reload, prompt, cursor reset, or lost Undo history.
  Compare filesystem identity where possible (including symlink aliases); handle lookup errors
  normally rather than allowing path comparison failures to crash the app.
- A successful switch displays the new file clean, with synchronized formatting controls and no
  loading operations in its Undo history, as the existing Open flow does.
- File > Open remains usable without a browsing folder and can open files outside the root.
  Opening such a file does not silently change the browser root.
- The window title remains the authoritative active-document label. Tree selection is navigation
  focus, not proof that a row is the active document. On a blocked/failed switch, restore selection
  to the active file if it is visible in the root; otherwise clear the attempted file selection.
- Add File > Close Document using Qt's standard Close shortcut. It applies the same unsaved guard,
  then returns to a clean blank Untitled editor while keeping the folder tree open.
- New and application Close retain their existing protection. Close Document does not quit the app.

## What counts as an edit

Use the live QTextDocument modified state as the source of truth. Do not create a second dirty
flag from selectionChanged, cursorPositionChanged, focus events, or toolbar synchronization.

| Action | Unsaved edit? |
| --- | --- |
| Insert, paste, replace, cut, or delete document text | Yes |
| Change existing text's bold/italic/strike formatting | Yes |
| Change a paragraph's heading/list/quote structure | Yes, including real empty-block structure changes |
| Move cursor, select text, copy, scroll, change focus | No |
| Select tree rows or expand/collapse folders | No |
| Resize, hide/collapse sidebar, change theme or visual profile | No |
| Change only the inline typing mode for future input | No, unless document content/formatting is actually changed |
| Open a file successfully or save successfully | Clean baseline |
| Undo all edits back to the saved/opened baseline | Clean; no prompt |
| Redo an edit after returning to the baseline | Modified; prompt |

Verify these rules with real Qt widgets before wiring the tree. If a presentation-only operation
changes the modified state, fix that operation narrowly; do not clear the document's modified flag
in a general cursor/selection handler, which could conceal genuine unsaved work.

Use Qt's native undo/save checkpoint semantics. This slice does not compare serialized documents
on each keystroke or promise content-equality detection when a user manually types and deletes back
to identical contents without Undo. Formatting changes in .txt retain the existing editor behavior;
this slice does not redesign plain-text formatting or persistence.

## Blocking unsaved-change dialog

When a different document is requested and the current document is modified, show a window-modal
native dialog before replacing the editor document:

- Title: Unsaved changes
- Message: Save changes to “<filename>” before continuing? Use Untitled when there is no path.
- Buttons: Save, Discard, Cancel.
- Save is the default. Escape or closing the dialog is Cancel.
- While the dialog is open, do not accept a second document-switch request or replace the pending
  destination. The editor must remain on the original document until the decision is resolved.

| Decision/result | Required behavior |
| --- | --- |
| Current document is clean | Open destination without an unsaved-change dialog |
| Save succeeds | Continue opening the requested destination |
| Save fails, including Markdown verification failure | Report the error; remain on the original edited document |
| Save for Untitled opens a filename dialog, then user cancels | Cancel the switch; preserve unsaved work |
| Discard | Continue opening destination without writing the current file |
| Cancel, Escape, or dialog close | Cancel the switch; preserve original state |
| Destination read/parse fails after Discard | Keep original edits, path, Undo history, and modified state |
| Destination read/parse fails after successful Save | Keep original document, now legitimately saved/clean |

Discard is permission to replace the document, not an instruction to clear it immediately. Never
clear text, reset Undo, or mark it clean before the destination has successfully loaded.
Cursor/selection are not reasons to prompt, but must survive cancelled and failed switches.

## Implementation steps

### 1. Characterize the modified-state contract

Extend the existing real-widget tests for content edits, formatting edits, clean interaction,
Undo back to the save checkpoint, Redo, and inline typing-mode changes. Reuse the existing prompt
fixtures. Any correction must target an observed discrepancy, not replace native Qt tracking.

### 2. Share the existing document-opening flow

Extract a small path-based opening method from open_document. It should return success/failure so
the tree can update selection only after the outcome is known. Keep reading/parsing separate from
installing the new document, with a temporary loaded document and correct Qt ownership/cleanup.

Separate the unsaved guard and the loader clearly to avoid double prompts. Retain the existing
File > Open ordering (guard, then picker), including its tested Cancel-before-picker behavior.
Tree activation knows its destination already and performs same-file detection before the guard.
Both routes reuse the loader and preserve existing Markdown/plain-text behavior and signal wiring.
Add a small in-progress guard only if needed for reentrant activation while native dialogs run;
do not build a navigation queue or manager.

### 3. Add the native folder tree

Use QFileSystemModel with QTreeView inside the existing sidebar. Keep the model read-only and
turn off editing and drag/drop in the view. Set both the model root path and the view root index;
setting only the model path does not restrict the visible tree to that folder.

Configure the model to retain directories, exclude dot entries, and filter supported document
extensions case-insensitively. Use Qt's built-in asynchronous directory population and file watching;
do not recursively scan the folder in Python or add a custom background worker.

Put the browser widget in src/ezmd/ui/file_browser.py if separating its model/view setup, empty
state, root handling, and activation signal keeps MainWindow readable. It emits a requested path;
it does not read document contents, save files, or own unsaved-change decisions.

### 4. Integrate lifecycle and presentation

Connect file activation to MainWindow's guarded switch. Add Open Folder, Close Folder, and Close
Document actions. Keep folder root state independent from current_path. Hide the whole browser
content when the sidebar collapses, leaving the existing expand rail visible. Preserve native
keyboard focus and use existing theme/profile roles for readable selection and focus indicators.

Clean up temporary documents on failed/cancelled operations and preserve the current document's
signal connections. Opening a new file must not accumulate live abandoned QTextDocuments.

### 5. Verify failure paths and update project docs

Add the tests below, run the full health gate, and update STATUS, BUILD_PLAN, ARCHITECTURE, and
this slice's status to distinguish implemented behavior from manual acceptance. Do not mark the
umbrella Build 04 complete. Preserve existing untracked experiments and pending documentation edits.

## Automated acceptance matrix

Use tmp_path directories and real Qt widgets. Await model signals or qtbot.waitUntil for directory
population; no fixed sleeps. Respond to native dialogs explicitly so offscreen tests cannot hang.

- Nested folders expand/collapse; supported extensions, uppercase extensions, and empty folders
  appear; unrelated/hidden files do not. File activation works by mouse and keyboard.
- Single-clicking rows and expanding folders never opens files or triggers an unsaved prompt.
- Clean Markdown and text files switch without prompting after cursor movement, text selection,
  copy, scrolling, theme/profile changes, and sidebar interactions.
- Text edits, formatting-only edits, and block-structure edits trigger exactly one prompt.
- Undo back to the saved baseline suppresses the prompt; Redo restores it.
- Save writes the old file before switching. Reopen it and verify its edited content/formatting.
- Discard switches without modifying the old file on disk.
- Cancel/Escape/dialog close preserve document text, formatting, path, dirty state, cursor,
  selection, and usable Undo/Redo; the requested file never becomes active.
- Failed Save, cancelled Untitled save picker, and failed Markdown verification block switching.
- Failed reads, invalid UTF-8, and parse failures retain the current document under both Save and
  Discard outcomes. Include a file deleted after the tree populated.
- Activating the current file or a resolvable alias never reloads or prompts. Symlink tests may
  skip only where the platform cannot create symlinks.
- Open/Close Folder changes only browser state even while the editor has unsaved edits.
- Close Document and New/Close application preserve the same Save/Discard/Cancel rules.
- A file opened outside the browsing root stays usable without changing that root.
- Tree refreshes and folder deletion never discard, reload, or mark editor content clean.
- Existing persistence, formatting, sidebar, and file safety tests remain green.

Full gate: `uv run --locked python bin/check.py` (QT_QPA_PLATFORM=offscreen for headless execution).
If Codex sandbox restrictions prevent BasedPyright environment discovery, run the gate with the
required execution permission; do not change dependencies to mask an environment restriction.
Record platform-specific results. The pre-existing Windows persistence issue remains separate debt.

## Owner manual acceptance

1. Open a real folder with nested Markdown/text files; browse using mouse and keyboard.
2. Select text and move the cursor in a clean file, then open another: no prompt.
3. Edit text and switch: exercise Save, Discard, and Cancel separately and inspect disk results.
4. Change only existing-text formatting and confirm the switch prompts.
5. Undo edits to the saved state and switch without a prompt; verify Redo makes it dirty again.
6. Edit an Untitled document, choose Save during switching, cancel its filename dialog, and confirm
   the draft remains. Repeat with a successful save.
7. Exercise an unavailable destination and confirm the current work remains intact.
8. Close a document, replace/close the browsing folder, and hide/collapse the sidebar. Check the
   documented differences between those operations and the readability of Light/Dark themes.

Completion requires the full gate, recorded platform results, and owner manual acceptance.

## Deliberately outside this slice

Tabs, multiple live documents, split editors, preview tabs, session restore, recent folders,
file creation/rename/delete/move, drag/drop, search, indexing, multiple roots, Git decorations,
automatic reload/merge of externally edited active files, and changes to Markdown persistence.
External-edit conflict detection remains a separate future file-safety task; filesystem-tree
refresh is not document conflict protection.

## Qt references

- QFileSystemModel: https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QFileSystemModel.html
- QTreeView: https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QTreeView.html
- QTextDocument: https://doc.qt.io/qtforpython-6/PySide6/QtGui/QTextDocument.html

## Implementation verification — 2026-12-02

- Added native folder browsing, Open/Close Folder, and Close Document.
- Shared the existing loader with guarded tree activation; retained Markdown safety verification.
- Added 30 focused real-widget cases covering navigation, edit state, failure paths, modal decisions,
  filesystem updates, and cleanup, alongside the existing test suite.
- Reviewed offscreen rendered Light/Dark layouts. This is not owner manual acceptance.
- Windows and macOS were not exercised locally. The pre-existing Windows persistence debt remains.
- Full Linux gate passed: zero BasedPyright errors, Ruff lint/format clean, 796 tests passed,
  96% coverage, and package import smoke test passed. This includes the existing untracked
  HTML diagnostic tests; 30 tests were added for this slice.

PR validation also passed with the unrelated untracked HTML probe excluded: 603 tests,
96% coverage, and the full lint/format/type/import gate. The probe is not part of the PR.
