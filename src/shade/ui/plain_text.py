"""Markdown answer -> plain text for the clipboard: easy to paste anywhere.

Parsed with the same Qt Markdown parser that renders the answer, so the copy
matches what is on screen; only list markers, link URLs, table rows and
paragraph breaks need putting back.
"""

from __future__ import annotations

from PySide6.QtGui import QTextBlock, QTextBlockFormat, QTextCursor, QTextDocument, QTextFormat, QTextListFormat

_BULLETS = {QTextListFormat.Style.ListDisc, QTextListFormat.Style.ListCircle, QTextListFormat.Style.ListSquare}
_TASKS = {QTextBlockFormat.MarkerType.Checked: "[x] ", QTextBlockFormat.MarkerType.Unchecked: "[ ] "}
_OBJECT = chr(0xFFFC)  # an image's placeholder character


def _inline(block: QTextBlock) -> str:
    parts = []
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        text, href = frag.text().replace(_OBJECT, ""), frag.charFormat().anchorHref()
        parts.append(f"{text} ({href})" if href and href != text else text)
        it += 1
    return "".join(parts)


def _line(block: QTextBlock) -> str:
    text = _inline(block)
    if (lst := block.textList()) is not None:
        fmt = lst.format()
        mark = "-" if fmt.style() in _BULLETS else lst.itemText(block)
        task = _TASKS.get(block.blockFormat().marker(), "")
        text = "  " * (fmt.indent() - 1) + f"{mark} {task}{text}"
    return text


def is_code(block: QTextBlock) -> bool:
    """A line of a fenced or indented code block (both carry a code language, maybe empty)."""
    return block.blockFormat().hasProperty(QTextFormat.Property.BlockCodeLanguage)


def _kind(block: QTextBlock) -> str:
    if (lst := block.textList()) is not None:
        # The first item of a top-level list starts a new list (after a paragraph or another list).
        return "list-start" if lst.format().indent() == 1 and lst.itemNumber(block) == 0 else "list"
    return "code" if is_code(block) else "text"


def _cell_text(cell) -> str:
    parts, it = [], cell.begin()
    while not it.atEnd():
        parts.append(_inline(it.currentBlock()))
        it += 1
    # md4c keeps the backslash of an escaped pipe inside table cells.
    return " ".join(parts).replace("\\|", "|")


def markdown_to_plain(markdown: str) -> str:
    """Lines of one list or one code block stay together; other blocks get a blank line between."""
    doc = QTextDocument()
    doc.setMarkdown(markdown)
    out: list[str] = []
    prev = ""
    block = doc.begin()
    while block.isValid():
        if (table := QTextCursor(block).currentTable()) is not None:
            kind = "table"
            lines = ["\t".join(_cell_text(table.cellAt(r, c)) for c in range(table.columns()))
                     for r in range(table.rows())]
            block = doc.findBlock(table.lastPosition() + 1)
        else:
            kind = _kind(block)
            line = _line(block)
            lines = [line if kind == "code" else line.rstrip()]
            block = block.next()
            if kind == "text" and not line.strip():
                continue  # rules and empty paragraphs
        same_block = kind == prev == "code" or (kind == "list" and prev.startswith("list"))
        if out and not same_block:
            out.append("")
        out.extend(lines)
        prev = kind
    return "\n".join(out)
