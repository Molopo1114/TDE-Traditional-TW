from tft_assistant.locale_tw import to_traditional_tw
from tft_assistant.data import Catalog


def test_simplified_to_traditional_tw_common_terms():
    assert to_traditional_tw("简体中文软件设置里面") == "簡體中文軟件設置裡面"
    assert to_traditional_tw("获得金币") == "獲得金幣"


def test_catalog_converts_upstream_entity_display_fields():
    pack = {
        "season": 1,
        "patch": "1.0",
        "version": "1.0.0",
        "fetched_at": "2026-01-01T00:00:00+00:00",
        "entities": {
            "champions": {"unit": {"id": "unit", "name": "阿狸"}},
            "items": {"item": {"id": "item", "name": "无用大棒"}},
            "augments": {"augment": {"id": "augment", "name": "获得金币", "description": "立即获得"}},
            "traits": {"trait": {"id": "trait", "name": "法师"}},
        },
    }
    Catalog(pack)
    assert pack["entities"]["items"]["item"]["name"] == "無用大棒"
    assert pack["entities"]["augments"]["augment"]["description"] == "立即獲得"


def test_refresh_reapplies_riot_zh_tw_champion_names(monkeypatch):
    from tft_assistant import data

    pack = {
        "version": "16.23.1",
        "entities": {
            "champions": {"TFT19_Ahri": {"id": "TFT19_Ahri", "name": "阿狸"}},
            "items": {}, "augments": {}, "traits": {},
        },
    }

    def fake_get_json(url):
        if "/zh_TW/tft-champion.json" in url:
            return {"data": {"TFT19_Ahri": {"name": "阿璃", "desc": "台服技能說明"}}}
        return {"data": {}}

    monkeypatch.setattr(data, "get_json", fake_get_json)
    sources, warnings = data.refresh_riot_tw_names(pack)
    assert pack["entities"]["champions"]["TFT19_Ahri"]["name"] == "阿璃"
    assert "champions" in sources
    assert any("覆蓋不足" in warning for warning in warnings)
