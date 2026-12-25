from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import re
from typing import Any


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Unit:
    id: str
    stars: int = 1
    items: list[str] = field(default_factory=list)
    stars_known: bool = True
    items_known: bool = False

    def copies(self) -> int:
        return 3 ** (self.stars - 1)


@dataclass
class GameState:
    season: int = 19
    patch: str = "19.1"
    catalog_snapshot: str | None = None
    local_player: str | None = None
    stage: str | None = None
    gold: int | None = None
    hp: int | None = None
    level: int | None = None
    xp: int | None = None
    board: list[Unit] = field(default_factory=list)
    bench: list[Unit] = field(default_factory=list)
    shop: list[str | None] = field(default_factory=lambda: [None] * 5)
    items: list[str] = field(default_factory=list)
    augments: list[str] = field(default_factory=list)
    choices: list[str] = field(default_factory=list)
    scene: str = "unknown"
    known_fields: list[str] = field(default_factory=list)
    confidence: dict[str, float] = field(default_factory=dict)
    uncertain: list[str] = field(default_factory=list)
    unit_observations: list[dict] = field(default_factory=list)
    special_units: list[dict] = field(default_factory=list)
    traits: list[str] = field(default_factory=list)
    combat_recap: dict = field(default_factory=dict)
    equipment_slots: list[dict] = field(default_factory=list)
    carousel: list[dict] = field(default_factory=list)
    strength: str = "unknown"
    streak: int | None = None
    xp_max: int | None = None
    plan: str = "flexible"
    comp_goal: str = "placement"
    target_comp: str | None = None
    observed_at: str = field(default_factory=now)
    source: str = "manual"
    confirmed: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict) -> "GameState":
        known = {key: value[key] for key in cls.__dataclass_fields__ if key in value}
        for location in ("board", "bench"):
            known[location] = [Unit(**entry) for entry in known.get(location, [])]
        state = cls(**known)
        state.validate()
        return state

    def validate(self) -> None:
        if self.stage is not None and not re.fullmatch(r"[1-9]-[1-7]", self.stage):
            raise ValueError("階段應填寫為 4-1 這樣的形式")
        for name, lower, upper in [("gold", 0, 999), ("hp", 0, 999), ("level", 1, 11), ("xp", 0, 999)]:
            value = getattr(self, name)
            if value is not None and (type(value) is not int or not lower <= value <= upper):
                raise ValueError(f"{name} 必須是 {lower}–{upper} 的整數，未知時留空")
        if len(self.shop) != 5:
            raise ValueError("商店必須包含 5 個槽位")
        if len(self.bench) > 9:
            raise ValueError("備戰席最多 9 個弈子")
        if len(self.board) > 14:
            raise ValueError("棋盤人數超過支持範圍，請核對是否重復錄入")
        if any(unit.stars not in (1, 2, 3, 4) for unit in self.board + self.bench):
            raise ValueError("弈子星級必須在 1–4 之間")
        if any(type(unit.stars_known) is not bool for unit in self.board + self.bench):
            raise ValueError("星級是否確認的標記必須為布爾值")
        if self.scene not in ("unknown", "lobby", "board", "augment", "carousel", "combat", "results", "recap"):
            raise ValueError("未知的畫面類型")
        if self.strength not in ("unknown", "weak", "stable", "strong"):
            raise ValueError("戰力判斷格式錯誤")
        if self.plan not in ("flexible", "reroll", "level"):
            raise ValueError("運營計劃格式錯誤")
        if self.comp_goal not in ("placement", "win", "top4"):
            raise ValueError("陣容目標必須是均衡排序、前四優先或吃雞優先")
        if self.xp_max is not None and (type(self.xp_max) is not int or not 0 < self.xp_max <= 999):
            raise ValueError("升級所需經驗格式錯誤")
        if self.streak is not None and (type(self.streak) is not int or not -20 <= self.streak <= 20):
            raise ValueError("連勝連敗格式錯誤")
        if not isinstance(self.carousel, list) or len(self.carousel) > 20 or any(not isinstance(option, dict) or not isinstance(option.get("item"), str) for option in self.carousel):
            raise ValueError("選秀物品格式錯誤")
        if not isinstance(self.combat_recap, dict) or not isinstance(self.combat_recap.get("rows", []), list):
            raise ValueError("戰鬥統計格式錯誤")
        if len(self.combat_recap.get("rows", [])) > 20 or any(not isinstance(row, dict) for row in self.combat_recap.get("rows", [])):
            raise ValueError("戰鬥統計條目格式錯誤")
        if not isinstance(self.equipment_slots, list) or len(self.equipment_slots) > 23 or any(not isinstance(slot, dict) for slot in self.equipment_slots):
            raise ValueError("裝備位置格式錯誤")


@dataclass
class Advice:
    title: str
    summary: str
    reasons: list[str]
    evidence: dict[str, Any] = field(default_factory=dict)
    score: float = 0
