"""A session exported to one file: Markdown with the screenshots inside, or PDF."""

import base64
from datetime import datetime

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage

from shade.export import session_markdown, title
from shade.models import HintRequest, Timing, Usage, Utterance
from shade.session import SessionWriter
from shade.ui.app import ShadeApp, export_path
from shade.ui.session_export import MARGIN_PX, PAGE_PX, export_session, session_document

STARTED = datetime(2026, 11, 9, 14, 5)


def _png(width, height=40):
    img = QImage(width, height, QImage.Format.Format_RGB32)
    img.fill(QColor("#3366cc"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def _session(tmp_path, screenshot_width=1600, notes=True):
    w = SessionWriter(tmp_path / "sessions", "Job Interview", STARTED)
    them = Utterance("them", "Why Kafka over RabbitMQ?", 65.0, 68.0)
    w.write_utterance(them)
    w.write_utterance(Utterance("me", "It keeps the log.", 70.0, 72.0))
    timing = Timing(requested=69.0, speech_end=68.0, text_ready=68.6, stt_s=0.4, first_token=70.1, done=71.0)
    req = HintRequest(1, "auto", "Why Kafka over RabbitMQ?", [them], timing=timing)
    w.write_hint(req, "Kafka **keeps** the log:\n\n```python\nconsumer.seek(0)\n```", "m", Usage(1, 1), 0.001, 0.001)
    shot = HintRequest(2, "screenshot", "", [them], _png(screenshot_width))
    w.write_hint(shot, "Use a set.", "m", Usage(1, 1), 0.001, 0.002)
    w.close()
    if notes:
        (w.dir / "notes.md").write_text("# Call notes\n\n## Summary\n- Talked about Kafka.\n", encoding="utf-8")
    return w.dir


def test_markdown_has_every_part_in_order(tmp_path):
    md = session_markdown(_session(tmp_path))
    assert md.startswith("# Shade session — Job Interview — 2026-11-09 14:05\n")
    order = ["## Call notes", "### Summary", "## Latency", "## Transcript", "## Hints", "### [01:08] #1 (auto)"]
    positions = [md.index(h) for h in order]
    assert positions == sorted(positions)
    assert "# Transcript —" not in md and "# Hints —" not in md  # the files' own titles are dropped


def test_transcript_lines_stay_apart(tmp_path):
    md = session_markdown(_session(tmp_path))
    assert "[01:05] Them: Why Kafka over RabbitMQ?\n\n[01:10] Me: It keeps the log." in md


def test_per_hint_latency_lines_are_left_out(tmp_path):
    d = _session(tmp_path)
    assert "_latency:" in (d / "hints.md").read_text(encoding="utf-8")
    md = session_markdown(d)
    assert "_latency:" not in md
    assert "time to first words" in md  # the summary stays


def test_screenshots_go_inside_the_markdown(tmp_path):
    d = _session(tmp_path)
    md = session_markdown(d)
    data = base64.b64encode((d / "hint-2.png").read_bytes()).decode("ascii")
    assert f"![screenshot](data:image/png;base64,{data})" in md
    assert "(hint-2.png)" in session_markdown(d, embed_images=False)


def test_session_without_notes_or_hints(tmp_path):
    w = SessionWriter(tmp_path, "Demo", STARTED)
    w.close()
    md = session_markdown(w.dir)
    assert "## Call notes" not in md and "## Latency" not in md
    assert "## Transcript\n\n(empty)" in md and "## Hints\n\n(none)" in md
    assert title(tmp_path / "2026-01-01_10-00_x") == "Shade session — 2026-01-01_10-00_x"


def test_export_markdown_file(tmp_path):
    d = _session(tmp_path)
    out = export_session(d, tmp_path / "call.md")
    assert out.read_text(encoding="utf-8") == session_markdown(d)


def test_export_pdf_file(tmp_path, qapp):
    out = export_session(_session(tmp_path), tmp_path / "call.pdf")
    data = out.read_bytes()
    assert data.startswith(b"%PDF")
    assert b"Shade session" in data  # the PDF's title


def test_pdf_shows_the_screenshot_scaled_to_the_page(tmp_path, qapp):
    doc = session_document(_session(tmp_path, screenshot_width=1600))
    widths = []
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            if fmt.isImageFormat():
                widths.append(fmt.toImageFormat().width())
            it += 1
        block = block.next()
    assert widths == [PAGE_PX.width() - 2 * MARGIN_PX]
    assert "Kafka keeps the log" in doc.toPlainText()
    assert "consumer.seek(0)" in doc.toPlainText()


def test_small_screenshot_keeps_its_size(tmp_path, qapp):
    doc = session_document(_session(tmp_path, screenshot_width=200))
    assert "consumer" in doc.toPlainText()
    block = doc.begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            if fmt.isImageFormat():
                assert fmt.toImageFormat().width() == 0  # natural size
            it += 1
        block = block.next()


def test_export_path_adds_the_chosen_type():
    assert export_path("C:/x/call", "PDF (*.pdf)").name == "call.pdf"
    assert export_path("C:/x/call", "Markdown (*.md)").name == "call.md"
    assert export_path("C:/x/call.MD", "PDF (*.pdf)").name == "call.MD"
    assert export_path("C:/x/2026-11-09_14-05_job", "PDF (*.pdf)").name == "2026-11-09_14-05_job.pdf"


class _App:
    def __init__(self):
        self.messages = []

    def notify(self, message, open_on_click=None):
        self.messages.append((message, open_on_click))


def test_app_reports_the_export_and_opens_it_on_click(tmp_path, qapp):
    app = _App()
    out = tmp_path / "call.pdf"
    ShadeApp.export_session_to(app, _session(tmp_path), out)
    assert app.messages == [("Exported: call.pdf. Click to open.", out)]


def test_app_reports_a_failed_export(tmp_path, qapp):
    app = _App()
    ShadeApp.export_session_to(app, _session(tmp_path), tmp_path / "no-such-dir" / "call.md")
    assert app.messages[0][0].startswith("Export failed:")
    assert app.messages[0][1] is None


def test_app_reports_a_failed_pdf_export(tmp_path, qapp):
    app = _App()
    ShadeApp.export_session_to(app, _session(tmp_path), tmp_path / "no-such-dir" / "call.pdf")
    assert app.messages[0][0].startswith("Export failed:")


def test_each_hint_part_is_its_own_paragraph(tmp_path):
    md = session_markdown(_session(tmp_path), embed_images=False)
    assert "**Q:** Why Kafka over RabbitMQ?\n\nKafka **keeps** the log:" in md
    assert "**Q:** (screenshot)\n\n![screenshot](hint-2.png)\n\nUse a set.\n\n*tokens in/out: 1/1" in md
    assert "_tokens" not in md


def test_long_call_runs_over_several_pages(tmp_path, qapp):
    w = SessionWriter(tmp_path, "Demo", STARTED)
    for i in range(300):
        w.write_utterance(Utterance("them" if i % 2 else "me", f"phrase number {i}", i, i + 1))
    w.close()
    assert session_document(w.dir).pageCount() > 3
    assert export_session(w.dir, tmp_path / "long.pdf").read_bytes().startswith(b"%PDF")
