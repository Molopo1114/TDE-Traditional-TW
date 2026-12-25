from collections import Counter
import re

from .data import Catalog
from .models import Advice, GameState
from .composition import strength_table
from .academy import augment_rating, reference, stats_text


def rank_comps(state: GameState, catalog: Catalog) -> list[Advice]:
    units = state.board + state.bench
    if not units and not state.items:
        return []
    # Until the stage is read, do not assume that one unupgraded unit is enough.
    limited_context = not state.stage or int(state.stage[0]) <= 2
    owned = {unit.id for unit in units}
    held = Counter(item for item in state.items + [item for unit in units for item in unit.items]
                   if not any(tag in item.casefold() for tag in ("consumable", "reforger", "itemremover", "duplicator")))
    ranked = []
    for strength_row in strength_table(catalog, state.comp_goal):
        # A strong existing lineup must not disappear behind a global top-half
        # cutoff. Keep the statistical quality floor, then compare resource fit.
        if not strength_row["qualified"]:
            continue
        comp = strength_row["comp"]
        if comp.get("provider") == "TFT Academy":
            if comp.get("requirements_unknown") or not set(comp.get("required_augments", [])) <= set(state.augments):
                continue
            if not Counter(comp.get("required_items", [])) <= held:
                continue
        matching = owned.intersection(comp["units"])
        core = {build["unit"] for build in comp["builds"]}
        primary = comp["builds"][0]["unit"] if comp.get("builds") else None
        primary_matched = bool(primary and primary in matching)
        best_stars = {identifier: max(u.stars if u.stars_known else 1 for u in units if u.id == identifier) for identifier in owned}
        def unit_weight(identifier):
            return (4 if identifier == primary else 2 if identifier in core else 1) * (1 + .8 * (best_stars[identifier] - 1))
        match_score = sum(unit_weight(unit) for unit in matching)
        wanted = Counter(item for build in comp["builds"] for item in build["items"])
        item_matches = sum((wanted & held).values())
        remaining = Counter(state.items)
        craftable = []
        for item in wanted - held:
            recipe = catalog.pack.get("recipes", {}).get(item)
            if recipe and Counter(recipe) <= remaining:
                remaining.subtract(recipe)
                craftable.append(item)
        item_matches += len(craftable)
        labels = comp["name"].split(" · ")
        augment_matches = []
        for augment in state.augments:
            description = catalog.entities["augments"][augment].get("description", "")
            if any(len(label) >= 2 and label in description for label in labels):
                augment_matches.append(augment)
        transition = sum(max(0, best_stars[unit] - 1) for unit in owned - set(comp["units"]))
        # One secondary gear holder is not an anchor for a whole new direction.
        if not primary_matched and len(matching) < 2 and not item_matches and not augment_matches:
            continue
        upgraded_primary = primary_matched and any(unit.id == primary and unit.stars_known and unit.stars >= 2 for unit in units)
        if limited_context and len(matching) < 2 and not upgraded_primary and not item_matches and not augment_matches:
            # Two unrelated observed units are still just one matched opening
            # anchor. Count evidence for this direction, not total team size.
            continue
        held_weight = sum(unit_weight(unit) for unit in owned)
        roster_coverage = len(matching) / max(1, len(set(comp["units"])))
        unit_fit = .25 * primary_matched + .50 * match_score / max(1, held_weight) + .25 * roster_coverage
        item_fit = min(1, item_matches / max(1, sum(held.values()))) if held else 0
        fit = .65 * unit_fit + .35 * item_fit if held else unit_fit
        switch_cost = min(2.0, transition * .4)
        score = 6 * fit + 3 * strength_row["strength"] - switch_cost
        if state.target_comp == comp["id"]:
            score += .3
        item_note = f"已讀裝備匹配 {item_matches} 件" if held or "items" in state.known_fields else "裝備未讀取"
        matched_names = "、".join(catalog.name(unit) for unit in sorted(matching, key=lambda unit: (unit != primary, unit not in core, catalog.name(unit))))
        primary_note = (f"主軸「{catalog.name(primary)}」" + ("已匹配" if primary_matched else "未確認")) if primary else "來源未標明主軸"
        reasons = [f"{primary_note}；名單重合 {len(matching)}/{len(set(comp['units']))} 名" + (f"（{matched_names}）" if matched_names else "") + f"；{item_note}。",
                   stats_text(comp)]
        missing = [catalog.name(unit) for unit in comp["units"] if unit not in owned]
        reasons.append("缺少弈子：" + "、".join(missing))
        if craftable:
            reasons.append("現有散件可合成：" + "、".join(catalog.name(item) for item in craftable) + "。")
        if augment_matches:
            reasons.append("已選強化與該方向有關聯：" + "、".join(catalog.name(augment) for augment in augment_matches) + "。")
        shop = [catalog.name(unit) for unit in state.shop if unit in comp["units"]]
        if shop:
            reasons.append("本輪商店中的陣容牌：" + "、".join(shop) + "。購買前核對當前星級與裝備方向。")
        if not units:
            reasons.append("當前只按裝備篩選方向，尚未確認來牌，不要直接鎖陣。")
        if state.stage and int(state.stage[0]) <= 3:
            reasons.append("開局優先對子、二星和現有裝備的承接能力；這是後續方向，不要求現在湊齊終局陣容。")
        if len(owned - set(comp["units"])) >= 4:
            reasons.append("已有多張陣外棋子，轉陣前需評估賣卡、星級和當前戰力的損失。")
        ranked.append(Advice(comp["name"], " / ".join(catalog.name(unit) for unit in comp["units"]), reasons,
                             {"comp": comp, "matched": sorted(matching), "strength": strength_row["strength"],
                              "fit": fit, "primary": primary, "primary_matched": primary_matched,
                              "roster_coverage": roster_coverage,
                              "switch_cost": switch_cost if all(u.stars_known for u in units) else None,
                              "score_type": "來源質量篩選後的局面適配分，不等於勝率"}, score))
    return sorted(ranked, key=lambda advice: advice.score, reverse=True)


def augment_advice(state: GameState, catalog: Catalog, comp: dict | None) -> list[Advice]:
    results = []
    stage = int(state.stage.split("-")[0]) if state.stage else None
    for identifier in state.choices:
        entry = catalog.entities["augments"][identifier]
        description = re.sub(r"<[^>]+>", "", entry.get("description", ""))
        rating = augment_rating(catalog, identifier, state.stage)
        tier = rating.get("tier")
        score = {"S": 3, "A": 2, "B": 1, "C": 0, "D": -1}.get(tier, 0)
        reasons = [f"{rating['provider']} 專家評級 {tier}（{rating.get('stage') or '通用'}）。" if tier else "當前數據源沒有適用於本階段的該強化評級。", description]
        if re.search("金幣|經驗|免費.*刷新|刷新.*免費", description):
            reasons.append("包含經濟資源，需按效果中的到賬回合規劃花費。")
            if stage and stage <= 3:
                score += 0.4
            if state.hp is not None and state.hp <= 30:
                score -= 0.6
                reasons.append("當前血量較低，延遲收益需要與立即補強的選項比較。")
        if comp:
            labels = comp["name"].split(" · ")
            synergies = [name for name in labels if len(name) >= 2 and name in description]
            if synergies:
                score += 0.8
                reasons.append("與候選方向「" + "、".join(synergies) + "」有文字效果上的關聯。")
        reasons.append("當前排序由專家評級與少量局勢規則生成，尚無條件化勝率。")
        results.append(Advice(entry["name"], "候選強化比較", reasons, {"source_type": "專家評級＋效果規則", "id": identifier}, score))
    return sorted(results, key=lambda advice: advice.score, reverse=True)


def item_advice(state: GameState, catalog: Catalog, comps: list[Advice]) -> list[Advice]:
    results = []
    owned = {unit.id: unit for unit in state.board + state.bench}
    if not state.items:
        return [Advice("錄入當前裝備與散件", "裝備庫中的物品用於判斷現在合成或留件。", ["在左側裝備列表中逐個添加，重復散件按實際數量添加。"])]
    desired = {}
    for rank, advice in enumerate(comps[:3]):
        for build in advice.evidence["comp"]["builds"]:
            for item in build["items"]:
                desired.setdefault(item, []).append((build["unit"], advice.title, rank))
    recipes = catalog.pack.get("recipes", {})
    supply = Counter(state.items)
    choices = [(item, None) for item in supply]
    for item, recipe in recipes.items():
        if Counter(recipe) <= supply:
            choices.append((item, recipe))
    for identifier, recipe in choices:
        if identifier not in desired:
            continue
        targets = desired[identifier]
        targets = sorted(targets, key=lambda entry: (entry[0] not in owned, entry[2]))
        target, comp_name, rank = targets[0]
        if target in owned and len(owned[target].items) >= 3:
            continue
        action = "可以合成" if recipe else "已有成裝"
        reasons = [f"候選陣容「{comp_name}」的常見出裝包含這件裝備。"]
        rating = reference(catalog).get("item_tiers", {}).get(identifier, {})
        if rating:
            reasons.append(f"TFT Academy 通用裝備評級 {rating['tier']}；具體價值仍取決於攜帶者與當前裝備組合。")
        if recipe:
            reasons.append("消耗散件：" + " ＋ ".join(catalog.name(item) for item in recipe) + "。各方案分別比較，散件不可重復使用。")
        if target not in owned:
            reasons.append("目標弈子尚未持有，先保留或交給合適過渡棋子時，應考慮之後賣卡轉裝。")
        if state.hp is not None and state.hp <= 40:
            reasons.append("當前血量偏低，能立即給在場弈子帶來收益的合成值得優先比較。")
        results.append(Advice(catalog.name(identifier), f"{action} · 目標 {catalog.name(target)}", reasons,
                              {"item": identifier, "target": target, "recipe": recipe, "source_type": "陣容常見出裝"}, 3 - rank + (target in owned)))
    if not results:
        results.append(Advice("保留散件並核對目標出裝", "當前物品未匹配到前三候選陣容的已知合成。", ["可查看陣容頁的常見出裝，並核對裝備配方數據。", "尚未建立完整即時戰力模型，無法精確估計現在合裝增加多少勝率。 "]))
    return sorted(results, key=lambda advice: advice.score, reverse=True)


def economy_advice(state: GameState, catalog: Catalog, comp: dict | None) -> list[Advice]:
    if state.gold is None or state.level is None:
        return [Advice("先確認金幣與等級", "這兩項決定可用預算。", ["識別未讀出的數值保留為空，請先校准或手動填寫。"])]
    gold, level = state.gold, state.level
    own = {}
    for unit in state.board + state.bench:
        if unit.id not in own or unit.stars > own[unit.id].stars:
            own[unit.id] = unit
    missing = [build["unit"] for build in (comp or {}).get("builds", []) if build["unit"] not in own or own[build["unit"]].stars < 2]
    targets = "、".join(catalog.name(unit) for unit in missing[:3]) or "尚未指定核心升級目標"
    reserve = min(gold, sum(catalog.entities["champions"][unit].get("cost", 0) for unit in missing[:2]))
    excess = max(0, gold - 50 - reserve)
    budget = max(0, gold - 20 - reserve)
    stage = int(state.stage.split("-")[0]) if state.stage else None
    urgent = (state.hp is not None and state.hp <= 30) or state.strength == "weak" or (state.streak is not None and state.streak <= -3)
    can_level = False
    rules = catalog.pack.get("level_xp", {})
    required_xp = state.xp_max if state.xp_max is not None else rules.get(str(level))
    xp_cost = None
    if required_xp is not None and state.xp is not None:
        xp_cost = max(0, ((required_xp - state.xp + 3) // 4) * 4)
        can_level = xp_cost <= gold - reserve
    if stage is not None and stage <= 2 and not urgent and state.plan != "reroll":
        return [Advice("開局先用自然來牌補質量", "暫不為指定單卡大量D牌；優先二星、合理前後排和裝備承接。",
                       [f"當前 {state.stage}，{level} 級，{gold} 金幣。", "保留能組成對子和已有羈絆的來牌；是否升人口取決於連勝價值與棋盤質量。",
                        "戰力或血量承壓時應轉為小搜補強；這條建議不表示當前棋盤一定安全。"], {"conditional": True}, 2)]
    if not state.board or state.hp is None or any(not unit.stars_known for unit in state.board):
        if stage is not None and stage >= 4:
            return [Advice("先判斷本回合補強需求", "核心未二星或正在大掉血：先D到關鍵提升；棋盤已穩定：再考慮升級和留經濟。",
                           [f"當前 {state.stage}，{level} 級，{gold} 金幣。", "尚未確認棋盤或血量，不能把未知局勢當作安全存錢。",
                            "沒有明確提升目標時停止無目的刷新；保留買卡預算。"], {"conditional": True, "missing": [x for x, v in [("棋盤", state.board), ("血量", state.hp is not None), ("星級", all(unit.stars_known for unit in state.board))] if not v]}, 0)]
        return [Advice("按質量決定小搜或留經濟", "若前後排未成型或連續大敗，先小搜補二星；能穩住則為升級留錢。",
                       ["當前缺少足夠棋盤或血量信息，無法給出確定的D牌額度。", "不要僅因為金幣接近50就忽略本回合掉血風險。"], {"conditional": True}, 0)]
    results = [
        Advice("現在搜牌", f"預留買卡 {reserve} 金幣，示例保留 20 金幣，可刷新 {budget // 2} 次。",
               [f"觀察的升級目標：{targets}。", "低血量或核心星級不足時可優先考慮，停止線需要按本輪結果調整。", "這是預算計算；共享卡池、解鎖狀態等未確認時，暫不輸出命中概率。"], score=3 if urgent else 1),
        Advice("存錢／只搜利息以上", f"預留買卡後，50 金幣以上可刷新 {excess // 2} 次。",
               ["僅在現有棋盤能穩住、已有合適質量時等待；大掉血或核心未成型時改為補強。", "這是血量與質量規則，尚無精確戰鬥預測。"], score=0 if urgent else (0.5 if stage and stage >= 5 and state.strength != "strong" else 2)),
        Advice("先升級再搜", f"升級預計花 {xp_cost} 金幣。" if xp_cost is not None else "需要確認當前經驗和本版本升級經驗表。",
               [f"目標：從 {level} 人口向下一人口推進。", f"扣除升級與買卡後可刷新 {max(0, gold - (xp_cost or 0) - reserve) // 2} 次。" if can_level else "當前缺少可驗證的升級預算，先核對數據後執行。"], score=1.5 if can_level and not urgent else -1),
    ]
    return sorted(results, key=lambda advice: advice.score, reverse=True)


def recommend(state: GameState, catalog: Catalog) -> dict[str, list[Advice]]:
    state.validate()
    catalog.validate_state(state)
    comps = rank_comps(state, catalog)
    primary = comps[0].evidence["comp"] if comps else None
    return {"陣容": comps[:5], "海克斯": augment_advice(state, catalog, primary),
            "裝備": item_advice(state, catalog, comps), "搜牌與經濟": economy_advice(state, catalog, primary)}
