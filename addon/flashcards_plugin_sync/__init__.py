"""Tools > Sync with Flashcards Plugin: decks to the reader's SD card, its reviews back to Anki."""
from __future__ import annotations

import os

from aqt import mw
from aqt.operations import QueryOp
from aqt.qt import (QAction, QDialog, QDialogButtonBox, QFileDialog, QInputDialog, QLabel, QListWidget, QListWidgetItem,
                    QMessageBox, QStorageInfo, Qt, QVBoxLayout, qconnect)

TITLE = "Sync with Flashcards Plugin"


def find_cards() -> list[str]:
    """The mounted volumes that are a reader's SD card."""
    roots = [v.rootPath() for v in QStorageInfo.mountedVolumes() if v.isValid() and v.isReady() and not v.isReadOnly()]
    return [r for r in roots if any(os.path.isdir(os.path.join(r, d)) for d in (".crosspoint", "flashcards"))]


def choose_card() -> str | None:
    found = find_cards()
    if len(found) == 1:
        return found[0]
    if found:
        root, ok = QInputDialog.getItem(mw, TITLE, "Which SD card is the reader's?", found, 0, False)
        return root if ok else None
    box = QMessageBox(mw)
    box.setWindowTitle(TITLE)
    box.setText("No SD card of a reader found.")
    box.setInformativeText("Put the reader's SD card into this computer and try again, or choose the card yourself.")
    choose = box.addButton("Choose…", QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    if box.clickedButton() is not choose:
        return None
    return QFileDialog.getExistingDirectory(mw, "The reader's SD card") or None


class DeckDialog(QDialog):
    def __init__(self, ticked: set[int]):
        super().__init__(mw)
        self.setWindowTitle(TITLE)
        self.resize(420, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Decks on the reader. A deck includes its subdecks."))
        self.list = QListWidget()
        for deck in mw.col.decks.all_names_and_ids(include_filtered=False):
            item = QListWidgetItem(deck.name)
            item.setData(Qt.ItemDataRole.UserRole, str(deck.id))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if deck.id in ticked else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        layout.addWidget(self.list)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.sync = buttons.addButton("Sync", QDialogButtonBox.ButtonRole.AcceptRole)
        qconnect(buttons.accepted, self.accept)
        qconnect(buttons.rejected, self.reject)
        qconnect(self.list.itemChanged, lambda _: self.sync.setEnabled(bool(self.chosen()) or bool(ticked)))
        self.sync.setEnabled(bool(ticked))
        layout.addWidget(buttons)

    def chosen(self) -> list[int]:
        items = (self.list.item(i) for i in range(self.list.count()))
        return [int(i.data(Qt.ItemDataRole.UserRole)) for i in items if i.checkState() == Qt.CheckState.Checked]


def on_card(root: str) -> set[int]:
    """This collection's decks that this add-on put on the card."""
    from .deck_file import decks_on_card

    return {i for i, files in decks_on_card(root).items()
            if mw.col.decks.get(i, default=False) and any(h.get("source") == "anki" for _, h in files)}


def start() -> None:
    if mw.col is None:
        return
    root = choose_card()
    if root:
        ticked = on_card(root)
        if ticked:
            sync(root, sorted(ticked))
        else:
            choose_decks(root, ticked)


def choose_decks(root: str, ticked: set[int]) -> None:
    dialog = DeckDialog(ticked)
    if dialog.exec():
        sync(root, dialog.chosen())


def sync(root: str, deck_ids: list[int]) -> None:
    def work(col) -> dict:
        from .deck_file import sync_folder
        from .pictures import DeskApi

        # Anki's own backup, when one is due.
        col.create_backup(backup_folder=mw.pm.backupFolder(), force=False, wait_for_completion=True)

        def show(name: str, done: int, total: int) -> None:
            mw.taskman.run_on_main(lambda: mw.progress.update(label=f"{name}\n{done} / {total}", value=done, max=total))

        return sync_folder(DeskApi(col), root, deck_ids, show)

    def finished(result: dict) -> None:
        mw.reset()
        done(root, result)

    def failed(error: Exception) -> None:
        mw.reset()
        QMessageBox.warning(mw, TITLE, f"The sync stopped:\n{error}\n\nReviews that are not in Anki yet are still on the card.")

    QueryOp(parent=mw, op=work, success=finished).failure(failed).with_progress("Syncing…").run_in_background()


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def done(root: str, result: dict) -> None:
    text = (f"{plural(result['reviews'], 'review', 'reviews')} added to Anki.\n"
            f"{plural(result['decks'], 'deck', 'decks')} with {plural(result['cards'], 'card', 'cards')} on the SD card.")
    if result["unreadable"]:
        text += "\n\nNot read, and still on the card: " + ", ".join(result["unreadable"])
    box = QMessageBox(mw)
    box.setWindowTitle(TITLE)
    box.setText(text)
    box.setInformativeText("Eject the SD card before you take it out.")
    change = box.addButton("Change Decks…", QMessageBox.ButtonRole.ActionRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Ok))
    box.exec()
    if box.clickedButton() is change:
        choose_decks(root, on_card(root))


action = QAction(TITLE, mw)
qconnect(action.triggered, start)
mw.form.menuTools.addAction(action)
