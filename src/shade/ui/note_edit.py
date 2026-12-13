"""The 'Note to AI' box under the answer."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QPlainTextEdit, QSizePolicy, QWidget

NOTE_MAX_LINES = 5  # the note box grows up to this many lines, then scrolls


class NoteEdit(QPlainTextEdit):
    """Box to type a note to the AI: Enter asks now, Ctrl+Enter only adds it,
    Shift+Enter starts a new line. One line high; grows with the text up to
    NOTE_MAX_LINES, then scrolls."""

    submitted = Signal(str, bool)  # text, ask now

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("note")
        self.setPlaceholderText(
            "Note to AI — Enter: ask now · Ctrl+Enter: just add to the context · Shift+Enter: new line"
        )
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(2)
        self.textChanged.connect(self._fit_height)
        self._fit_height()

    def text(self) -> str:
        return self.toPlainText()

    def _fit_height(self, *_) -> None:
        # A plain-text document's height is its number of laid-out lines
        # (wrapped lines included); blocks not laid out yet count as one.
        doc = self.document()
        lines = max(1, round(doc.size().height()), doc.blockCount())
        shown = min(lines, NOTE_MAX_LINES)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded if lines > NOTE_MAX_LINES else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        # Border and padding from the stylesheet: what the frame adds around the text area.
        m = self.contentsMargins()
        height = shown * self.fontMetrics().lineSpacing() + 2 * doc.documentMargin() + m.top() + m.bottom()
        self.setFixedHeight(round(height))

    def changeEvent(self, e):  # noqa: N802
        super().changeEvent(e)
        if e.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit_height()

    def showEvent(self, e):  # noqa: N802
        super().showEvent(e)
        self._fit_height()

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText("\n")  # soft Enter: a new line in the note
                return
            text = self.text().strip()
            if text:
                ask = not (e.modifiers() & Qt.KeyboardModifier.ControlModifier)
                self.clear()
                self.submitted.emit(text, ask)
            return
        super().keyPressEvent(e)
