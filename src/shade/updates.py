"""Is there a newer Shade? Asks GitHub for the latest release of the repository."""

from __future__ import annotations

import json
import re
import ssl
import urllib.request
from dataclasses import dataclass

import truststore

LATEST_URL = "https://api.github.com/repos/sibprojects/shade/releases/latest"
TIMEOUT_S = 10


@dataclass(frozen=True)
class Release:
    version: str  # "0.2.0", without the "v"
    url: str  # the release page, where the zip is downloaded


def version_key(text: str) -> tuple[int, ...]:
    """(0, 2, 0) for "v0.2.0" or "0.2.0"; () when there is no version in it."""
    m = re.match(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(n) for n in m.group(1).split(".")) if m else ()


def is_newer(latest: str, current: str) -> bool:
    new, old = version_key(latest), version_key(current)
    if not new or not old:  # "dev" or a tag that is not a version: don't nag
        return False
    width = max(len(new), len(old))  # 0.2 == 0.2.0
    return new + (0,) * (width - len(new)) > old + (0,) * (width - len(old))


def parse_release(data: dict) -> Release:
    tag = str(data.get("tag_name") or "")
    if not version_key(tag):
        raise ValueError(f"not a version: {tag!r}")
    return Release(tag.lstrip("v"), str(data.get("html_url") or ""))


def latest_release(current: str, url: str = LATEST_URL, timeout: float = TIMEOUT_S) -> Release:
    """The newest published release (drafts and pre-releases are skipped by GitHub).
    Raises OSError or ValueError when GitHub can't be reached or answers oddly."""
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": f"Shade/{current}"},
    )
    # The Windows certificate store, as a browser checks it (Python's own check
    # misses certificates Windows would fetch).
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:  # noqa: S310
        return parse_release(json.loads(response.read().decode("utf-8")))
