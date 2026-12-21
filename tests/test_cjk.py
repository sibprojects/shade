from types import SimpleNamespace

import pytest

from shade.detect import RuleDetector
from shade.languages import word_count
from shade.models import Utterance
from shade.rules import looks_like_question
from shade.stt import Transcriber, is_junk


def test_word_count_with_and_without_spaces():
    assert word_count("What is a closure?") == 4
    assert word_count("你能解释一下什么是闭包吗？") == 6  # 12 characters and a "？"
    assert word_count("好") == 1
    assert word_count("クロージャとは何ですか？") == 6
    assert word_count("Redis 和 Kafka 有什么区别") == 1 + 1 + 1 + 3  # mixed: words and characters


def _them(text):
    return Utterance(source="them", text=text, start=0.0, end=1.0)


def test_chinese_question_is_found_by_the_rules():
    d = RuleDetector()
    assert d.check(_them("你能解释一下什么是闭包吗？"), []) == "你能解释一下什么是闭包吗？"
    assert d.check(_them("好的？"), []) is None  # too short, like "Okay?"


def test_full_width_question_mark_counts():
    assert looks_like_question("クロージャとは何ですか？")


@pytest.mark.parametrize(
    "text",
    [
        "优优独播剧场——YoYo Television Series Exclusive",
        "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目",
        "字幕志愿者 杨茜茜",
        "中文字幕志愿者 杨栋梁",
        "感谢观看",
        "作詞・曲・編曲 李宗盛",
        "未经许可,不得翻唱或使用",
        "ご視聴ありがとうございました",
        "ご視聴ありがとうございました。",
    ],
)
def test_chinese_and_japanese_hallucinations_are_junk(text):
    assert is_junk(text)


@pytest.mark.parametrize("text", ["你能解释一下什么是闭包吗？", "我在上一家公司做了三年后端开发。", "はい、そうです。"])
def test_real_lines_are_kept(text):
    assert not is_junk(text)


def _transcriber(segments, language):
    t = Transcriber.__new__(Transcriber)
    t.model = SimpleNamespace(transcribe=lambda audio, **kw: (iter(segments), SimpleNamespace(language=language)))
    return t


def _seg(text, logprob):
    return SimpleNamespace(text=text, avg_logprob=logprob)


def test_unsure_chinese_is_dropped_as_noise():
    t = _transcriber([_seg("你能解释一下", -0.3), _seg("放入冰箱", -1.7)], "zh")
    assert t.transcribe(None, language="zh") == "你能解释一下"


def test_chinese_detected_automatically_is_filtered_too():
    t = _transcriber([_seg("泡泡的泡泡", -1.67)], "zh")
    assert t.transcribe(None, language="auto") == ""


def test_chinese_parts_are_joined_without_spaces():
    t = _transcriber([_seg("你好，", -0.2), _seg("我叫小王。", -0.3)], "zh")
    assert t.transcribe(None, language="zh") == "你好，我叫小王。"


def test_other_languages_keep_unsure_lines():
    t = _transcriber([_seg("Could you", -0.2), _seg("repeat that", -1.4)], "en")
    assert t.transcribe(None) == "Could you repeat that"
