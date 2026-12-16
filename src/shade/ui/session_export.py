"""Export a session to one file: PDF (to read or print) or Markdown (to edit)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF, QSizeF, QUrl
from PySide6.QtGui import (
    QFont,
    QImage,
    QPageLayout,
    QPageSize,
    QPdfWriter,
    QTextCursor,
    QTextDocument,
)

from shade.export import session_markdown, title
from shade.ui.code_style import style_code_blocks
from shade.ui.plain_text import set_markdown

# The document is laid out on an A4 page at 96 px per inch, so its point sizes
# come out at the same size on paper.
PAGE_PX = QSizeF(794, 1123)
MARGIN_PX = 57  # 15 mm
TEXT_PT = 10
CODE_PT = 9


def export_session(session_dir: Path, out: Path) -> Path:
    """Write the session to `out`: Markdown for .md, otherwise PDF."""
    out = Path(out)
    if out.suffix.lower() == ".md":
        out.write_text(session_markdown(session_dir), encoding="utf-8", newline="\n")
    else:
        write_pdf(session_dir, out)
    return out


def session_document(session_dir: Path) -> QTextDocument:
    d = Path(session_dir)
    doc = QTextDocument()
    doc.setDocumentMargin(MARGIN_PX)
    doc.setPageSize(PAGE_PX)
    font = QFont(doc.defaultFont())
    font.setPointSize(TEXT_PT)
    doc.setDefaultFont(font)
    set_markdown(doc, session_markdown(d, embed_images=False))
    for png in d.glob("hint-*.png"):  # after the Markdown: setting it clears the resources
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(png.name), QImage(str(png)))
    style_code_blocks(doc, CODE_PT)
    _fit_images(doc, PAGE_PX.width() - 2 * MARGIN_PX)
    return doc


def write_pdf(session_dir: Path, out: Path) -> None:
    doc = session_document(session_dir)
    writer = QPdfWriter(str(out))
    writer.setTitle(title(session_dir))
    writer.setCreator("Shade")
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)  # the document has its own
    doc.print_(writer)
    del writer  # closes the file
    if not out.is_file() or out.stat().st_size == 0:
        raise OSError(f"could not write {out}")  # Qt does not raise on its own


def _fit_images(doc: QTextDocument, width: float) -> None:
    """Screenshots wider than the page are scaled down to its width."""
    wide = []  # (position, length, format): changed after the walk, not during it
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            frag = it.fragment()
            if frag.charFormat().isImageFormat():
                fmt = frag.charFormat().toImageFormat()
                image = doc.resource(QTextDocument.ResourceType.ImageResource, QUrl(fmt.name()))
                if isinstance(image, QImage) and image.width() > width:
                    fmt.setWidth(width)
                    fmt.setHeight(image.height() * width / image.width())
                    wide.append((frag.position(), frag.length(), fmt))
            it += 1
        block = block.next()
    for pos, length, fmt in wide:
        cursor = QTextCursor(doc)
        cursor.setPosition(pos)
        cursor.setPosition(pos + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.setCharFormat(fmt)
