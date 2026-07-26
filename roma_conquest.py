#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — DEDITIO ET IMPERIUM.

Капитуляция иностранных держав и послевоенное урегулирование.
Модуль не считает сражения: он читает Regiones Orbis, Bella Regnorum,
Civitates Artificiales и Principes et Domus, после чего применяет политический
результат войны и судьбу правителя.

Публичный контракт:
    ensure_state(player, ctx=None)
    capitulation_report(player, power_key, ctx=None)
    should_offer_capitulation(player, power_key, war=None, ctx=None)
    apply_settlement(player, power_key, settlement, ruler_fate=None, ctx=None)
    handle_council_event(player, event, ctx=None, ui=None)
"""
from __future__ import annotations

import re
import textwrap
from typing import Any

MODULE_VERSION = "1.0.0-deditio-imperium"
SCHEMA_VERSION = 1
MAX_HISTORY = 240
ROME = "rome"


def _i(value: Any, default: int = 0, low: int | None = None, high: int | None = None) -> int:
    try:
        value = int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        value = default
    if low is not None: value = max(low, value)
    if high is not None: value = min(high, value)
    return value


def _list(value: Any) -> list: return value if isinstance(value, list) else []
def _dict(value: Any) -> dict: return value if isinstance(value, dict) else {}
def _ctx(ctx: dict | None) -> dict: return ctx if isinstance(ctx, dict) else {}


def _plain(value: Any) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(value or ""))
    text = re.sub(r"\[[^\]]+\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


class UI:
    def __init__(self, ctx: dict | None = None): self.ctx = _ctx(ctx); self.C = self.ctx.get("C")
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
    def header(self, title: str, icon: str = "🏛", subtitle: str = "") -> None:
        fn = self.ctx.get("rui_header")
        if callable(fn) and self.C is not None:
            try: fn(title, icon, getattr(self.C, "GOLD", ""), subtitle); return
            except TypeError:
                try: fn(title, icon, getattr(self.C, "GOLD", "")); return
                except Exception: pass
            except Exception: pass
        print(self.color(f"\n{'═'*76}\n  {icon} {title}\n{'═'*76}", "GOLD", True))
        if subtitle: self.wrap(subtitle, "GRAY")
    def info(self, text: Any, color: str = "WHITE") -> None: print(self.color("  " + str(text), color))
    def wrap(self, text: Any, color: str = "WHITE") -> None:
        for line in textwrap.wrap(str(text), width=78, break_long_words=False): print(self.color("  " + line, color))
    def choice(self, prompt: str, valid: list[str]) -> str:
        fn = self.ctx.get("ask_choice")
        if callable(fn):
            try: return str(fn(prompt, valid)).upper()
            except TypeError: pass
        valid = [str(x).upper() for x in valid]
        while True:
            try: value = input(prompt).strip().upper()
            except EOFError: return valid[0]
            if value in valid: return value
    def pause(self, text: str = "Нажмите Enter...") -> None:
        fn = self.ctx.get("pause")
        if callable(fn):
            try: fn(text); return
            except TypeError:
                try: fn(); return
                except Exception: pass
        try: input("\n  " + text)
        except EOFError: pass


def _world(ctx: dict) -> Any: return ctx.get("WORLD_REGIONS")
def _rulers(ctx: dict) -> Any: return ctx.get("RULERS")
def _ai(ctx: dict) -> Any: return ctx.get("AI_CIVILIZATION")
def _nations(ctx: dict) -> Any: return ctx.get("NATIONS")


def _nation(ctx: dict, key: str) -> dict:
    module = _nations(ctx)
    if module is not None:
        if hasattr(module, "get_nation"):
            try: return _dict(module.get_nation(key))
            except Exception: pass
        try: return _dict(module.NATIONS.get(key))
        except Exception: pass
    return {"name": key, "region": key, "ruler_title": "правитель"}


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    state = getattr(player, "conquest_system", None)
    if not isinstance(state, dict): state = {}; player.conquest_system = state
    state.setdefault("schema", SCHEMA_VERSION); state.setdefault("version", MODULE_VERSION)
    state.setdefault("settlements", []); state.setdefault("history", []); state.setdefault("clients", {})
    state["settlements"] = [x for x in _list(state.get("settlements")) if isinstance(x, dict)][-MAX_HISTORY:]
    state["history"] = [x for x in _list(state.get("history")) if isinstance(x, dict)][-MAX_HISTORY:]
    state["schema"] = SCHEMA_VERSION; state["version"] = MODULE_VERSION
    player.conquest_system = state
    return state


def _native_cities(player: Any, key: str, ctx: dict) -> list[tuple[str, str, dict]]:
    module = _world(ctx); result: list[tuple[str, str, dict]] = []
    if module is None or not hasattr(module, "ensure_state"): return result
    try: state = module.ensure_state(player, ctx)
    except Exception: return result
    for pname, region in _dict(state.get("regions")).items():
        if str(_dict(region).get("native_power")) != str(key): continue
        for cname, city in _dict(_dict(region).get("cities")).items():
            if isinstance(city, dict): result.append((str(pname), str(cname), city))
    return result


def capitulation_report(player: Any, power_key: str, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); key = str(power_key); native = _native_cities(player, key, ctx)
    total = len(native); roman = sum(1 for _, _, c in native if str(c.get("owner")) == ROME)
    capitals = []
    world = _world(ctx)
    if world is not None and hasattr(world, "ensure_state"):
        try:
            for region in _dict(world.ensure_state(player, ctx).get("regions")).values():
                if str(_dict(region).get("native_power")) != key: continue
                cap = str(_dict(region).get("capital", "")); c = _dict(_dict(region).get("cities")).get(cap)
                if cap: capitals.append(bool(_dict(c).get("owner") == ROME))
        except Exception: pass
    capital_lost = bool(capitals) and any(capitals)
    power = {}
    ai = _ai(ctx)
    if ai is not None and hasattr(ai, "get_power_state"):
        try: power = _dict(ai.get_power_state(player, key, ctx))
        except Exception: pass
    manpower = _i(power.get("manpower", 100), 100, 0); treasury = _i(power.get("treasury", 200), 200, 0)
    war_exhaustion = _i(power.get("war_exhaustion", 0), 0, 0, 100)
    land = 0
    if ai is not None and hasattr(ai, "land_power"):
        try: land = _i(ai.land_power(player, key, ctx), 0, 0)
        except Exception: pass
    occupation_pct = int(round((roman / total) * 100)) if total else 0
    pressure = int(round(occupation_pct * 0.56))
    pressure += 18 if capital_lost else 0
    pressure += min(18, war_exhaustion // 5)
    if manpower < 90: pressure += 8
    if manpower < 40: pressure += 8
    if treasury < 120: pressure += 6
    if treasury < 40: pressure += 6
    if land < 80: pressure += 8
    pressure = _i(pressure, 0, 0, 100)
    return {
        "power": key, "total_cities": total, "roman_cities": roman, "occupation_pct": occupation_pct,
        "capital_lost": capital_lost, "manpower": manpower, "treasury": treasury,
        "war_exhaustion": war_exhaustion, "land_power": land, "pressure": pressure,
    }


def should_offer_capitulation(player: Any, power_key: str, war: dict | None = None, ctx: dict | None = None) -> bool:
    report = capitulation_report(player, power_key, ctx)
    war = _dict(war)
    score = _i(war.get("war_score", 0), 0, -100, 100)
    enemy_weariness = _i(war.get("enemy_weariness", 0), 0, 0, 100)
    if report["total_cities"] <= 0: return False
    if report["occupation_pct"] >= 100: return True
    if report["pressure"] >= 78 and score >= 35: return True
    if report["capital_lost"] and report["occupation_pct"] >= 60 and (score >= 45 or enemy_weariness >= 75): return True
    return False


def _set_diplomacy_end(player: Any, key: str, *, client: bool = False, tribute: int = 0) -> None:
    diplomacy = getattr(player, "diplomacy", None)
    if not isinstance(diplomacy, dict): diplomacy = {}; player.diplomacy = diplomacy
    row = diplomacy.get(key) if isinstance(diplomacy.get(key), dict) else {"name": key}
    diplomacy[key] = row
    row["at_war"] = False; row["non_aggression"] = True; row["war_ended_turn"] = _i(getattr(player, "turn", 1), 1)
    row["tension"] = 35 if client else 52
    if tribute > 0: row["tribute"] = tribute
    if client:
        row["client"] = True; row["alliance"] = True; row["disposition"] = max(_i(row.get("disposition", 30), 30), 42); row["trust"] = max(_i(row.get("trust", 20),20), 30)


def _ruler_fate(player: Any, key: str, fate: str, ctx: dict) -> str:
    module = _rulers(ctx); fate = str(fate or "captive")
    status = {
        "client": "client", "captive": "captive", "depose": "deposed", "exile": "exiled",
        "execute": "executed", "triumph": "triumph_captive",
    }.get(fate, "captive")
    if module is not None and hasattr(module, "set_ruler_status"):
        try: module.set_ruler_status(player, key, status, ctx, reason=f"conquest:{fate}")
        except Exception: pass
    return status


def apply_settlement(player: Any, power_key: str, settlement: str, ruler_fate: str | None = None, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); key = str(power_key); settlement = str(settlement)
    state = ensure_state(player, ctx); world = _world(ctx); report_before = capitulation_report(player, key, ctx)
    changed = 0; tribute = 0; client = False
    if settlement == "annex":
        if world is not None and hasattr(world, "set_city_owner"):
            for province, city, cstate in _native_cities(player, key, ctx):
                if str(cstate.get("owner")) != ROME:
                    try:
                        if world.set_city_owner(player, province, city, ROME, ctx, reason="capitulation_annexation"): changed += 1
                    except Exception: pass
        status = _ruler_fate(player, key, ruler_fate or "captive", ctx)
        _set_diplomacy_end(player, key)
    elif settlement == "client":
        client = True
        # Клиентскому дому возвращается внутренняя администрация его исконных городов.
        if world is not None and hasattr(world, "set_city_owner"):
            for province, city, cstate in _native_cities(player, key, ctx):
                if str(cstate.get("owner")) != key:
                    try:
                        if world.set_city_owner(player, province, city, key, ctx, reason="client_restoration"): changed += 1
                    except Exception: pass
        status = _ruler_fate(player, key, "client", ctx)
        _set_diplomacy_end(player, key, client=True)
        state.setdefault("clients", {})[key] = {"since_turn": _i(getattr(player,"turn",1),1), "ruler_status": status}
    elif settlement == "tribute":
        power = {}
        ai = _ai(ctx)
        if ai is not None and hasattr(ai, "get_power_state"):
            try: power = _dict(ai.get_power_state(player, key, ctx))
            except Exception: pass
        tribute = max(15, min(180, _i(power.get("treasury", 100), 100) // 4))
        if power:
            power["treasury"] = max(0, _i(power.get("treasury",0),0) - tribute)
        player.gold = _i(getattr(player,"gold",0),0) + tribute
        status = "ruling"
        _set_diplomacy_end(player, key, tribute=tribute)
    else:
        status = "ruling"; _set_diplomacy_end(player, key)
    ai = _ai(ctx)
    if ai is not None and hasattr(ai, "get_power_state"):
        try:
            power = _dict(ai.get_power_state(player, key, ctx))
            if power:
                if world is not None and hasattr(world, "controlled_regions"):
                    try: power["regions"] = list(world.controlled_regions(player, key, ctx))
                    except Exception: pass
                power["active"] = bool(power.get("regions"))
        except Exception:
            pass
    item = {
        "turn": _i(getattr(player,"turn",1),1), "power": key, "settlement": settlement,
        "ruler_fate": ruler_fate, "ruler_status": status, "cities_changed": changed,
        "tribute": tribute, "client": client, "report_before": report_before,
    }
    state["settlements"].append(item); state["settlements"] = state["settlements"][-MAX_HISTORY:]
    state["history"].append(item); state["history"] = state["history"][-MAX_HISTORY:]
    annales = ctx.get("ANNALES")
    if annales is not None and hasattr(annales, "record_event"):
        try:
            annales.record_event(player, category="diplomacy", title=f"Урегулирование: {_nation(ctx,key).get('name',key)}",
                                  text=f"Итог войны: {settlement}; судьба правителя: {status}.",
                                  reason="Капитуляция иностранной державы.", severity=5,
                                  data={"system":"deditio_imperium", **item})
        except Exception: pass
    return item


def _capitulation_event(player: Any, event: dict, ctx: dict, ui: UI) -> bool:
    key = str(event.get("power")); nation = _nation(ctx, key); report = capitulation_report(player, key, ctx)
    rulers = _rulers(ctx); ruler = {}
    if rulers is not None and hasattr(rulers, "get_ruler"):
        try: ruler = _dict(rulers.get_ruler(player, key, ctx))
        except Exception: pass
    ui.screen(); ui.header("DEDITIO — КАПИТУЛЯЦИЯ", "🏳", nation.get("name", key))
    ui.wrap(f"Держава просит прекратить войну. Рим контролирует {report['roman_cities']} из {report['total_cities']} её городов ({report['occupation_pct']}%).")
    if ruler: ui.info(f"{ruler.get('title','Правитель')}: {ruler.get('name','неизвестен')}.", "CYAN")
    ui.info(f"Давление капитуляции: {report['pressure']}/100; столица {'потеряна' if report['capital_lost'] else 'ещё удерживается'}.", "GOLD")
    print("  A. Полная аннексия")
    print("  C. Оставить клиентское государство")
    print("  T. Мир за контрибуцию")
    print("  W. Белый мир")
    print("  R. Отказаться и продолжить войну")
    pick = ui.choice("\n  Решение Рима: ", ["A","C","T","W","R"])
    if pick == "R": return True
    if pick == "C":
        result = apply_settlement(player, key, "client", "client", ctx)
        ui.wrap("Правящий дом сохраняет власть как клиент Рима.", "GREEN")
    elif pick == "T":
        result = apply_settlement(player, key, "tribute", None, ctx)
        ui.wrap(f"Принята контрибуция: {result.get('tribute',0)} золота.", "GREEN")
    elif pick == "W":
        result = apply_settlement(player, key, "white_peace", None, ctx)
        ui.wrap("Заключён мир без изменения государственного строя.", "GREEN")
    else:
        ui.screen(); ui.header("SORS PRINCIPIS", "👑", "Судьба побеждённого правителя")
        print("  P. Пленник Рима")
        print("  D. Свергнуть и оставить жить")
        print("  E. Изгнать")
        print("  X. Казнить")
        print("  T. Сохранить для триумфа")
        fate_pick = ui.choice("\n  Приговор: ", ["P","D","E","X","T"])
        fate = {"P":"captive","D":"depose","E":"exile","X":"execute","T":"triumph"}[fate_pick]
        result = apply_settlement(player, key, "annex", fate, ctx)
        ui.wrap(f"Держава аннексирована. Статус правителя: {result.get('ruler_status')}.", "GREEN")
    # Удаляем активную войну из Bella Regnorum, если модуль доступен.
    warfare = ctx.get("WARFARE_AI")
    if warfare is not None and hasattr(warfare, "ensure_state"):
        try: warfare.ensure_state(player, ctx).get("wars", {}).pop(key, None)
        except Exception: pass
    ui.pause(); return True


def handle_council_event(player: Any, event: dict, ctx: dict | None = None, ui: Any = None) -> bool:
    context = _ctx(ctx); etype = str(event.get("type", event.get("event_type", "")))
    if etype != "conquest.capitulation": return True
    return _capitulation_event(player, event, context, ui if ui is not None else UI(context))


def expire_council_event(player: Any, event: dict, ctx: dict | None = None) -> None:
    # Молчание Рима означает продолжение войны, а не автоматическую аннексию.
    return None
