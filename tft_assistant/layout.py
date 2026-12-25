"""Conservative client-area separation for the standard PC TFT HUD."""
import math


def unit_region_error(entry, field):
    box = entry.get("bbox") if isinstance(entry, dict) else None
    if not isinstance(box, list) or len(box) != 4 or any(type(x) not in (int, float) or not math.isfinite(x) or not 0 <= x <= 1000 for x in box):
        return "沒有有效位置框"
    left, top, right, bottom = box
    if not left < right or not top < bottom:
        return "位置框無效"
    x, y = (left + right) / 2, (top + bottom) / 2
    if top >= 820 or y >= 835:
        return "位於底部商店／操作欄，不是已持有棋子"
    if x < 120 or x > 885:
        return "位於側邊信息面板，不是棋盤或備戰席"
    if field == "bench" and y < 550:
        return "不在底部備戰席區域"
    return None


def unit_labels_error(entry, catalog):
    labels = entry.get("items")
    if isinstance(labels, list):
        traits = [label for label in labels if isinstance(label, str) and catalog.resolve(label, "traits")
                  and not catalog.resolve(label, "items")]
        if traits:
            return "把羈絆文字當成攜帶裝備：" + "、".join(traits[:3])
    return None
