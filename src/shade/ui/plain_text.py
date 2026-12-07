"""Markdown answer -> plain text for the clipboard: easy to paste anywhere.

Parsed with the same Qt Markdown parser that renders the answer, so the copy
matches what is on screen; only list markers, link URLs, table rows and
paragraph breaks need putting back.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import groupby

from PySide6.QtGui import (QTextBlock, QTextBlockFormat, QTextCursor, QTextDocument, QTextFormat, QTextFragment,
                           QTextListFormat)

# GitHub Markdown without raw HTML: answers often say List<String> or <T> outside
# backticks, and as HTML those (and all text after them) would vanish.
MARKDOWN_FEATURES = (QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                     | QTextDocument.MarkdownFeature.MarkdownNoHTML)

_BULLETS = {QTextListFormat.Style.ListDisc, QTextListFormat.Style.ListCircle, QTextListFormat.Style.ListSquare}
_TASKS = {QTextBlockFormat.MarkerType.Checked: "[x] ", QTextBlockFormat.MarkerType.Unchecked: "[ ] "}
_OBJECT = chr(0xFFFC)  # an image's placeholder character
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:(//)?", re.IGNORECASE)


def set_markdown(doc: QTextDocument, markdown: str) -> None:
    doc.setMarkdown(markdown, MARKDOWN_FEATURES)
    if "\\|" in markdown:
        # md4c keeps the backslash of an escaped pipe in table-cell code spans.
        cursor = doc.find("\\|")
        while not cursor.isNull():
            if cursor.currentTable() is not None:
                cursor.insertText("|")
            cursor = doc.find("\\|", cursor)


def code_key(block: QTextBlock) -> tuple[str, bool] | None:
    """(language, fenced) for a line of a fenced or indented code block, else None."""
    fmt = block.blockFormat()
    if not fmt.hasProperty(QTextFormat.Property.BlockCodeLanguage):
        return None
    return fmt.stringProperty(QTextFormat.Property.BlockCodeLanguage), fmt.hasProperty(
        QTextFormat.Property.BlockCodeFence)


def code_runs(doc: QTextDocument) -> list[list[QTextBlock]]:
    """The code blocks: neighbouring code lines with the same key, without blank lines at the end."""
    runs: list[list[QTextBlock]] = []
    prev = None
    block = doc.begin()
    while block.isValid():
        if (key := code_key(block)) is not None:
            if key == prev:
                runs[-1].append(block)
            else:
                runs.append([block])
        prev = key
        block = block.next()
    for run in runs:
        while run and not run[-1].text().strip():
            run.pop()
    return [run for run in runs if run]


def _fragments(block: QTextBlock) -> Iterator[QTextFragment]:
    it = block.begin()
    while not it.atEnd():
        yield it.fragment()
        it += 1


def _inline(block: QTextBlock) -> str:
    """The block's text; a link's URL once after its whole text, unless the text is the URL."""
    code = code_key(block) is not None
    parts = []
    for href, frags in groupby(_fragments(block), lambda f: f.charFormat().anchorHref()):
        text = "".join(f.text() for f in frags).replace(_OBJECT, "")
        if not code:
            text = text.replace("\xa0", " ")
        parts.append(text)
        if href and text not in (href, _SCHEME.sub("", href)):
            parts.append(f" ({href})")
    return "".join(parts)


def _cell_text(cell) -> str:
    parts, it = [], cell.begin()
    while not it.atEnd():
        parts.append(_inline(it.currentBlock()))
        it += 1
    return " ".join(parts)


def markdown_to_plain(markdown: str) -> str:
    """Lines of one list or one code block stay together; other blocks get a blank line between."""
    doc = QTextDocument()
    set_markdown(doc, markdown)
    run_of = {b.blockNumber(): n for n, run in enumerate(code_runs(doc)) for b in run}
    text_col: dict[int, int] = {}  # list level -> column where its items' text starts
    out: list[str] = []
    prev = None  # "list", ("code", run number), or None for a block that stands alone
    block = doc.begin()
    while block.isValid():
        nxt, new_list = block.next(), False
        if (table := QTextCursor(block).currentTable()) is not None:
            kind = None
            lines = ["\t".join(_cell_text(table.cellAt(r, c)) for c in range(table.columns()))
                     for r in range(table.rows())]
            nxt = doc.findBlock(table.lastPosition() + 1)
        else:
            text = _inline(block)
            indent = block.blockFormat().indent()
            if (lst := block.textList()) is not None:
                kind, fmt = "list", lst.format()
                level = fmt.indent()
                new_list = level == 1 and lst.itemNumber(block) == 0
                mark = "-" if fmt.style() in _BULLETS else lst.itemText(block)
                prefix = "  " * (level - 1) + f"{mark} {_TASKS.get(block.blockFormat().marker(), '')}"
                text_col[level] = len(prefix)
                text = prefix + text
            elif code_key(block) is not None:
                kind = ("code", run_of.get(block.blockNumber()))
                if kind[1] is None:  # a blank line at the end of a code block
                    block, prev = nxt, None
                    continue
            elif indent and prev == "list":
                kind = "list"  # a further paragraph of a list item
                text = " " * text_col.get(indent, 3 * indent) + text
            else:
                kind = None
                if not text.strip():  # rules and empty paragraphs
                    block, prev = nxt, None
                    continue
            lines = [text if isinstance(kind, tuple) else text.rstrip()]
        if out and (new_list or kind is None or kind != prev):
            out.append("")
        out.extend(lines)
        prev = kind
        block = nxt
    return "\n".join(out)
