"""Search in the History tab: only the matching answers, the words marked."""

from shade.models import HintDelta, HintDone, HintStarted, Usage
from shade.ui.hint_view import HintView, matches, search_words


def _answer(v, n, question, answer):
    v.handle(HintStarted(n, "hotkey", question))
    v.handle(HintDelta(n, answer))
    v.handle(HintDone(n, "m", Usage(1, 1), 0.0, 0.0))


def _view(qtbot):
    v = HintView()
    qtbot.addWidget(v)
    _answer(v, 1, "What is a deadlock?", "Two threads wait for each other's **lock**.")
    _answer(v, 2, "Tell me about Kafka", "A log of events; consumers read at their own pace.")
    _answer(v, 3, "Kafka vs RabbitMQ?", "Kafka keeps the log; RabbitMQ deletes after delivery.")
    return v


def test_search_shows_only_matching_entries(qtbot):
    v = _view(qtbot)
    v.history_search.setText("kafka")
    text = v.history_text()
    assert "Tell me about Kafka" in text and "Kafka vs RabbitMQ?" in text
    assert "deadlock" not in text
    assert v.history_found_text() == "2 of 3"


def test_every_word_must_match_in_any_order_and_case(qtbot):
    v = _view(qtbot)
    v.history_search.setText("  RABBITMQ   kafka ")
    assert "Kafka vs RabbitMQ?" in v.history_text()
    assert "Tell me about Kafka" not in v.history_text()
    assert v.history_found_text() == "1 of 3"


def test_markdown_marks_do_not_hide_a_match(qtbot):
    v = _view(qtbot)
    v.history_search.setText("other's lock")
    assert "deadlock" in v.history_text()


def test_nothing_found_and_clearing_shows_all_again(qtbot):
    v = _view(qtbot)
    v.history_search.setText("postgres")
    assert v.history_text().strip() == ""
    assert v.history_found_text() == "0 of 3"
    v.history_search.clear()
    assert all(q in v.history_text() for q in ("deadlock", "Tell me about Kafka", "RabbitMQ"))
    assert v.history_found_text() == ""


def test_found_words_are_marked(qtbot):
    v = _view(qtbot)
    v.history_search.setText("kafka")
    marked = {s.cursor.selectedText().lower() for s in v._history_view.extraSelections()}
    assert marked == {"kafka"}
    assert len(v._history_view.extraSelections()) == 3  # two questions and one answer


def test_new_answers_follow_the_search(qtbot):
    v = _view(qtbot)
    v.history_search.setText("kafka")
    _answer(v, 4, "What is Redis?", "An in-memory store.")
    assert "Redis" not in v.history_text()
    assert v.history_found_text() == "2 of 4"
    _answer(v, 5, "Kafka partitions?", "Ordered within a partition.")
    assert "Kafka partitions?" in v.history_text()
    assert v.history_found_text() == "3 of 5"


def test_matching_rules():
    assert search_words(" A  b ") == ["a", "b"]
    assert matches("**Q:** x\n\n`Foo` bar", ["foo", "bar"])
    assert not matches("**Q:** x", ["y"])


def test_history_tab_holds_the_search(qtbot):
    v = HintView()
    qtbot.addWidget(v)
    history_tab = v.tabs.widget(1)
    assert history_tab.isAncestorOf(v.history_search)
    assert history_tab.isAncestorOf(v._history_view)
    assert v.history_search.placeholderText() == "Search history"
