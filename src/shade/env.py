"""API keys from a local `.env` file (git-ignored).

Variables already set in the environment win over the file (an empty one
counts as not set). Keys are only put into the process environment, never
written anywhere else. Loading again picks up keys filled in since.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_ENV_PATH = Path(".env")


def load_env(path: Path = DEFAULT_ENV_PATH) -> bool:
    """Load `path` into os.environ without overriding; False if there is no file."""
    if not path.is_file():
        return False
    for name, value in dotenv_values(path, encoding="utf-8").items():
        if value and not os.environ.get(name):
            os.environ[name] = value
    return True
