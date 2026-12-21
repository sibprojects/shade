"""User settings stored as TOML. API keys are never stored here."""

from __future__ import annotations

import copy
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from urllib.parse import urlparse

import tomli_w

from shade.languages import speech_model_for

DEFAULT_SETTINGS_PATH = Path("settings.toml")


def _preset(label, base_url, model, key_env, supports_images):
    return {
        "label": label,
        "base_url": base_url,
        "model": model,
        "detector_model": model,
        "key_env": key_env,
        "supports_images": supports_images,
    }


DEFAULT_PRESETS: dict[str, dict] = {
    "openai": _preset("OpenAI", "https://api.openai.com/v1", "gpt-5-mini", "OPENAI_API_KEY", True),
    "grok": _preset("Grok (xAI)", "https://api.x.ai/v1", "grok-4-fast", "XAI_API_KEY", True),
    "groq": _preset("Groq", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "GROQ_API_KEY", False),
    "deepseek": _preset("DeepSeek", "https://api.deepseek.com", "deepseek-chat", "DEEPSEEK_API_KEY", False),
    "gemini": _preset(
        "Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        "gemini-2.5-flash",
        "GEMINI_API_KEY",
        True,
    ),
    "local": _preset("Local model (this PC)", "http://localhost:11434/v1", "qwen2.5vl:7b", "", True),
    # Ollama on another computer in the home network: put its IP address here.
    "network": _preset("Local model (network PC)", "http://192.168.1.50:11434/v1", "gemma3:12b", "", True),
}

DEFAULT_HOTKEYS = {
    "ask": "<ctrl>+<alt>+a",
    "screenshot": "<ctrl>+<alt>+s",
    "toggle_view": "<ctrl>+<alt>+v",
    "toggle_overlay": "<ctrl>+<alt>+o",
    "toggle_window": "<ctrl>+<alt>+w",
    "click_through": "<ctrl>+<alt>+c",
    "dismiss": "<ctrl>+<alt>+d",
    "toggle_auto": "<ctrl>+<alt>+q",
    "shorter": "<ctrl>+<alt>+1",
    "more": "<ctrl>+<alt>+2",
    "code": "<ctrl>+<alt>+3",
    "followups": "<ctrl>+<alt>+4",
    "recap": "<ctrl>+<alt>+r",
}

DEFAULT_PRICES = {
    "claude-opus-5-5": [4.0, 20.0],
    "claude-sonnet-5-5": [2.0, 10.0],
    "claude-haiku-5-5": [0.10, 0.50],
}


@dataclass
class Settings:
    provider: str = "claude"
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "low"
    claude_detector_model: str = "claude-haiku-5-5"
    # Claude Code (subscription): the installed `claude` CLI with the user's own sign-in.
    cc_model: str = "claude-opus-5-5"
    cc_detector_model: str = "claude-haiku-5-5"
    cc_effort: str = "low"
    cc_path: str = ""  # empty: find `claude` automatically
    cc_auto: bool = True  # questions are found by rules, so only answers use the plan
    presets: dict[str, dict] = field(default_factory=lambda: copy.deepcopy(DEFAULT_PRESETS))
    fallback_provider: str = ""  # answers when the main model fails (e.g. usage limit); "" = none
    display_mode: str = "window"
    window_theme: str = "day"  # "day" | "night"
    window_font_size: int = 14
    overlay_font_size: int = 12
    window_code_font_size: int = 12  # code blocks: 2 pt smaller than the text by default
    overlay_code_font_size: int = 10
    window_transcript_font_size: int = 10  # transcript and history: 4 pt smaller by default
    overlay_transcript_font_size: int = 8
    overlay_opacity: float = 0.85  # background alpha; text stays opaque
    overlay_bg_color: str = "#101218"
    overlay_text_color: str = "#f2f2f2"
    click_through: bool = False
    auto_enabled: bool = True
    auto_notes: bool = True  # write call notes (notes.md) when a session stops
    mic_device: str | None = None
    loopback_device: str | None = None
    mic_gain: float = 1.0  # x1..x20, applied before speech detection
    call_language: str = "en"  # Whisper code or "auto" (shade.languages)
    stt_model: str = "large-v3-turbo"  # or "large-v3" (most accurate) / "distil-large-v3"
    stt_compute: str = "float16"
    stt_model_light: str = "small.en"
    stt_compute_light: str = "int8_float16"
    # Without an NVIDIA GPU: a model the CPU transcribes in about a second.
    stt_model_cpu: str = "small.en"
    stt_compute_cpu: str = "int8"
    vad_silence_ms: int = 600
    context_seconds: int = 180
    profiles_dir: str = "profiles"
    sessions_dir: str = "sessions"
    keep_sessions_days: int = 0  # delete session folders older than this; 0 = keep all
    check_updates: bool = True  # ask GitHub for a newer release at startup
    show_welcome: bool = True  # the setup window at startup while the model has no key
    hotkeys: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    prices: dict[str, list[float]] = field(default_factory=lambda: copy.deepcopy(DEFAULT_PRICES))


def _on_this_pc(base_url: str) -> bool:
    host = (urlparse(base_url).hostname or "localhost").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")


def llm_on_this_pc(s: Settings) -> bool:
    """True when the answer model runs on this computer's GPU."""
    if s.provider not in s.presets:  # Claude API, Claude Code: not on this GPU
        return False
    return _on_this_pc(s.presets.get(s.provider, {}).get("base_url", ""))


def auto_allowed(s: Settings) -> bool:
    """Auto hints with Claude Code (subscription) only when explicitly allowed."""
    return s.provider != "claude_code" or s.cc_auto


def detection_by_rules(s: Settings) -> bool:
    """With the subscription, questions are found by rules so detection doesn't spend the plan."""
    return s.provider == "claude_code"


def stt_config(s: Settings, device: str = "cuda") -> tuple[str, str]:
    """Speech model and compute type; lighter when the answer model shares this
    GPU (a model on another PC in the network leaves it alone), and the small
    one on the CPU."""
    if device == "cpu":
        model, compute = s.stt_model_cpu, s.stt_compute_cpu
    elif llm_on_this_pc(s):
        model, compute = s.stt_model_light, s.stt_compute_light
    else:
        model, compute = s.stt_model, s.stt_compute
    return speech_model_for(model, s.call_language), compute


def _merge_presets(saved: dict) -> dict[str, dict]:
    merged = copy.deepcopy(DEFAULT_PRESETS)
    for key, values in saved.items():
        merged[key] = {**merged.get(key, {}), **values}
        if key in DEFAULT_PRESETS:  # built-in names follow the app, not old files
            merged[key]["label"] = DEFAULT_PRESETS[key]["label"]
    return merged


def load_settings(path: Path) -> Settings:
    """Load settings; a missing file is created with defaults."""
    if not path.exists():
        settings = Settings()
        save_settings(settings, path)
        return settings
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    known = {f.name for f in fields(Settings)}
    kwargs = {k: v for k, v in data.items() if k in known}
    if "presets" in kwargs:
        kwargs["presets"] = _merge_presets(kwargs["presets"])
    if "hotkeys" in kwargs:
        kwargs["hotkeys"] = {**DEFAULT_HOTKEYS, **kwargs["hotkeys"]}
    # Files from before code font sizes existed: code 2 pt smaller than the text.
    for text_key, code_key in (
        ("window_font_size", "window_code_font_size"),
        ("overlay_font_size", "overlay_code_font_size"),
    ):
        if code_key not in kwargs and text_key in kwargs:
            kwargs[code_key] = max(7, int(kwargs[text_key]) - 2)
    # Files from before transcript font sizes existed: 4 pt smaller than the text, as it was.
    for text_key, small_key in (
        ("window_font_size", "window_transcript_font_size"),
        ("overlay_font_size", "overlay_transcript_font_size"),
    ):
        if small_key not in kwargs and text_key in kwargs:
            kwargs[small_key] = max(7, int(kwargs[text_key]) - 4)
    return Settings(**kwargs)


def save_settings(s: Settings, path: Path) -> None:
    # TOML has no null: unset optional values are simply omitted.
    data = {k: v for k, v in asdict(s).items() if v is not None}
    path.write_text(tomli_w.dumps(data), encoding="utf-8")
