"""Markdown answer -> plain text for the clipboard: easy to paste anywhere."""

from __future__ import annotations

import re

_FENCE = re.compile(r"^\s*(```|~~~)")
_RULE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
_QUOTE = re.compile(r"^\s{0,3}>\s?")
_BULLET = re.compile(r"^(\s*)[*+-]\s+")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")

# Escaped characters are swapped for placeholders so the rules below skip them.
_ESC = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|~>])")
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)[^)]*\)")
_AUTOLINK = re.compile(r"<((?:https?|mailto):[^>\s]+)>")
_CODE = re.compile(r"(`+)(.+?)\1")
_INLINE = [
    re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"),
    re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"),
    re.compile(r"~~(?=\S)(.+?)(?<=\S)~~"),
    re.compile(r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])"),
    re.compile(r"(?<!\w)_(?=\S)([^_]+?)(?<=\S)_(?!\w)"),
]


def _inline(text: str) -> str:
    escaped: list[str] = []

    def keep(m: re.Match[str]) -> str:
        escaped.append(m.group(1))
        return f"\x00{len(escaped) - 1}\x00"

    text = _ESC.sub(keep, text)
    codes: list[str] = []

    def code(m: re.Match[str]) -> str:
        codes.append(m.group(2).strip())
        return f"\x01{len(codes) - 1}\x01"

    text = _CODE.sub(code, text)
    text = _IMAGE.sub(r"\1", text)
    text = _LINK.sub(lambda m: m.group(1) if m.group(1) == m.group(2) else f"{m.group(1)} ({m.group(2)})", text)
    text = _AUTOLINK.sub(r"\1", text)
    for rule in _INLINE:
        text = rule.sub(r"\1", text)
    text = re.sub(r"\x01(\d+)\x01", lambda m: codes[int(m.group(1))], text)
    return re.sub(r"\x00(\d+)\x00", lambda m: escaped[int(m.group(1))], text)


def _table_row(line: str) -> str:
    cells = line.strip().strip("|").split("|")
    return "\t".join(_inline(c.strip()) for c in cells)


def markdown_to_plain(markdown: str) -> str:
    out: list[str] = []
    in_code = False
    for line in markdown.splitlines():
        if _FENCE.match(line):
            in_code = not in_code
            continue
        if in_code:
            out.append(line)
            continue
        if "|" in line and _TABLE_SEP.match(line):
            continue
        if _RULE.match(line):
            continue
        while _QUOTE.match(line):
            line = _QUOTE.sub("", line, count=1)
        if m := _HEADING.match(line):
            line = m.group(1)
        if line.strip().startswith("|") and line.strip().endswith("|"):
            out.append(_table_row(line))
            continue
        line = _BULLET.sub(r"\1- ", line)
        out.append(_inline(line).rstrip())
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip("\n")
