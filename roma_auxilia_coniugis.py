#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — AUXILIA CONIUGIS.

Уникальные династические корпуса супруг. Корпус является обычным римским
Legion в player.legions, поэтому участвует во всех существующих операциях
Exercitus. Особое происхождение, лояльность и бонусы хранятся отдельно в
player.dynasty_system['military'], что сохраняет совместимость save/load и
не требует расширять сериализацию Legion.

Публичный контракт:
    ensure_state(player, ctx=None)
    process_turn(player, ctx=None)
    corps_offer(player, ctx=None)
    recruit_corps(player, ctx=None)
    corps_for_legion(player, legion_name, ctx=None)
    group_effects(player, group, ctx=None)
    notify_battle(player, group, won, margin, ctx=None)
    reinforce_corps(player, corps_id=None, ctx=None)
    open_menu(player, ctx=None)
"""
from __future__ import annotations

import math
import random
import re
import textwrap
import uuid
from typing import Any

MODULE_VERSION = "1.0.0-auxilia-coniugis"
SCHEMA_VERSION = 1
MAX_HISTORY = 180


def _i(value: Any, default: int = 0, low: int | None = None, high: int | None = None) -> int:
    try: value = int(round(float(value)))
    except (TypeError, ValueError, OverflowError): value = default
    if low is not None: value = max(low, value)
    if high is not None: value = min(high, value)
    return value


def _f(value: Any, default: float = 0.0) -> float:
    try: return float(value)
    except (TypeError, ValueError, OverflowError): return default


def _clamp(value: Any, low: int = 0, high: int = 100, default: int = 0) -> int:
    return _i(value, default, low, high)


def _dict(value: Any) -> dict: return value if isinstance(value, dict) else {}
def _list(value: Any) -> list: return value if isinstance(value, list) else []
def _ctx(ctx: dict | None) -> dict: return ctx if isinstance(ctx, dict) else {}


def _plain(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    text = re.sub(r"\[[^\]]+\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


class UI:
    def __init__(self, ctx: dict | None = None):
        self.ctx = _ctx(ctx); self.C = self.ctx.get("C")
    def color(self, text: Any, color: str = "WHITE", bold: bool = False) -> str:
        fn = self.ctx.get("clr")
        if callable(fn) and self.C is not None:
            try:
                code = getattr(self.C, color, "")
                if bold: code = getattr(self.C, "BOLD", "") + code
                return fn(str(text), code)
            except Exception: pass
        return str(text)
    def screen(self) -> None:
        fn = self.ctx.get("rui_screen_start") or self.ctx.get("clear")
        if callable(fn):
            try: fn(); return
            except Exception: pass
    def header(self, title: str, icon: str = "⚜", subtitle: str = "") -> None:
        fn = self.ctx.get("rui_header")
        if callable(fn) and self.C is not None:
            try: fn(title, icon, getattr(self.C, "PURPLE", ""), subtitle); return
            except TypeError:
                try: fn(title, icon, getattr(self.C, "PURPLE", "")); return
                except Exception: pass
            except Exception: pass
        print(self.color(f"\n{'═' * 76}\n  {icon} {title}\n{'═' * 76}", "PURPLE", True))
        if subtitle: self.wrap(subtitle, "GRAY")
    def section(self, title: str, color: str = "GOLD") -> None:
        print(self.color(f"\n  ── {title} ──", color, True))
    def info(self, text: Any, color: str = "WHITE") -> None: print(self.color("  " + str(text), color))
    def wrap(self, text: Any, color: str = "WHITE") -> None:
        for line in textwrap.wrap(str(text), width=76, break_long_words=False): print(self.color("  " + line, color))
    def table(self, title: str, headers: list[str], rows: list[tuple], color: str = "CYAN") -> None:
        self.section(title, color)
        widths = [len(_plain(h)) for h in headers]; clean = []
        for row in rows:
            vals = [_plain(v) for v in row]; clean.append(vals)
            for i, val in enumerate(vals[:len(widths)]): widths[i] = min(34, max(widths[i], len(val)))
        print("  " + " | ".join(str(h).ljust(widths[i]) for i, h in enumerate(headers)))
        print("  " + "-+-".join("-" * w for w in widths))
        for row in clean: print("  " + " | ".join(row[i][:widths[i]].ljust(widths[i]) for i in range(len(headers))))
    def choice(self, prompt: str, valid: list[str]) -> str:
        values = [str(v).upper() for v in valid]
        fn = self.ctx.get("read_choice")
        if callable(fn):
            try: return str(fn(self.color(prompt, "CYAN"), values)).upper()
            except Exception: pass
        while True:
            ans = input(prompt).strip().upper()
            if ans in values: return ans
            print("  Допустимо: " + ", ".join(values))
    def pause(self) -> None:
        fn = self.ctx.get("rui_pause") or self.ctx.get("pause")
        if callable(fn):
            try: fn(); return
            except Exception: pass
        input("\n  Нажмите Enter...")


# Профили определяют специализацию, но имя каждого корпуса формируется из
# конкретной супруги и её родины, поэтому даже процедурные династии получают
# постоянный, персональный корпус.
ARCHETYPE_PROFILES: dict[str, dict[str, Any]] = {
    "italic":      {"mult": 6.0, "quality": 9,  "strength": 95, "morale": 98, "effects": {"defense_pct": .10, "readiness_flat": 5, "land_pct": .04}, "reform": {"defense_pct": .05, "readiness_flat": 2}},
    "gallic":      {"mult": 5.0, "quality": 8,  "strength": 95, "morale": 98, "effects": {"attack_pct": .14, "mobility_flat": 11, "land_pct": .03}, "reform": {"attack_pct": .06, "mobility_flat": 4}},
    "british":     {"mult": 5.0, "quality": 8,  "strength": 92, "morale": 99, "effects": {"attack_pct": .12, "mobility_flat": 14}, "reform": {"attack_pct": .05, "readiness_flat": 3}},
    "germanic":    {"mult": 5.5, "quality": 8,  "strength": 98, "morale":100, "effects": {"attack_pct": .16, "defense_pct": .04, "mobility_flat": 7}, "reform": {"attack_pct": .06, "land_pct": .04}},
    "iberian":     {"mult": 5.2, "quality": 9,  "strength": 92, "morale": 95, "effects": {"attack_pct": .10, "defense_pct": .05, "mobility_flat": 9}, "reform": {"mobility_flat": 5, "readiness_flat": 2}},
    "hellenistic": {"mult": 6.0, "quality": 9,  "strength": 95, "morale": 95, "effects": {"defense_pct": .10, "siege_pct": .15, "readiness_flat": 4}, "reform": {"siege_pct": .08, "defense_pct": .04}},
    "punic":       {"mult": 6.5, "quality": 9,  "strength": 95, "morale": 94, "effects": {"attack_pct": .10, "mobility_flat": 10, "naval_pct": .08}, "reform": {"attack_pct": .05, "naval_pct": .05}},
    "numidian":    {"mult": 5.5, "quality": 9,  "strength": 90, "morale": 95, "effects": {"attack_pct": .08, "mobility_flat": 19, "land_pct": .04}, "reform": {"mobility_flat": 6, "attack_pct": .04}},
    "egyptian":    {"mult": 8.0, "quality":10,  "strength": 95, "morale": 97, "effects": {"attack_pct": .08, "defense_pct": .08, "siege_pct": .20, "readiness_flat": 5}, "reform": {"siege_pct": .08, "readiness_flat": 3}},
    "parthian":    {"mult": 8.0, "quality":10,  "strength":100, "morale": 97, "effects": {"attack_pct": .20, "defense_pct": .05, "mobility_flat": 18, "siege_pct": -.08}, "reform": {"attack_pct": .07, "mobility_flat": 5}},
    "armenian":    {"mult": 7.0, "quality":10,  "strength": 98, "morale": 97, "effects": {"attack_pct": .16, "defense_pct": .10, "mobility_flat": 11}, "reform": {"defense_pct": .05, "land_pct": .04}},
    "judaean":     {"mult": 5.5, "quality": 9,  "strength": 92, "morale":100, "effects": {"defense_pct": .18, "readiness_flat": 7, "siege_pct": .05}, "reform": {"defense_pct": .06, "readiness_flat": 3}},
    "anatolian":   {"mult": 5.8, "quality": 9,  "strength": 94, "morale": 95, "effects": {"defense_pct": .10, "mobility_flat": 10, "siege_pct": .06}, "reform": {"attack_pct": .05, "mobility_flat": 4}},
    "thracian":    {"mult": 5.4, "quality": 9,  "strength": 92, "morale": 96, "effects": {"attack_pct": .14, "mobility_flat": 13, "defense_pct": .04}, "reform": {"attack_pct": .05, "mobility_flat": 4}},
    "dacian":      {"mult": 5.5, "quality": 9,  "strength": 98, "morale": 98, "effects": {"attack_pct": .18, "defense_pct": .05, "land_pct": .04}, "reform": {"attack_pct": .06, "defense_pct": .04}},
    "illyrian":    {"mult": 5.2, "quality": 9,  "strength": 90, "morale": 95, "effects": {"attack_pct": .10, "mobility_flat": 13, "naval_pct": .08}, "reform": {"mobility_flat": 4, "naval_pct": .05}},
}

SPECIAL_NAMES = {
    "софонис": ("Cohors Africana Sophonibae", "массильская конница и пуническая дисциплина"),
    "клеопатра vii": ("Legio Alexandrina", "александрийские инженеры и царская агема"),
    "береника iv": ("Cohors Regia Aegypti", "царская гвардия Птолемеев"),
    "арсино": ("Exercitus Arsinoes", "александрийская царская дружина"),
    "родогун": ("Ala Cataphractaria Arsacidarum", "аршакидские катафракты"),
    "муса": ("Custodes Musae", "личная династическая гвардия"),
    "пифодор": ("Legio Pontica Regia", "понтийская царская конница и горная пехота"),
    "картиманд": ("Cohors Brigantum Reginae", "бригантская дружина и разведчики"),
    "боудик": ("Exercitus Icenorum", "икенская ударная дружина"),
    "эппонин": ("Equites Lingonum", "галльская конница и разведка"),
    "ливия": ("Legio Claudia", "италийская династическая гвардия"),
    "октавия": ("Legio Concordiae", "гвардия согласия римских домов"),
    "фульвия": ("Legio Fulviana", "личная политическая армия дома"),
    "корнелия": ("Legio Optimatium", "аристократическая гвардия"),
    "юлия": ("Legio Iulia Augusta", "династическая гвардия Юлиев"),
}

ARCHETYPE_LABELS = {
    "italic": "Cohors Italica", "gallic": "Cohors Gallica", "british": "Cohors Britannica",
    "germanic": "Cohors Germanica", "iberian": "Cohors Hispana", "hellenistic": "Legio Hellenica",
    "punic": "Cohors Punica", "numidian": "Ala Numidica", "egyptian": "Legio Alexandrina",
    "parthian": "Ala Cataphractaria", "armenian": "Ala Armeniaca", "judaean": "Cohors Iudaica",
    "anatolian": "Legio Anatolica", "thracian": "Cohors Thracica", "dacian": "Cohors Dacica",
    "illyrian": "Cohors Illyrica",
}


def _dynasty_state(player: Any) -> dict:
    state = getattr(player, "dynasty_system", None)
    if not isinstance(state, dict):
        state = {}; setattr(player, "dynasty_system", state)
    return state


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    root = _dynasty_state(player)
    military = root.setdefault("military", {})
    military.setdefault("schema", SCHEMA_VERSION)
    military.setdefault("version", MODULE_VERSION)
    military.setdefault("corps", {})
    military.setdefault("history", [])
    military.setdefault("last_tick_turn", 0)
    military.setdefault("senate_suspicion", 0)
    fixed: dict[str, dict] = {}
    for cid, row in _dict(military.get("corps")).items():
        if not isinstance(row, dict): continue
        row.setdefault("id", str(cid)); row.setdefault("status", "active")
        row["dynastic_loyalty"] = _clamp(row.get("dynastic_loyalty", 65), 0, 100, 65)
        row.setdefault("battles", 0); row.setdefault("victories", 0); row.setdefault("last_loyalty_turn", 0)
        row.setdefault("stage3_reform", False); row.setdefault("stage4_guard", False)
        fixed[str(row.get("id", cid))] = row
    military["corps"] = fixed
    military["history"] = [x for x in _list(military.get("history")) if isinstance(x, dict)][-MAX_HISTORY:]
    military["schema"] = SCHEMA_VERSION; military["version"] = MODULE_VERSION
    return military


def _spouse(player: Any) -> dict:
    return _dict(_dynasty_state(player).get("spouse"))


def _nation(ctx: dict, power: str) -> dict:
    module = ctx.get("NATIONS")
    if module is None:
        try: import roma_nations as module  # type: ignore
        except Exception: module = None
    if module is not None and hasattr(module, "get_nation"):
        try: return _dict(module.get_nation(power))
        except Exception: pass
    return {"key": power, "name": power, "region": power, "military_archetype": "hellenistic"}


def _profile(spouse: dict, ctx: dict) -> tuple[dict, dict]:
    nation = _nation(ctx, str(spouse.get("power", "")))
    archetype = str(nation.get("military_archetype") or "hellenistic")
    profile = dict(ARCHETYPE_PROFILES.get(archetype, ARCHETYPE_PROFILES["hellenistic"]))
    profile["effects"] = dict(profile.get("effects", {})); profile["reform"] = dict(profile.get("reform", {}))
    profile["archetype"] = archetype
    return nation, profile


def _special_name(spouse: dict, nation: dict, archetype: str) -> tuple[str, str]:
    low = str(spouse.get("name", "")).lower()
    for token, pair in SPECIAL_NAMES.items():
        if token in low: return pair
    base = ARCHETYPE_LABELS.get(archetype, "Cohors Dynastica")
    first = re.sub(r"[^A-Za-zА-Яа-яЁё]+", "", str(spouse.get("name", "Domus")).split()[0]) or "Domus"
    house = str(spouse.get("house") or "царского дома")
    return f"{base} {first}", f"отборные войска дома {house} из {nation.get('region', spouse.get('power'))}"


def _relationship_stage(spouse: dict) -> int:
    # Стадия уже рассчитывается roma_dynasties; fallback нужен для старых сейвов.
    stored = _i(spouse.get("relationship_stage", -1), -1)
    if stored >= 0: return _clamp(stored, 0, 4, 0)
    trust = _clamp(spouse.get("trust", 60), 0, 100, 60); opinion = _clamp(spouse.get("opinion", 65), 0, 100, 65)
    if trust >= 92 and opinion >= 88: return 4
    if trust >= 82 and opinion >= 78: return 3
    if trust >= 72 and opinion >= 68: return 2
    if trust >= 60 and opinion >= 58: return 1
    return 0


def _base_legion_cost(player: Any, ctx: dict) -> int:
    fn = ctx.get("legion_recruitment_cost")
    if callable(fn):
        try: return max(1, _i(fn(player), 80))
        except Exception: pass
    return max(1, 80 + len(_list(getattr(player, "legions", []))) * 25)


def corps_offer(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); state = ensure_state(player, ctx); spouse = _spouse(player)
    if not spouse: return {"available": False, "reason": "нет супруги"}
    stage = _relationship_stage(spouse)
    nation, profile = _profile(spouse, ctx)
    name, description = _special_name(spouse, nation, profile["archetype"])
    existing = next((x for x in state["corps"].values() if str(x.get("spouse_id")) == str(spouse.get("source_person_id") or spouse.get("id")) and x.get("status") not in {"disbanded", "defected"}), None)
    mult = _f(profile.get("mult", 6.0), 6.0)
    if stage >= 2: mult *= .90
    cost = max(1, int(round(_base_legion_cost(player, ctx) * mult)))
    return {
        "available": stage >= 1 and existing is None,
        "reason": "доступен" if stage >= 1 and existing is None else "уже сформирован" if existing else "требуется стадия отношений I",
        "stage": stage, "cost": cost, "name": name, "description": description,
        "nation": nation, "profile": profile, "spouse": spouse, "existing": existing,
    }


def _record(player: Any, title: str, text: str, ctx: dict) -> None:
    state = ensure_state(player, ctx); turn = _i(getattr(player, "turn", 1), 1)
    state["history"].append({"turn": turn, "title": title, "text": text}); state["history"] = state["history"][-MAX_HISTORY:]
    annals = ctx.get("ANNALES") or ctx.get("ANNALS")
    if annals is not None:
        fn = getattr(annals, "record_event", None)
        if callable(fn):
            try: fn(player, title, category="military", severity=3, source="auxilia_coniugis", details=text)
            except Exception: pass
    log = getattr(player, "event_log", None)
    if isinstance(log, list): log.append(f"⚜ {title}: {text}"); del log[:-30]


def recruit_corps(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); offer = corps_offer(player, ctx)
    if not offer.get("available"): return {"ok": False, "reason": offer.get("reason", "недоступно"), "offer": offer}
    cost = _i(offer.get("cost", 0), 0, 1)
    if _i(getattr(player, "gold", 0), 0) < cost: return {"ok": False, "reason": f"нужно {cost} золота", "offer": offer}
    cls = ctx.get("Legion")
    if cls is None: return {"ok": False, "reason": "класс Legion недоступен", "offer": offer}
    profile = _dict(offer.get("profile")); spouse = _dict(offer.get("spouse")); name = str(offer.get("name"))
    existing_names = {str(getattr(l, "name", "")) for l in _list(getattr(player, "legions", []))}
    if name in existing_names:
        suffix = 2
        while f"{name} II" in existing_names: suffix += 1
        name = f"{name} II" if suffix == 2 else f"{name} {suffix}"
    try: legion = cls(name, quality=_i(profile.get("quality", 9), 9), elite=_i(profile.get("quality", 9), 9) >= 10)
    except TypeError: legion = cls(name)
    except Exception as exc: return {"ok": False, "reason": f"не удалось создать корпус: {exc}", "offer": offer}
    legion.quality = _i(profile.get("quality", 9), 9, 1, 10)
    legion.strength = _i(profile.get("strength", 95), 95, 1, 100)
    legion.morale = _i(profile.get("morale", 95), 95, 1, 100)
    legion.battles = max(_i(getattr(legion, "battles", 0), 0), 4)
    legion.veterans = True; legion.elite = legion.quality >= 10; legion.fatigue = 0
    if not isinstance(getattr(player, "legions", None), list): player.legions = []
    player.legions.append(legion); player.gold -= cost
    stage = _i(offer.get("stage", 1), 1)
    initial_loyalty = _clamp(50 + _clamp(spouse.get("trust", 60), 0, 100, 60) // 4 + stage * 5, 0, 100, 72)
    cid = "CONIUGIS-" + uuid.uuid4().hex[:10]
    row = {
        "id": cid, "legion_name": name, "display_name": name, "spouse_id": spouse.get("source_person_id") or spouse.get("id"),
        "spouse_name": spouse.get("name"), "house": spouse.get("house"), "power": spouse.get("power"),
        "archetype": profile.get("archetype"), "description": offer.get("description"), "recruited_turn": _i(getattr(player, "turn", 1), 1),
        "recruit_cost": cost, "cost_multiplier": profile.get("mult"), "dynastic_loyalty": initial_loyalty,
        "base_effects": dict(profile.get("effects", {})), "reform_effects": dict(profile.get("reform", {})),
        "stage3_reform": stage >= 3, "stage4_guard": stage >= 4, "status": "active", "battles": 0, "victories": 0,
        "last_loyalty_turn": _i(getattr(player, "turn", 1), 1), "loyalty_history": [], "replacement_spending": 0,
    }
    military = ensure_state(player, ctx)
    military["corps"][cid] = row
    if row.get("stage4_guard"):
        military["senate_suspicion"] = _clamp(military.get("senate_suspicion", 0) + 8, 0, 100, 0)
    army = ctx.get("ARMY_GROUPS")
    if army is not None and hasattr(army, "auto_organize"):
        try:
            if hasattr(army, "ensure_state"): army.ensure_state(player, ctx)
            army.auto_organize(player, ctx, force=False)
        except Exception:
            pass
    _record(player, "Auxilia Coniugis сформированы", f"{name} вступает на службу Риму. Покровительница: {spouse.get('name')}; стоимость {cost}; династическая лояльность {initial_loyalty}/100.", ctx)
    return {"ok": True, "corps": row, "cost": cost}


def corps_for_legion(player: Any, legion_name: str, ctx: dict | None = None) -> dict:
    state = ensure_state(player, ctx)
    return next((row for row in state["corps"].values() if str(row.get("legion_name")) == str(legion_name) and row.get("status") == "active"), {})


def _corps_in_group(player: Any, group: dict, ctx: dict) -> list[dict]:
    names = {str(x) for x in _list(group.get("legions"))}
    return [row for row in ensure_state(player, ctx)["corps"].values() if row.get("status") == "active" and str(row.get("legion_name")) in names]


def _loyalty_factor(loyalty: int) -> float:
    if loyalty >= 85: return 1.08
    if loyalty >= 65: return 1.00
    if loyalty >= 50: return .88
    if loyalty >= 30: return .60
    return 0.0


def group_effects(player: Any, group: dict, ctx: dict | None = None) -> dict[str, float]:
    ctx = _ctx(ctx); corps_rows = _corps_in_group(player, group, ctx)
    out: dict[str, float] = {"corps_count": float(len(corps_rows)), "loyalty_min": 100.0}
    for row in corps_rows:
        loyalty = _clamp(row.get("dynastic_loyalty", 65), 0, 100, 65); out["loyalty_min"] = min(out["loyalty_min"], float(loyalty))
        factor = _loyalty_factor(loyalty)
        effects = dict(_dict(row.get("base_effects")))
        if row.get("stage3_reform"): 
            for key, val in _dict(row.get("reform_effects")).items(): effects[key] = _f(effects.get(key, 0), 0) + _f(val, 0)
        if row.get("stage4_guard"):
            effects["defense_pct"] = _f(effects.get("defense_pct", 0), 0) + .05
            effects["readiness_flat"] = _f(effects.get("readiness_flat", 0), 0) + 3
            effects["land_pct"] = _f(effects.get("land_pct", 0), 0) + .03
        for key, val in effects.items(): out[key] = _f(out.get(key, 0), 0) + _f(val, 0) * factor
    if not corps_rows: out["loyalty_min"] = 100.0
    return out


def _at_war_with_homeland(player: Any, power: str, ctx: dict) -> bool:
    row = _dict(_dict(getattr(player, "diplomacy", {})).get(power))
    if row.get("at_war"): return True
    warfare = ctx.get("WARFARE_AI")
    if warfare is not None and hasattr(warfare, "ensure_state"):
        try: return str(power) in _dict(warfare.ensure_state(player, ctx).get("wars"))
        except Exception: pass
    return False


def _legion_obj(player: Any, name: str) -> Any | None:
    for legion in _list(getattr(player, "legions", [])):
        if str(getattr(legion, "name", "")) == str(name): return legion
    return None


def _remove_from_groups(player: Any, legion_name: str) -> None:
    state = _dict(getattr(player, "army_group_system", {}))
    for group in _list(state.get("groups")):
        if not isinstance(group, dict): continue
        group["legions"] = [x for x in _list(group.get("legions")) if str(x) != str(legion_name)]


def _defect(player: Any, row: dict, ctx: dict) -> None:
    legion_name = str(row.get("legion_name", "")); _remove_from_groups(player, legion_name)
    if isinstance(getattr(player, "legions", None), list): player.legions[:] = [l for l in player.legions if str(getattr(l, "name", "")) != legion_name]
    row["status"] = "defected"; row["defected_turn"] = _i(getattr(player, "turn", 1), 1)
    _record(player, "Династический корпус покинул Рим", f"{legion_name} отказался сражаться против родины {row.get('spouse_name')} и покинул римскую службу.", ctx)


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); state = ensure_state(player, ctx); turn = _i(getattr(player, "turn", 1), 1)
    if _i(state.get("last_tick_turn", 0), 0) >= turn: return state
    state["last_tick_turn"] = turn; spouse = _spouse(player); stage = _relationship_stage(spouse) if spouse else 0
    for row in list(state["corps"].values()):
        if row.get("status") != "active": continue
        loyalty = _clamp(row.get("dynastic_loyalty", 65), 0, 100, 65); delta = 0; reasons = []
        if spouse and str(row.get("spouse_id")) == str(spouse.get("source_person_id") or spouse.get("id")):
            trust = _clamp(spouse.get("trust", 60), 0, 100, 60)
            if trust >= 80: delta += 1; reasons.append("доверие супруги")
            elif trust < 45: delta -= 2; reasons.append("разлад при дворе")
            if stage >= 3: delta += 1; reasons.append("прочное династическое соглашение")
            if _i(spouse.get("obedience_streak", 0), 0) >= 5: delta += 1
            if stage >= 3 and not row.get("stage3_reform"):
                row["stage3_reform"] = True; _record(player, "Реформа династического корпуса", f"{row.get('legion_name')} получает особую реформу дома {row.get('house')}.", ctx)
            if stage >= 4 and not row.get("stage4_guard"):
                row["stage4_guard"] = True; state["senate_suspicion"] = _clamp(state.get("senate_suspicion", 0) + 8, 0, 100, 0)
                _record(player, "Dynastica Custodia", f"{row.get('legion_name')} становится династической гвардией. Сенаторы начинают внимательнее следить за влиянием дома {row.get('house')}.", ctx)
        if _at_war_with_homeland(player, str(row.get("power", "")), ctx):
            delta -= 10; reasons.append("война с родиной супруги")
        if _legion_obj(player, str(row.get("legion_name", ""))) is None:
            row["status"] = "destroyed"; row["destroyed_turn"] = turn; continue
        new = _clamp(loyalty + delta, 0, 100, loyalty); row["dynastic_loyalty"] = new; row["last_loyalty_turn"] = turn
        if delta:
            row.setdefault("loyalty_history", []).append({"turn": turn, "from": loyalty, "to": new, "delta": delta, "reasons": reasons}); row["loyalty_history"] = row["loyalty_history"][-40:]
        # Дезертирство возможно только в крайнем случае и только при войне с родиной.
        if new <= 10 and _at_war_with_homeland(player, str(row.get("power", "")), ctx) and random.random() < .25:
            _defect(player, row, ctx)
    # Политическая цена личной гвардии не бьёт каждый ход; подозрение медленно ослабевает.
    state["senate_suspicion"] = max(0, _i(state.get("senate_suspicion", 0), 0) - (1 if turn % 8 == 0 else 0))
    return state


def notify_battle(player: Any, group: dict, won: bool, margin: int, ctx: dict | None = None) -> None:
    ctx = _ctx(ctx)
    for row in _corps_in_group(player, group, ctx):
        row["battles"] = _i(row.get("battles", 0), 0) + 1
        old = _clamp(row.get("dynastic_loyalty", 65), 0, 100, 65)
        delta = 2 if won else -1
        if won and _i(margin, 0) >= 20: delta += 1
        if not won and _i(margin, 0) <= -20: delta -= 1
        row["dynastic_loyalty"] = _clamp(old + delta, 0, 100, old)
        if won: row["victories"] = _i(row.get("victories", 0), 0) + 1


def reinforce_corps(player: Any, corps_id: str | None = None, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); state = ensure_state(player, ctx)
    rows = [r for r in state["corps"].values() if r.get("status") == "active"]
    row = state["corps"].get(str(corps_id)) if corps_id else (rows[0] if len(rows) == 1 else None)
    if not isinstance(row, dict): return {"ok": False, "reason": "корпус не выбран"}
    legion = _legion_obj(player, str(row.get("legion_name", "")))
    if legion is None: return {"ok": False, "reason": "формирование уничтожено"}
    strength = _clamp(getattr(legion, "strength", 0), 0, 100, 0); missing = 100 - strength
    if missing <= 0: return {"ok": False, "reason": "корпус уже укомплектован"}
    base = _base_legion_cost(player, ctx); cost = max(1, int(math.ceil(base * 0.035 * missing)))
    if _i(getattr(player, "gold", 0), 0) < cost: return {"ok": False, "reason": f"нужно {cost} золота"}
    player.gold -= cost; legion.strength = 100; legion.morale = min(100, _i(getattr(legion, "morale", 80), 80) + 8)
    row["replacement_spending"] = _i(row.get("replacement_spending", 0), 0) + cost
    row["dynastic_loyalty"] = _clamp(row.get("dynastic_loyalty", 65) + 2, 0, 100, 65)
    _record(player, "Пополнение Auxilia Coniugis", f"{row.get('legion_name')} восстановлен до полной численности за {cost} золота.", ctx)
    return {"ok": True, "cost": cost, "corps": row}


def open_menu(player: Any, ctx: dict | None = None) -> None:
    ctx = _ctx(ctx); ui = UI(ctx)
    while True:
        state = ensure_state(player, ctx); offer = corps_offer(player, ctx); active = [x for x in state["corps"].values() if x.get("status") == "active"]
        ui.screen(); ui.header("AUXILIA CONIUGIS", "⚜", "Династические корпуса супруги")
        spouse = _spouse(player)
        if not spouse:
            ui.info("Сначала требуется династический брак.", "GRAY"); ui.pause(); return
        ui.info(f"Покровительница: {spouse.get('name')} — дом {spouse.get('house')}", "PURPLE")
        ui.info(f"Стадия отношений: {_relationship_stage(spouse)}/4   Казна: {getattr(player, 'gold', 0)}", "GOLD")
        if active:
            ui.table("Действующие корпуса", ["Корпус", "Лояльность", "Бои/победы", "Реформа", "Гвардия"], [
                (r.get("legion_name"), f"{r.get('dynastic_loyalty')}/100", f"{r.get('battles',0)}/{r.get('victories',0)}", "да" if r.get("stage3_reform") else "нет", "да" if r.get("stage4_guard") else "нет") for r in active
            ], "CYAN")
        else:
            ui.wrap(f"Предлагаемый корпус: {offer.get('name')} — {offer.get('description')}. Цена: {offer.get('cost')} золота. {offer.get('reason')}.", "WHITE")
        print("\n  1. Сформировать корпус" if offer.get("available") else "\n  1. Сформировать корпус (недоступно)")
        print("  2. Пополнить действующий корпус")
        print("  3. Хроника корпуса")
        print("  Q. Назад")
        ch = ui.choice("\n  Выбор: ", ["1", "2", "3", "Q"])
        if ch == "Q": return
        if ch == "1":
            result = recruit_corps(player, ctx)
            ui.info((f"Сформирован {result['corps']['legion_name']} за {result['cost']} золота." if result.get("ok") else str(result.get("reason"))), "GREEN" if result.get("ok") else "RED"); ui.pause()
        elif ch == "2":
            rows = [x for x in state["corps"].values() if x.get("status") == "active"]
            if not rows: ui.info("Нет действующих корпусов.", "GRAY"); ui.pause(); continue
            for i, r in enumerate(rows, 1):
                legion = _legion_obj(player, str(r.get("legion_name", ""))); print(f"  {i}. {r.get('legion_name')} — сила {getattr(legion,'strength','—')}, лояльность {r.get('dynastic_loyalty')}")
            pick = ui.choice("  Корпус (Q — назад): ", [str(i) for i in range(1, len(rows)+1)] + ["Q"])
            if pick != "Q":
                result = reinforce_corps(player, rows[int(pick)-1].get("id"), ctx)
                ui.info((f"Пополнение оплачено: {result.get('cost')} золота." if result.get("ok") else str(result.get("reason"))), "GREEN" if result.get("ok") else "RED"); ui.pause()
        elif ch == "3":
            hist = state.get("history", [])[-40:]
            if hist: ui.table("Хроника", ["Ход", "Событие", "Содержание"], [(h.get("turn"), h.get("title"), h.get("text")) for h in reversed(hist)], "CYAN")
            else: ui.info("Хроника пуста.", "GRAY")
            ui.pause()
