"""S19 Artifact (Ornn / Artifact Anvil) statistics, champion/comp matching, and item replacement engine."""
from __future__ import annotations

from functools import lru_cache
import re

from .comp_library import CompLibrary
from .item_intelligence import (
    classify_artifact_power,
    comp_item_delta,
    compare_emblem_choices,
    craftable_stats_table,
    mine_signature_holders,
    radiant_stats_table,
)
from .overlay_model import core_gear, secondary_gear
from .visual_attributes import base_item_id


def is_artifact_item(item_id: str | None) -> bool:
    """Return True if item_id is an S19 Artifact (DA_Artifact_* / DA_Item_Artifact_*)."""
    s = str(item_id or "")
    return "Artifact" in s and "Component_" not in s


def is_radiant_item(item_id: str | None) -> bool:
    """Return True if item_id is a playable S19 Radiant item (excluding consumable chests)."""
    s = str(item_id or "")
    return ("Radiant" in s) and ("Chest" not in s) and ("Component_" not in s)


def is_component_item(item_id: str | None) -> bool:
    """Return True if item_id is an S19 base item component."""
    s = str(item_id or "")
    return "Component_" in s


# Curated held-item golden synergy pairs for S19 Artifacts: (held_base_ids, concise_synergy_note)
_ARTIFACT_SYNERGY_RULES: dict[str, list[tuple[tuple[str, ...], str]]] = {
    "DA_Artifact_BlightingJewel": [
        (("DA_GuinsoosRageblade", "DA_NashorsTooth", "DA_SpearOfShojin", "DA_RedBuff"), "高頻疊層極速削魔抗回藍"),
    ],
    "DA_Artifact_LightshieldCrest": [
        (("DA_GargoyleStoneplate", "DA_BrambleVest", "DA_DragonsClaw", "DA_ProtectorsVow"), "高雙抗讓全隊護盾翻倍"),
    ],
    "DA_Artifact_TitanicHydra": [
        (("DA_WarmogsArmor", "DA_SteraksGage", "DA_Bloodthirster", "DA_SpiritVisage"), "血量轉順劈傷害與續航拉滿"),
    ],
    "DA_Artifact_HellfireHatchet": [
        (("DA_Bloodthirster", "DA_SteraksGage", "DA_TitansResolve"), "殘血攻速斬殺更穩不易暴斃"),
    ],
    "DA_Artifact_LichBane": [
        (("DA_SpearOfShojin", "DA_BlueBuff", "DA_NashorsTooth"), "高頻施法連續觸發強化普攻"),
    ],
    "DA_Artifact_GoldCollector": [
        (("DA_InfinityEdge", "DA_LastWhisper", "DA_GuinsoosRageblade"), "高爆發暴擊收割滾經濟"),
    ],
    "DA_Artifact_GamblersBlade": [
        (("DA_GuinsoosRageblade", "DA_RedBuff", "DA_KrakensFury"), "高速疊攻速印鈔效率翻倍"),
    ],
    "DA_Artifact_WitsEnd": [
        (("DA_GuinsoosRageblade", "DA_TitansResolve", "DA_KrakensFury"), "攻速附傷疊加全能吸血拉滿"),
    ],
    "DA_Artifact_TheIndomitable": [
        (("DA_WarmogsArmor", "DA_SpiritVisage", "DA_GargoyleStoneplate"), "拉人免控單頂坦度與回血質變"),
    ],
    "DA_Artifact_EternalPact": [
        (("DA_RabadonsDeathcap", "DA_JeweledGauntlet", "DA_ArchangelsStaff", "DA_WarmogsArmor"), "高法強給主坦厚盾並靠主坦施法極速回藍"),
    ],
    "DA_Artifact_VoidGauntlet": [
        (("DA_WarmogsArmor", "DA_SpiritVisage", "DA_SteraksGage", "DA_GargoyleStoneplate"), "高血量存滿傷害陣亡大範圍法傷自爆"),
    ],
    "DA_Artifact_AegisOfDawn": [
        (("DA_Artifact_AegisOfDusk", "DA_BrambleVest", "DA_GargoyleStoneplate"), "高護甲偷甲回血，配黃昏聖盾頻率翻倍"),
    ],
    "DA_Artifact_AegisOfDusk": [
        (("DA_Artifact_AegisOfDawn", "DA_DragonsClaw", "DA_GargoyleStoneplate"), "高魔抗偷魔抗打法傷，配黎明聖盾頻率翻倍"),
    ],
    "DA_Artifact_DeathsDefiance": [
        (("DA_TitansResolve", "DA_SteraksGage", "DA_GuinsoosRageblade"), "近戰戰士殘局容錯拉滿"),
    ],
    "DA_Artifact_Manazane": [
        (("DA_JeweledGauntlet", "DA_RabadonsDeathcap", "DA_ArchangelsStaff"), "開局秒連放兩次高爆發技能"),
    ],
    "DA_Artifact_Fishbones": [
        (("DA_InfinityEdge", "DA_GuinsoosRageblade", "DA_Deathblade"), "安全射程拉滿輸出"),
    ],
    "DA_Artifact_RapidFireCannon": [
        (("DA_InfinityEdge", "DA_GuinsoosRageblade", "DA_Deathblade", "DA_Bloodthirster"), "遠距離安全輸出或近戰無傷打人"),
    ],
    "DA_Artifact_SnipersFocus": [
        (("DA_InfinityEdge", "DA_JeweledGauntlet", "DA_GuinsoosRageblade", "DA_SpearOfShojin"), "遠距離百分比增傷爆炸"),
    ],
    "DA_Artifact_HorizonFocus": [
        (("DA_ProtectorsVow", "DA_Evenshroud", "DA_AdaptiveHelm"), "穩定先手控場觸發閃電斬殺"),
    ],
    "DA_Artifact_ZhonyasParadox": [
        (("DA_JeweledGauntlet", "DA_RabadonsDeathcap", "DA_ArchangelsStaff"), "殘血金身清仇恨多打兩輪爆發"),
    ],
    "DA_Artifact_Dawncore": [
        (("DA_JeweledGauntlet", "DA_RabadonsDeathcap", "DA_ArchangelsStaff"), "減藍耗後法強爆發頻率翻倍"),
    ],
}

# Functional overlap / conflict checks against already held completed items
_SHRED_MR_ITEMS = frozenset({"DA_VoidStaff", "DA_IonicSpark", "DA_Artifact_BlightingJewel", "DA_Artifact_StatikkShiv"})
_SUNDER_ARMOR_ITEMS = frozenset({"DA_LastWhisper", "DA_Evenshroud"})
_BURN_WOUND_ITEMS = frozenset({"DA_SunfireCape", "DA_Morellonomicon", "DA_RedBuff"})
_SUSTAIN_ITEMS = frozenset({"DA_Bloodthirster", "DA_HandOfJustice", "DA_HextechGunblade", "DA_Artifact_DeathsDefiance", "DA_Artifact_WitsEnd"})
_PURE_AS_ITEMS = frozenset({"DA_GuinsoosRageblade", "DA_RedBuff", "DA_NashorsTooth", "DA_KrakensFury", "DA_Artifact_GamblersBlade", "DA_Artifact_RapidFireCannon"})

# Curated Radiant (光明裝) strength tiers & 1-line tips for Radiant Armory 5-choice
_RADIANT_TIER_META: dict[str, tuple[str, float, str]] = {
    "DA_GargoyleStoneplate_Radiant": ("S", 3.88, "T0頂級光明前排：單頂雙抗與秒回血質變，任意主坦通吃"),
    "DA_WarmogsArmorRadiant": ("S", 3.92, "T0頂級光明肉裝：巨額生命值+百分比回血，前排坦度翻倍"),
    "DA_GuinsoosRagebladeRadiant": ("S", 3.90, "T0攻速核心神裝：疊速翻倍，攻速主C直接起飛"),
    "DA_JeweledGauntletRadiant": ("S", 3.95, "T0法爆爆發神裝：超高法強與暴擊倍率，法系主C首選"),
    "DA_SpearOfShojinRadiant": ("S", 3.96, "T0啓動神裝：超高回藍與雙攻，技能主C無縫施法"),
    "DA_InfinityEdgeRadiant": ("S", 3.98, "T0物理暴擊神裝：高額物攻+100%暴擊傷害質變"),
    "DA_BloodthirsterRadiant": ("S", 4.00, "T0戰士續航神裝：超厚護盾與高全能吸血，近戰主C不死"),
    "DA_SteraksGageRadiant": ("S", 4.02, "T0近戰血手：巨額血盾與攻擊力，戰士主C極強"),
    "DA_DragonsClawRadiant": ("S", 4.03, "高魔抗+高頻最大生命回血，法系大環境最強前排"),
    "DA_SpiritVisage_Radiant": ("S", 4.04, "高額免傷+持續百分比回血，單頂主坦越打越肉"),
    "DA_AdaptiveHelm_Radiant": ("S", 4.05, "前排雙抗/後排高速回藍兩開花，極度百搭"),
    "DA_MorellonomiconRadiant": ("A", 4.08, "高法強+全屏持久重傷，大範圍技能副C/主C極佳"),
    "DA_RedBuffRadiant": ("A", 4.09, "超高攻速+全隊增傷重傷，射手與攻速核百搭"),
    "DA_CrownguardRadiant": ("A", 4.10, "開局超厚護盾+破盾高法強，法坦主坦絕配"),
    "DA_TitansResolveRadiant": ("A", 4.11, "滿層巨額雙攻雙抗與免控，近戰戰士疊滿無敵"),
    "DA_RabadonsDeathcap_Radiant": ("A", 4.12, "純法強數值天花板，吃高法強系數的主C收益極高"),
    "DA_HandOfJusticeRadiant": ("A", 4.13, "同時享雙攻雙爆與高吸血，刺客/戰士/法核通吃"),
    "DA_HextechGunbladeRadiant": ("A", 4.14, "高額雙攻同時大幅奶前排主坦，保前排神裝"),
    "DA_NashorsToothRadiant": ("A", 4.14, "施法後超高攻速回藍循環，法系主C強力啓動件"),
    "DA_GiantSlayer_Radiant": ("A", 4.15, "高雙攻+對前排巨額增傷，後期過肉神裝"),
    "DA_StrikersFlailRadiant": ("A", 4.15, "暴擊觸發高額全傷加成，配無盡/法爆輸出爆炸"),
    "DA_BlueBuffRadiant": ("A", 4.16, "低藍條法核無限連發技能，啓動極快"),
    "DA_ArchangelsStaffRadiant": ("A", 4.16, "殘局無限疊法強毀天滅地，慢節奏陣極強"),
    "DA_KrakensFury_Radiant": ("A", 4.17, "普攻持續疊加高額攻擊力，長線射手大殺器"),
    "DA_ThiefsGlovesRadiant": ("A", 4.12, "每回合隨機兩件光明裝，給空裝高費五費副C極賺"),
    "DA_ProtectorsVowRadiant": ("A", 4.18, "開局秒放技能+高雙抗護盾，功能控場前排極強"),
    "DA_SteadfastHeartRadiant": ("A", 4.18, "全程高額減傷，硬抗集火極穩"),
    "DA_BrambleVestRadiant": ("A", 4.19, "克制物理暴擊陣，高護甲+反傷清場"),
    "DA_SunfireCape_Radiant": ("B", 4.22, "大範圍高頻灼燒重傷，前中期連勝強勢"),
    "DA_IonicSparkRadiant": ("B", 4.22, "大範圍減魔抗+高額電擊反傷，法陣前排核心功能裝"),
    "DA_EvenshroudRadiant": ("B", 4.23, "大範圍破甲+高雙抗，物理陣主坦核心功能裝"),
    "DA_VoidStaffRadiant": ("B", 4.24, "高攻速法強+群體削魔抗，法陣缺破魔抗時必拿"),
    "DA_LastWhisperRadiant": ("B", 4.24, "高攻速暴擊+群體破甲，物理陣缺破甲時必拿"),
    "DA_DeathbladeRadiant": ("B", 4.21, "超高面板物理攻擊力，吃純AD倍率射手很猛"),
    "DA_EdgeOfNightRadiant": ("B", 4.25, "不可選中脫仇恨+高攻速物攻，近戰刺客防集火"),
    "DA_QuicksilverRadiant": ("B", 4.26, "超長免控+持續疊攻速，怕控制的近戰主C必選"),
}


def _collect_held_base_items(scan: dict | None) -> list[str]:
    if not isinstance(scan, dict):
        return []
    out: list[str] = []
    for key in ("equipped_items", "bench_equipped_items", "inventory_items", "manual_owned_items"):
        for iid in (scan.get(key) or ()):
            if not iid or is_component_item(iid):
                continue
            out.append(base_item_id(str(iid)))
    return out


def _team_utility_group_label(item_base_id: str) -> tuple[frozenset[str], str] | None:
    if item_base_id in _SHRED_MR_ITEMS:
        return _SHRED_MR_ITEMS, "減魔抗"
    if item_base_id in _SUNDER_ARMOR_ITEMS:
        return _SUNDER_ARMOR_ITEMS, "破甲"
    if item_base_id in _BURN_WOUND_ITEMS:
        return _BURN_WOUND_ITEMS, "重傷灼燒"
    return None


# Rich domain profiles for all 32 S19 Artifacts:
# role: "carry_ap" | "carry_ad" | "carry_as" | "carry_melee" | "tank" | "flex"
# replaces: standard completed items this artifact directly substitutes for (first matched in comp gear is credited)
# champions: signature S19 champions that gain outsized value from this artifact
ARTIFACT_PROFILES: dict[str, dict] = {
    "DA_Artifact_BlightingJewel": {
        "role": "carry_ap",
        "tag": "高頻法傷削魔抗回藍",
        "replaces": ["DA_VoidStaff", "DA_Morellonomicon", "DA_JeweledGauntlet", "DA_ArchangelsStaff", "DA_SpearOfShojin"],
        "champions": ["DA_Seraphine19_Indie", "DA_Mel19", "DA_Yuumi19", "DA_Malzahar19", "DA_Teemo19", "DA_Bard19", "DA_Taliyah19"],
        "tip": "持續多段/全屏法傷最強神器：快速把魔抗削至 0 後每次傷害狂回藍，給薩勒芬妮/梅爾/悠米/瑪爾扎哈質變。",
    },
    "DA_Artifact_TitanicHydra": {
        "role": "carry_melee",
        "tag": "近戰血量轉濺射物理",
        "replaces": ["DA_SteraksGage", "DA_TitansResolve", "DA_Bloodthirster", "DA_InfinityEdge"],
        "champions": ["DA_Mordekaiser19", "DA_Wukong19", "DA_Yone19", "DA_Yasuo19", "DA_LeeSin19", "DA_Briar19"],
        "tip": "近戰戰士兼顧高坦度與順劈清場，配飲血/泰坦或狂徒收益極高，莫德凱撒/永恩/悟空極適配。",
    },
    "DA_Artifact_GamblersBlade": {
        "role": "carry_as",
        "tag": "攻速打錢經濟核",
        "replaces": ["DA_GuinsoosRageblade", "DA_RedBuff", "DA_NashorsTooth", "DA_GiantSlayer"],
        "champions": ["DA_Zeri19", "DA_Kayle19", "DA_Aphelios19", "DA_TwistedFate19", "DA_Jinx19", "DA_Draven19"],
        "tip": "前中期高攻速主C打工印鈔神器，卡 30 金以上攻速拉滿；後期可保留給高攻速射手/迅擊鼓手。",
    },
    "DA_Artifact_ZhonyasParadox": {
        "role": "carry_ap",
        "tag": "法系保命免控不可選中",
        "replaces": ["DA_HandOfJustice", "DA_JeweledGauntlet", "DA_RabadonsDeathcap", "DA_NightHarvester"],
        "champions": ["DA_Gwen19", "DA_Vladimir19", "DA_AkaliKDA19", "DA_Mel19", "DA_Evelynn19", "DA_Swain19"],
        "tip": "前排法戰與刺客防暴斃神裝：殘血金身清仇恨，格溫/弗拉基米爾/阿卡麗/梅爾極其強勢。",
    },
    "DA_Artifact_GoldCollector": {
        "role": "carry_ad",
        "tag": "物理暴擊斬殺打錢",
        "replaces": ["DA_InfinityEdge", "DA_Deathblade", "DA_GiantSlayer", "DA_LastWhisper"],
        "champions": ["DA_Jhin19", "DA_MissFortune19", "DA_Xayah19", "DA_Draven19", "DA_Vayne19", "DA_Qiyana19"],
        "tip": "物理高爆發收割印鈔機，燼/厄運小姐/霞/奇亞娜早拿到能滾起巨大經濟雪球。",
    },
    "DA_Artifact_LichBane": {
        "role": "carry_ap",
        "tag": "低藍耗放技能後強化普攻",
        "replaces": ["DA_JeweledGauntlet", "DA_RabadonsDeathcap", "DA_NashorsTooth", "DA_ArchangelsStaff"],
        "champions": ["DA_Gwen19", "DA_19_Ahri", "DA_TwistedFate19", "DA_Yuumi19", "DA_Aurora19", "DA_AkaliKDA19"],
        "tip": "高頻施法英雄爆發翻倍，給低藍條/快攻速法核（阿狸/格溫/崔斯特/阿蘿拉）收益拉滿。",
    },
    "DA_Artifact_LightshieldCrest": {
        "role": "tank",
        "tag": "雙抗轉全隊護盾主坦神裝",
        "replaces": ["DA_GargoyleStoneplate", "DA_BrambleVest", "DA_DragonsClaw", "DA_Crownguard"],
        "champions": ["DA_Nasus19", "DA_Amumu19", "DA_Yorick19", "DA_Garen19", "DA_Leona19", "DA_Braum19", "DA_Thresh19"],
        "tip": "雙抗越高護盾越厚，直接給高雙抗主坦（內瑟斯/阿木木/布隆/約里克/蓋倫），配石像鬼板甲絕配。",
    },
    "DA_Artifact_WitsEnd": {
        "role": "carry_as",
        "tag": "攻速附帶魔傷與吸血",
        "replaces": ["DA_Bloodthirster", "DA_GuinsoosRageblade", "DA_HandOfJustice", "DA_NashorsTooth"],
        "champions": ["DA_Mordekaiser19", "DA_Kayle19", "DA_Zeri19", "DA_Yone19", "DA_TwistedFate19", "DA_Gwen19"],
        "tip": "兼顧高攻速、附帶魔傷與全能吸血，高攻速近戰或混傷主C（莫德凱撒/凱爾/澤麗/永恩）極好用。",
    },
    "DA_Artifact_EternalPact": {
        "role": "carry_ap",
        "tag": "後排法核綁定主坦聯動回藍套盾",
        "replaces": ["DA_SpearOfShojin", "DA_BlueBuff", "DA_ArchangelsStaff", "DA_RabadonsDeathcap"],
        "champions": ["DA_Seraphine19_Indie", "DA_Mel19", "DA_19_Ahri", "DA_Malzahar19", "DA_Teemo19", "DA_Syndra19", "DA_Lulu19"],
        "tip": "前後排聯動法系神器：務必給後排法核/輔助佩戴來綁定己方最高血量主坦（如可酷伯/蒙多），千萬別給主坦自己穿；主坦施法狂回藍、每6秒按法強給主坦套厚盾，主坦陣亡後爆發收割。",
    },
    "DA_Artifact_InfinityForce": {
        "role": "flex",
        "tag": "全屬性面板萬金油",
        "replaces": ["DA_SteraksGage", "DA_HandOfJustice", "DA_TitansResolve", "DA_GiantSlayer"],
        "champions": ["DA_Mordekaiser19", "DA_Akali_TrueDamage19", "DA_Yone19", "DA_Vi19", "DA_Smeech19", "DA_LeeSin19"],
        "tip": "全能面板怪，物理/法系/戰士都能直接戴，特別適合吃雙攻雙抗血量的近戰核心。",
    },
    "DA_Artifact_StatikkShiv": {
        "role": "carry_as",
        "tag": "高頻電弧群體法傷削魔抗",
        "replaces": ["DA_VoidStaff", "DA_GuinsoosRageblade", "DA_NashorsTooth", "DA_RedBuff"],
        "champions": ["DA_TwistedFate19", "DA_Kayle19", "DA_Zeri19", "DA_Bard19", "DA_Jinx19", "DA_Kaisa19"],
        "tip": "高攻速英雄高頻觸發電弧清後排，兼顧攻速與群體法傷，給崔斯特/凱爾/澤麗/巴德表現亮眼。",
    },
    "DA_Artifact_TheIndomitable": {
        "role": "tank",
        "tag": "免控拉人+15%最大生命單頂主坦",
        "replaces": ["DA_SteadfastHeart", "DA_SpiritVisage", "DA_WarmogsArmor", "DA_GargoyleStoneplate"],
        "champions": ["DA_Yorick19", "DA_Garen19", "DA_Kobuko19", "DA_Thresh19", "DA_DrMundo19", "DA_Zac19"],
        "tip": "大幅降移速換取全程免控、+15%最大生命並將目標拉入近戰，給單頂主坦（約里克/可酷伯/蓋倫/蒙多）極強。",
    },
    "DA_Artifact_HellfireHatchet": {
        "role": "carry_melee",
        "tag": "高攻速百分比生命物理斬殺",
        "replaces": ["DA_GiantSlayer", "DA_GuinsoosRageblade", "DA_SteraksGage", "DA_TitansResolve"],
        "champions": ["DA_Mordekaiser19", "DA_Briar19", "DA_Yone19", "DA_Yasuo19", "DA_Olaf19", "DA_Vi19"],
        "tip": "血量越低攻速越快且附帶最大生命傷害，配飲血/血手給近戰戰士（莫德凱撒/貝蕾亞/永恩）極猛。",
    },
    "DA_Item_Artifact_TalismanOfAscension": {
        "role": "tank",
        "tag": "22秒延遲飛升變身大魔王",
        "replaces": ["DA_WarmogsArmor", "DA_TitansResolve", "DA_SpiritVisage", "DA_SteraksGage"],
        "champions": ["DA_DrMundo19", "DA_Garen19", "DA_Yorick19", "DA_Vladimir19", "DA_Zac19", "DA_Nunu19"],
        "tip": "必須給能穩活過 22 秒的超肉前排/法坦（蒙多/蓋倫/約里克/弗拉基米爾），飛升後毀天滅地。",
    },
    "DA_Artifact_HorizonFocus": {
        "role": "carry_ap",
        "tag": "眩暈控制觸發雷擊百分比真傷",
        "replaces": ["DA_Morellonomicon", "DA_JeweledGauntlet", "DA_ArchangelsStaff", "DA_ProtectorsVow"],
        "champions": ["DA_Alistar19", "DA_Kennen19", "DA_Thresh19", "DA_Amumu19", "DA_Zac19", "DA_Braum19", "DA_Rakan19"],
        "tip": "只給帶穩定群體/高頻眩暈控制的弈子（阿利斯塔/凱南/錘石/阿木木/扎克/布隆），沒控制千萬別亂給。",
    },
    "DA_Artifact_Dawncore": {
        "role": "carry_ap",
        "tag": "疊法強與減藍耗高頻施法",
        "replaces": ["DA_SpearOfShojin", "DA_BlueBuff", "DA_ArchangelsStaff", "DA_RabadonsDeathcap"],
        "champions": ["DA_Mel19", "DA_Taliyah19", "DA_19_Ahri", "DA_Sona19", "DA_Janna19", "DA_Syndra19"],
        "tip": "每次施法永久降低最大法力值，越打放技能越快，梅爾/塔莉埡/阿狸/娑娜拿到直接化身機關槍。",
    },
    "DA_Artifact_NavoriFlickerblade": {
        "role": "carry_as",
        "tag": "普攻無限疊攻速與雙攻",
        "replaces": ["DA_GuinsoosRageblade", "DA_RedBuff", "DA_GiantSlayer", "DA_KrakenSlayer"],
        "champions": ["DA_Zeri19", "DA_Kayle19", "DA_Aphelios19", "DA_Jinx19", "DA_Vayne19", "DA_Draven19"],
        "tip": "加強版羊刀，攻速疊加極快且額外加雙攻，所有普攻流射手/迅擊鼓手（澤麗/凱爾/金克絲/厄斐琉斯）畢業神裝。",
    },
    "DA_Artifact_MogulsMail": {
        "role": "tank",
        "tag": "挨打疊雙抗血量滿層掉金幣",
        "replaces": ["DA_WarmogsArmor", "DA_GargoyleStoneplate", "DA_SpiritVisage", "DA_SunfireCape"],
        "champions": ["DA_Leona19", "DA_Yorick19", "DA_KSante19", "DA_Garen19", "DA_Braum19", "DA_Zac19"],
        "tip": "前中期單頂主坦超級印鈔機，每回合穩定產錢+高坦度，特別適合運營速8/速9陣容。",
    },
    "DA_Artifact_Mittens": {
        "role": "carry_melee",
        "tag": "高攻速免冰冷減傷與移速",
        "replaces": ["DA_Quicksilver", "DA_GuinsoosRageblade", "DA_TitansResolve", "DA_Bloodthirster"],
        "champions": ["DA_Mordekaiser19", "DA_Yone19", "DA_Yasuo19", "DA_Zeri19", "DA_Briar19", "DA_Viego19"],
        "tip": "自帶超高攻速與 20% 減傷+免攻速削減，近戰主C（莫德凱撒/永恩/亞索）戴上絲滑輸出。",
    },
    "DA_Artifact_Fishbones": {
        "role": "carry_ad",
        "tag": "射程翻倍隨機鎖定切後排",
        "replaces": ["DA_GiantSlayer", "DA_Deathblade", "DA_RedBuff", "DA_GuinsoosRageblade"],
        "champions": ["DA_Jhin19", "DA_Draven19", "DA_Vayne19", "DA_Aphelios19", "DA_Xayah19", "DA_MissFortune19"],
        "tip": "直接越過前排抽獎秒殺敵方後排主C，高單發物理主C（德萊文/燼/霞/薇恩）拿了極具翻盤上限。",
    },
    "DA_Artifact_Hullcrusher": {
        "role": "tank",
        "tag": "孤立單頂巨額雙抗與生命",
        "replaces": ["DA_GargoyleStoneplate", "DA_WarmogsArmor", "DA_BrambleVest", "DA_DragonsClaw"],
        "champions": ["DA_Yorick19", "DA_Garen19", "DA_Thresh19", "DA_Leona19", "DA_Vladimir19", "DA_KSante19"],
        "tip": "注意站位：周圍 1 格不能站友軍！適合單頂前排主坦或單排副坦，切記別把其他前排貼著放。",
    },
    "DA_Artifact_AegisOfDawn": {
        "role": "tank",
        "tag": "高頻偷護甲按護甲回血主坦",
        "replaces": ["DA_BrambleVest", "DA_GargoyleStoneplate", "DA_ProtectorsVow", "DA_SunfireCape"],
        "champions": ["DA_Leona19", "DA_Yorick19", "DA_Garen19", "DA_Kobuko19", "DA_Thresh19", "DA_Braum19"],
        "tip": "每2.5秒偷取1格內敵人護甲並按自身護甲回血，與黃昏聖盾同穿頻率翻倍；直接給主坦替代反甲/板甲。",
    },
    "DA_Artifact_CappaJuice": {
        "role": "flex",
        "tag": "參與擊殺疊帽子永久加雙攻",
        "replaces": ["DA_RabadonsDeathcap", "DA_Deathblade", "DA_GiantSlayer", "DA_JeweledGauntlet"],
        "champions": ["DA_Mel19", "DA_19_Ahri", "DA_Jinx19", "DA_Mordekaiser19", "DA_Gwen19", "DA_Draven19"],
        "tip": "每次參與擊殺戴一頂帽子永久 +1% 物攻與 +1% 法強（陣亡掉 20%），物理/法系主C通用，越早拿滾雪球越猛。",
    },
    "DA_Artifact_SeekersArmguard": {
        "role": "carry_ap",
        "tag": "擊殺疊加雙抗法強法戰裝",
        "replaces": ["DA_TitansResolve", "DA_ArchangelsStaff", "DA_Crownguard", "DA_RabadonsDeathcap"],
        "champions": ["DA_Gwen19", "DA_Vladimir19", "DA_Swain19", "DA_AkaliKDA19", "DA_Evelynn19", "DA_Rell19"],
        "tip": "前排法系戰士核心神器：收割越猛越肉，格溫/弗拉基米爾/斯維因/阿卡麗必搶。",
    },
    "DA_Artifact_DeathsDefiance": {
        "role": "carry_melee",
        "tag": "一半傷害轉流血防被秒+吸血",
        "replaces": ["DA_Bloodthirster", "DA_SteraksGage", "DA_HandOfJustice", "DA_EdgeOfNight"],
        "champions": ["DA_Mordekaiser19", "DA_Yone19", "DA_Yasuo19", "DA_LeeSin19", "DA_Qiyana19", "DA_Briar19"],
        "tip": "近戰主C防瞬間蒸發神裝，相當於強化版飲血+免秒，莫德凱撒/永恩/奇亞娜/亞索極適配。",
    },
    "DA_Artifact_Manazane": {
        "role": "carry_ap",
        "tag": "首次施法後狂回120藍連放技能",
        "replaces": ["DA_SpearOfShojin", "DA_BlueBuff", "DA_NashorsTooth", "DA_ArchangelsStaff"],
        "champions": ["DA_Mel19", "DA_Taliyah19", "DA_MissFortune19", "DA_Janna19", "DA_Sona19", "DA_Alune19"],
        "tip": "高藍耗大招流主C核爆神器：開局連甩兩三個大招直接清屏，梅爾/塔莉埡/厄運小姐/娑娜質變。",
    },
    "DA_Artifact_VoidGauntlet": {
        "role": "tank",
        "tag": "前排儲存最大生命陣亡大範圍自爆",
        "replaces": ["DA_WarmogsArmor", "DA_SpiritVisage", "DA_SteadfastHeart", "DA_SunfireCape"],
        "champions": ["DA_Kobuko19", "DA_DrMundo19", "DA_Zac19", "DA_Garen19", "DA_Yorick19", "DA_Braum19"],
        "tip": "高血量前排坦克神器：開局與每秒持續儲存最大生命值，陣亡時對4格內敵人平分等額法傷；務必給高血主坦（可酷伯/蒙多/扎克/蓋倫），配狂徒/振奮收益爆炸。",
    },
    "DA_Artifact_SilvermereDawn": {
        "role": "carry_melee",
        "tag": "巨額攻擊雙抗免控+普攻眩暈",
        "replaces": ["DA_SteraksGage", "DA_Deathblade", "DA_Quicksilver", "DA_TitansResolve"],
        "champions": ["DA_Wukong19", "DA_LeeSin19", "DA_Mordekaiser19", "DA_Vi19", "DA_Graves19", "DA_Qiyana19"],
        "tip": "注意會鎖定 0.5 攻速！千萬別給吃攻速的射手，只給高技能倍率/近戰一擊必殺戰士（悟空/李青/奇亞娜/蔚）。",
    },
    "DA_Artifact_AegisOfDusk": {
        "role": "tank",
        "tag": "高頻偷魔抗按魔抗打法傷主坦",
        "replaces": ["DA_DragonsClaw", "DA_Evenshroud", "DA_IonicSpark", "DA_GargoyleStoneplate"],
        "champions": ["DA_Yorick19", "DA_Leona19", "DA_Kobuko19", "DA_Thresh19", "DA_Zac19", "DA_Garen19"],
        "tip": "每2.5秒偷取1格內敵人魔抗並按自身魔抗造成法傷，與黎明聖盾同穿頻率翻倍；多法系局給主坦替代龍牙/離子火花。",
    },
    "DA_Artifact_LudensTempest": {
        "role": "carry_ap",
        "tag": "溢傷濺射清場爆發",
        "replaces": ["DA_RabadonsDeathcap", "DA_JeweledGauntlet", "DA_GiantSlayer", "DA_Morellonomicon"],
        "champions": ["DA_19_Ahri", "DA_Jhin19", "DA_Aurora19", "DA_Taliyah19", "DA_Mel19", "DA_Syndra19"],
        "tip": "單點高溢傷核爆神器：溢出傷害全額濺射周圍，給阿狸/燼/阿蘿拉等高單發爆發主C能一槍炸死一片。",
    },
    "DA_Artifact_RapidFireCannon": {
        "role": "carry_melee",
        "tag": "加攻擊距離+擊殺繼續增射程",
        "replaces": ["DA_GuinsoosRageblade", "DA_RedBuff", "DA_Quicksilver", "DA_GiantSlayer"],
        "champions": ["DA_Mordekaiser19", "DA_Yone19", "DA_Yasuo19", "DA_Qiyana19", "DA_Viego19", "DA_Briar19"],
        "tip": "近戰戰士變遠程無傷輸出神器：讓莫德凱撒/永恩/亞索/奇亞娜站在二排安全輸出，避免暴斃。",
    },
    "DA_Artifact_ForbiddenIdol": {
        "role": "tank",
        "tag": "護盾值50%永久轉為最大生命",
        "replaces": ["DA_WarmogsArmor", "DA_SpiritVisage", "DA_GargoyleStoneplate", "DA_Crownguard"],
        "champions": ["DA_Garen19", "DA_Rell19", "DA_Thresh19", "DA_Amumu19", "DA_Rakan19", "DA_Yorick19"],
        "tip": "僅推薦給自帶高頻高額護盾的坦克（蓋倫/芮爾/洛）或配護衛/護盾海克斯，普通坦戴收益一般。",
    },
}


def _strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(text or ""))).strip()


def artifact_stats_table(catalog) -> dict[str, dict]:
    """Compute dual-source S19 stats, empirical unit proofs, and 5-tier power grades for all 32 artifacts."""
    items = (catalog.entities.get("items") or {}) if catalog else {}
    known_champs = (catalog.entities.get("champions") or {}) if catalog else {}

    table: dict[str, dict] = {}
    for iid, ent in items.items():
        if not is_artifact_item(iid):
            continue
        pw = classify_artifact_power(catalog, iid)
        prof = ARTIFACT_PROFILES.get(iid) or {}
        emp_ids = list(pw["empirical_unit_ids"])
        # Merge: 1) empirical MetaTFT Top-10 artifact holders, 2) curated domain anchors,
        # 3) auto-mined MetaTFT item-signature champions (eliminates manual omission blind spots!).
        curated = [u for u in (prof.get("champions") or []) if u in known_champs]
        mined = mine_signature_holders(catalog, iid, limit=8)
        merged_champs = list(dict.fromkeys(emp_ids + curated + mined))
        base_score = round(pw["power_score"] * 4.0, 2)
        table[iid] = {
            "id": iid,
            "name": ent.get("name") or catalog.name(iid),
            "description": _strip_html(ent.get("description") or ""),
            "count": pw["count"],
            "avg": pw["avg"],
            "top4": pw["top4"],
            "win": pw["win"],
            "tier": pw["tier"],
            "academy_tier": pw["academy_tier"],
            "power_score": pw["power_score"],
            "power_grade": pw["power_grade"],
            "grade_label": pw["grade_label"],
            "verdict_unlocked": pw["verdict_unlocked"],
            "empirical_units": pw["empirical_units"],
            "empirical_unit_ids": emp_ids,
            "base_score": base_score,
            "role": prof.get("role", "flex"),
            "tag": prof.get("tag", "奧恩神器"),
            "replaces": list(prof.get("replaces") or []),
            "champions": merged_champs,
            "tip": prof.get("tip", ""),
        }
    return table


def _comp_role_slots(comp_details: dict, catalog) -> list[dict]:
    """Extract ordered (role, unit_id, unit_name, item_ids) slots for a comp (主C, 主坦, 副C, 副坦)."""
    gear = comp_details.get("gear") or []
    slots = []
    seen_uids = set()
    for role, group in list(core_gear(gear)) + list(secondary_gear(gear)):
        u = group.get("unit") or {}
        uid = u.get("id")
        if not uid or uid in seen_uids:
            continue
        seen_uids.add(uid)
        item_ids = [base_item_id(it.get("id")) for it in (group.get("summary") or [])[:3] if it.get("id")]
        slots.append({
            "role": role,
            "unit_id": uid,
            "unit_name": u.get("name") or (catalog.name(uid) if catalog else uid),
            "item_ids": item_ids,
        })
    return slots


def _best_comps_for_artifact(catalog, artifact_id: str, stats_row: dict, source: str = "metatft", limit: int = 3) -> list[dict]:
    """Find the top S19 comps that pair best with a given artifact (prioritizing empirical unit_items holders)."""
    if not catalog:
        return []
    lib = CompLibrary(catalog, source if source in ("metatft", "academy") else "metatft")
    emp_champs = set(stats_row.get("empirical_unit_ids") or ())
    sig_champs = set(stats_row.get("champions") or ())
    role = stats_row.get("role", "flex")
    grade = stats_row.get("power_grade", "situational")
    scored = []
    for cid in lib.comps:
        det = lib.details(cid)
        if not det:
            continue
        slots = _comp_role_slots(det, catalog)
        if not slots:
            continue
        best_match = None
        for idx, sl in enumerate(slots):
            uid = sl["unit_id"]
            is_primary = sl["role"] in ("主C", "主坦")
            is_carry = sl["role"] in ("主C", "副C")
            is_tank = sl["role"] in ("主坦", "副坦")
            role_ok = (
                role == "flex"
                or (role == "tank" and is_tank)
                or (role != "tank" and is_carry)
            )
            emp_hit = uid in emp_champs
            sig_hit = uid in sig_champs
            # For specialist artifacts (e.g. Rapid Firecannon), only consider empirical holders as pivot targets!
            if grade == "specialist" and not emp_hit:
                continue
            rep_hit = next((iid for iid in (stats_row.get("replaces") or ()) if iid in sl["item_ids"]), None)
            pts = 0.0
            if emp_hit:
                pts += 2.8 if is_primary else 1.5
            elif sig_hit:
                pts += 1.9 if is_primary else (1.55 if rep_hit else 0.95)
            if role_ok and rep_hit:
                pts += 0.9 if is_primary else 0.65
            elif role_ok and is_primary:
                pts += 0.30
            if pts > 0 and (best_match is None or pts > best_match[0]):
                best_match = (pts, sl, rep_hit, emp_hit or sig_hit, emp_hit)
        if best_match and best_match[0] >= 1.4:
            st = det.get("stats") or {}
            c_avg = float(st["avg"]) if isinstance(st.get("avg"), (int, float)) else 4.6
            scored.append({
                "id": cid,
                "name": det["name"],
                "avg": round(c_avg, 2),
                "holder_id": best_match[1]["unit_id"],
                "holder_name": best_match[1]["unit_name"],
                "holder_role": best_match[1]["role"],
                "replaces_id": best_match[2],
                "replaces_name": catalog.name(best_match[2]) if best_match[2] else None,
                "sig_hit": best_match[3],
                "emp_hit": best_match[4],
                "_score": best_match[0] + max(0.0, (4.8 - c_avg) * 0.55),
            })
    scored.sort(key=lambda r: (-r["_score"], r["avg"], r["name"]))
    return scored[:limit]


def recommend_artifact_for_comp(
    catalog,
    artifact_id: str,
    comp_details: dict | None = None,
    *,
    stats_table: dict | None = None,
    held_items: list[str] | None = None,
) -> dict:
    """Evaluate how well an artifact fits a specific comp + already held items (replace / synergy / conflict)."""
    table = stats_table if stats_table is not None else artifact_stats_table(catalog)
    info = table.get(artifact_id)
    if not info:
        return {
            "id": artifact_id,
            "name": catalog.name(artifact_id) if catalog else str(artifact_id),
            "tier": "B", "avg": 4.35, "top4": 0.52, "win": 0.13,
            "tag": "", "tip": "", "champions": [],
            "fit_delta": 0.0, "fit_tag": None, "fit_tone": None,
            "holder_id": None, "holder_name": None, "holder_role": None,
            "replaces_id": None, "replaces_name": None,
            "synergy_note": None, "conflict_note": None, "advice_line": None,
            "reason": "暫無該神器數據",
        }

    held_list = [base_item_id(x) for x in (held_items or ()) if x]
    held_set = set(held_list)
    recipes = ((catalog.pack.get("recipes") or {}) if catalog else {})

    # Held-item golden synergy check (works both locked and unlocked!)
    synergy_note = None
    synergy_partner_ids: set[str] = set()
    for syn_ids, syn_desc in _ARTIFACT_SYNERGY_RULES.get(artifact_id, ()):
        synergy_partner_ids.update(syn_ids)
        if synergy_note is None:
            hit_syn = next((sid for sid in syn_ids if sid in held_set), None)
            if hit_syn:
                syn_nm = catalog.name(hit_syn) if catalog else hit_syn
                synergy_note = f"配已有【{syn_nm}】：{syn_desc}"

    # Held-item functional conflict / overlap check
    conflict_note = None
    conflict_penalty = 0.0
    if artifact_id in ("DA_Artifact_BlightingJewel", "DA_Artifact_StatikkShiv"):
        overlap_mr = next((x for x in ("DA_VoidStaff", "DA_IonicSpark") if x in held_set), None)
        if overlap_mr:
            nm = catalog.name(overlap_mr) if catalog else overlap_mr
            conflict_note = f"已有【{nm}】提供減魔抗，減抗部分重疊"
            conflict_penalty = 0.25 if artifact_id == "DA_Artifact_BlightingJewel" else 0.40
    if not conflict_note and artifact_id in ("DA_Artifact_DeathsDefiance", "DA_Artifact_WitsEnd"):
        sustain_hits = [x for x in held_list if x in _SUSTAIN_ITEMS]
        if len(sustain_hits) >= 2:
            conflict_note = "已有2件續航裝，定位重疊建議轉給副C/副坦"
            conflict_penalty = 0.35
    if not conflict_note and artifact_id in ("DA_Artifact_GamblersBlade", "DA_Artifact_RapidFireCannon"):
        as_hits = [x for x in held_list if x in _PURE_AS_ITEMS]
        if len(as_hits) >= 2:
            conflict_note = "已有2件攻速裝，缺爆發/保命時注意別溢出"
            conflict_penalty = 0.30

    grade = info.get("power_grade", "situational")
    grade_label = info.get("grade_label", "補位T2")
    power_score = float(info.get("power_score", 0.5))
    emp_champs = set(info.get("empirical_unit_ids") or ())

    base_advice = f"✨ {synergy_note}" if synergy_note else (f"⚠️ {conflict_note}" if conflict_note else None)
    base_out = {
        "id": artifact_id,
        "name": info["name"],
        "tier": info["tier"],
        "academy_tier": info.get("academy_tier"),
        "power_score": power_score,
        "power_grade": grade,
        "grade_label": grade_label,
        "verdict_unlocked": info.get("verdict_unlocked", ""),
        "empirical_units": info.get("empirical_units") or [],
        "empirical_unit_ids": list(emp_champs),
        "avg": info["avg"],
        "top4": info["top4"],
        "win": info["win"],
        "count": info["count"],
        "tag": info["tag"],
        "tip": info["tip"],
        "champions": info["champions"],
        "fit_delta": round((0.25 if synergy_note else 0.0) - conflict_penalty, 2),
        "fit_tag": None,
        "fit_tone": None,
        "holder_id": None,
        "holder_name": None,
        "holder_role": None,
        "replaces_id": None,
        "replaces_name": None,
        "synergy_note": synergy_note,
        "conflict_note": conflict_note,
        "advice_line": base_advice,
        "reason": info.get("verdict_unlocked") or info["tip"] or info["tag"],
    }
    if not comp_details:
        return base_out

    slots = _comp_role_slots(comp_details, catalog)
    sig_champs = set(info["champions"])
    role = info["role"]

    best_slot = None
    best_delta = -1.0
    best_rep = None
    best_rep_unbuilt = False
    best_rep_already_built = False
    best_sig = False
    best_emp = False

    _PURE_AD_CORE_ITEMS = frozenset({
        "DA_Deathblade", "DA_InfinityEdge", "DA_LastWhisper", "DA_KrakenSlayer",
        "DA_Bloodthirster", "DA_RunaansHurricane", "DA_SteraksGage", "DA_TitansResolve",
    })
    _PURE_AP_CORE_ITEMS = frozenset({
        "DA_RabadonsDeathcap", "DA_ArchangelsStaff", "DA_JeweledGauntlet",
        "DA_Morellonomicon", "DA_VoidStaff", "DA_NashorsTooth", "DA_HextechGunblade",
        "DA_AdaptiveHelm",
    })

    for sl in slots:
        uid = sl["unit_id"]
        is_primary = sl["role"] in ("主C", "主坦")
        is_carry = sl["role"] in ("主C", "副C")
        is_tank = sl["role"] in ("主坦", "副坦")
        slot_items = set(sl["item_ids"] or ())
        ad_cnt = sum(1 for iid in slot_items if iid in _PURE_AD_CORE_ITEMS)
        ap_cnt = sum(1 for iid in slot_items if iid in _PURE_AP_CORE_ITEMS)
        is_pure_ad_carry = is_carry and ad_cnt >= 1 and ap_cnt == 0
        is_pure_ap_carry = is_carry and ap_cnt >= 1 and ad_cnt == 0
        role_match = (
            role == "flex"
            or (role == "tank" and is_tank)
            or (
                role != "tank"
                and is_carry
                and not (role == "carry_ap" and is_pure_ad_carry)
                and not (role == "carry_ad" and is_pure_ap_carry)
            )
        )
        emp_hit = uid in emp_champs
        sig_hit = uid in sig_champs
        matched_reps = [iid for iid in info["replaces"] if iid in sl["item_ids"]]
        # Prefer replacing a core item that has NOT been built yet.
        unbuilt_rep = next((iid for iid in matched_reps if iid not in held_set), None)
        rep_hit = unbuilt_rep or (matched_reps[0] if matched_reps else None)
        rep_unbuilt = bool(unbuilt_rep)
        rep_is_synergy_combo = bool(rep_hit and not unbuilt_rep and rep_hit in synergy_partner_ids)
        rep_already_built = bool(matched_reps and not unbuilt_rep and held_set and not rep_is_synergy_combo)

        d = 0.0
        if emp_hit:
            d += 1.25 if is_primary else 0.75
            if grade == "specialist":
                # Empirical champion-specific spike (e.g. Rapid Firecannon on Mordekaiser)
                d += 0.95 if is_primary else 0.55
            if rep_unbuilt:
                d += 0.35
            elif rep_hit:
                d += 0.15
        elif sig_hit and role_match:
            d += 0.85 if is_primary else 0.45
            if rep_unbuilt:
                d += 0.35
            elif rep_hit:
                d += 0.15
        elif role_match and rep_unbuilt:
            d += 0.70 if is_primary else 0.38
        elif role_match and rep_hit:
            d += 0.42 if is_primary else 0.22
        elif role_match and is_primary:
            d += 0.25 if role == "flex" else 0.15
        else:
            d -= 0.45

        if rep_already_built and not emp_hit:
            d -= 0.25

        if best_slot is None or d > best_delta:
            best_slot = sl
            best_delta = d
            best_rep = rep_hit
            best_rep_unbuilt = rep_unbuilt
            best_rep_already_built = rep_already_built
            best_sig = sig_hit and role_match
            best_emp = emp_hit

    if best_slot is None:
        return base_out

    if synergy_note and best_delta > 0:
        best_delta += 0.28
    if conflict_penalty > 0 and not ((best_emp or best_sig) and artifact_id == "DA_Artifact_BlightingJewel"):
        best_delta -= conflict_penalty

    # Strength Gate: prevent weak or non-matching specialist artifacts from inflating past strong fitting choices.
    if grade == "weak":
        best_delta = min(best_delta, 0.45)
    elif grade == "specialist" and not best_emp:
        best_delta = min(best_delta, 0.25)

    if not conflict_note and best_rep_already_built:
        rep_nm_b = catalog.name(best_rep) if (best_rep and catalog) else ""
        conflict_note = f"同定位【{rep_nm_b}】已做出，可轉給副C/副坦"

    rep_name = catalog.name(best_rep) if best_rep else None
    holder_txt = f"{best_slot['role']} {best_slot['unit_name']}"
    saved_txt = ""
    if best_rep and best_rep_unbuilt:
        rec_parts = recipes.get(best_rep) or []
        if len(rec_parts) == 2 and catalog:
            saved_txt = f"省{catalog.name(rec_parts[0])}+{catalog.name(rec_parts[1])}"
        rep_txt = f"（替未做【{rep_name}】" + (f"，{saved_txt}）" if saved_txt else "）")
    elif rep_name:
        rep_txt = f"（替 {rep_name}）"
    else:
        rep_txt = ""

    is_primary_slot = best_slot["role"] in ("主C", "主坦")
    if grade == "weak":
        if best_delta >= 0.20:
            fit_tag, fit_tone = "偏弱過渡", "warn"
            reason = f"可給 {holder_txt}{rep_txt}，但版本數據偏弱（均名 {info['avg']:.2f}），優先選更強神器"
        else:
            fit_tag, fit_tone = "偏弱不契合", "warn"
            reason = f"版本數據偏弱（均名 {info['avg']:.2f}）且與當前核心不契合"
    elif grade == "specialist":
        if best_emp:
            fit_tag, fit_tone = "特化適配", "gold" if is_primary_slot else "good"
            reason = f"實證 Top-10 特化適配 {holder_txt}{rep_txt} · {info['tag']}"
        else:
            emp_str = "、".join(u["unit_name"] for u in (info.get("empirical_units") or [])[:2])
            fit_tag, fit_tone = "非特化核", "warn"
            reason = f"全場均名 {info['avg']:.2f} 偏弱，僅實證適配【{emp_str or '特定近戰'}】"
    elif (best_emp or (best_sig and grade == "commit")) and is_primary_slot:
        fit_tag, fit_tone = "絕配神器", "gold"
        emp_mark = "（實證Top-10）" if best_emp else ""
        reason = f"極配 {holder_txt}{rep_txt}{emp_mark} · {info['tag']}"
    elif best_delta >= 0.65:
        fit_tag, fit_tone = ("強力補強" if grade in ("commit", "strong") else "適配陣容"), "good"
        reason = f"推薦給 {holder_txt}{rep_txt} · {info['tag']}"
    elif best_delta >= 0.15:
        fit_tag, fit_tone = "可用過渡", None
        reason = f"可給 {holder_txt}{rep_txt}"
    else:
        fit_tag, fit_tone = "與陣偏離", "warn"
        reason = f"與當前核心定位不太契合（偏{info['tag']}）"

    advice_parts = []
    if synergy_note:
        advice_parts.append(f"✨ {synergy_note}")
    if conflict_note:
        advice_parts.append(f"⚠️ {conflict_note}")
    advice_line = "  |  ".join(advice_parts) if advice_parts else None

    is_mismatch = best_delta < 0.15 and not (best_emp or (best_sig and grade == "commit" and is_primary_slot))
    return {
        **base_out,
        "fit_delta": round(best_delta, 2),
        "fit_tag": fit_tag,
        "fit_tone": fit_tone,
        "holder_id": None if is_mismatch else best_slot["unit_id"],
        "holder_name": None if is_mismatch else best_slot["unit_name"],
        "holder_role": None if is_mismatch else best_slot["role"],
        "replaces_id": None if is_mismatch else best_rep,
        "replaces_name": None if is_mismatch else rep_name,
        "empirical_match": best_emp,
        "synergy_note": synergy_note,
        "conflict_note": conflict_note,
        "advice_line": advice_line,
        "reason": reason,
    }


def _resolve_target_comp_details(catalog, target_comp: str | None, source: str = "metatft") -> dict | None:
    if not target_comp or not catalog:
        return None
    for src in (source, "metatft", "academy"):
        if src not in ("metatft", "academy"):
            continue
        lib = CompLibrary(catalog, src)
        det = lib.details(target_comp)
        if det:
            return det
    return None


def compare_artifact_choices(
    catalog,
    choice_ids: list[str],
    target_comp: str | None = None,
    *,
    source: str = "metatft",
    scan: dict | None = None,
) -> dict:
    """Rank 2-4 Artifact Anvil choices for the live overlay (with held-item synergy & conflict checks)."""
    table = artifact_stats_table(catalog)
    comp_details = _resolve_target_comp_details(catalog, target_comp, source=source)
    held_items = _collect_held_base_items(scan)

    ranked = []
    for slot_idx, aid in enumerate(choice_ids[:5]):
        if not aid:
            ranked.append({
                "slot": slot_idx, "id": "", "name": "未確認", "tier": "?", "avg": 9.0,
                "score": -9.0, "fit_tag": None, "fit_tone": None,
                "summary": "暫未識別該神器選項", "advice_line": None, "reasons": [],
            })
            continue
        ev = recommend_artifact_for_comp(catalog, aid, comp_details, stats_table=table, held_items=held_items)
        t_row = table.get(aid) or {}
        p_score = float(ev.get("power_score", t_row.get("power_score", 0.5)))
        grade = ev.get("power_grade", "situational")
        grade_lbl = ev.get("grade_label", "補位T2")
        if comp_details:
            # Locked comp: prioritize 主C/主坦/副C slot compatibility while keeping dual-source power baseline.
            # Strongly penalize truly mismatched / off-role artifacts (e.g. AP EternalPact on pure-AD Draven)
            # so an unusable item never outscores a usable tank/carry artifact.
            if ev.get("fit_tag") == "與陣偏離":
                total_score = round(1.60 * p_score + ev["fit_delta"] * 1.45 - 0.65, 3)
            else:
                total_score = round(3.20 * p_score + ev["fit_delta"] * 1.35, 3)
            pivot_comps = []
            summary = ev["reason"]
        else:
            # Unlocked: lead with dual-source meta power & only suggest commit pivots for T0/commit artifacts.
            total_score = round(4.20 * p_score + ev["fit_delta"], 3)
            pivot_comps = _best_comps_for_artifact(catalog, aid, t_row, source=source, limit=2)
            if grade == "commit":
                ev["fit_tag"], ev["fit_tone"] = grade_lbl, "gold"
                if pivot_comps:
                    comp_str = " / ".join(c["name"] for c in pivot_comps)
                    summary = f"定陣直通：{comp_str}（均名 {ev['avg']:.2f}）"
                else:
                    summary = ev.get("verdict_unlocked") or ev["reason"]
            elif grade == "strong":
                ev["fit_tag"], ev["fit_tone"] = grade_lbl, "good"
                ref_str = (" · 順手配 " + "/".join(c["name"] for c in pivot_comps[:2])) if pivot_comps else ""
                summary = f"順手強裝（均名 {ev['avg']:.2f}），打工/補強好用，不必強定陣{ref_str}"
            elif grade == "specialist":
                ev["fit_tag"], ev["fit_tone"] = grade_lbl, "warn"
                summary = ev.get("verdict_unlocked") or ev["reason"]
            elif grade == "weak":
                ev["fit_tag"], ev["fit_tone"] = grade_lbl, "warn"
                summary = ev.get("verdict_unlocked") or ev["reason"]
                pivot_comps = []
            else:
                ev["fit_tag"], ev["fit_tone"] = grade_lbl, None
                summary = ev.get("verdict_unlocked") or ev["reason"]
        reasons = [summary]
        if ev.get("synergy_note"):
            reasons.append("✨ 裝備配合：" + ev["synergy_note"])
        if ev.get("conflict_note"):
            reasons.append("⚠️ 衝突提醒：" + ev["conflict_note"])
        if ev["tip"] and ev["tip"] != summary:
            reasons.append("思路：" + ev["tip"])
        ranked.append({
            "slot": slot_idx,
            **ev,
            "score": total_score,
            "summary": summary,
            "pivot_comps": pivot_comps,
            "reasons": reasons,
        })

    ranked.sort(key=lambda r: (-r["score"], r["avg"]))
    best = next((r for r in ranked if r.get("id")), None)
    action = f"優先選「{best['name']}」" if best else "等待識別神器四選一"
    return {
        "armory_kind": "artifact",
        "target_name": comp_details["name"] if comp_details else None,
        "action": action,
        "best": best,
        "choices": ranked,
    }


_JEWELED_LOTUS_AUG_IDS = frozenset({"DA_JeweledLotus_I", "DA_JeweledLotus_II"})
_SPELL_CRIT_ITEMS = frozenset({"DA_JeweledGauntlet", "DA_InfinityEdge"})


def _evaluate_standard_or_radiant_option(
    catalog,
    item_id: str,
    *,
    is_radiant: bool,
    comp_details: dict | None,
    held_items: list[str],
    strict_rules: dict,
    meta_usage: dict[str, int],
    has_lotus: bool = False,
    rad_table: dict | None = None,
    craft_table: dict | None = None,
) -> dict:
    """Score one Radiant (5-choice) or Completed Item Anvil (4-choice) option using dual-source real data."""
    base_id = base_item_id(item_id)
    name = catalog.name(item_id) if catalog else item_id
    base_name = catalog.name(base_id) if catalog else base_id
    held_set = set(held_items)
    recipes = (catalog.pack.get("recipes") or {}) if catalog else {}

    rad_tbl = rad_table if rad_table is not None else radiant_stats_table(catalog)
    cr_tbl = craft_table if craft_table is not None else craftable_stats_table(catalog)
    in_comp_delta_info = comp_item_delta(catalog, comp_details, base_id) if comp_details else None
    shrunk_delta = float(in_comp_delta_info["shrunk_delta"]) if in_comp_delta_info else 0.0
    delta_adj = max(-0.45, min(0.55, -shrunk_delta * 2.5)) if in_comp_delta_info else 0.0
    delta_note = (
        f"（本陣實測均名 {in_comp_delta_info['avg']:.2f}，Δ{in_comp_delta_info['delta']:+.2f}）"
        if (in_comp_delta_info and abs(in_comp_delta_info["delta"]) >= 0.06)
        else ""
    )

    if is_radiant:
        rad_row = rad_tbl.get(item_id)
        if rad_row:
            tier = rad_row["tier"]
            avg = rad_row["avg"]
            tip = rad_row["tip"]
            p_score = float(rad_row["power_score"])
        else:
            cr_row = cr_tbl.get(base_id)
            tier = cr_row["tier"] if cr_row else "A"
            avg = {"S": 3.98, "A": 4.10, "B": 4.22}.get(tier, 4.15)
            p_score = float(cr_row["power_score"]) if cr_row else 0.55
            tip = f"光明強化裝（基礎版 {tier} 級）"
        base_score = 3.80 * p_score
        sub_quality = 1.0 if tier == "S" else (0.82 if tier == "A" else (0.58 if tier == "B" else 0.35))
    else:
        cr_row = cr_tbl.get(base_id)
        if cr_row:
            tier = cr_row["tier"]
            p_score = float(cr_row["power_score"])
            sub_quality = float(cr_row["sub_quality"])
            tip = cr_row["tip"]
        else:
            usage = int(meta_usage.get(base_id, 0))
            if usage >= 10:
                tier, p_score, sub_quality = "S", 0.90, 0.95
            elif usage >= 5:
                tier, p_score, sub_quality = "A", 0.68, 0.72
            else:
                tier, p_score, sub_quality = "B", 0.38, 0.45
            tip = f"當前版本成裝（{usage}套主流陣使用）" if usage >= 3 else "偏向特定陣容的功能/補位成裝"
        # Display indicative tier placement proxy (avoiding raw survivorship-biased global avg on standard items)
        avg = round(float(in_comp_delta_info["avg"]), 2) if in_comp_delta_info else {"S": 4.05, "A": 4.22, "B": 4.42, "C": 4.55}.get(tier, 4.30)
        base_score = 2.60 * p_score + delta_adj

    fit_delta = 0.0
    fit_tag, fit_tone = None, None
    advice_line = None
    reasons = []

    # Team-utility overlap check (e.g. already have Sunfire/Morello/RedBuff or Evenshroud/LW or Ionic/Void)
    util_info = _team_utility_group_label(base_id)
    util_overlap_nm = None
    if util_info:
        grp, lbl = util_info
        ov = next((h for h in held_items if h in grp), None)
        if ov:
            util_overlap_nm = (catalog.name(ov) if catalog else ov, lbl)

    # Jeweled Lotus I/II already grants team-wide spell crit -> IE / JG overlap heavily and should not be recommended!
    lotus_overlap = bool(has_lotus and base_id in _SPELL_CRIT_ITEMS)

    if lotus_overlap:
        fit_delta = -0.95 if is_radiant else -1.35
        fit_tag, fit_tone = "暴擊重疊", "warn"
        summary = f"已有珠光蓮花（技能已可暴擊），【{base_name}】核心特效重疊，建議改拿純面板/前排裝"
        advice_line = "⚠️ 已選珠光蓮花：技能自帶暴擊，法爆/無盡收益大幅稀釋"
    elif comp_details:
        slots = _comp_role_slots(comp_details, catalog)
        best_match = None
        for sl in slots:
            is_primary = sl["role"] in ("主C", "主坦")
            is_carry = sl["role"] == "主C"
            if base_id in sl["item_ids"]:
                already = base_id in held_set
                rank = (4 if (is_primary and not already) else (3 if not already else 1), 1 if is_carry else 0)
                if best_match is None or rank > best_match[0]:
                    best_match = (rank, "exact", sl, base_id, already)
            else:
                for target_iid in sl["item_ids"]:
                    if target_iid in held_set:
                        continue
                    rule = strict_rules.get(target_iid)
                    if rule and (base_id in rule[0] or base_id in rule[1]):
                        is_strict = base_id in rule[0]
                        rank = (2 if (is_primary and is_strict) else 1, 1 if is_carry else 0)
                        if best_match is None or rank > best_match[0]:
                            best_match = (rank, "sub", sl, target_iid, False)

        if best_match:
            _, mkind, sl, target_iid, already = best_match
            holder_txt = f"{sl['role']} {sl['unit_name']}"
            if mkind == "exact" and not already:
                is_primary = sl["role"] in ("主C", "主坦")
                if is_radiant and tier == "C":
                    fit_delta = 0.85 if is_primary else 0.45
                    fit_tag, fit_tone = "弱光明核心", "warn"
                    summary = f"雖為 {holder_txt} 核心光明版，但該光明均名 {avg:.2f} 偏弱，可優先看 S/A 光明"
                else:
                    fit_delta = 1.85 if sl["role"] == "主C" else (1.50 if sl["role"] == "主坦" else 0.95)
                    fit_tag = ("極配光明" if is_radiant else "核心缺口") if is_primary else "副核補強"
                    fit_tone = "gold" if is_primary else "good"
                    rec_parts = recipes.get(base_id) or []
                    saved = f"（省{catalog.name(rec_parts[0])}+{catalog.name(rec_parts[1])}）" if len(rec_parts) == 2 and catalog else ""
                    summary = (
                        f"直補 {holder_txt} 未做神裝的光明升級版{saved}"
                        if is_radiant else f"直補 {holder_txt} 未做核心裝{saved}{delta_note}"
                    )
            elif mkind == "sub":
                t_nm = catalog.name(target_iid) if catalog else target_iid
                raw_sub = 1.05 if sl["role"] in ("主C", "主坦") else 0.60
                fit_delta = round(raw_sub * sub_quality, 2)
                if tier in ("B", "C") and not is_radiant:
                    fit_tag, fit_tone = f"偏弱平替({tier}級)", "warn"
                    summary = f"僅作 {holder_txt}【{t_nm}】降檔平替（【{base_name}】為版本 {tier} 級，非剛需慎拿）"
                else:
                    fit_tag = "適配光明" if is_radiant else "優質平替"
                    fit_tone = "good"
                    summary = f"可頂替 {holder_txt} 未做【{t_nm}】" + ("的光明上位" if is_radiant else f"（{tier}級平替{delta_note}）")
            else:
                fit_delta = -0.35 if is_radiant else -0.55
                fit_tag, fit_tone = "已有重復", "warn"
                summary = f"【{base_name}】已做出，重復拿收益下降，僅缺裝備時轉給副核"
                advice_line = f"⚠️ 已有【{base_name}】，優先拿未做完的核心缺口"
        else:
            fit_delta = -0.25 if not is_radiant else (0.10 if tier == "S" else -0.15)
            fit_tag = "T0泛用光明" if (is_radiant and tier == "S") else ("弱勢光明" if (is_radiant and tier == "C") else "非核心裝")
            fit_tone = "good" if (is_radiant and tier == "S") else "warn"
            summary = f"非當前陣容核心裝 · {tip}" if is_radiant else f"非目標核心裝（{tip}）"

        if util_overlap_nm and fit_tone != "warn":
            ov_nm, ov_lbl = util_overlap_nm
            fit_delta -= 0.65
            fit_tag, fit_tone = "功能重復", "warn"
            advice_line = f"⚠️ 已有【{ov_nm}】提供{ov_lbl}，避免重復拿同功能裝"
    else:
        summary = tip
        if util_overlap_nm:
            ov_nm, ov_lbl = util_overlap_nm
            fit_delta -= 0.45
            fit_tag, fit_tone = "功能重復", "warn"
            advice_line = f"⚠️ 已有【{ov_nm}】提供{ov_lbl}，功能重疊"
        elif is_radiant and tier == "S":
            fit_tag, fit_tone = "T0光明", "gold"
        elif is_radiant and tier == "C":
            fit_tag, fit_tone = "偏弱光明", "warn"
        elif not is_radiant and tier == "S":
            fit_tag, fit_tone = "S級成裝", "gold"
        elif not is_radiant and tier in ("B", "C"):
            fit_tag, fit_tone = f"偏弱({tier}級)", "warn"

    reasons.append(summary)
    if advice_line:
        reasons.append(advice_line)
    if tip and tip not in summary:
        reasons.append("定位：" + tip)

    return {
        "id": item_id,
        "name": name,
        "tier": tier,
        "avg": avg,
        "score": round(base_score + fit_delta, 3),
        "fit_delta": round(fit_delta, 2),
        "fit_tag": fit_tag,
        "fit_tone": fit_tone,
        "summary": summary,
        "advice_line": advice_line,
        "reasons": reasons,
    }


def _evaluate_component_anvil(
    catalog,
    choice_ids: list[str],
    comp_details: dict | None,
    scan: dict | None,
    *,
    owned_augments: list[str] | None = None,
) -> list[dict]:
    """Rank Component Anvil 4-choice options using bench pairing & locked-comp deficits."""
    from collections import Counter
    from .overlay_model import craftable_and_carousel

    recipes = (catalog.pack.get("recipes") or {}) if catalog else {}
    bench_parts = Counter((scan or {}).get("inventory_components") or {})
    # Compute comp-specific missing items & role priority if locked
    missing_by_role: list[tuple[str, str, str, list[str]]] = []
    part_deficit = Counter()
    if comp_details and catalog:
        hints = craftable_and_carousel(scan or {}, comp_details, catalog, owned_augments=owned_augments)
        for m in (hints.get("missing_items") or ()):
            iid = m.get("id")
            rec = recipes.get(iid) or []
            if len(rec) == 2:
                missing_by_role.append((iid, m.get("name") or catalog.name(iid), m.get("role") or "核心", list(rec)))
                part_deficit.update(rec)
    part_deficit = part_deficit - bench_parts

    _UNIV_PART_RANK = {
        "DA_Component_RecurveBow": (1.0, "攻速/破甲/羊刀通用核心散件"),
        "DA_Component_BFSword": (0.95, "物理輸出與青龍刀通用核心散件"),
        "DA_Component_NeedlesslyLargeRod": (0.92, "法強爆發與羊刀/鬼書通用散件"),
        "DA_Component_TearOfTheGoddess": (0.90, "法系啓動裝（青龍刀/藍霸符/虛空）關鍵散件"),
        "DA_Component_ChainVest": (0.88, "石像鬼/日炎/泰坦前排核心散件"),
        "DA_Component_GiantsBelt": (0.86, "狂徒/日炎/血手前排通用散件"),
        "DA_Component_NegatronCloak": (0.82, "石像鬼/飲血/離子/薄暮百搭散件"),
        "DA_Component_SparringGloves": (0.84, "無盡/法爆/正義雙爆通用散件"),
        "DA_Component_Spatula": (1.10, "金鏟鏟：可合成高階轉職紋章"),
        "DA_Component_FryingPan": (1.10, "金鍋鍋：可合成高階職業紋章"),
    }

    ranked = []
    for slot_idx, cid in enumerate(choice_ids[:5]):
        if not cid:
            continue
        nm = catalog.name(cid) if catalog else cid
        base_u, univ_tip = _UNIV_PART_RANK.get(cid, (0.70, "基礎散件"))
        score = base_u
        fit_tag, fit_tone = None, None
        advice_line = None
        summary = univ_tip

        if comp_details:
            # Check if picking this component IMMEDIATELY crafts an unbuilt core item with an existing bench part!
            instant_hit = None
            for iid, inm, role, rec in missing_by_role:
                if cid not in rec:
                    continue
                other = rec[1] if rec[0] == cid else rec[0]
                if bench_parts.get(other, 0) > 0:
                    prio = 3 if role == "主C" else (2 if role == "主坦" else 1)
                    if instant_hit is None or prio > instant_hit[0]:
                        instant_hit = (prio, iid, inm, role, other)
            if instant_hit:
                prio, _, inm, role, other = instant_hit
                other_nm = catalog.name(other) if catalog else other
                score += 2.6 if role == "主C" else (2.1 if role == "主坦" else 1.4)
                fit_tag, fit_tone = "立合成裝", "gold"
                summary = f"與備戰【{other_nm}】立合 {role} 核心【{inm}】！"
                advice_line = f"✨ 拿到直接合成【{inm}】，戰力立刻提升"
            elif part_deficit.get(cid, 0) > 0:
                need_cnt = int(part_deficit[cid])
                want_items = [inm for _, inm, _, rec in missing_by_role if cid in rec][:2]
                is_carry_need = any(role == "主C" and cid in rec for _, _, role, rec in missing_by_role)
                score += (1.5 if is_carry_need else 1.1) + min(0.4, need_cnt * 0.15)
                fit_tag, fit_tone = "核心缺件", "good"
                summary = f"當前缺 {need_cnt} 個（合 {' / '.join(want_items)}）"
            else:
                score -= 0.4
                fit_tag, fit_tone = "暫不缺件", "warn"
                summary = f"目標核心暫不缺此散件 · {univ_tip}"
        else:
            # Unlocked: still show immediate versatile crafts with bench parts!
            pair_craft = None
            for iid, rec in recipes.items():
                if len(rec) == 2 and cid in rec and "Emblem" not in iid and "Tactician" not in iid:
                    other = rec[1] if rec[0] == cid else rec[0]
                    if bench_parts.get(other, 0) > 0:
                        pair_craft = (catalog.name(other), catalog.name(iid))
                        break
            if pair_craft:
                score += 0.65
                fit_tag, fit_tone = "立合過渡", "good"
                summary = f"可與備戰【{pair_craft[0]}】立合【{pair_craft[1]}】"

        tier = "S" if score >= 2.5 else ("A" if score >= 1.5 else "B")
        ranked.append({
            "slot": slot_idx,
            "id": cid,
            "name": nm,
            "tier": tier,
            "avg": 4.2,
            "score": round(score, 3),
            "fit_tag": fit_tag,
            "fit_tone": fit_tone,
            "summary": summary,
            "advice_line": advice_line,
            "reasons": [summary] + ([advice_line] if advice_line else []),
        })
    ranked.sort(key=lambda r: (-r["score"], r["slot"]))
    return ranked


def compare_armory_choices(
    catalog,
    armory_kind: str,
    choice_ids: list[str],
    target_comp: str | None = None,
    *,
    source: str = "metatft",
    scan: dict | None = None,
    owned_augments: list[str] | None = None,
) -> dict:
    """Unified recommender for all 5 armory modals: artifact, radiant, completed, component, emblem."""
    kind = str(armory_kind or "artifact")
    if kind == "artifact":
        return compare_artifact_choices(catalog, choice_ids, target_comp, source=source, scan=scan)
    if kind == "emblem":
        return compare_emblem_choices(catalog, choice_ids, target_comp, source=source, scan=scan)

    comp_details = _resolve_target_comp_details(catalog, target_comp, source=source)
    held_items = _collect_held_base_items(scan)
    aug_pool = list(owned_augments or ()) + list((scan or {}).get("owned_augments") or ())
    has_lotus = any(str(a) in _JEWELED_LOTUS_AUG_IDS for a in aug_pool if a)

    if kind == "component":
        ranked = _evaluate_component_anvil(catalog, choice_ids, comp_details, scan, owned_augments=aug_pool)
        best = ranked[0] if ranked else None
        return {
            "armory_kind": "component",
            "target_name": comp_details["name"] if comp_details else None,
            "action": f"優先拿「{best['name']}」" if best else "等待識別散件鍛造器",
            "best": best,
            "choices": ranked,
        }

    # Radiant (5-choice) or Completed Item Anvil (4-choice)
    from .overlay_model import _STRICT_SLOT_RULES
    meta_usage: dict[str, int] = {}
    if catalog:
        for c in (catalog.pack.get("comps") or ()):
            for b in (c.get("builds") or ()):
                for iid in (b.get("items") or ()):
                    bi = base_item_id(iid)
                    meta_usage[bi] = meta_usage.get(bi, 0) + 1

    rad_tbl = radiant_stats_table(catalog)
    cr_tbl = craftable_stats_table(catalog)
    is_rad = (kind == "radiant")
    ranked = []
    for slot_idx, iid in enumerate(choice_ids[:5]):
        if not iid:
            continue
        row = _evaluate_standard_or_radiant_option(
            catalog, iid,
            is_radiant=is_rad,
            comp_details=comp_details,
            held_items=held_items,
            strict_rules=_STRICT_SLOT_RULES,
            meta_usage=meta_usage,
            has_lotus=has_lotus,
            rad_table=rad_tbl,
            craft_table=cr_tbl,
        )
        row["slot"] = slot_idx
        ranked.append(row)
    ranked.sort(key=lambda r: (-r["score"], r["avg"], r["slot"]))
    best = ranked[0] if ranked else None
    lbl = "光明裝" if is_rad else "成裝"
    return {
        "armory_kind": kind,
        "target_name": comp_details["name"] if comp_details else None,
        "action": f"優先選「{best['name']}」" if best else f"等待識別{lbl}選項",
        "best": best,
        "choices": ranked,
    }


def best_artifacts_for_comp(catalog, comp_details: dict, *, limit: int = 6) -> list[dict]:
    """Return the highest-value artifacts for a given comp (filtering out weak T3 traps)."""
    if not catalog or not comp_details:
        return []
    table = artifact_stats_table(catalog)
    scored = []
    for aid, info in table.items():
        if info.get("power_grade") == "weak":
            continue
        ev = recommend_artifact_for_comp(catalog, aid, comp_details, stats_table=table)
        if ev["fit_delta"] >= 0.45:
            p_score = float(info.get("power_score", 0.5))
            scored.append({**ev, "total_score": round(ev["fit_delta"] * 1.35 + p_score * 3.20, 3)})
    scored.sort(key=lambda r: (-r["total_score"], r["avg"]))
    return scored[:limit]


def artifact_comp_bonus(catalog, held_artifacts: list[str], comp_details: dict, *, stats_table: dict | None = None) -> tuple[float, list[str]]:
    """Compute strength-gated board-direction fit bonus & concise reasons for held artifacts."""
    if not held_artifacts or not comp_details:
        return 0.0, []
    table = stats_table if stats_table is not None else artifact_stats_table(catalog)
    total_bonus = 0.0
    reasons = []
    for aid in dict.fromkeys(held_artifacts):
        if not is_artifact_item(aid):
            continue
        ev = recommend_artifact_for_comp(catalog, aid, comp_details, stats_table=table)
        grade = ev.get("power_grade", "situational")
        if grade == "weak":
            # Never warp comp direction around statistically weak artifacts (e.g. Fishbones, Forbidden Idol).
            continue
        if grade == "specialist":
            if ev.get("empirical_match"):
                total_bonus += 0.11
                reasons.append(f"已持特化神器【{ev['name']}】· {ev['reason']}")
            continue
        if ev["fit_tone"] == "gold":
            total_bonus += 0.16 if grade == "commit" else 0.10
            reasons.append(f"已持有絕配神器【{ev['name']}】· {ev['reason']}")
        elif ev["fit_tone"] == "good":
            total_bonus += 0.09 if grade == "commit" else 0.06
            reasons.append(f"已持有適配神器【{ev['name']}】· {ev['reason']}")
    return min(0.24, round(total_bonus, 3)), reasons[:2]
