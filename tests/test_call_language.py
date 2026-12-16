"""The call language: speech model, answers and call notes follow it; English stays as it was."""

import numpy as np

from shade.config import Settings, load_settings, save_settings, stt_config
from shade.languages import LANGUAGES, answer_language, known, speech_model_for, whisper_language
from shade.models import Utterance
from shade.notes import NOTES_RULES, notes_rules
from shade.prompt import ANSWER_RULES, answer_rules, build_system
from shade.stt import SttWorker, build_stt_prompt, is_junk
from shade.ui.settings_dialog import SettingsDialog

PROFILE = "## This call\n- Backend interview at Acme, Kafka and Postgres\n"


def test_english_is_the_default_and_unknown_codes_fall_back_to_it(tmp_path):
    assert Settings().call_language == "en"
    path = tmp_path / "settings.toml"
    save_settings(Settings(call_language="ru"), path)
    assert load_settings(path).call_language == "ru"
    assert known("xx") == "en" and whisper_language("xx") == "en"
    assert answer_language("xx") == "English"


def test_auto_lets_whisper_detect():
    assert whisper_language("auto") is None
    assert whisper_language("es") == "es"
    assert answer_language("auto") == "the language of the call"


def test_no_language_without_spaces_between_words():
    assert "zh" not in LANGUAGES and "ja" not in LANGUAGES  # questions are found by word count


def test_english_only_speech_models_are_swapped_for_other_languages():
    assert speech_model_for("small.en", "en") == "small.en"
    assert speech_model_for("small.en", "ru") == "small"
    assert speech_model_for("distil-large-v3", "auto") == "large-v3-turbo"
    assert speech_model_for("large-v3", "de") == "large-v3"
    assert stt_config(Settings(call_language="ru", stt_model="distil-large-v3")) == ("large-v3-turbo", "float16")
    assert stt_config(Settings(stt_model="distil-large-v3")) == ("distil-large-v3", "float16")


def test_english_answer_rules_are_unchanged():
    assert answer_rules("en") == ANSWER_RULES
    assert "natural spoken English" in ANSWER_RULES and "English only." in ANSWER_RULES


def test_answers_in_the_call_language_even_over_an_english_profile():
    rules = answer_rules("ru")
    assert "natural spoken Russian" in rules
    assert "Write in Russian only, even where the profile says English" in rules
    assert "English only." not in rules
    assert build_system(PROFILE, "ru").startswith(rules)
    assert "the language of the call" in answer_rules("auto")


def test_call_notes_in_the_call_language_with_the_same_headings():
    assert "English only." in NOTES_RULES and notes_rules("en") == NOTES_RULES
    rules = notes_rules("es")
    assert "Write in Spanish only" in rules
    assert "## Questions" in rules and "keep the headings as they are" in rules
    assert "{only}" not in rules


def test_stt_prompt_drops_the_english_profile_topic_in_other_languages():
    recent = [Utterance("them", "Расскажите про Kafka", 1, 2)]
    assert build_stt_prompt(PROFILE, recent).startswith("Backend interview at Acme")
    assert build_stt_prompt(PROFILE, recent, "ru") == "Расскажите про Kafka"
    assert build_stt_prompt(PROFILE, [], "ru") is None


def test_worker_passes_the_language_to_the_speech_model():
    calls = []

    class Fake:
        def transcribe(self, audio, prompt=None, language="en"):
            calls.append(language)
            return "Привет, расскажите о себе"

    got = []
    w = SttWorker(Fake(), got.append, language="ru")
    w.submit("them", np.zeros(1600, dtype=np.float32), 0.0, 1.0)
    w.stop()
    assert calls == ["ru"] and got[0].text == "Привет, расскажите о себе"


def test_english_worker_calls_the_speech_model_as_before():
    class OldFake:  # no language argument at all
        def transcribe(self, audio):
            return "Hello there"

    got = []
    w = SttWorker(OldFake(), got.append)
    w.submit("them", np.zeros(1600, dtype=np.float32), 0.0, 1.0)
    w.stop()
    assert got[0].text == "Hello there"


def test_whisper_silence_phrases_in_other_languages_are_dropped():
    assert is_junk("Продолжение следует...")
    assert is_junk("Субтитры сделал DimaTorzok")
    assert is_junk("Sous-titres réalisés par la communauté d'Amara.org")
    assert not is_junk("Продолжение следует после обеда, а пока расскажите о себе")


def test_settings_dialog_picks_the_language(qtbot):
    d = SettingsDialog(Settings(call_language="ru"), {"mic": [], "loopback": []})
    qtbot.addWidget(d)
    assert d.call_language.currentText() == "Russian"
    assert d.tabs.widget(2).isAncestorOf(d.call_language)
    d.call_language.setCurrentIndex(d.call_language.findData("auto"))
    assert d.result_settings().call_language == "auto"
    assert d.call_language.itemText(0) == "English"
