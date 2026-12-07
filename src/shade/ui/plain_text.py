"""Markdown answer -> plain text for the clipboard: easy to paste anywhere.

Parsed with the same Qt Markdown parser that renders the answer, so the copy
matches what is on screen; only list markers, link URLs, table rows and
paragraph breaks need putting back.
"""

from __future__ import annotations

from PySide6.QtGui import QTextBlock, QTextBlockFormat, QTextCursor, QTextDocument, QTextFormat, QTextListFormat

# GitHub Markdown without raw HTML: answers often say List<String> or <T> outside
# backticks, and as HTML those (and all text after them) would vanish.
MARKDOWN_FEATURES = (QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                     | QTextDocument.MarkdownFeature.MarkdownNoHTML)

_BULLETS = {QTextListFormat.Style.ListDisc, QTextListFormat.Style.ListCircle, QTextListFormat.Style.ListSquare}
_TASKS = {QTextBlockFormat.MarkerType.Checked: "[x] ", QTextBlockFormat.MarkerType.Unchecked: "[ ] "}
_OBJECT = chr(0xFFFC)  # an image's placeholder character


def set_markdown(doc: QTextDocument, markdown: str) -> None:
    doc.setMarkdown(markdown, MARKDOWN_FEATURES)


def code_key(block: QTextBlock) -> tuple[str, bool] | None:
    """(language, fenced) for a line of a fenced or indented code block, else None.
    Neighbouring lines with the same key are one code block."""
    fmt = block.blockFormat()
    if not fmt.hasProperty(QTextFormat.Property.BlockCodeLanguage):
        return None
    return fmt.stringProperty(QTextFormat.Property.BlockCodeLanguage), fmt.hasProperty(
        QTextFormat.Property.BlockCodeFence)


def is_code(block: QTextBlock) -> bool:
    return code_key(block) is not None


def _inline(block: QTextBlock) -> str:
    """The block's text; a link's URL once after its whole text, unless the text is the URL."""
    parts: list[str] = []
    link_text, href = "", ""

    def close_link() -> None:
        if href and link_text not in (href, href.removeprefix("mailto:")):
            parts.append(f" ({href})")

    code = is_code(block)
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        text = frag.text().replace(_OBJECT, "")
        if not code:
            text = text.replace("\xa0", " ")
        frag_href = frag.charFormat().anchorHref()
        if frag_href != href:
            close_link()
            link_text, href = "", frag_href
        link_text += text
        parts.append(text)
        it += 1
    close_link()
    return "".join(parts)


def _line(block: QTextBlock) -> str:
    text = _inline(block)
    if (lst := block.textList()) is not None:
        fmt = lst.format()
        mark = "-" if fmt.style() in _BULLETS else lst.itemText(block)
        task = _TASKS.get(block.blockFormat().marker(), "")
        text = "  " * (fmt.indent() - 1) + f"{mark} {task}{text}"
    elif indent := block.blockFormat().indent():
        text = "   " * indent + text  # a further paragraph of a list item
    return text


def _kind(block: QTextBlock, prev: str) -> str:
    if (lst := block.textList()) is not None:
        # The first item of a top-level list starts a new list (after a paragraph or another list).
        return "list-start" if lst.format().indent() == 1 and lst.itemNumber(block) == 0 else "list"
    if (key := code_key(block)) is not None:
        return f"code:{key}"
    if block.blockFormat().indent() and prev.startswith("list"):
        return "list"
    return "text"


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
    set_markdown(doc, markdown)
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
            kind = _kind(block, prev)
            line = _line(block)
            lines = [line if kind.startswith("code") else line.rstrip()]
            block = block.next()
            if kind == "text" and not line.strip():
                continue  # rules and empty paragraphs
        same_block = (kind == prev and kind.startswith("code")) or (kind == "list" and prev.startswith("list"))
        if not same_block:
            while out and not out[-1].strip():
                out.pop()  # blank lines at the end of a code block
            if out:
                out.append("")
        out.extend(lines)
        prev = kind
    return "\n".join(out).rstrip()
