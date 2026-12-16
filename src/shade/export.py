"""One session folder -> one Markdown document, for reading the call over afterwards.

In order: the call notes (if written), the latency summary, the transcript and
the hints with their screenshots. The PDF is made from the same Markdown
(shade.ui.session_export).
"""

from __future__ import annotations

import base64
import re
from pathlib import Path

_TITLE = re.compile(r"^# (Transcript|Hints) — (.*)$", re.MULTILINE)
_HEADING = re.compile(r"^(#{1,5}) ", re.MULTILINE)
_LATENCY_LINE = re.compile(r"^_latency: .*\n", re.MULTILINE)
_IMAGE = re.compile(r"!\[([^\]]*)\]\((hint-\d+\.png)\)")
_QUESTION = re.compile(r"^\*\*Q:\*\* ?(.*)\n", re.MULTILINE)
_IMAGE_LINE = re.compile(r"^(!\[[^\]]*\]\(hint-\d+\.png\))\n", re.MULTILINE)
_COST_LINE = re.compile(r"\n_(tokens in/out: .*)_$", re.MULTILINE)


def _paragraphs(hints: str) -> str:
    """hints.md puts the question, the screenshot, the answer and the cost on
    neighbouring lines; as Markdown they would run into one paragraph."""
    hints = _QUESTION.sub(lambda m: f"**Q:** {m.group(1).strip() or '(screenshot)'}\n\n", hints)
    hints = _IMAGE_LINE.sub(r"\1\n\n", hints)
    # Italic with "*": Qt shows "_text_" underlined.
    return _COST_LINE.sub(r"\n\n*\1*", hints)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def _body(text: str) -> str:
    """The file without its own "# ..." title line."""
    return _TITLE.sub("", text, count=1).strip()


def _demote(text: str) -> str:
    """One heading level down, so every part sits under its own "##" heading."""
    return _HEADING.sub(r"#\1 ", text)


def title(session_dir: Path) -> str:
    d = Path(session_dir)
    for name in ("transcript.md", "hints.md"):
        m = _TITLE.search(_read(d / name))
        if m:
            return f"Shade session — {m.group(2)}"
    return f"Shade session — {d.name}"


def session_markdown(session_dir: Path, embed_images: bool = True) -> str:
    """The whole session as Markdown. Screenshots are put inside the text
    (embed_images) so the file stands alone; otherwise they stay links to the
    PNG files next to it."""
    d = Path(session_dir)
    parts = [f"# {title(d)}"]
    notes = _read(d / "notes.md").strip()
    if notes:
        parts.append(_demote(notes))
    latency = _read(d / "latency.md").strip()
    if latency:
        parts.append(_demote(latency))
    transcript = _body(_read(d / "transcript.md"))
    # One paragraph per line: in Markdown neighbouring lines would run together.
    lines = [line for line in transcript.splitlines() if line.strip()]
    parts.append("## Transcript\n\n" + ("\n\n".join(lines) or "(empty)"))
    hints = _paragraphs(_LATENCY_LINE.sub("", _body(_read(d / "hints.md")))).strip()
    if embed_images:
        hints = _IMAGE.sub(lambda m: _embedded(d, m), hints)
    parts.append("## Hints\n\n" + (_demote(hints) or "(none)"))
    return "\n\n".join(parts) + "\n"


def _embedded(d: Path, m: re.Match) -> str:
    png = d / m.group(2)
    if not png.is_file():
        return m.group(0)
    data = base64.b64encode(png.read_bytes()).decode("ascii")
    return f"![{m.group(1)}](data:image/png;base64,{data})"
