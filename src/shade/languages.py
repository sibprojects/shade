"""The language of the call: what the speech model listens for and what the answers are in.

Languages that do not separate words with spaces (Chinese, Japanese) are left
out: question detection counts words.
"""

from __future__ import annotations

AUTO = "auto"  # the speech model guesses each phrase's language

# Whisper code -> name, in the order shown in Settings.
LANGUAGES = {
    "en": "English",
    AUTO: "Detect automatically",
    "ar": "Arabic",
    "cs": "Czech",
    "nl": "Dutch",
    "fr": "French",
    "de": "German",
    "hi": "Hindi",
    "it": "Italian",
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
