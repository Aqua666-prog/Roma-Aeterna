#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — REGIONES ORBIS.

Единый runtime-слой политического контроля над 44 регионами из provinces.lua.
Lua остаётся неизменяемой географией; этот модуль хранит владельцев городов,
контроль регионов, гарнизоны, оккупацию и память смены власти в save Player.

Публичный контракт:
    ensure_state(player, ctx=None)
    process_turn(player, ctx=None)
    region_key(name)
    power_for_region(name)
    province_state(player, province, ctx=None)
    city_state(player, province, city, ctx=None)
    city_owner(player, province, city, ctx=None)
    set_city_owner(player, province, city, owner, ctx=None, reason='war')
    controlled_cities(player, owner, ctx=None)
    controlled_regions(player, owner, ctx=None)
    adjacent_regions(player, province, ctx=None)
    sync_legacy_roman_control(player, ctx=None)
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
from pathlib import Path
from typing import Any

MODULE_VERSION = "2.0.0-garrisons"
SCHEMA_VERSION = 2
ROME = "rome"
MAX_HISTORY = 500

GARRISON_TIERS = {
    0: {"name": "Без постоянного гарнизона", "mult": 0.0, "strength": 0, "morale": 65},
    1: {"name": "Малый гарнизон", "mult": 0.50, "strength": 30, "morale": 76},
    2: {"name": "Средний гарнизон", "mult": 1.00, "strength": 60, "morale": 84},
    3: {"name": "Большой гарнизон", "mult": 1.75, "strength": 100, "morale": 91},
}

# Шесть старых ключей сохраняются, чтобы дипломатия/династии старых сейвов
# продолжили видеть знакомые державы. Остальные ключи производятся из Lua-имён.
LEGACY_REGION_POWERS = {
    "Carthago": "carthage",
    "Numidia": "numidia",
    "Aegyptus": "egypt",
    "Gallia": "gauls",
    "Asia Minor": "pergamon",
    "Mesopotamia": "parthia",
}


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


def region_key(name: str) -> str:
    """Стабильный ASCII-ish ключ региона/локальной державы."""
    raw = str(name or "").strip()
    if raw in LEGACY_REGION_POWERS:
        return LEGACY_REGION_POWERS[raw]
    slug = re.sub(r"[^a-z0-9]+", "_", raw.lower()).strip("_")
    if slug:
        return slug
    return "region_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


def power_for_region(name: str) -> str:
    return region_key(name)


_LUA_CACHE: list[dict] | None = None


def _lua_tokens(text: str) -> list[tuple[str, str]]:
    """Минимальный tokenizer для декларативного provinces.lua без выполнения Lua."""
    text = re.sub(r"--\[\[.*?\]\]", "", text, flags=re.S)
    text = re.sub(r"--[^\n]*", "", text)
    pattern = re.compile(
        r'\s*(?:(?P<string>"(?:\\.|[^"\\])*")|(?P<number>-?\d+(?:\.\d+)?)|(?P<ident>[A-Za-z_][A-Za-z0-9_]*)|(?P<sym>[{}=,;]))',
        re.S,
    )
    out=[]; pos=0
    while pos < len(text):
        m=pattern.match(text,pos)
        if not m:
            # Файл декларативный; незнакомые символы безопасно пропускаем.
            pos += 1; continue
        pos=m.end()
        kind=next(k for k,v in m.groupdict().items() if v is not None)
        out.append((kind,m.group(kind)))
    return out


def _parse_lua_table(tokens: list[tuple[str,str]], index: int = 0) -> tuple[Any, int]:
    if index >= len(tokens) or tokens[index][1] != "{": raise ValueError("expected {")
    index += 1; array=[]; mapping={}; has_named=False
    while index < len(tokens) and tokens[index][1] != "}":
        kind,val=tokens[index]
        # named field: identifier = value
        if kind=="ident" and index+1 < len(tokens) and tokens[index+1][1]=="=":
            key=val; index += 2; value,index=_parse_lua_value(tokens,index); mapping[key]=value; has_named=True
        else:
            value,index=_parse_lua_value(tokens,index); array.append(value)
        if index < len(tokens) and tokens[index][1] in {",",";"}: index += 1
    if index >= len(tokens): raise ValueError("unterminated table")
    index += 1
    if has_named and array:
        for i,value in enumerate(array,1): mapping[i]=value
        return mapping,index
    return (mapping if has_named else array),index


def _parse_lua_value(tokens: list[tuple[str,str]], index: int) -> tuple[Any,int]:
    kind,val=tokens[index]
    if val=="{": return _parse_lua_table(tokens,index)
    if kind=="string":
        # provinces.lua использует обычные JSON-совместимые escape-последовательности.
        import json
        try: value=json.loads(val)
        except Exception: value=val[1:-1]
        return value,index+1
    if kind=="number": return (float(val) if "." in val else int(val)),index+1
    if kind=="ident":
        if val=="true": return True,index+1
        if val=="false": return False,index+1
        if val=="nil": return None,index+1
        return val,index+1
    raise ValueError(f"unexpected token {tokens[index]}")


def _load_provinces_lua_fallback() -> list[dict]:
    global _LUA_CACHE
    if _LUA_CACHE is not None: return copy.deepcopy(_LUA_CACHE)
    candidates=[Path(__file__).resolve().with_name("provinces.lua")]
    for path in candidates:
        if not path.exists(): continue
        try:
            tokens=_lua_tokens(path.read_text(encoding="utf-8"))
            # skip leading `return`
            start=next((i for i,t in enumerate(tokens) if t[1]=="{"),None)
            if start is None: continue
            data,_=_parse_lua_table(tokens,start)
            rows=[x for x in _list(data) if isinstance(x,dict) and x.get("name")]
            if rows:
                _LUA_CACHE=rows; return copy.deepcopy(rows)
        except Exception:
            continue
    return []


def _province_defs(ctx: dict) -> list[dict]:
    data = [p for p in _list(ctx.get("PROVINCES_DATA")) if isinstance(p, dict) and p.get("name")]
    # Встроенный fallback старых сборок может содержать сокращённый набор городов.
    # Если рядом есть полноценный provinces.lua, он имеет приоритет как source of truth.
    lua = _load_provinces_lua_fallback()
    if lua and (not data or sum(len(_list(p.get("cities"))) for p in lua) > sum(len(_list(p.get("cities"))) for p in data)):
        return lua
    return data


def _province_def(ctx: dict, name: str) -> dict:
    return next((p for p in _province_defs(ctx) if str(p.get("name")) == str(name)), {})


def _city_defs(province: dict) -> list[dict]:
    return [c for c in _list(province.get("cities")) if isinstance(c, dict) and c.get("name")]


def _roman_owned_regions(player: Any) -> set[str]:
    return {
        str(p.get("name")) for p in _list(getattr(player, "provinces", []))
        if isinstance(p, dict) and p.get("name")
    }


def _legacy_captured_cities(player: Any, province: str) -> set[str]:
    campaigns = _dict(getattr(player, "city_campaigns", {}))
    value = campaigns.get(province, [])
    if isinstance(value, dict):
        value = value.get("captured", value.get("cities", []))
    return {str(x) for x in _list(value)}


def _derive_traits(province: dict) -> list[str]:
    name = str(province.get("name", ""))
    traits: list[str] = []
    if province.get("sea_access") or province.get("sea_zone"):
        traits.append("coastal")
    wealth = _i(province.get("wealth", 3), 3, 0)
    if wealth >= 7:
        traits.append("wealthy")
    elif wealth <= 3:
        traits.append("poor")
    city_types = {str(c.get("type", "")).lower() for c in _city_defs(province)}
    if any("порт" in t for t in city_types): traits.append("ports")
    if any("руд" in t for t in city_types): traits.append("mining")
    if any("землед" in t for t in city_types): traits.append("agricultural")
    if any("креп" in t or "воен" in t for t in city_types): traits.append("martial")
    if any("религ" in t for t in city_types): traits.append("religious_centers")
    special = {
        "Latium": ["roman_heartland", "capital_region"],
        "Sicilia": ["grain_basket", "island"],
        "Sardinia et Corsica": ["island"],
        "Carthago": ["punic_heritage", "merchant_elite"],
        "Aegyptus": ["nile", "grain_basket", "hellenistic_court"],
        "Judaea": ["temple_center", "strong_religious_identity"],
        "Gallia": ["tribal", "celtic"],
        "Magna Germania": ["tribal", "frontier"],
        "Britannia": ["tribal", "island"],
        "Caledonia": ["tribal", "frontier"],
        "Hibernia": ["tribal", "island"],
        "Mesopotamia": ["eastern_crossroads"],
    }
    traits.extend(special.get(name, []))
    return list(dict.fromkeys(traits))


def _initial_city_garrison(owner: str, city: dict, province: dict) -> dict:
    # Римские гарнизоны позже покупаются отдельно. Иностранные города получают
    # минимальную органическую охрану, чтобы контрнаступление/осада имели объект.
    if owner == ROME:
        return {"owner": ROME, "tier": 0, "strength": 0, "morale": 70, "paid": False}
    defense = _i(city.get("defense", city.get("difficulty", 3) * 6), 18, 0)
    wealth = _i(province.get("wealth", 3), 3, 0)
    strength = _clamp(16 + defense // 2 + wealth * 2, 12, 70, 28)
    return {"owner": owner, "tier": 1, "strength": strength, "morale": 72, "paid": False}


def _new_region(province: dict, player: Any) -> dict:
    name = str(province.get("name"))
    native_owner = power_for_region(name)
    roman_full = name in _roman_owned_regions(player)
    legacy_captured = _legacy_captured_cities(player, name)
    cities: dict[str, dict] = {}
    for city in _city_defs(province):
        cname = str(city.get("name"))
        owner = ROME if roman_full or cname in legacy_captured else native_owner
        cities[cname] = {
            "name": cname,
            "owner": owner,
            "original_owner": native_owner,
            "occupation": owner != native_owner,
            "occupation_turn": _i(getattr(player, "turn", 1), 1) if owner != native_owner else 0,
            "fortification": _clamp(city.get("defense", city.get("difficulty", 3) * 12), 0, 100, 35),
            "garrison": _initial_city_garrison(owner, city, province),
            "history": [],
        }
    capital = next(iter(cities), name)
    if cities:
        owner = cities.get(capital, {}).get("owner", native_owner)
    else:
        owner = ROME if roman_full else native_owner
    wealth = _i(province.get("wealth", 3), 3, 0)
    unrest = _clamp(province.get("unrest", 10), 0, 100, 10)
    return {
        "name": name,
        "native_power": native_owner,
        "owner": owner,
        "capital": capital,
        "wealth": wealth,
        "stability": _clamp(78 - unrest // 2, 0, 100, 70),
        "prosperity": _clamp(42 + wealth * 7 - unrest // 3, 0, 100, 60),
        "authority": _clamp(72 - unrest // 3, 0, 100, 65),
        "local_power": _clamp(40 + wealth * 5, 0, 100, 55),
        "contention": _clamp(unrest, 0, 100, 10),
        "traits": _derive_traits(province),
        "neighbors": [str(x) for x in _list(province.get("neighbors"))],
        "sea_zone": province.get("sea_zone"),
        "cities": cities,
        "memory": {},
        "history": [],
    }


def _normalize_city(city: dict, default_owner: str) -> None:
    city.setdefault("owner", default_owner)
    city.setdefault("original_owner", default_owner)
    city.setdefault("occupation", city.get("owner") != city.get("original_owner"))
    city.setdefault("occupation_turn", 0)
    city.setdefault("fortification", 30)
    city.setdefault("garrison", {"owner": city.get("owner"), "tier": 0, "strength": 0, "morale": 70, "paid": False})
    city.setdefault("history", [])
    g = _dict(city.get("garrison"))
    g.setdefault("owner", city.get("owner")); g.setdefault("tier", 0); g.setdefault("strength", 0); g.setdefault("morale", 70); g.setdefault("paid", False)
    tier = _i(g.get("tier", 0), 0, 0, 3); g["tier"] = tier
    g.setdefault("max_strength", max(_i(g.get("strength",0),0), _i(GARRISON_TIERS.get(tier, GARRISON_TIERS[0]).get("strength",0),0) if g.get("owner") == ROME else _i(g.get("strength",0),0)))
    g.setdefault("purchase_value", 0)
    g["strength"] = _i(g.get("strength", 0), 0, 0)
    g["max_strength"] = max(g["strength"], _i(g.get("max_strength",g["strength"]),g["strength"],0))
    g["morale"] = _clamp(g.get("morale", 70), 0, 100, 70)
    city["garrison"] = g
    city["history"] = [x for x in _list(city.get("history")) if isinstance(x, dict)][-80:]


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx)
    state = getattr(player, "world_regions", None)
    if not isinstance(state, dict):
        state = {}
        player.world_regions = state
    state.setdefault("schema", SCHEMA_VERSION)
    state.setdefault("version", MODULE_VERSION)
    state.setdefault("regions", {})
    state.setdefault("history", [])
    state.setdefault("last_tick_turn", 0)

    regions = _dict(state.get("regions"))
    for province in _province_defs(ctx):
        name = str(province.get("name"))
        if not isinstance(regions.get(name), dict):
            regions[name] = _new_region(province, player)
        r = regions[name]
        r.setdefault("name", name)
        r.setdefault("native_power", power_for_region(name))
        r.setdefault("capital", next((str(c.get("name")) for c in _city_defs(province)), name))
        r.setdefault("owner", r.get("native_power"))
        r.setdefault("wealth", _i(province.get("wealth", 3), 3))
        r.setdefault("stability", 70); r.setdefault("prosperity", 60); r.setdefault("authority", 65); r.setdefault("local_power", 55); r.setdefault("contention", 10)
        r.setdefault("traits", _derive_traits(province)); r.setdefault("neighbors", [str(x) for x in _list(province.get("neighbors"))]); r.setdefault("sea_zone", province.get("sea_zone"))
        r.setdefault("cities", {}); r.setdefault("memory", {}); r.setdefault("history", [])
        cities = _dict(r.get("cities"))
        for cdef in _city_defs(province):
            cname = str(cdef.get("name"))
            if not isinstance(cities.get(cname), dict):
                owner = ROME if name in _roman_owned_regions(player) or cname in _legacy_captured_cities(player, name) else r["native_power"]
                cities[cname] = {
                    "name": cname, "owner": owner, "original_owner": r["native_power"],
                    "occupation": owner != r["native_power"], "occupation_turn": 0,
                    "fortification": _clamp(cdef.get("defense", cdef.get("difficulty", 3) * 12), 0, 100, 35),
                    "garrison": _initial_city_garrison(owner, cdef, province), "history": [],
                }
            _normalize_city(cities[cname], r["native_power"])
        r["cities"] = cities
        for metric in ("stability", "prosperity", "authority", "local_power", "contention"):
            r[metric] = _clamp(r.get(metric, 50), 0, 100, 50)
        r["history"] = [x for x in _list(r.get("history")) if isinstance(x, dict)][-120:]
        _recompute_region_owner(r)
    state["regions"] = regions
    state["history"] = [x for x in _list(state.get("history")) if isinstance(x, dict)][-MAX_HISTORY:]
    state["schema"] = SCHEMA_VERSION; state["version"] = MODULE_VERSION
    player.world_regions = state
    # Старые сейвы сначала накладываются на карту; затем новые изменения уже
    # синхронизируются обратно через set_city_owner().
    _overlay_legacy_roman_control(player, state, ctx)
    return state


def _recompute_region_owner(region: dict) -> str:
    cities = _dict(region.get("cities"))
    capital = str(region.get("capital", ""))
    capital_owner = _dict(cities.get(capital)).get("owner")
    counts: dict[str, int] = {}
    for city in cities.values():
        if isinstance(city, dict):
            owner = str(city.get("owner", region.get("native_power", "neutral")))
            counts[owner] = counts.get(owner, 0) + 1
    if capital_owner:
        owner = str(capital_owner)
    elif counts:
        owner = max(counts, key=lambda k: counts[k])
    else:
        owner = str(region.get("native_power", "neutral"))
    region["owner"] = owner
    region["control"] = counts
    return owner


def _overlay_legacy_roman_control(player: Any, state: dict, ctx: dict) -> None:
    full = _roman_owned_regions(player)
    for pname, region in _dict(state.get("regions")).items():
        legacy = _legacy_captured_cities(player, pname)
        for cname, city in _dict(region.get("cities")).items():
            if pname in full or cname in legacy:
                city["owner"] = ROME
                city["occupation"] = city.get("original_owner") != ROME
                g = _dict(city.get("garrison"))
                # Не превращаем старый захват в бесплатный купленный гарнизон.
                if g.get("owner") != ROME:
                    city["garrison"] = {"owner": ROME, "tier": 0, "strength": 0, "morale": 70, "paid": False}
        _recompute_region_owner(region)


def province_state(player: Any, province: str, ctx: dict | None = None) -> dict:
    return _dict(ensure_state(player, ctx).get("regions", {}).get(str(province)))


def city_state(player: Any, province: str, city: str, ctx: dict | None = None) -> dict:
    return _dict(province_state(player, province, ctx).get("cities", {}).get(str(city)))


def city_owner(player: Any, province: str, city: str, ctx: dict | None = None) -> str | None:
    value = city_state(player, province, city, ctx).get("owner")
    return str(value) if value is not None else None


def _record_change(player: Any, state: dict, region: dict, city: dict, old: str, new: str, reason: str, ctx: dict) -> None:
    item = {
        "turn": _i(getattr(player, "turn", 1), 1), "province": region.get("name"), "city": city.get("name"),
        "from": old, "to": new, "reason": reason,
    }
    state.setdefault("history", []).append(item); state["history"] = state["history"][-MAX_HISTORY:]
    region.setdefault("history", []).append(item); region["history"] = region["history"][-120:]
    city.setdefault("history", []).append(item); city["history"] = city["history"][-80:]
    annales = ctx.get("ANNALES")
    if annales is not None and hasattr(annales, "record_event"):
        try:
            annales.record_event(
                player, category="military", title=f"Смена контроля: {city.get('name')}",
                text=f"{city.get('name')} ({region.get('name')}): {old} → {new}.",
                reason=reason, severity=3, data={"system": "regiones_orbis", **item},
            )
        except Exception:
            pass


def set_city_owner(player: Any, province: str, city: str, owner: str, ctx: dict | None = None, reason: str = "war") -> bool:
    ctx = _ctx(ctx); state = ensure_state(player, ctx); region = _dict(state.get("regions", {}).get(str(province)))
    c = _dict(region.get("cities", {}).get(str(city)))
    if not c:
        return False
    owner = str(owner)
    old = str(c.get("owner", region.get("native_power", "neutral")))
    if old == owner:
        return True
    c["owner"] = owner
    c["occupation"] = owner != c.get("original_owner")
    c["occupation_turn"] = _i(getattr(player, "turn", 1), 1)
    if owner == ROME:
        # Новый римский захват не создаёт бесплатную оккупационную армию.
        c["garrison"] = {"owner": ROME, "tier": 0, "strength": 0, "max_strength": 0, "morale": 65, "paid": False, "purchase_value": 0}
    else:
        # ИИ не занимается ручной покупкой: после возвращения/захвата города
        # формируется базовая местная охрана, которую затем можно усилить.
        fort = _i(c.get("fortification", 30), 30, 0, 100)
        strength = _clamp(20 + fort // 5, 18, 45, 26)
        c["garrison"] = {"owner": owner, "tier": 1, "strength": strength, "max_strength": strength, "morale": 72, "paid": False, "purchase_value": 0}
    _record_change(player, state, region, c, old, owner, reason, ctx)
    _recompute_region_owner(region)
    _sync_legacy_region(player, str(province), region, ctx)
    return True


def _sync_legacy_region(player: Any, province_name: str, region: dict, ctx: dict) -> None:
    roman_cities = [name for name, c in _dict(region.get("cities")).items() if _dict(c).get("owner") == ROME]
    campaigns = getattr(player, "city_campaigns", None)
    if not isinstance(campaigns, dict):
        campaigns = {}; player.city_campaigns = campaigns
    all_roman = bool(region.get("cities")) and len(roman_cities) == len(region.get("cities", {}))
    if roman_cities and not all_roman:
        campaigns[province_name] = list(roman_cities)
    else:
        campaigns.pop(province_name, None)

    provinces = getattr(player, "provinces", None)
    if not isinstance(provinces, list):
        provinces = []; player.provinces = provinces
    existing = next((p for p in provinces if isinstance(p, dict) and p.get("name") == province_name), None)
    if all_roman and existing is None:
        pdef = _province_def(ctx, province_name)
        if pdef:
            provinces.append(copy.deepcopy(pdef))
    elif not all_roman and existing is not None:
        try:
            provinces.remove(existing)
        except ValueError:
            pass



def _legion_base_cost(player: Any, ctx: dict) -> int:
    fn = ctx.get("legion_recruitment_cost")
    if callable(fn):
        try:
            return max(1, _i(fn(player), 80, 1))
        except Exception:
            pass
    settings = ctx.get("SETTINGS")
    if isinstance(settings, dict):
        return max(1, _i(settings.get("legion_recruit_cost", 80), 80, 1))
    return 80


def roman_garrison_cost(player: Any, tier: int, ctx: dict | None = None) -> int:
    tier = _i(tier, 0, 0, 3); row = GARRISON_TIERS[tier]
    return max(0, int(round(_legion_base_cost(player, _ctx(ctx)) * float(row["mult"]))))


def buy_roman_garrison(player: Any, province: str, city: str, tier: int, ctx: dict | None = None) -> dict:
    """Покупает/изменяет постоянный гарнизон без изъятия людей из легионов."""
    ctx = _ctx(ctx); tier = _i(tier, 0, 0, 3); c = city_state(player, province, city, ctx)
    if not c:
        return {"ok": False, "reason": "unknown_city"}
    if str(c.get("owner")) != ROME:
        return {"ok": False, "reason": "not_roman"}
    current = _dict(c.get("garrison")); old_tier = _i(current.get("tier", 0), 0, 0, 3) if current.get("owner") == ROME else 0
    old_cost = roman_garrison_cost(player, old_tier, ctx); new_cost = roman_garrison_cost(player, tier, ctx)
    gold = _i(getattr(player, "gold", 0), 0, 0)
    delta = new_cost - old_cost
    refund = 0
    if delta > 0 and gold < delta:
        return {"ok": False, "reason": "gold", "need": delta, "gold": gold, "old_tier": old_tier, "new_tier": tier}
    if delta > 0:
        player.gold = gold - delta
    elif delta < 0:
        # Сокращение возвращает только часть затрат: демобилизация и перевозка стоят денег.
        refund = int(round(abs(delta) * 0.35)); player.gold = gold + refund
    row = GARRISON_TIERS[tier]
    old_strength = _i(current.get("strength", 0), 0, 0)
    new_max = _i(row["strength"], 0, 0)
    if tier > old_tier:
        strength = max(old_strength, new_max)
    else:
        strength = min(old_strength, new_max)
    c["garrison"] = {
        "owner": ROME, "tier": tier, "strength": strength, "max_strength": new_max,
        "morale": _i(row["morale"], 70, 0, 100), "paid": tier > 0,
        "purchase_value": new_cost, "purchased_turn": _i(getattr(player, "turn", 1), 1),
    }
    return {"ok": True, "old_tier": old_tier, "new_tier": tier, "paid": max(0, delta), "refund": refund, "cost": new_cost, "garrison": c["garrison"]}


def reinforce_ai_garrison(player: Any, province: str, city: str, owner: str, ctx: dict | None = None, amount: int = 12) -> bool:
    c = city_state(player, province, city, ctx)
    if not c or str(c.get("owner")) != str(owner) or str(owner) == ROME:
        return False
    g = _dict(c.get("garrison")); fort = _i(c.get("fortification", 30), 30, 0, 100)
    cap = max(_i(g.get("max_strength", 0), 0), 30 + fort // 3)
    g["owner"] = str(owner); g["tier"] = max(1, _i(g.get("tier", 1), 1)); g["max_strength"] = cap
    g["strength"] = min(cap, _i(g.get("strength", 0), 0) + max(1, _i(amount, 12, 1)))
    g["morale"] = min(92, _i(g.get("morale", 72), 72) + 2); g["paid"] = False
    c["garrison"] = g; return True

def sync_legacy_roman_control(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); state = ensure_state(player, ctx)
    for pname, region in state.get("regions", {}).items():
        if isinstance(region, dict):
            _sync_legacy_region(player, str(pname), region, ctx)
    return state


def controlled_cities(player: Any, owner: str, ctx: dict | None = None) -> list[tuple[str, str]]:
    owner = str(owner); result: list[tuple[str, str]] = []
    for pname, region in ensure_state(player, ctx).get("regions", {}).items():
        for cname, city in _dict(region.get("cities")).items():
            if _dict(city).get("owner") == owner:
                result.append((str(pname), str(cname)))
    return result


def controlled_regions(player: Any, owner: str, ctx: dict | None = None, *, require_all_cities: bool = False) -> list[str]:
    owner = str(owner); result = []
    for pname, region in ensure_state(player, ctx).get("regions", {}).items():
        cities = list(_dict(region.get("cities")).values())
        if require_all_cities:
            match = bool(cities) and all(_dict(c).get("owner") == owner for c in cities)
        else:
            match = region.get("owner") == owner or any(_dict(c).get("owner") == owner for c in cities)
        if match:
            result.append(str(pname))
    return result


def adjacent_regions(player: Any, province: str, ctx: dict | None = None) -> list[str]:
    return [str(x) for x in _list(province_state(player, province, ctx).get("neighbors"))]


def frontline_cities(player: Any, attacker: str, defender: str, ctx: dict | None = None) -> list[tuple[str, str]]:
    """Города defender в регионах, соседних контролю attacker, плюс оккупированные города defender."""
    state = ensure_state(player, ctx); attacker_regions = set(controlled_regions(player, attacker, ctx))
    result: list[tuple[str, str]] = []
    for pname, region in state.get("regions", {}).items():
        neighbors = set(_list(region.get("neighbors")))
        touches = pname in attacker_regions or bool(neighbors & attacker_regions)
        if not touches:
            continue
        for cname, city in _dict(region.get("cities")).items():
            if _dict(city).get("owner") == defender:
                result.append((str(pname), str(cname)))
    return result


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); state = ensure_state(player, ctx); turn = _i(getattr(player, "turn", 1), 1)
    if _i(state.get("last_tick_turn", 0), 0) >= turn:
        return state
    state["last_tick_turn"] = turn
    for region in state.get("regions", {}).values():
        if not isinstance(region, dict):
            continue
        for city in _dict(region.get("cities")).values():
            if not isinstance(city, dict):
                continue
            g = _dict(city.get("garrison")); owner = str(city.get("owner", ""))
            # Постоянный римский гарнизон восстанавливается медленно и бесплатно:
            # его покупка уже представляет постоянный оккупационный контингент.
            if owner == ROME and g.get("paid") and _i(g.get("tier", 0), 0) > 0:
                cap = _i(g.get("max_strength", GARRISON_TIERS[_i(g.get("tier",1),1,1,3)]["strength"]), 0, 0)
                g["max_strength"] = cap
                if _i(g.get("strength",0),0) < cap:
                    g["strength"] = min(cap, _i(g.get("strength",0),0) + max(2, cap // 12))
                g["morale"] = min(_i(GARRISON_TIERS[_i(g.get("tier",1),1,1,3)]["morale"],80), _i(g.get("morale",70),70)+2)
                city["garrison"] = g
        _recompute_region_owner(region)
    sync_legacy_roman_control(player, ctx)
    return state
