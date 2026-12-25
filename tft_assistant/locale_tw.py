"""Compatibility conversion for legacy Simplified Chinese cache entries.

New game entity names are fetched from Riot Data Dragon zh_TW; this converter
exists only so older offline catalogs remain readable until refreshed.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _translation_table() -> dict[int, str]:
    path = Path(__file__).with_name("s2t_char_map.json")
    try:
        mapping = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeError(f"繁體中文轉換字典載入失敗：{path}") from error
    return str.maketrans(mapping)


# Context-sensitive variants commonly missed by a character-only map.
_PHRASE_MAP = (
    ("里面", "裡面"),
    ("里边", "裡邊"),
    ("后台", "後台"),
    ("后面", "後面"),
    ("后续", "後續"),
    ("头发", "頭髮"),
    ("发展", "發展"),
    ("干杯", "乾杯"),
    ("干净", "乾淨"),
    ("面条", "麵條"),
)


def to_traditional_tw(value: str) -> str:
    """Convert Simplified Chinese characters to Traditional Chinese (TW).

    Legacy cached values may still be Simplified Chinese. New releases should
    use Riot Data Dragon zh_TW directly rather than treating conversion as
    a substitute for the Taiwan client localization.
    """
    if not isinstance(value, str) or not value:
        return value
    for simplified, traditional in _PHRASE_MAP:
        value = value.replace(simplified, traditional)
    return value.translate(_translation_table())
