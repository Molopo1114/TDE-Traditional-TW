"""Local HUD monitoring only: never calls a model or changes the analyzed board."""
from .vision import DEFAULT_REGIONS, Recognizer


KEY_STAGES = {"2-1": "強化／開局方向", "2-5": "過渡質量與升級", "3-2": "強化／D牌節奏",
              "4-1": "主力陣容與止血", "4-2": "強化選擇", "5-1": "最終陣容與經濟取捨"}


class HudMonitor:
    def __init__(self, recognizer=None):
        self.recognizer = recognizer or Recognizer()
        self.pending = {}
        self.values = {}
        self.choices = ()

    def read(self, image, catalog):
        # HP is deliberately absent: the player list cannot establish local ownership.
        regions = {name: DEFAULT_REGIONS[name] for name in ("stage", "gold", "level", "xp")}
        regions.update({f"choice_{index}": DEFAULT_REGIONS[f"choice_{index}"] for index in range(1, 4)})
        result = self.recognizer.read(image, catalog, regions, mode="augment")
        return self.update(result)

    def update(self, reading):
        current = {row["field"]: row["value"] for row in reading.get("readings", [])
                   if isinstance(row, dict) and row.get("value") is not None
                   and type(row.get("confidence")) in (int, float) and row["confidence"] >= 0.94}
        # Agreement across two samples is required; disappearance clears the live value.
        self.values = {key: value for key, value in current.items() if self.pending.get(key) == value}
        self.pending = current
        self.choices = tuple(self.values[name] for name in ("choice_1", "choice_2", "choice_3") if name in self.values)
        stage = self.values.get("stage")
        hint = "檢測到強化選項，可按快捷鍵分析" if len(self.choices) >= 2 else (
            f"到達{stage}：可分析{KEY_STAGES[stage]}" if stage in KEY_STAGES else "按需觸發關鍵分析")
        return {"observed_at": reading.get("observed_at"), "values": dict(self.values), "hint": hint,
                "notice": "本地OCR，僅作場合提示；不是新的棋盤分析", "api_calls": 0}
