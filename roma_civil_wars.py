#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — BELLUM CIVILE.

Полноценный пакет гражданских войн поверх мировой карты из 44 регионов.
Модуль не заменяет старый локальный "мятеж одной AI-фракции", а строит
стратегический раскол Республики: часть легионов и регионов переходит к
мятежникам, начинается борьба за города, а исход войны меняет режим.

Публичный контракт:
    ensure_state(player, ctx=None)
    process_turn(player, ctx=None)
    risk_breakdown(player, ctx=None)
    start_civil_war(player, ctx=None, kind=None, leader_name=None)
    active_war(player, ctx=None)
"""
from __future__ import annotations

import copy
import random
import uuid
from typing import Any

try:
    import roma_world_regions as WORLD_REGIONS
except Exception:
    WORLD_REGIONS = None

MODULE_VERSION = "1.0.0-bellum-civile"
SCHEMA_VERSION = 1
MAX_HISTORY = 200
ROME = "rome"


def _i(value: Any, default: int = 0, low: int | None = None, high: int | None = None) -> int:
    try:
        value = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        value = default
    if low is not None:
        value = max(low, value)
    if high is not None:
        value = min(high, value)
    return value


def _clamp(value: Any, low: int = 0, high: int = 100, default: int = 0) -> int:
    return _i(value, default, low, high)


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _ctx(ctx: dict | None) -> dict:
    return ctx if isinstance(ctx, dict) else {}


def _rng(player: Any, *parts: Any) -> random.Random:
    seed = "|".join(str(x) for x in (getattr(player, "turn", 1), getattr(player, "year", 0), *parts))
    return random.Random(seed)


def _log(player: Any, ctx: dict, text: str) -> None:
    try:
        event_log = getattr(player, "event_log", None)
        if not isinstance(event_log, list):
            event_log = []
            player.event_log = event_log
        event_log.append(text)
        del event_log[:-10]
    except Exception:
        pass
    fn = ctx.get("log_event")
    if callable(fn):
        try:
            fn(player, text)
        except Exception:
            pass
    annales = ctx.get("ANNALES")
    if annales is not None and hasattr(annales, "record_event"):
        try:
            annales.record_event(
                player,
                category="civil_war",
                title="Bellum Civile",
                text=text,
                severity=4,
                data={"system": "bellum_civile", "turn": _i(getattr(player, "turn", 1), 1)},
            )
        except Exception:
            pass


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    state = getattr(player, "civil_war_system", None)
    if not isinstance(state, dict):
        state = {}
        player.civil_war_system = state
    state.setdefault("schema", SCHEMA_VERSION)
    state.setdefault("version", MODULE_VERSION)
    state.setdefault("counter", 0)
    state.setdefault("cooldown_until", 0)
    state.setdefault("last_tick_turn", 0)
    state.setdefault("active_wars", [])
    state.setdefault("history", [])
    state.setdefault("warnings", [])
    state["active_wars"] = [w for w in _list(state.get("active_wars")) if isinstance(w, dict)]
    state["history"] = [w for w in _list(state.get("history")) if isinstance(w, dict)][-MAX_HISTORY:]
    state["warnings"] = [str(x) for x in _list(state.get("warnings"))][-30:]
    state["schema"] = SCHEMA_VERSION
    state["version"] = MODULE_VERSION
    player.civil_wars = state  # удобный alias и совместимость с будущими патчами
    return state


def active_war(player: Any, ctx: dict | None = None) -> dict | None:
    state = ensure_state(player, ctx)
    for war in _list(state.get("active_wars")):
        if isinstance(war, dict) and war.get("status") == "active":
            return war
    return None


def _roman_regions(player: Any, ctx: dict) -> list[str]:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is not None and hasattr(world, "controlled_regions"):
        try:
            return list(world.controlled_regions(player, ROME, ctx))
        except Exception:
            pass
    provinces = getattr(player, "provinces", None)
    return [str(p.get("name")) for p in _list(provinces) if isinstance(p, dict) and p.get("name")]


def _region_row(player: Any, province: str, ctx: dict) -> dict:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is not None and hasattr(world, "province_state"):
        try:
            return _dict(world.province_state(player, province, ctx))
        except Exception:
            pass
    return {}


def _roman_legions(player: Any) -> list[Any]:
    return [l for l in _list(getattr(player, "legions", [])) if hasattr(l, "to_dict")]


def _legion_power(legion: Any) -> int:
    if isinstance(legion, dict):
        quality = _i(legion.get("quality", 5), 5, 1, 10)
        strength = _i(legion.get("strength", quality * 10), quality * 10, 1, 100)
        morale = _clamp(legion.get("morale", 75), 0, 100, 75)
        veterans = bool(legion.get("veterans", False))
        elite = bool(legion.get("elite", False))
        general = _dict(legion.get("general"))
        loyalty = _clamp(general.get("loyalty", 65), 0, 100, 65)
    else:
        quality = _i(getattr(legion, "quality", 5), 5, 1, 10)
        strength = _i(getattr(legion, "strength", quality * 10), quality * 10, 1, 100)
        morale = _clamp(getattr(legion, "morale", 75), 0, 100, 75)
        veterans = bool(getattr(legion, "veterans", False))
        elite = bool(getattr(legion, "elite", False))
        general = getattr(legion, "general", None)
        loyalty = _clamp(getattr(general, "loyalty", 65), 0, 100, 65)
    total = quality * 7 + strength + morale // 2 + loyalty // 5
    if veterans:
        total += 18
    if elite:
        total += 12
    return max(1, total)


def _risk_terms(player: Any, ctx: dict) -> dict[str, int]:
    low_loyalty_generals = sum(1 for l in _roman_legions(player) if _clamp(getattr(getattr(l, "general", None), "loyalty", 70), 0, 100, 70) <= 35)
    legion_count = len(_roman_legions(player))
    provinces = len(_roman_regions(player, ctx))
    dyn = _dict(getattr(player, "dynasty_system", {}))
    military = _dict(dyn.get("military"))
    senate_suspicion = _clamp(military.get("senate_suspicion", 0), 0, 100, 0)
    terms = {
        "unrest": int(_clamp(getattr(player, "unrest", 0), 0, 100, 0) * 0.9),
        "senate": max(0, 55 - _clamp(getattr(player, "senate_rep", 50), 0, 100, 50)),
        "people": max(0, 55 - _clamp(getattr(player, "people_rep", 50), 0, 100, 50)),
        "morale": max(0, 55 - _clamp(getattr(player, "morale", 70), 0, 100, 70)),
        "disloyal_generals": low_loyalty_generals * 14,
        "overextension": max(0, provinces - 8) * 2,
        "senate_suspicion": senate_suspicion // 2,
        "treasury": 10 if _i(getattr(player, "gold", 0), 0) < 80 else 0,
        "legions": 8 if legion_count >= 8 else 0,
    }
    return terms


def risk_breakdown(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx)
    terms = _risk_terms(player, ctx)
    total = sum(max(0, _i(v, 0)) for v in terms.values())
    level = "low" if total < 45 else "elevated" if total < 70 else "high" if total < 95 else "critical"
    return {"score": total, "level": level, "terms": terms}


def _choose_kind(player: Any, ctx: dict) -> str:
    breakdown = risk_breakdown(player, ctx)
    if any(_clamp(getattr(getattr(l, "general", None), "loyalty", 70), 0, 100, 70) <= 25 for l in _roman_legions(player)):
        return "usurpation"
    if breakdown["terms"].get("unrest", 0) >= 60 and len(_roman_regions(player, ctx)) >= 6:
        return "separatist"
    if breakdown["terms"].get("senate", 0) >= breakdown["terms"].get("people", 0):
        return "senatorial"
    return "popular"


def _leader_for_kind(player: Any, kind: str, rebel_legions: list[Any]) -> str:
    if kind == "usurpation" and rebel_legions:
        legion = max(rebel_legions, key=_legion_power)
        general = _dict(legion.get("general")) if isinstance(legion, dict) else _dict(getattr(legion, "general", {}).__dict__)
        return str(general.get("name") or "Амбициозный легат")
    mapping = {
        "senatorial": "Сенатская коалиция",
        "popular": "Популярская партия",
        "separatist": "Лига провинциальных наместников",
        "usurpation": "Амбициозный легат",
    }
    return mapping.get(kind, "Мятежники")


def _split_legions(player: Any, ctx: dict, rebel_regions: list[str], kind: str) -> tuple[list[dict], list[Any]]:
    legions = list(_roman_legions(player))
    if len(legions) <= 1:
        return [], legions
    scored = []
    for legion in legions:
        loyalty = _clamp(getattr(getattr(legion, "general", None), "loyalty", 70), 0, 100, 70)
        score = 120 - loyalty
        if str(getattr(legion, "location", "")) in rebel_regions:
            score += 35
        if kind == "usurpation":
            score += 20
        if getattr(legion, "veterans", False):
            score += 8
        scored.append((score, legion))
    scored.sort(key=lambda x: x[0], reverse=True)
    rebel_target = max(1, min(len(legions) // 2, 1 + len(rebel_regions) // 2))
    rebel = [lg for _, lg in scored[:rebel_target]]
    loyal = [lg for _, lg in scored[rebel_target:]]
    if not loyal and rebel:
        loyal = [rebel.pop()]
    player.legions = loyal
    return [lg.to_dict() for lg in rebel], loyal


def _choose_rebel_regions(player: Any, ctx: dict, kind: str) -> list[str]:
    regions = _roman_regions(player, ctx)
    if not regions:
        return []
    scored = []
    for province in regions:
        row = _region_row(player, province, ctx)
        score = _clamp(row.get("contention", 0), 0, 100, 0)
        score += _clamp(row.get("local_power", 0), 0, 100, 0) // 2
        score += max(0, 60 - _clamp(row.get("authority", 55), 0, 100, 55))
        score += max(0, 55 - _clamp(row.get("stability", 60), 0, 100, 60))
        traits = set(str(x) for x in _list(row.get("traits")))
        if "wealthy" in traits:
            score += 6
        if "frontier" in traits:
            score += 6
        if province == "Latium":
            score -= 40
        scored.append((score, province))
    scored.sort(key=lambda x: x[0], reverse=True)
    count = 1 + min(max(0, len(regions) - 2) // 3, 4)
    if kind == "separatist":
        count += 1
    if kind == "popular":
        count = max(2, count)
    picked = [name for _, name in scored[:count] if _ > 10]
    if not picked and regions:
        picked = [scored[0][1]]
    if kind in {"senatorial", "popular"} and "Latium" in regions and risk_breakdown(player, ctx)["score"] >= 110:
        picked.append("Latium")
    return list(dict.fromkeys(picked))


def _flip_region_to_rebels(player: Any, ctx: dict, province: str, rebel_key: str) -> list[str]:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    changed = []
    if world is None or not hasattr(world, "province_state") or not hasattr(world, "set_city_owner"):
        return changed
    row = _dict(world.province_state(player, province, ctx))
    capital = str(row.get("capital", ""))
    cities = _dict(row.get("cities"))
    for cname, city in cities.items():
        if str(_dict(city).get("owner")) != ROME:
            continue
        # Столица и основные центры переходят обязательно, периферия — не всегда.
        if cname == capital or random.random() < 0.7:
            if world.set_city_owner(player, province, cname, rebel_key, ctx, reason="civil_war_start"):
                changed.append(str(cname))
    try:
        world.sync_legacy_roman_control(player, ctx)
    except Exception:
        pass
    return changed


def _war_strength(war: dict) -> int:
    return sum(_legion_power(l) for l in _list(war.get("rebel_legions"))) + _i(war.get("treasury", 0), 0) // 12


def _loyal_strength(player: Any) -> int:
    return sum(_legion_power(l) for l in _roman_legions(player)) + _i(getattr(player, "gold", 0), 0) // 18


def start_civil_war(player: Any, ctx: dict | None = None, kind: str | None = None, leader_name: str | None = None) -> dict:
    ctx = _ctx(ctx)
    state = ensure_state(player, ctx)
    if active_war(player, ctx):
        return {"ok": False, "reason": "already_active"}
    if _i(state.get("cooldown_until", 0), 0) > _i(getattr(player, "turn", 1), 1):
        return {"ok": False, "reason": "cooldown"}
    kind = str(kind or _choose_kind(player, ctx))
    rebel_regions = _choose_rebel_regions(player, ctx, kind)
    rebel_legions, loyal_legions = _split_legions(player, ctx, rebel_regions, kind)
    state["counter"] = _i(state.get("counter", 0), 0) + 1
    war_id = f"CW-{state['counter']:03d}"
    rebel_key = f"roman_rebels_{state['counter']:03d}"
    leader = str(leader_name or _leader_for_kind(player, kind, rebel_legions))
    captured = {}
    for province in rebel_regions:
        changed = _flip_region_to_rebels(player, ctx, province, rebel_key)
        if changed:
            captured[province] = changed
    treasury = max(40, _i(getattr(player, "gold", 0), 0) // 4)
    grain = max(20, _i(getattr(player, "grain", 0), 0) // 5)
    player.gold = max(0, _i(getattr(player, "gold", 0), 0) - treasury)
    player.grain = max(0, _i(getattr(player, "grain", 0), 0) - grain)
    player.senate_rep = max(0, _clamp(getattr(player, "senate_rep", 50), 0, 100, 50) - 10)
    player.people_rep = max(0, _clamp(getattr(player, "people_rep", 50), 0, 100, 50) - 8)
    player.morale = max(0, _clamp(getattr(player, "morale", 70), 0, 100, 70) - 10)
    player.unrest = _clamp(getattr(player, "unrest", 0), 0, 100, 0) + 18
    war = {
        "id": war_id,
        "status": "active",
        "kind": kind,
        "leader": leader,
        "rebel_key": rebel_key,
        "started_turn": _i(getattr(player, "turn", 1), 1),
        "ended_turn": None,
        "rebel_regions": rebel_regions,
        "captured_regions": captured,
        "rebel_legions": rebel_legions,
        "treasury": treasury,
        "grain": grain,
        "loyalist_victories": 0,
        "rebel_victories": 0,
        "rounds": 0,
        "history": [],
        "consequence": None,
    }
    state.setdefault("active_wars", []).append(war)
    state.setdefault("warnings", []).append(f"Bellum Civile: {leader} поднял мятеж ({kind}).")
    state["warnings"] = state["warnings"][-30:]
    _log(player, ctx, f"Bellum Civile: {leader} поднимает мятеж. Мятежникам переходят {len(rebel_regions)} регион(ов) и {len(rebel_legions)} легион(ов).")
    return {"ok": True, "war": war, "rebel_key": rebel_key}


def _cities_of_owner_in_province(player: Any, province: str, owner: str, ctx: dict) -> list[str]:
    row = _region_row(player, province, ctx)
    cities = []
    for cname, city in _dict(row.get("cities")).items():
        if str(_dict(city).get("owner")) == str(owner):
            cities.append(str(cname))
    return cities


def _choose_attack_target(player: Any, from_regions: list[str], attacker_owner: str, defender_owner: str, ctx: dict) -> tuple[str, str] | None:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is None or not hasattr(world, "adjacent_regions"):
        return None
    candidates = []
    for province in from_regions:
        try:
            neighbors = list(world.adjacent_regions(player, province, ctx))
        except Exception:
            neighbors = []
        for nb in neighbors:
            cities = _cities_of_owner_in_province(player, nb, defender_owner, ctx)
            row = _region_row(player, nb, ctx)
            capital = str(row.get("capital", ""))
            for cname in cities:
                score = 20 + (_clamp(_dict(_dict(row.get("cities")).get(cname)).get("fortification", 25), 25, 0, 100) // -8)
                if cname == capital:
                    score += 14
                candidates.append((score, nb, cname))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return (candidates[0][1], candidates[0][2])


def _city_defense(player: Any, province: str, city: str, ctx: dict, defending_rebel_key: str | None = None) -> int:
    row = _region_row(player, province, ctx)
    city_row = _dict(_dict(row.get("cities")).get(city))
    garrison = _dict(city_row.get("garrison"))
    defense = _i(garrison.get("strength", 18), 18, 0)
    # Полевые силы по месту усиливают защиту.
    if defending_rebel_key:
        for legion in _list(active_war(player, ctx).get("rebel_legions")):
            if str(legion.get("location", "")) in {province, city}:
                defense += int(_legion_power(legion) * 0.55)
    else:
        for legion in _roman_legions(player):
            if str(getattr(legion, "location", "")) in {province, city}:
                defense += int(_legion_power(legion) * 0.55)
    return max(10, defense)


def _damage_legion_dict(legion: dict, loss: int, won: bool) -> None:
    legion["strength"] = max(0, _i(legion.get("strength", 60), 60) - loss)
    legion["morale"] = _clamp(_i(legion.get("morale", 75), 75) + (5 if won else -12), 0, 100, 75)
    legion["battles"] = _i(legion.get("battles", 0), 0) + 1
    if won and legion.get("battles", 0) >= 3:
        legion["veterans"] = True


def _damage_legion_obj(legion: Any, loss: int, won: bool) -> None:
    try:
        legion.strength = max(0, _i(getattr(legion, "strength", 60), 60) - loss)
        legion.morale = _clamp(_i(getattr(legion, "morale", 75), 75) + (5 if won else -12), 0, 100, 75)
        legion.battles = _i(getattr(legion, "battles", 0), 0) + 1
        if won and getattr(legion, "battles", 0) >= 3:
            legion.veterans = True
    except Exception:
        pass


def _purge_destroyed_rebel_legions(war: dict) -> None:
    war["rebel_legions"] = [l for l in _list(war.get("rebel_legions")) if _i(_dict(l).get("strength", 0), 0) > 0]


def _rebel_regions_now(player: Any, war: dict, ctx: dict) -> list[str]:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is not None and hasattr(world, "controlled_regions"):
        try:
            return list(world.controlled_regions(player, str(war.get("rebel_key")), ctx))
        except Exception:
            pass
    return []


def _apply_postwar_consequence(player: Any, war: dict, ctx: dict, victory: str) -> str:
    kind = str(war.get("kind", "senatorial"))
    if victory == "loyalists":
        harsh = _clamp(getattr(player, "senate_rep", 50), 0, 100, 50) < 55 or kind == "senatorial"
        consequence = "proscription" if harsh else "amnesty"
        if harsh:
            player.senate_rep = _clamp(getattr(player, "senate_rep", 50), 0, 100, 50) + 6
            player.people_rep = max(0, _clamp(getattr(player, "people_rep", 50), 0, 100, 50) - 4)
            player.unrest = max(0, _clamp(getattr(player, "unrest", 0), 0, 100, 0) - 8)
        else:
            player.people_rep = _clamp(getattr(player, "people_rep", 50), 0, 100, 50) + 8
            player.unrest = max(0, _clamp(getattr(player, "unrest", 0), 0, 100, 0) - 12)
        player.morale = _clamp(getattr(player, "morale", 70), 0, 100, 70) + 6
        return consequence
    # Победа мятежников не завершает кампанию игрой over: режим меняется,
    # но государство продолжается под новым порядком.
    consequence = "new_regime"
    player.senate_rep = 45 if kind == "popular" else 58
    player.people_rep = 64 if kind == "popular" else 48
    player.unrest = max(10, _clamp(getattr(player, "unrest", 0), 0, 100, 0) - 15)
    player.morale = max(35, _clamp(getattr(player, "morale", 70), 0, 100, 70) - 5)
    return consequence


def _restore_or_merge_after_war(player: Any, war: dict, ctx: dict, victory: str) -> None:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    rebel_key = str(war.get("rebel_key"))
    if world is not None and hasattr(world, "ensure_state") and hasattr(world, "set_city_owner"):
        state = world.ensure_state(player, ctx)
        for province, row in _dict(state.get("regions")).items():
            for city_name, city in _dict(_dict(row).get("cities")).items():
                if str(_dict(city).get("owner")) == rebel_key:
                    world.set_city_owner(player, str(province), str(city_name), ROME, ctx, reason="civil_war_end")
        try:
            world.sync_legacy_roman_control(player, ctx)
        except Exception:
            pass
    legion_cls = ctx.get("Legion")
    if victory == "rebels" and legion_cls is not None and hasattr(legion_cls, "from_dict"):
        # Победившие мятежники становятся новой римской армией.
        for row in _list(war.get("rebel_legions")):
            try:
                leg = legion_cls.from_dict(copy.deepcopy(_dict(row)))
                leg.location = "Roma" if not str(getattr(leg, "location", "")) else getattr(leg, "location")
                getattr(player, "legions", []).append(leg)
            except Exception:
                continue


def _end_war(player: Any, war: dict, ctx: dict, victory: str) -> None:
    state = ensure_state(player, ctx)
    war["status"] = "ended"
    war["victory"] = victory
    war["ended_turn"] = _i(getattr(player, "turn", 1), 1)
    war["consequence"] = _apply_postwar_consequence(player, war, ctx, victory)
    _restore_or_merge_after_war(player, war, ctx, victory)
    state["active_wars"] = [w for w in _list(state.get("active_wars")) if _dict(w).get("id") != war.get("id")]
    state["history"].append(copy.deepcopy(war))
    state["history"] = state["history"][-MAX_HISTORY:]
    state["cooldown_until"] = _i(getattr(player, "turn", 1), 1) + 12
    if victory == "loyalists":
        _log(player, ctx, f"Гражданская война завершена: верные Республике силы подавили мятеж ({war.get('consequence')}).")
    else:
        _log(player, ctx, "Гражданская война завершена: мятежники победили и установили новый режим в Риме.")


def _resolve_action(player: Any, war: dict, ctx: dict, *, attacker: str) -> None:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is None or not hasattr(world, "set_city_owner"):
        return
    rebel_regions = _rebel_regions_now(player, war, ctx)
    roman_regions = _roman_regions(player, ctx)
    if attacker == "rebels":
        from_regions = rebel_regions or list(war.get("rebel_regions", []))
        target = _choose_attack_target(player, from_regions, str(war.get("rebel_key")), ROME, ctx)
        attacking_legions = sorted(_list(war.get("rebel_legions")), key=_legion_power, reverse=True)[:2]
        if not target or not attacking_legions:
            return
        province, city = target
        attack = sum(_legion_power(l) for l in attacking_legions) + _i(war.get("treasury", 0), 0) // 18
        defense = _city_defense(player, province, city, ctx)
    else:
        target = _choose_attack_target(player, roman_regions, ROME, str(war.get("rebel_key")), ctx)
        attacking_legions = sorted(_roman_legions(player), key=_legion_power, reverse=True)[:2]
        if not target or not attacking_legions:
            return
        province, city = target
        attack = sum(_legion_power(l) for l in attacking_legions) + _i(getattr(player, "gold", 0), 0) // 20
        defense = _city_defense(player, province, city, ctx, defending_rebel_key=str(war.get("rebel_key")))
    chance = attack / max(1.0, attack + defense)
    roll = _rng(player, war.get("id"), attacker, province, city, war.get("rounds", 0)).random()
    success = roll < chance
    if attacker == "rebels":
        for legion in attacking_legions:
            _damage_legion_dict(legion, 6 if success else 12, success)
        _purge_destroyed_rebel_legions(war)
        if success:
            world.set_city_owner(player, province, city, str(war.get("rebel_key")), ctx, reason="civil_war_battle")
            war["rebel_victories"] = _i(war.get("rebel_victories", 0), 0) + 1
            _log(player, ctx, f"Мятежники берут {city} в регионе {province}.")
        else:
            war["loyalist_victories"] = _i(war.get("loyalist_victories", 0), 0) + 1
            _log(player, ctx, f"Мятежники отброшены от {city} в регионе {province}.")
    else:
        for legion in attacking_legions:
            _damage_legion_obj(legion, 5 if success else 11, success)
        if success:
            world.set_city_owner(player, province, city, ROME, ctx, reason="civil_war_battle")
            # ближайший мятежный легион тоже несёт потери
            if war.get("rebel_legions"):
                _damage_legion_dict(sorted(_list(war.get("rebel_legions")), key=_legion_power, reverse=True)[0], 10, False)
                _purge_destroyed_rebel_legions(war)
            war["loyalist_victories"] = _i(war.get("loyalist_victories", 0), 0) + 1
            _log(player, ctx, f"Верные Республике войска возвращают {city} в регионе {province}.")
        else:
            war["rebel_victories"] = _i(war.get("rebel_victories", 0), 0) + 1
            _log(player, ctx, f"Лоялисты не смогли вернуть {city} в регионе {province}.")


def _war_should_end(player: Any, war: dict, ctx: dict) -> tuple[bool, str | None]:
    rebel_regions = _rebel_regions_now(player, war, ctx)
    war["rebel_regions"] = rebel_regions
    _purge_destroyed_rebel_legions(war)
    if not rebel_regions and not war.get("rebel_legions"):
        return True, "loyalists"
    # Захват Latium и отсутствие верных сил — победа мятежа.
    latium_cities = _cities_of_owner_in_province(player, "Latium", str(war.get("rebel_key")), ctx)
    if latium_cities and (not _roman_legions(player) or len(rebel_regions) >= max(2, len(_roman_regions(player, ctx)))):
        return True, "rebels"
    if not _roman_legions(player) and _war_strength(war) > 0:
        return True, "rebels"
    return False, None


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx)
    state = ensure_state(player, ctx)
    turn = _i(getattr(player, "turn", 1), 1)
    if _i(state.get("last_tick_turn", 0), 0) >= turn:
        return state
    state["last_tick_turn"] = turn
    war = active_war(player, ctx)
    if war is None:
        score = risk_breakdown(player, ctx)["score"]
        if score >= 95 and len(_roman_regions(player, ctx)) >= 2 and len(_roman_legions(player)) >= 2 and _i(state.get("cooldown_until", 0), 0) <= turn:
            start_civil_war(player, ctx)
        return state
    war["rounds"] = _i(war.get("rounds", 0), 0) + 1
    # Сперва мятежники, затем республиканцы.
    _resolve_action(player, war, ctx, attacker="rebels")
    ended, side = _war_should_end(player, war, ctx)
    if ended:
        _end_war(player, war, ctx, side or "loyalists")
        return state
    _resolve_action(player, war, ctx, attacker="loyalists")
    ended, side = _war_should_end(player, war, ctx)
    if ended:
        _end_war(player, war, ctx, side or "loyalists")
    else:
        # Длительная война истощает обе стороны.
        player.gold = max(0, _i(getattr(player, "gold", 0), 0) - 5)
        player.grain = max(0, _i(getattr(player, "grain", 0), 0) - 3)
        player.unrest = _clamp(getattr(player, "unrest", 0), 0, 100, 0) + 1
        war["treasury"] = max(0, _i(war.get("treasury", 0), 0) - 4)
        war["grain"] = max(0, _i(war.get("grain", 0), 0) - 2)
    return state

# ─── PACKAGE VII: BELLUM CIVILE — FULL STRATEGIC LAYER ────────────────────
# The definitions below deliberately override the Package VI minimal core.
MODULE_VERSION = "2.0.0-bellum-civile-complete"
SCHEMA_VERSION = 2


def _aux_uid(unit: dict) -> str:
    return str(unit.get("army_uid") or unit.get("id") or unit.get("key") or unit.get("name") or "aux")


def _split_auxilia(player: Any, rebel_regions: list[str]) -> list[dict]:
    kept, defected = [], []
    for unit in _list(getattr(player, "aux_units", [])):
        if not isinstance(unit, dict):
            continue
        province = str(unit.get("province", ""))
        morale = _clamp(unit.get("morale", 70), 0, 100, 70)
        chance = 0.15 + (0.45 if province in rebel_regions else 0.0) + max(0, 55 - morale) / 250
        if random.random() < min(0.85, chance):
            defected.append(copy.deepcopy(unit))
        else:
            kept.append(unit)
    player.aux_units = kept
    return defected


def _split_fleet(player: Any, ctx: dict) -> list[dict]:
    navy = ctx.get("NAVY")
    if navy is None or not hasattr(navy, "ensure_state"):
        return []
    try:
        fleet = navy.ensure_state(player, ctx)
    except Exception:
        return []
    kept, defected = [], []
    for sq in _list(fleet.get("squadrons")):
        if not isinstance(sq, dict):
            continue
        morale = _clamp(sq.get("morale", 70), 0, 100, 70)
        damage = _clamp(sq.get("damage", 0), 0, 100, 0)
        chance = 0.18 + max(0, 60 - morale) / 250 + damage / 500
        if random.random() < min(0.70, chance):
            defected.append(copy.deepcopy(sq))
        else:
            kept.append(sq)
    fleet["squadrons"] = kept
    return defected


def _split_governors(player: Any, rebel_regions: list[str]) -> dict[str, dict]:
    governors = getattr(player, "governors", None)
    if not isinstance(governors, dict):
        return {}
    defected = {}
    for province in list(governors):
        gov = governors.get(province)
        loyalty = _clamp(getattr(gov, "loyalty", 70), 0, 100, 70)
        if province in rebel_regions and (loyalty <= 55 or random.random() < 0.35):
            try:
                defected[str(province)] = gov.to_dict()
            except Exception:
                defected[str(province)] = {"name": getattr(gov, "name", "Наместник"), "trait_key": getattr(gov, "trait_key", "administrator"), "loyalty": loyalty}
            governors.pop(province, None)
    return defected


def _cleanup_army_groups(player: Any, ctx: dict) -> None:
    module = ctx.get("ARMY_GROUPS")
    if module is not None and hasattr(module, "ensure_state"):
        try:
            module.ensure_state(player, ctx)
        except Exception:
            pass


def _faction_coalitions(player: Any, kind: str) -> dict:
    rows = [f for f in _list(getattr(player, "ai_factions", [])) if not getattr(f, "defeated", False)]
    rows.sort(key=lambda f: _i(getattr(f, "influence", 0), 0), reverse=True)
    rebel, loyal = [], []
    for i, faction in enumerate(rows):
        name = str(getattr(faction, "name", "Фракция"))
        influence = _i(getattr(faction, "influence", 0), 0)
        if i == 0 or influence >= 72:
            rebel.append(name)
            faction.at_war = True
        else:
            loyal.append(name)
    if not rebel:
        rebel = ["Оппозиционная коалиция"]
    return {"rebel": rebel, "loyalist": loyal, "kind": kind}


def _claimant_name(player: Any, kind: str, war: dict) -> str:
    if kind == "usurpation" and war.get("enemy_legions"):
        top = max(_list(war.get("enemy_legions")), key=_legion_power)
        return str(_dict(_dict(top).get("general")).get("name") or war.get("leader") or "Военный претендент")
    if kind == "separatist" and war.get("enemy_governors"):
        row = next(iter(_dict(war.get("enemy_governors")).values()), {})
        return str(_dict(row).get("name") or war.get("leader") or "Провинциальный претендент")
    coalition = _dict(war.get("coalitions"))
    return str(next(iter(_list(coalition.get("rebel"))), war.get("leader") or "Претендент"))


def _extend_start_result(player: Any, ctx: dict, result: dict) -> dict:
    if not result.get("ok"):
        return result
    war = _dict(result.get("war"))
    rebel_regions = list(_list(war.get("rebel_regions")))
    war["player_side"] = "loyalists"
    war["enemy_key"] = str(war.get("rebel_key"))
    war["loyalist_key"] = ROME
    war["enemy_legions"] = list(_list(war.pop("rebel_legions", [])))
    war["enemy_auxilia"] = _split_auxilia(player, rebel_regions)
    war["enemy_squadrons"] = _split_fleet(player, ctx)
    war["enemy_governors"] = _split_governors(player, rebel_regions)
    war["coalitions"] = _faction_coalitions(player, str(war.get("kind")))
    war["claimant"] = _claimant_name(player, str(war.get("kind")), war)
    war["legitimacy"] = {"player": 58, "enemy": 52}
    war["senate_support"] = {"player": _clamp(getattr(player, "senate_rep", 50), 0, 100, 50), "enemy": max(10, 100 - _clamp(getattr(player, "senate_rep", 50), 0, 100, 50))}
    war["people_support"] = {"player": _clamp(getattr(player, "people_rep", 50), 0, 100, 50), "enemy": max(10, 100 - _clamp(getattr(player, "people_rep", 50), 0, 100, 50))}
    war["war_exhaustion"] = {"player": 8, "enemy": 8}
    war["foreign_aid"] = {"player": {}, "enemy": {}}
    war["negotiations"] = []
    war["settlement"] = None
    war["side_choice_pending"] = True
    war["last_interactive_turn"] = 0
    war["last_foreign_aid_turn"] = 0
    war["last_defection_turn"] = 0
    player.civil_war_active = True
    _cleanup_army_groups(player, ctx)
    return result


_start_civil_war_package6 = start_civil_war

def start_civil_war(player: Any, ctx: dict | None = None, kind: str | None = None, leader_name: str | None = None) -> dict:
    return _extend_start_result(player, _ctx(ctx), _start_civil_war_package6(player, ctx, kind=kind, leader_name=leader_name))


def _legion_from_dict(row: dict, ctx: dict) -> Any | None:
    cls = ctx.get("Legion")
    if cls is not None and hasattr(cls, "from_dict"):
        try:
            return cls.from_dict(copy.deepcopy(row))
        except Exception:
            return None
    return None


def _swap_city_sides(player: Any, war: dict, ctx: dict) -> None:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is None or not hasattr(world, "ensure_state") or not hasattr(world, "set_city_owner"):
        return
    enemy_key = str(war.get("enemy_key"))
    loyalist_key = f"roman_loyalists_{str(war.get('id','cw')).lower()}"
    state = world.ensure_state(player, ctx)
    changes = []
    for province, region in _dict(state.get("regions")).items():
        for city_name, city in _dict(_dict(region).get("cities")).items():
            owner = str(_dict(city).get("owner"))
            if owner == ROME:
                changes.append((str(province), str(city_name), loyalist_key))
            elif owner == enemy_key:
                changes.append((str(province), str(city_name), ROME))
    for province, city, owner in changes:
        world.set_city_owner(player, province, city, owner, ctx, reason="civil_war_side_choice")
    war["enemy_key"] = loyalist_key
    war["loyalist_key"] = loyalist_key
    try:
        world.sync_legacy_roman_control(player, ctx)
    except Exception:
        pass


def choose_player_side(player: Any, ctx: dict | None = None, side: str = "loyalists") -> dict:
    ctx = _ctx(ctx)
    war = active_war(player, ctx)
    if not war:
        return {"ok": False, "reason": "no_active_war"}
    side = str(side).lower()
    if side not in {"loyalists", "rebels"}:
        return {"ok": False, "reason": "bad_side"}
    if not war.get("side_choice_pending"):
        return {"ok": False, "reason": "already_chosen"}
    if side == "rebels":
        old_player_legions = [l.to_dict() for l in _roman_legions(player)]
        new_player_legions = [x for row in _list(war.get("enemy_legions")) if (x := _legion_from_dict(_dict(row), ctx)) is not None]
        player.legions = new_player_legions
        war["enemy_legions"] = old_player_legions

        old_aux = [copy.deepcopy(x) for x in _list(getattr(player, "aux_units", [])) if isinstance(x, dict)]
        player.aux_units = [copy.deepcopy(x) for x in _list(war.get("enemy_auxilia")) if isinstance(x, dict)]
        war["enemy_auxilia"] = old_aux

        navy = ctx.get("NAVY")
        if navy is not None and hasattr(navy, "ensure_state"):
            try:
                fleet = navy.ensure_state(player, ctx)
                old_sq = [copy.deepcopy(x) for x in _list(fleet.get("squadrons")) if isinstance(x, dict)]
                fleet["squadrons"] = [copy.deepcopy(x) for x in _list(war.get("enemy_squadrons")) if isinstance(x, dict)]
                war["enemy_squadrons"] = old_sq
            except Exception:
                pass

        old_govs = {}
        for province, gov in _dict(getattr(player, "governors", {})).items():
            try:
                old_govs[str(province)] = gov.to_dict()
            except Exception:
                pass
        gov_cls = ctx.get("Governor")
        player.governors = {}
        if gov_cls is not None and hasattr(gov_cls, "from_dict"):
            for province, row in _dict(war.get("enemy_governors")).items():
                try:
                    player.governors[str(province)] = gov_cls.from_dict(row)
                except Exception:
                    pass
        war["enemy_governors"] = old_govs

        _swap_city_sides(player, war, ctx)
        war["player_side"] = "rebels"
        # Political meaning of the bars flips as the player backs the claimant.
        for key in ("legitimacy", "senate_support", "people_support"):
            row = _dict(war.get(key))
            row["player"], row["enemy"] = _i(row.get("enemy", 50), 50), _i(row.get("player", 50), 50)
            war[key] = row
        _log(player, ctx, f"{getattr(player,'name','Рим')} поддерживает претендента {war.get('claimant')}; правительственные силы становятся противником.")
    else:
        _log(player, ctx, "Римское правительство отвергает требования мятежников и призывает верные силы к оружию.")
    war["side_choice_pending"] = False
    _cleanup_army_groups(player, ctx)
    return {"ok": True, "side": side, "war": war}


def _asset_power_aux(rows: list[dict]) -> int:
    return sum(_i(r.get("strength", 0), 0) + _i(r.get("attack", 0), 0) + _i(r.get("defense", 0), 0) for r in rows if isinstance(r, dict))


def _asset_power_fleet(rows: list[dict]) -> int:
    return sum(max(5, 40 - _i(r.get("damage", 0), 0) // 2 + _i(r.get("morale", 70), 70) // 4) for r in rows if isinstance(r, dict))


def _enemy_strength_v2(war: dict) -> int:
    return (
        sum(_legion_power(l) for l in _list(war.get("enemy_legions")))
        + _asset_power_aux(_list(war.get("enemy_auxilia")))
        + _asset_power_fleet(_list(war.get("enemy_squadrons")))
        + _i(war.get("treasury", 0), 0) // 10
    )


def _player_strength_v2(player: Any, ctx: dict) -> int:
    navy_power = 0
    navy = ctx.get("NAVY")
    if navy is not None and hasattr(navy, "naval_power"):
        try:
            navy_power = _i(navy.naval_power(player, ctx), 0)
        except Exception:
            pass
    return sum(_legion_power(l) for l in _roman_legions(player)) + _asset_power_aux(_list(getattr(player, "aux_units", []))) + navy_power // 2 + _i(getattr(player, "gold", 0), 0) // 15


def _political_tick(player: Any, war: dict) -> None:
    legit = _dict(war.get("legitimacy")); senate = _dict(war.get("senate_support")); people = _dict(war.get("people_support")); exhaustion = _dict(war.get("war_exhaustion"))
    loyal_v = _i(war.get("loyalist_victories", 0), 0)
    rebel_v = _i(war.get("rebel_victories", 0), 0)
    player_wins = loyal_v if war.get("player_side") == "loyalists" else rebel_v
    enemy_wins = rebel_v if war.get("player_side") == "loyalists" else loyal_v
    swing = max(-4, min(4, player_wins - enemy_wins))
    legit["player"] = _clamp(_i(legit.get("player", 55), 55) + (1 if swing > 0 else -1 if swing < 0 else 0), 0, 100, 55)
    legit["enemy"] = _clamp(_i(legit.get("enemy", 50), 50) + (-1 if swing > 0 else 1 if swing < 0 else 0), 0, 100, 50)
    senate["player"] = _clamp((_i(senate.get("player", 50), 50) * 3 + _clamp(getattr(player, "senate_rep", 50), 0, 100, 50)) // 4, 0, 100, 50)
    people["player"] = _clamp((_i(people.get("player", 50), 50) * 3 + _clamp(getattr(player, "people_rep", 50), 0, 100, 50)) // 4, 0, 100, 50)
    senate["enemy"] = _clamp(100 - senate["player"] + enemy_wins * 2, 0, 100, 50)
    people["enemy"] = _clamp(100 - people["player"] + enemy_wins * 2, 0, 100, 50)
    exhaustion["player"] = _clamp(_i(exhaustion.get("player", 0), 0) + 2, 0, 100, 0)
    exhaustion["enemy"] = _clamp(_i(exhaustion.get("enemy", 0), 0) + 2, 0, 100, 0)
    war["legitimacy"], war["senate_support"], war["people_support"], war["war_exhaustion"] = legit, senate, people, exhaustion


def _dynamic_defections(player: Any, war: dict, ctx: dict) -> None:
    turn = _i(getattr(player, "turn", 1), 1)
    if _i(war.get("last_defection_turn", 0), 0) >= turn:
        return
    war["last_defection_turn"] = turn
    if not _roman_legions(player):
        return
    enemy_legions = _list(war.get("enemy_legions"))
    for legion in list(_roman_legions(player)):
        loyalty = _clamp(getattr(getattr(legion, "general", None), "loyalty", 70), 0, 100, 70)
        if loyalty > 32:
            continue
        chance = min(0.55, 0.10 + (33 - loyalty) / 80 + _i(_dict(war.get("legitimacy")).get("enemy", 50), 50) / 500)
        if _rng(player, war.get("id"), getattr(legion, "name", "legion"), "defect").random() < chance:
            enemy_legions.append(legion.to_dict())
            try:
                player.legions.remove(legion)
            except ValueError:
                pass
            _log(player, ctx, f"{legion.name} переходит на сторону противника вместе с легатом {getattr(legion.general,'name','') }.")
    war["enemy_legions"] = enemy_legions

    # A captured/isolated governor can also defect during the war.
    governors = getattr(player, "governors", None)
    if isinstance(governors, dict):
        enemy_key = str(war.get("enemy_key"))
        for province in list(governors):
            gov = governors.get(province)
            loyalty = _clamp(getattr(gov, "loyalty", 70), 0, 100, 70)
            if loyalty > 25:
                continue
            if _cities_of_owner_in_province(player, str(province), enemy_key, ctx):
                try:
                    war.setdefault("enemy_governors", {})[str(province)] = gov.to_dict()
                except Exception:
                    pass
                governors.pop(province, None)
                _log(player, ctx, f"Наместник {getattr(gov,'name','')} в {province} признаёт власть противника.")
    _cleanup_army_groups(player, ctx)


def _foreign_intervention_tick(player: Any, war: dict, ctx: dict) -> None:
    turn = _i(getattr(player, "turn", 1), 1)
    if turn - _i(war.get("last_foreign_aid_turn", 0), 0) < 3:
        return
    war["last_foreign_aid_turn"] = turn
    aid = _dict(war.get("foreign_aid")); aid.setdefault("player", {}); aid.setdefault("enemy", {})
    diplomacy = _dict(getattr(player, "diplomacy", {}))
    choices = []
    for key, row in diplomacy.items():
        if not isinstance(row, dict):
            continue
        disposition = _clamp(row.get("disposition", 50), 0, 100, 50)
        if row.get("alliance") or disposition >= 72:
            choices.append(("player", str(key), 18 + disposition // 5))
        elif row.get("at_war") or disposition <= 28:
            choices.append(("enemy", str(key), 20 + (100 - disposition) // 5))
    if not choices:
        return
    side, key, amount = max(choices, key=lambda x: x[2])
    aid[side][key] = _i(aid[side].get(key, 0), 0) + amount
    if side == "player":
        player.gold = _i(getattr(player, "gold", 0), 0) + amount
        _dict(war.get("legitimacy"))["player"] = _clamp(_i(_dict(war.get("legitimacy")).get("player", 50), 50) - 1, 0, 100, 50)
        _log(player, ctx, f"Иностранная держава {key} предоставляет правительству помощь на {amount} золота.")
    else:
        war["treasury"] = _i(war.get("treasury", 0), 0) + amount
        _dict(war.get("legitimacy"))["enemy"] = _clamp(_i(_dict(war.get("legitimacy")).get("enemy", 50), 50) - 1, 0, 100, 50)
        _log(player, ctx, f"Иностранная держава {key} тайно финансирует противников Рима на {amount} золота.")
    war["foreign_aid"] = aid


def issue_donativum(player: Any, ctx: dict | None = None, amount: int = 120) -> dict:
    war = active_war(player, ctx)
    if not war:
        return {"ok": False, "reason": "no_active_war"}
    amount = max(30, _i(amount, 120, 30))
    if _i(getattr(player, "gold", 0), 0) < amount:
        return {"ok": False, "reason": "gold"}
    player.gold -= amount
    for legion in _roman_legions(player):
        try:
            legion.general.adjust_loyalty(10)
            legion.morale = _clamp(getattr(legion, "morale", 75) + 6, 0, 100, 75)
        except Exception:
            pass
    war.setdefault("history", []).append({"turn": _i(getattr(player,"turn",1),1), "action": "donativum", "amount": amount})
    _log(player, _ctx(ctx), f"Выплачено donativum: {amount} золота. Лояльность и мораль верных войск растут.")
    return {"ok": True, "amount": amount}


def political_appeal(player: Any, ctx: dict | None = None, audience: str = "senate") -> dict:
    war = active_war(player, ctx)
    if not war:
        return {"ok": False, "reason": "no_active_war"}
    audience = "people" if str(audience).lower().startswith("p") else "senate"
    cost = 35
    if _i(getattr(player, "gold", 0), 0) < cost:
        return {"ok": False, "reason": "gold"}
    player.gold -= cost
    row_name = "people_support" if audience == "people" else "senate_support"
    row = _dict(war.get(row_name)); gain = 6 + _rng(player, war.get("id"), audience, "appeal").randint(0, 7)
    row["player"] = _clamp(_i(row.get("player", 50), 50) + gain, 0, 100, 50)
    row["enemy"] = _clamp(_i(row.get("enemy", 50), 50) - gain // 2, 0, 100, 50)
    war[row_name] = row
    if audience == "people":
        player.people_rep = _clamp(getattr(player, "people_rep", 50) + 3, 0, 100, 50)
    else:
        player.senate_rep = _clamp(getattr(player, "senate_rep", 50) + 3, 0, 100, 50)
    return {"ok": True, "gain": gain, "audience": audience}


def secure_governors(player: Any, ctx: dict | None = None) -> dict:
    war = active_war(player, ctx)
    if not war:
        return {"ok": False, "reason": "no_active_war"}
    governors = getattr(player, "governors", None)
    if not isinstance(governors, dict) or not governors:
        return {"ok": False, "reason": "no_governors"}
    cost = 20 + 10 * len(governors)
    if _i(getattr(player, "gold", 0), 0) < cost:
        return {"ok": False, "reason": "gold"}
    player.gold -= cost
    for gov in governors.values():
        try:
            gov.adjust_loyalty(12)
        except Exception:
            pass
    return {"ok": True, "cost": cost}


def _negotiation_balance(player: Any, war: dict, ctx: dict) -> float:
    p = _player_strength_v2(player, ctx)
    e = _enemy_strength_v2(war)
    territorial = len(_roman_regions(player, ctx)) - len(_rebel_regions_now(player, war, ctx))
    legit = _i(_dict(war.get("legitimacy")).get("player", 50), 50) - _i(_dict(war.get("legitimacy")).get("enemy", 50), 50)
    return (p - e) / max(50.0, p + e) + territorial * 0.03 + legit * 0.006


def negotiate(player: Any, ctx: dict | None = None, terms: str = "amnesty") -> dict:
    ctx = _ctx(ctx); war = active_war(player, ctx)
    if not war:
        return {"ok": False, "reason": "no_active_war"}
    terms = str(terms).lower()
    balance = _negotiation_balance(player, war, ctx)
    exhaustion = _dict(war.get("war_exhaustion"))
    base = {
        "amnesty": 0.35 + balance * 0.45 + _i(exhaustion.get("enemy", 0), 0) / 250,
        "power_share": 0.55 - abs(balance) * 0.35 + (_i(exhaustion.get("player",0),0)+_i(exhaustion.get("enemy",0),0))/350,
        "exile": 0.25 + balance * 0.55 + _i(exhaustion.get("enemy",0),0)/220,
        "surrender": 1.0,
    }.get(terms, 0.0)
    accepted = terms == "surrender" or _rng(player, war.get("id"), terms, "negotiation", len(_list(war.get("negotiations")))).random() < max(0.05, min(0.90, base))
    row = {"turn": _i(getattr(player,"turn",1),1), "terms": terms, "accepted": accepted, "balance": round(balance,3)}
    war.setdefault("negotiations", []).append(row)
    if not accepted:
        _dict(war.get("legitimacy"))["enemy"] = _clamp(_i(_dict(war.get("legitimacy")).get("enemy",50),50)+2,0,100,50)
        _log(player, ctx, f"Переговоры провалились: противник отверг условия «{terms}».")
        return {"ok": True, "accepted": False, "terms": terms}
    if terms == "surrender":
        _end_war_v2(player, war, ctx, "enemy", settlement="capitulation")
    else:
        _end_war_v2(player, war, ctx, "player", settlement=terms)
    return {"ok": True, "accepted": True, "terms": terms}


def _regional_scars(player: Any, war: dict, ctx: dict, severity: int) -> None:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is None or not hasattr(world, "ensure_state"):
        return
    try:
        state = world.ensure_state(player, ctx)
    except Exception:
        return
    touched = set(_list(war.get("rebel_regions"))) | set(_list(war.get("captured_regions", {}).keys()))
    for province in touched:
        row = _dict(_dict(state.get("regions")).get(str(province)))
        if not row:
            continue
        row["stability"] = _clamp(_i(row.get("stability",60),60)-severity,0,100,60)
        row["prosperity"] = _clamp(_i(row.get("prosperity",60),60)-max(1,severity//2),0,100,60)
        row["contention"] = _clamp(_i(row.get("contention",20),20)+severity,0,100,20)
        memory = row.setdefault("memory", {})
        memory["civil_war_scars"] = _i(memory.get("civil_war_scars",0),0)+1
        memory["last_civil_war_turn"] = _i(getattr(player,"turn",1),1)


def _reset_factions(player: Any, war: dict, winner: str) -> None:
    rebel_names = set(_list(_dict(war.get("coalitions")).get("rebel")))
    for faction in _list(getattr(player, "ai_factions", [])):
        faction.at_war = False
        if str(getattr(faction, "name", "")) in rebel_names:
            if winner == "player" and war.get("player_side") == "loyalists":
                faction.influence = max(8, _i(getattr(faction,"influence",30),30)//3)
                if war.get("settlement") == "proscription":
                    faction.defeated = True
            elif winner == "enemy" and war.get("player_side") == "loyalists":
                faction.influence = max(45, _i(getattr(faction,"influence",40),40))


def _winner_assets_to_player(player: Any, war: dict, ctx: dict, winner: str, settlement: str) -> None:
    enemy_won = winner == "enemy"
    player_side = str(war.get("player_side", "loyalists"))
    political_enemy_victory = enemy_won
    if political_enemy_victory:
        # A regime change: the winning enemy army becomes the core of Rome's army.
        new_legions = [x for row in _list(war.get("enemy_legions")) if (x := _legion_from_dict(_dict(row), ctx)) is not None]
        survivors = _roman_legions(player)
        if settlement in {"amnesty", "power_share"}:
            new_legions.extend(survivors[: max(0, 2 - len(new_legions))])
        if new_legions:
            player.legions = new_legions
        player.aux_units = [copy.deepcopy(x) for x in _list(war.get("enemy_auxilia")) if isinstance(x, dict)] + (_list(getattr(player,"aux_units",[]))[:2] if settlement == "power_share" else [])
        navy = ctx.get("NAVY")
        if navy is not None and hasattr(navy, "ensure_state"):
            try:
                fleet = navy.ensure_state(player, ctx)
                fleet["squadrons"] = [copy.deepcopy(x) for x in _list(war.get("enemy_squadrons")) if isinstance(x, dict)]
            except Exception:
                pass
    else:
        # Loyal victory can reincorporate some defeated formations under lenient terms.
        if settlement in {"amnesty", "power_share"}:
            for row in _list(war.get("enemy_legions"))[:2]:
                leg = _legion_from_dict(_dict(row), ctx)
                if leg is not None:
                    try:
                        leg.general.loyalty = min(_clamp(getattr(leg.general,"loyalty",50),0,100,50), 55)
                    except Exception:
                        pass
                    player.legions.append(leg)
            player.aux_units.extend(copy.deepcopy(_list(war.get("enemy_auxilia")))[:2])
    _cleanup_army_groups(player, ctx)


def _restore_all_map_to_rome(player: Any, war: dict, ctx: dict) -> None:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is None or not hasattr(world, "ensure_state") or not hasattr(world, "set_city_owner"):
        return
    state = world.ensure_state(player, ctx)
    special = {str(war.get("enemy_key")), str(war.get("rebel_key")), str(war.get("loyalist_key"))}
    for province, region in _dict(state.get("regions")).items():
        for city_name, city in _dict(_dict(region).get("cities")).items():
            if str(_dict(city).get("owner")) in special:
                world.set_city_owner(player, str(province), str(city_name), ROME, ctx, reason="civil_war_settlement")
    try:
        world.sync_legacy_roman_control(player, ctx)
    except Exception:
        pass


def _end_war_v2(player: Any, war: dict, ctx: dict, winner: str, settlement: str | None = None) -> None:
    state = ensure_state(player, ctx)
    settlement = str(settlement or ("proscription" if winner == "player" and _clamp(getattr(player,"senate_rep",50),0,100,50)<50 else "amnesty" if winner == "player" else "new_regime"))
    war["status"] = "ended"; war["winner"] = winner; war["ended_turn"] = _i(getattr(player,"turn",1),1); war["settlement"] = settlement
    _winner_assets_to_player(player, war, ctx, winner, settlement)
    _restore_all_map_to_rome(player, war, ctx)
    _regional_scars(player, war, ctx, 9 if settlement in {"proscription","new_regime","capitulation"} else 5)
    if winner == "player":
        if settlement == "proscription":
            player.senate_rep = _clamp(getattr(player,"senate_rep",50)+8,0,100,50); player.people_rep = _clamp(getattr(player,"people_rep",50)-6,0,100,50); player.unrest=max(0,_clamp(getattr(player,"unrest",0),0,100,0)-8)
        elif settlement == "power_share":
            player.senate_rep = _clamp(getattr(player,"senate_rep",50)+4,0,100,50); player.people_rep = _clamp(getattr(player,"people_rep",50)+4,0,100,50); player.unrest=max(0,_clamp(getattr(player,"unrest",0),0,100,0)-15)
        else:
            player.people_rep = _clamp(getattr(player,"people_rep",50)+8,0,100,50); player.unrest=max(0,_clamp(getattr(player,"unrest",0),0,100,0)-12)
        state["current_regime"] = "republic" if war.get("player_side") == "loyalists" else "claimant_regime"
    else:
        kind = str(war.get("kind"))
        state["current_regime"] = "military_regime" if kind == "usurpation" else "popular_regime" if kind == "popular" else "senatorial_regime" if kind == "senatorial" else "provincial_compromise"
        player.senate_rep = 58 if kind == "senatorial" else 45
        player.people_rep = 64 if kind == "popular" else 48
        player.unrest = max(8, _clamp(getattr(player,"unrest",0),0,100,0)-18)
        player.morale = max(40, _clamp(getattr(player,"morale",70),0,100,70)-4)
    _reset_factions(player, war, winner)
    state["active_wars"] = [w for w in _list(state.get("active_wars")) if _dict(w).get("id") != war.get("id")]
    state.setdefault("history", []).append(copy.deepcopy(war)); state["history"] = state["history"][-MAX_HISTORY:]
    state["cooldown_until"] = _i(getattr(player,"turn",1),1) + 15
    player.civil_war_active = False
    _log(player, ctx, f"Bellum Civile завершено. Победитель: {'сторона игрока' if winner=='player' else 'противник'}; урегулирование: {settlement}.")


def _enemy_regions_now(player: Any, war: dict, ctx: dict) -> list[str]:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is not None and hasattr(world, "controlled_regions"):
        try:
            return list(world.controlled_regions(player, str(war.get("enemy_key")), ctx))
        except Exception:
            pass
    return []


def _resolve_action_v2(player: Any, war: dict, ctx: dict, attacker: str) -> None:
    world = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if world is None or not hasattr(world, "set_city_owner"):
        return
    enemy_key = str(war.get("enemy_key"))
    enemy_regions = _enemy_regions_now(player, war, ctx)
    player_regions = _roman_regions(player, ctx)
    if attacker == "enemy":
        from_regions = enemy_regions or _list(war.get("rebel_regions"))
        target = _choose_attack_target(player, from_regions, enemy_key, ROME, ctx)
        attackers = sorted(_list(war.get("enemy_legions")), key=_legion_power, reverse=True)[:2]
        if not target or not attackers:
            return
        province, city = target
        attack = sum(_legion_power(l) for l in attackers) + _asset_power_aux(_list(war.get("enemy_auxilia")))//4 + _i(war.get("treasury",0),0)//20
        defense = _city_defense(player, province, city, ctx)
    else:
        target = _choose_attack_target(player, player_regions, ROME, enemy_key, ctx)
        attackers = sorted(_roman_legions(player), key=_legion_power, reverse=True)[:2]
        if not target or not attackers:
            return
        province, city = target
        attack = sum(_legion_power(l) for l in attackers) + _asset_power_aux(_list(getattr(player,"aux_units",[])))//4 + _i(getattr(player,"gold",0),0)//22
        # Temporarily feed enemy key to defense helper using a shallow alias.
        original = war.get("rebel_key"); war["rebel_key"] = enemy_key
        try:
            defense = _city_defense(player, province, city, ctx, defending_rebel_key=enemy_key)
        finally:
            war["rebel_key"] = original
    chance = max(0.12, min(0.88, attack / max(1.0, attack + defense)))
    success = _rng(player, war.get("id"), attacker, province, city, war.get("rounds",0)).random() < chance
    if attacker == "enemy":
        for legion in attackers: _damage_legion_dict(legion, 6 if success else 12, success)
        war["enemy_legions"] = [l for l in _list(war.get("enemy_legions")) if _i(_dict(l).get("strength",0),0)>0]
        if success:
            world.set_city_owner(player, province, city, enemy_key, ctx, reason="civil_war_battle")
            war["rebel_victories"] = _i(war.get("rebel_victories",0),0)+1
            _log(player, ctx, f"Противник берёт {city} ({province}).")
        else:
            war["loyalist_victories"] = _i(war.get("loyalist_victories",0),0)+1
    else:
        for legion in attackers: _damage_legion_obj(legion, 5 if success else 11, success)
        player.legions = [l for l in _roman_legions(player) if _i(getattr(l,"strength",0),0)>0]
        if success:
            world.set_city_owner(player, province, city, ROME, ctx, reason="civil_war_battle")
            if war.get("enemy_legions"):
                _damage_legion_dict(sorted(_list(war.get("enemy_legions")), key=_legion_power, reverse=True)[0], 10, False)
                war["enemy_legions"]=[l for l in _list(war.get("enemy_legions")) if _i(_dict(l).get("strength",0),0)>0]
            war["loyalist_victories"] = _i(war.get("loyalist_victories",0),0)+1
            _log(player, ctx, f"Сторона игрока возвращает {city} ({province}).")
        else:
            war["rebel_victories"] = _i(war.get("rebel_victories",0),0)+1


def _war_end_condition_v2(player: Any, war: dict, ctx: dict) -> tuple[bool, str | None]:
    enemy_regions = _enemy_regions_now(player, war, ctx)
    enemy_legions = [l for l in _list(war.get("enemy_legions")) if _i(_dict(l).get("strength",0),0)>0]
    war["enemy_legions"] = enemy_legions
    if not enemy_regions and not enemy_legions:
        return True, "player"
    if not _roman_legions(player) and _enemy_strength_v2(war)>0:
        return True, "enemy"
    # Political collapse can end a long war even before every city changes hands.
    legit = _dict(war.get("legitimacy")); exhaustion=_dict(war.get("war_exhaustion"))
    if _i(legit.get("enemy",50),50)<=15 and _i(exhaustion.get("enemy",0),0)>=75:
        return True, "player"
    if _i(legit.get("player",50),50)<=15 and _i(exhaustion.get("player",0),0)>=75:
        return True, "enemy"
    return False, None


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    state = getattr(player, "civil_war_system", None)
    if not isinstance(state, dict):
        state = {}; player.civil_war_system = state
    state.setdefault("schema", SCHEMA_VERSION); state.setdefault("version", MODULE_VERSION); state.setdefault("counter",0); state.setdefault("cooldown_until",0); state.setdefault("last_tick_turn",0); state.setdefault("active_wars",[]); state.setdefault("history",[]); state.setdefault("warnings",[]); state.setdefault("current_regime","republic")
    state["active_wars"]=[w for w in _list(state.get("active_wars")) if isinstance(w,dict)]
    for war in state["active_wars"]:
        # Migration from Package VI wars.
        war.setdefault("player_side","loyalists"); war.setdefault("enemy_key", str(war.get("rebel_key","roman_rebels"))); war.setdefault("enemy_legions", list(_list(war.pop("rebel_legions", [])))); war.setdefault("enemy_auxilia",[]); war.setdefault("enemy_squadrons",[]); war.setdefault("enemy_governors",{}); war.setdefault("coalitions",{"rebel":[],"loyalist":[]}); war.setdefault("claimant",war.get("leader","Претендент")); war.setdefault("legitimacy",{"player":55,"enemy":50}); war.setdefault("senate_support",{"player":50,"enemy":50}); war.setdefault("people_support",{"player":50,"enemy":50}); war.setdefault("war_exhaustion",{"player":0,"enemy":0}); war.setdefault("foreign_aid",{"player":{},"enemy":{}}); war.setdefault("negotiations",[]); war.setdefault("side_choice_pending",False); war.setdefault("last_foreign_aid_turn",0); war.setdefault("last_defection_turn",0)
    state["history"]=[w for w in _list(state.get("history")) if isinstance(w,dict)][-MAX_HISTORY:]
    state["schema"]=SCHEMA_VERSION; state["version"]=MODULE_VERSION; player.civil_war_system=state; player.civil_wars=state
    player.civil_war_active = any(_dict(w).get("status")=="active" for w in state["active_wars"])
    return state


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx=_ctx(ctx); state=ensure_state(player,ctx); turn=_i(getattr(player,"turn",1),1)
    if _i(state.get("last_tick_turn",0),0)>=turn: return state
    state["last_tick_turn"]=turn
    war=active_war(player,ctx)
    if war is None:
        score=risk_breakdown(player,ctx)["score"]
        if score>=95 and len(_roman_regions(player,ctx))>=2 and len(_roman_legions(player))>=2 and _i(state.get("cooldown_until",0),0)<=turn:
            start_civil_war(player,ctx)
        return state
    player.civil_war_active=True
    war["rounds"]=_i(war.get("rounds",0),0)+1
    _political_tick(player,war); _dynamic_defections(player,war,ctx); _foreign_intervention_tick(player,war,ctx)
    _resolve_action_v2(player,war,ctx,"enemy")
    ended,winner=_war_end_condition_v2(player,war,ctx)
    if ended:
        _end_war_v2(player,war,ctx,winner or "player"); return state
    _resolve_action_v2(player,war,ctx,"player")
    ended,winner=_war_end_condition_v2(player,war,ctx)
    if ended:
        _end_war_v2(player,war,ctx,winner or "player"); return state
    player.gold=max(0,_i(getattr(player,"gold",0),0)-6); player.grain=max(0,_i(getattr(player,"grain",0),0)-4); player.unrest=_clamp(getattr(player,"unrest",0)+1,0,100,0)
    war["treasury"]=max(0,_i(war.get("treasury",0),0)-5); war["grain"]=max(0,_i(war.get("grain",0),0)-3)
    return state


def _status_lines(player: Any, war: dict, ctx: dict) -> list[str]:
    legit=_dict(war.get("legitimacy")); senate=_dict(war.get("senate_support")); people=_dict(war.get("people_support")); exhaustion=_dict(war.get("war_exhaustion"))
    return [
        f"Тип: {war.get('kind')} • претендент: {war.get('claimant')} • ваша сторона: {war.get('player_side')}",
        f"Легионы: ваши {len(_roman_legions(player))}, противника {len(_list(war.get('enemy_legions')))} • регионы противника {len(_enemy_regions_now(player,war,ctx))}",
        f"Легитимность: {legit.get('player',50)} / {legit.get('enemy',50)} • Сенат: {senate.get('player',50)} / {senate.get('enemy',50)} • Народ: {people.get('player',50)} / {people.get('enemy',50)}",
        f"Усталость: {exhaustion.get('player',0)} / {exhaustion.get('enemy',0)} • казна противника {war.get('treasury',0)}",
    ]


def handle_interactive(player: Any, ctx: dict | None = None) -> None:
    ctx=_ctx(ctx); war=active_war(player,ctx)
    if not war: return
    read_choice=ctx.get("read_choice"); clr=ctx.get("clr"); C=ctx.get("C"); pause=ctx.get("pause")
    if war.get("side_choice_pending") and callable(read_choice):
        print("\n  ⚔ BELLUM CIVILE — РАСКОЛ РИМА")
        for line in _status_lines(player,war,ctx): print("  "+line)
        print("  1. Остаться с правительством и Сенатом")
        print(f"  2. Поддержать претендента: {war.get('claimant')}")
        choice=read_choice("  Сторона: ",["1","2"])
        choose_player_side(player,ctx,"rebels" if choice=="2" else "loyalists")
        war=active_war(player,ctx)
        if not war: return
    if not callable(read_choice): return
    print("\n  ⚔ BELLUM CIVILE — ВОЕННЫЙ СОВЕТ")
    for line in _status_lines(player,war,ctx): print("  "+line)
    print("  1. Выплатить donativum (120 золота)")
    print("  2. Обратиться к Сенату (35 золота)")
    print("  3. Обратиться к народу (35 золота)")
    print("  4. Закрепить наместников")
    print("  5. Предложить амнистию")
    print("  6. Предложить раздел власти")
    print("  7. Потребовать изгнания претендента")
    print("  8. Капитулировать и признать новый режим")
    print("  Q. Продолжить войну")
    choice=read_choice("  Решение: ",["1","2","3","4","5","6","7","8","Q"])
    if choice=="1": issue_donativum(player,ctx)
    elif choice=="2": political_appeal(player,ctx,"senate")
    elif choice=="3": political_appeal(player,ctx,"people")
    elif choice=="4": secure_governors(player,ctx)
    elif choice=="5": negotiate(player,ctx,"amnesty")
    elif choice=="6": negotiate(player,ctx,"power_share")
    elif choice=="7": negotiate(player,ctx,"exile")
    elif choice=="8": negotiate(player,ctx,"surrender")
    if callable(pause):
        try: pause()
        except Exception: pass


def preemptive_action(player: Any, ctx: dict | None = None) -> dict:
    ctx=_ctx(ctx); war=active_war(player,ctx)
    if war:
        return {"ok":False,"reason":"active_war"}
    factions=[f for f in _list(getattr(player,"ai_factions",[])) if not getattr(f,"defeated",False)]
    if not factions: return {"ok":False,"reason":"no_factions"}
    target=max(factions,key=lambda f:_i(getattr(f,"influence",0),0))
    cost=80
    if _i(getattr(player,"gold",0),0)<cost: return {"ok":False,"reason":"gold"}
    player.gold-=cost
    influence=_i(getattr(target,"influence",0),0)
    chance=max(0.25,min(0.85,0.75-influence/180+_clamp(getattr(player,"senate_rep",50),0,100,50)/300))
    success=_rng(player,getattr(target,"name","faction"),"preemptive").random()<chance
    if success:
        target.influence=max(5,influence-25); target.strength=max(5,_i(getattr(target,"strength",20),20)-12); player.senate_rep=max(0,_clamp(getattr(player,"senate_rep",50),0,100,50)-3)
    else:
        target.influence=min(100,influence+12); target.strength=min(100,_i(getattr(target,"strength",20),20)+8); player.people_rep=max(0,_clamp(getattr(player,"people_rep",50),0,100,50)-4)
    return {"ok":True,"success":success,"target":getattr(target,"name","Фракция")}

# ─── FINAL POLITICAL EXTENSIONS ────────────────────────────────────────────

def claimant_options(player: Any, ctx: dict | None = None) -> list[dict]:
    war = active_war(player, ctx)
    if not war:
        return []
    options = []
    seen = set()
    for row in sorted(_list(war.get("enemy_legions")), key=_legion_power, reverse=True)[:2]:
        name = str(_dict(_dict(row).get("general")).get("name") or "Военный претендент")
        if name not in seen:
            options.append({"name": name, "type": "general", "senate": -5, "people": 0, "army": 12}); seen.add(name)
    for name in _list(_dict(war.get("coalitions")).get("rebel"))[:2]:
        if str(name) not in seen:
            options.append({"name": str(name), "type": "faction", "senate": 8 if war.get("kind")=="senatorial" else 0, "people": 8 if war.get("kind")=="popular" else 2, "army": 0}); seen.add(str(name))
    for row in list(_dict(war.get("enemy_governors")).values())[:1]:
        name = str(_dict(row).get("name") or "Провинциальный наместник")
        if name not in seen:
            options.append({"name": name, "type": "governor", "senate": 2, "people": 4, "army": 3}); seen.add(name)
    if not options:
        options.append({"name": str(war.get("claimant") or "Претендент"), "type":"faction", "senate":0, "people":0, "army":0})
    return options[:4]


def choose_claimant(player: Any, ctx: dict | None = None, index: int = 0) -> dict:
    war = active_war(player, ctx)
    if not war:
        return {"ok":False,"reason":"no_active_war"}
    options = claimant_options(player, ctx)
    if not options:
        return {"ok":False,"reason":"no_claimants"}
    index = max(0,min(len(options)-1,_i(index,0)))
    choice = options[index]
    war["claimant"] = choice["name"]
    war["claimant_type"] = choice["type"]
    senate = _dict(war.get("senate_support")); people = _dict(war.get("people_support")); legit = _dict(war.get("legitimacy"))
    senate["enemy"] = _clamp(_i(senate.get("enemy",50),50)+_i(choice.get("senate",0),0),0,100,50)
    people["enemy"] = _clamp(_i(people.get("enemy",50),50)+_i(choice.get("people",0),0),0,100,50)
    legit["enemy"] = _clamp(_i(legit.get("enemy",50),50)+max(0,_i(choice.get("senate",0),0)+_i(choice.get("people",0),0))//4,0,100,50)
    war["senate_support"],war["people_support"],war["legitimacy"] = senate,people,legit
    return {"ok":True,"claimant":choice}


def _client_regime_settlement(player: Any, war: dict, ctx: dict) -> None:
    state = ensure_state(player, ctx)
    clients = state.setdefault("client_regimes", [])
    for province in _list(war.get("rebel_regions"))[:2]:
        clients.append({
            "id":"CR-"+uuid.uuid4().hex[:8], "region":str(province),
            "created_turn":_i(getattr(player,"turn",1),1), "loyalty":58,
            "tribute":10, "former_claimant":str(war.get("claimant","")),
            "status":"autonomous_client",
        })
        row=_region_row(player,str(province),ctx)
        if row:
            row["authority"]=_clamp(_i(row.get("authority",55),55)+10,0,100,55)
            row["contention"]=_clamp(_i(row.get("contention",20),20)-12,0,100,20)
            row.setdefault("memory",{})["civil_war_client_settlement"]=_i(getattr(player,"turn",1),1)
    state["client_regimes"] = clients[-20:]


def _postwar_foreign_reactions(player: Any, war: dict, winner: str) -> None:
    diplomacy=_dict(getattr(player,"diplomacy",{})); aid=_dict(war.get("foreign_aid"))
    for side in ("player","enemy"):
        for key,amount in _dict(aid.get(side)).items():
            row=_dict(diplomacy.get(key))
            if not row: continue
            delta = 8 if side==winner else -5
            row["disposition"]=_clamp(_i(row.get("disposition",50),50)+delta,0,100,50)


# Extend final settlement with client regime + diplomatic aftermath + governor staffing.
_end_war_v2_base = _end_war_v2

def _end_war_v2(player: Any, war: dict, ctx: dict, winner: str, settlement: str | None = None) -> None:
    settlement = str(settlement or "") or None
    if settlement == "provincial_autonomy":
        _client_regime_settlement(player, war, ctx)
        settlement_for_base = "power_share"
    else:
        settlement_for_base = settlement
    enemy_governors = copy.deepcopy(_dict(war.get("enemy_governors")))
    _end_war_v2_base(player, war, ctx, winner, settlement=settlement_for_base)
    # Base removed the active war, but the archived copy receives the effective settlement.
    state=ensure_state(player,ctx)
    archived = next((x for x in reversed(_list(state.get("history"))) if _dict(x).get("id")==war.get("id")),None)
    if settlement == "provincial_autonomy" and isinstance(archived,dict): archived["settlement"]="provincial_autonomy"
    gov_cls=ctx.get("Governor")
    if winner=="enemy" and gov_cls is not None and hasattr(gov_cls,"from_dict"):
        for province,row in enemy_governors.items():
            if str(province) in _roman_regions(player,ctx):
                try: player.governors[str(province)]=gov_cls.from_dict(row)
                except Exception: pass
    elif winner=="player" and settlement in {"amnesty","power_share","provincial_autonomy"} and gov_cls is not None and hasattr(gov_cls,"from_dict"):
        for province,row in list(enemy_governors.items())[:2]:
            if str(province) in _roman_regions(player,ctx) and str(province) not in _dict(getattr(player,"governors",{})):
                try:
                    gov=gov_cls.from_dict(row); gov.loyalty=min(55,_clamp(getattr(gov,"loyalty",45),0,100,45)); player.governors[str(province)]=gov
                except Exception: pass
    _postwar_foreign_reactions(player, war, winner)


_negotiate_base = negotiate

def negotiate(player: Any, ctx: dict | None = None, terms: str = "amnesty") -> dict:
    ctx=_ctx(ctx); war=active_war(player,ctx)
    if not war: return {"ok":False,"reason":"no_active_war"}
    terms=str(terms).lower()
    if terms=="armistice":
        balance=abs(_negotiation_balance(player,war,ctx)); exhaustion=_dict(war.get("war_exhaustion"))
        chance=0.38 + (_i(exhaustion.get("player",0),0)+_i(exhaustion.get("enemy",0),0))/300 - balance*0.3
        accepted=_rng(player,war.get("id"),"armistice",len(_list(war.get("negotiations")))).random()<max(0.1,min(0.85,chance))
        war.setdefault("negotiations",[]).append({"turn":_i(getattr(player,"turn",1),1),"terms":"armistice","accepted":accepted})
        if accepted:
            war["truce_until"]=_i(getattr(player,"turn",1),1)+3
            _log(player,ctx,"Стороны заключают трёхходовое перемирие для переговоров.")
        return {"ok":True,"accepted":accepted,"terms":"armistice"}
    if terms=="provincial_autonomy":
        if str(war.get("kind"))!="separatist": return {"ok":False,"reason":"wrong_kind"}
        balance=_negotiation_balance(player,war,ctx); exhaustion=_dict(war.get("war_exhaustion"))
        chance=0.58-abs(balance)*0.25+_i(exhaustion.get("enemy",0),0)/350
        accepted=_rng(player,war.get("id"),"autonomy",len(_list(war.get("negotiations")))).random()<max(0.15,min(0.9,chance))
        war.setdefault("negotiations",[]).append({"turn":_i(getattr(player,"turn",1),1),"terms":terms,"accepted":accepted})
        if accepted: _end_war_v2(player,war,ctx,"player",settlement="provincial_autonomy")
        return {"ok":True,"accepted":accepted,"terms":terms}
    return _negotiate_base(player,ctx,terms)


_process_turn_base_complete = process_turn

def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx=_ctx(ctx); state=ensure_state(player,ctx); war=active_war(player,ctx)
    if war and _i(war.get("truce_until",0),0)>=_i(getattr(player,"turn",1),1):
        turn=_i(getattr(player,"turn",1),1)
        if _i(state.get("last_tick_turn",0),0)>=turn: return state
        state["last_tick_turn"]=turn
        _political_tick(player,war); _foreign_intervention_tick(player,war,ctx)
        ex=_dict(war.get("war_exhaustion")); ex["player"]=_clamp(_i(ex.get("player",0),0)-3,0,100,0); ex["enemy"]=_clamp(_i(ex.get("enemy",0),0)-3,0,100,0); war["war_exhaustion"]=ex
        return state
    return _process_turn_base_complete(player,ctx)


_handle_interactive_base = handle_interactive

def handle_interactive(player: Any, ctx: dict | None = None) -> None:
    ctx=_ctx(ctx); war=active_war(player,ctx)
    if not war: return
    read_choice=ctx.get("read_choice")
    if war.get("side_choice_pending") and callable(read_choice):
        print("\n  ⚔ BELLUM CIVILE — ВЫБОР СТОРОНЫ")
        for line in _status_lines(player,war,ctx): print("  "+line)
        print("  1. Защищать действующее правительство")
        print("  2. Присоединиться к мятежу")
        side=read_choice("  Сторона: ",["1","2"])
        if side=="2":
            options=claimant_options(player,ctx)
            if len(options)>1:
                print("\n  Кого признать претендентом?")
                for i,row in enumerate(options,1): print(f"  {i}. {row['name']} — {row['type']}")
                pick=read_choice("  Претендент: ",[str(i) for i in range(1,len(options)+1)])
                choose_claimant(player,ctx,int(pick)-1)
            choose_player_side(player,ctx,"rebels")
        else:
            choose_player_side(player,ctx,"loyalists")
        war=active_war(player,ctx)
        if not war:return
    if not callable(read_choice): return
    print("\n  ⚔ BELLUM CIVILE — ВОЕННО-ПОЛИТИЧЕСКИЙ СОВЕТ")
    for line in _status_lines(player,war,ctx): print("  "+line)
    print("  1. Donativum армии (120 золота)")
    print("  2. Кампания в Сенате (35 золота)")
    print("  3. Обращение к народу (35 золота)")
    print("  4. Обеспечить верность наместников")
    print("  5. Предложить общую амнистию")
    print("  6. Предложить раздел власти")
    print("  7. Потребовать изгнания претендента")
    print("  8. Предложить перемирие")
    if war.get("kind")=="separatist": print("  9. Предложить провинциальную автономию")
    print("  0. Капитулировать")
    print("  Q. Продолжить войну без политического решения")
    valid=["1","2","3","4","5","6","7","8","0","Q"]+(["9"] if war.get("kind")=="separatist" else [])
    choice=read_choice("  Решение: ",valid)
    if choice=="1": issue_donativum(player,ctx)
    elif choice=="2": political_appeal(player,ctx,"senate")
    elif choice=="3": political_appeal(player,ctx,"people")
    elif choice=="4": secure_governors(player,ctx)
    elif choice=="5": negotiate(player,ctx,"amnesty")
    elif choice=="6": negotiate(player,ctx,"power_share")
    elif choice=="7": negotiate(player,ctx,"exile")
    elif choice=="8": negotiate(player,ctx,"armistice")
    elif choice=="9": negotiate(player,ctx,"provincial_autonomy")
    elif choice=="0": negotiate(player,ctx,"surrender")
    pause=ctx.get("pause")
    if callable(pause):
        try: pause()
        except Exception: pass

# ─── ARTILLERY SPLIT / FINAL ASSET COMPLETENESS ───────────────────────────

def _split_artillery(player: Any, rebel_ratio: float = 0.30) -> dict[str, int]:
    inventory = getattr(player, "artillery_inventory", None)
    if not isinstance(inventory, dict):
        return {}
    defected = {}
    for key in list(inventory):
        qty = max(0, _i(inventory.get(key, 0), 0))
        take = int(round(qty * max(0.0, min(0.65, rebel_ratio))))
        if qty >= 2 and take == 0:
            take = 1
        if take:
            defected[str(key)] = take
            inventory[key] = max(0, qty - take)
    return defected


# Wrap the current start one final time to include artillery.
_start_civil_war_without_artillery = start_civil_war

def start_civil_war(player: Any, ctx: dict | None = None, kind: str | None = None, leader_name: str | None = None) -> dict:
    result = _start_civil_war_without_artillery(player, ctx, kind=kind, leader_name=leader_name)
    if result.get("ok"):
        war = _dict(result.get("war"))
        ratio = 0.38 if str(war.get("kind")) == "usurpation" else 0.30
        war["enemy_artillery"] = _split_artillery(player, ratio)
        _cleanup_army_groups(player, _ctx(ctx))
    return result


# Extend side switching so artillery follows the chosen coalition.
_choose_player_side_without_artillery = choose_player_side

def choose_player_side(player: Any, ctx: dict | None = None, side: str = "loyalists") -> dict:
    ctx = _ctx(ctx)
    war = active_war(player, ctx)
    old_inventory = copy.deepcopy(_dict(getattr(player, "artillery_inventory", {}))) if war and str(side).lower() == "rebels" else None
    enemy_artillery_before = copy.deepcopy(_dict(war.get("enemy_artillery"))) if war else {}
    result = _choose_player_side_without_artillery(player, ctx, side)
    war = active_war(player, ctx)
    if result.get("ok") and war and str(side).lower() == "rebels" and old_inventory is not None:
        player.artillery_inventory = enemy_artillery_before
        war["enemy_artillery"] = old_inventory
        _cleanup_army_groups(player, ctx)
    return result


_enemy_strength_without_artillery = _enemy_strength_v2

def _enemy_strength_v2(war: dict) -> int:
    return _enemy_strength_without_artillery(war) + sum(max(0, _i(v, 0)) * 18 for v in _dict(war.get("enemy_artillery")).values())


_player_strength_without_artillery = _player_strength_v2

def _player_strength_v2(player: Any, ctx: dict) -> int:
    return _player_strength_without_artillery(player, ctx) + sum(max(0, _i(v, 0)) * 18 for v in _dict(getattr(player, "artillery_inventory", {})).values())


_end_war_v2_without_artillery = _end_war_v2

def _end_war_v2(player: Any, war: dict, ctx: dict, winner: str, settlement: str | None = None) -> None:
    enemy_artillery = copy.deepcopy(_dict(war.get("enemy_artillery")))
    _end_war_v2_without_artillery(player, war, ctx, winner, settlement)
    if winner == "enemy":
        player.artillery_inventory = enemy_artillery
    elif str(settlement or "") in {"amnesty", "power_share", "provincial_autonomy"}:
        inventory = getattr(player, "artillery_inventory", None)
        if not isinstance(inventory, dict): inventory = {}; player.artillery_inventory = inventory
        for key, qty in enemy_artillery.items(): inventory[key] = _i(inventory.get(key,0),0) + max(0,_i(qty,0))//2
    _cleanup_army_groups(player, ctx)
