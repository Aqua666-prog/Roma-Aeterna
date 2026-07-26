#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Opera Publica compatibility layer: municipal buildings and light city events.

This module restores the API expected by roma_aeterna.py.  It deliberately keeps
city construction separate from field armies and from Regiones Orbis state.
"""
from __future__ import annotations
import random
from typing import Any
import roma_buildings as BUILDINGS

MODULE_VERSION = "1.0.0-opera-publica-restored"
SCHEMA_VERSION = 1


def _dict(v: Any) -> dict: return v if isinstance(v, dict) else {}
def _list(v: Any) -> list: return v if isinstance(v, list) else []
def _i(v: Any, d: int = 0) -> int:
    try: return int(round(float(v)))
    except Exception: return d


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    state = getattr(player, "city_events", None)
    if not isinstance(state, dict):
        state = {}; player.city_events = state
    state.setdefault("schema", SCHEMA_VERSION)
    state.setdefault("version", MODULE_VERSION)
    state.setdefault("built", {})
    state.setdefault("history", [])
    state.setdefault("last_tick_turn", 0)
    # Save migration: only known building ids survive.
    fixed: dict[str, list[str]] = {}
    for province, ids in _dict(state.get("built")).items():
        fixed[str(province)] = [str(x) for x in _list(ids) if str(x) in BUILDINGS.BY_ID][-60:]
    state["built"] = fixed
    state["history"] = [x for x in _list(state.get("history")) if isinstance(x, dict)][-200:]
    player.city_events = state
    return state


def construct(player: Any, province_name: str, building_id: str, ctx: dict | None = None) -> tuple[bool, str]:
    state = ensure_state(player, ctx); spec = BUILDINGS.BY_ID.get(str(building_id))
    if not spec: return False, "Неизвестное здание."
    owned = {str(p.get("name")) for p in getattr(player, "provinces", []) if isinstance(p, dict)}
    if str(province_name) not in owned: return False, "Провинция не принадлежит Риму."
    bucket = state["built"].setdefault(str(province_name), [])
    if building_id in bucket: return False, "Это сооружение уже построено в провинции."
    cost = _i(spec.get("cost", 0))
    if _i(getattr(player, "gold", 0)) < cost: return False, f"Нужно {cost} золота."
    player.gold -= cost; bucket.append(building_id)
    state["history"].append({"turn": _i(getattr(player, "turn", 1), 1), "province": province_name, "building": building_id, "action": "built"})
    return True, f"Построено: {spec['name']}."


def building_economy_snapshot(player: Any, ctx: dict | None = None) -> dict:
    state = ensure_state(player, ctx)
    gold = grain = upkeep = count = 0
    sector_bonuses: dict[str, dict[str, float]] = {}
    resource_output: dict[str, float] = {}; resource_input: dict[str, float] = {}
    for province, ids in state["built"].items():
        province_bonus = sector_bonuses.setdefault(province, {})
        for building_id in ids:
            spec = BUILDINGS.BY_ID.get(building_id)
            if not spec: continue
            count += 1; gold += _i(spec.get("gold_per_turn", 0)); grain += _i(spec.get("grain_per_turn", 0)); upkeep += _i(spec.get("upkeep", 0))
            sector = str(spec.get("sector", "commerce")); province_bonus[sector] = province_bonus.get(sector, 0.0) + float(spec.get("sector_bonus", 0.0) or 0.0)
            for key, value in _dict(spec.get("resource_output")).items(): resource_output[str(key)] = resource_output.get(str(key), 0.0) + float(value or 0.0)
            for key, value in _dict(spec.get("resource_input")).items(): resource_input[str(key)] = resource_input.get(str(key), 0.0) + float(value or 0.0)
    return {"gold_per_turn": gold, "grain_per_turn": grain, "upkeep": upkeep, "building_count": count, "province_sector_bonuses": sector_bonuses, "resource_output": resource_output, "resource_input": resource_input}


def process_turn(player: Any, ctx: dict | None = None, interactive: bool = False) -> dict:
    state = ensure_state(player, ctx); turn = _i(getattr(player, "turn", 1), 1)
    if _i(state.get("last_tick_turn", 0)) >= turn: return state
    state["last_tick_turn"] = turn
    # Rare background municipal incident; no popup is forced from this compatibility layer.
    if state["built"] and turn % 9 == 0:
        province = sorted(state["built"])[turn % len(state["built"])]
        state["history"].append({"turn": turn, "province": province, "action": "inspection", "text": "Муниципальные сооружения прошли очередную проверку."})
        state["history"] = state["history"][-200:]
    return state


def open_menu(player: Any, ctx: dict | None = None) -> None:
    state = ensure_state(player, ctx)
    print("\n  OPERA PUBLICA — городские сооружения")
    print(f"  Каталог: {len(BUILDINGS.BUILDING_CATALOG)} зданий; построено: {sum(len(v) for v in state['built'].values())}")
    provinces = [p for p in getattr(player, "provinces", []) if isinstance(p, dict)]
    if not provinces:
        print("  У Рима пока нет провинций для муниципального строительства.")
        return
    for province in provinces[:12]:
        name = str(province.get("name", "Provincia")); print(f"  • {name}: {len(state['built'].get(name, []))} сооружений")
