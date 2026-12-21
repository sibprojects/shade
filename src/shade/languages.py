"""The language of the call: what the speech model listens for and what the answers are in."""

from __future__ import annotations

import re

AUTO = "auto"  # the speech model guesses each phrase's language

# Whisper code -> name, in the order shown in Settings.
LANGUAGES = {
    "en": "English",
    AUTO: "Detect automatically",
    "ar": "Arabic",
    "zh": "Chinese",
    "cs": "Czech",
    "nl": "Dutch",
    "fr": "French",
    "de": "German",
    "hi": "Hindi",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "pl": "Polish",
    "pt": "Portuguese",
    "ru": "Russian",
    "es": "Spanish",
    "sv": "Swedish",
    "tr": "Turkish",
    "uk": "Ukrainian",
}

# English-only speech models -> a multilingual one of about the same size.
_MULTILINGUAL = {
    "tiny.en": "tiny",
    "base.en": "base",
    "small.en": "small",
    "medium.en": "medium",
    "distil-small.en": "small",
    "distil-medium.en": "medium",
    "distil-large-v2": "large-v3-turbo",
    "distil-large-v3": "large-v3-turbo",
    "distil-large-v3.5": "large-v3-turbo",
}


# Written without spaces between words.
NO_SPACES = ("zh", "ja")
_NO_SPACE_CHARS = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿]")


def word_count(text: str) -> int:
    """Words in a line; Chinese and Japanese characters count about two to a word."""
    count = 0
    for token in text.split():
        chars = len(_NO_SPACE_CHARS.findall(token))
        count += max(1, (chars + 1) // 2) if chars else 1
    return count


def known(code: str) -> str:
    """The code itself if Shade knows it, else English."""
    return code if code in LANGUAGES else "en"


def whisper_language(code: str) -> str | None:
    """What to tell the speech model: a language, or None to let it detect."""
    code = known(code)
    return None if code == AUTO else code


def speech_model_for(model: str, code: str) -> str:
    """English-only speech models cannot hear other languages: use the multilingual one."""
    return model if known(code) == "en" else _MULTILINGUAL.get(model, model)


def answer_language(code: str) -> str:
    """How the prompts name the language of the answers."""
    code = known(code)
    return "the language of the call" if code == AUTO else LANGUAGES[code]
