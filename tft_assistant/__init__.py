"""Local TFT observation and recommendation application."""
from __future__ import annotations

import json
import re
import urllib.request

APP_VERSION = "1.3.6-tw-fix"
GITHUB_REPO = "Molopo1114/TDE-Traditional-TW"
RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
ISSUES_URL = f"https://github.com/{GITHUB_REPO}/issues"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"


def parse_version_tuple(tag: str) -> tuple[int, ...]:
    """Parse a release tag like 'v1.1.0' or '1.2.3-beta' into a comparable integer tuple."""
    nums = re.findall(r"\d+", str(tag or ""))
    return tuple(int(n) for n in nums[:4]) if nums else ()


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    """Compare numeric versions, with the explicit 1.3.6 TW fix build after plain 1.3.6."""
    lv = parse_version_tuple(latest)
    cv = parse_version_tuple(current)
    if not lv or not cv:
        return False
    width = max(len(lv), len(cv))
    lv_pad = lv + (0,) * (width - len(lv))
    cv_pad = cv + (0,) * (width - len(cv))
    if lv_pad != cv_pad:
        return lv_pad > cv_pad

    def suffix(value: str) -> str:
        raw = str(value or "").strip()
        raw = re.sub(r"^[vV]?\\d+(?:\\.\\d+)*", "", raw)
        return raw.strip(" ._+-").lower()

    latest_suffix = suffix(latest)
    current_suffix = suffix(current)
    # The TW fix is a maintenance build of 1.3.6, not a new upstream feature version.
    # Treat it as newer than plain 1.3.6 so existing installs can receive the hotfix.
    return latest_suffix in {"tw-fix", "twfix"} and current_suffix not in {"tw-fix", "twfix"}


def check_latest_release(timeout: float = 4.0, *, api_url: str = LATEST_RELEASE_API) -> dict | None:
    """Read-only check against GitHub Releases API + CDN manifest fallback."""
    from .updater import fetch_latest_release_info
    return fetch_latest_release_info(timeout=timeout, current_version=APP_VERSION, api_url=api_url)
