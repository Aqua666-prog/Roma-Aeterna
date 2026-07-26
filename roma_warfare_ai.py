#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — BELLA REGNORUM 4.0.

Стратегическая война иностранных держав на карте Regiones Orbis.
Враг использует настоящие армии Civitates Artificiales и способен защищать
города, деблокировать направления, контратаковать и возвращать занятые Римом
города. War-state остаётся совместимым с Res Publica Orbis и старым
roma_war_director: wars[key] содержит war_score, weariness, front,
enemy_armies и last_result.
"""
from __future__ import annotations

import random
import re
import textwrap
import uuid
from typing import Any

MODULE_VERSION = "5.0.0-siege-counterwar"
SCHEMA_VERSION = 3
MAX_HISTORY = 320

try:
    import roma_world_regions as WORLD_REGIONS
except Exception:
    WORLD_REGIONS = None
try:
    import roma_ai_civilization as AI_CIVILIZATION
except Exception:
    AI_CIVILIZATION = None
try:
    import roma_nations as NATIONS_FALLBACK
except Exception:
    NATIONS_FALLBACK = None


def _i(value: Any, default: int = 0, low: int | None = None, high: int | None = None) -> int:
    try: value = int(round(float(value)))
    except (TypeError, ValueError, OverflowError): value = default
    if low is not None: value = max(low, value)
    if high is not None: value = min(high, value)
    return value


def _f(value: Any, default: float = 0.0) -> float:
    try: return float(value)
    except (TypeError, ValueError, OverflowError): return default


def _clamp(value: Any, low: int = 0, high: int = 100, default: int = 0) -> int: return _i(value, default, low, high)
def _list(value: Any) -> list: return value if isinstance(value, list) else []
def _dict(value: Any) -> dict: return value if isinstance(value, dict) else {}
def _ctx(ctx: dict | None) -> dict: return ctx if isinstance(ctx, dict) else {}


def _plain(value: Any) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(value or "")); text = re.sub(r"\[[^\]]+\]", "", text)
    return re.sub(r"\s+", " ", text).strip()


class UI:
    def __init__(self, ctx: dict | None = None): self.ctx = _ctx(ctx); self.C = self.ctx.get("C")
    def color(self, text: Any, color: str = "WHITE", bold: bool = False) -> str:
        fn = self.ctx.get("clr")
        if callable(fn) and self.C is not None:
            try:
                code = getattr(self.C, color, ""); code = (getattr(self.C, "BOLD", "") + code) if bold else code
                return fn(str(text), code)
            except Exception: pass
        return str(text)
    def screen(self) -> None:
        fn = self.ctx.get("rui_screen_start") or self.ctx.get("clear")
        if callable(fn):
            try: fn(); return
            except Exception: pass
    def header(self, title: str, icon: str = "⚔", subtitle: str = "") -> None:
        fn = self.ctx.get("rui_header")
        if callable(fn) and self.C is not None:
            try: fn(title, icon, getattr(self.C, "RED", ""), subtitle); return
            except TypeError:
                try: fn(title, icon, getattr(self.C, "RED", "")); return
                except Exception: pass
            except Exception: pass
        print(self.color(f"\n{'═'*76}\n  {icon} {title}\n{'═'*76}", "RED", True))
        if subtitle: self.wrap(subtitle, "GRAY")
    def section(self, title: str, color: str = "GOLD") -> None: print(self.color(f"\n  ── {title} ──", color, True))
    def info(self, text: Any, color: str = "WHITE") -> None: print(self.color("  " + str(text), color))
    def wrap(self, text: Any, color: str = "WHITE") -> None:
        for line in textwrap.wrap(str(text), width=78, break_long_words=False): print(self.color("  " + line, color))
    def table(self, title: str, headers: list[str], rows: list[tuple], color: str = "CYAN") -> None:
        self.section(title, color); print("  " + " | ".join(headers))
        for row in rows: print("  " + " | ".join(_plain(x) for x in row))
    def choice(self, prompt: str, valid: list[str]) -> str:
        valid = [str(v).upper() for v in valid]; fn = self.ctx.get("read_choice")
        if callable(fn):
            try: return str(fn(self.color(prompt, "CYAN"), valid)).upper()
            except Exception: pass
        while True:
            ans = input(prompt).strip().upper()
            if ans in valid: return ans
    def pause(self, text: str = "Нажмите Enter, чтобы продолжить...") -> None:
        fn = self.ctx.get("rui_pause") or self.ctx.get("pause")
        if callable(fn):
            try: fn(text); return
            except TypeError:
                try: fn(); return
                except Exception: pass
            except Exception: pass
        input("\n  " + text)


ARCHETYPE_DOCTRINES = {
    "punic": {"name":"Пуническое удушение","attack":7,"defense":5,"mobility":6,"recapture":1.15},
    "numidian": {"name":"Война без фронта","attack":5,"defense":2,"mobility":13,"recapture":1.08},
    "hellenistic": {"name":"Эллинистическая методичность","attack":4,"defense":10,"mobility":2,"recapture":1.00},
    "parthian": {"name":"Стратегическая глубина","attack":11,"defense":5,"mobility":13,"recapture":1.12},
    "egyptian": {"name":"Оборона Нила","attack":4,"defense":10,"mobility":3,"recapture":1.05},
    "gallic": {"name":"Война вождей","attack":11,"defense":2,"mobility":8,"recapture":1.18},
    "british": {"name":"Островные рейды","attack":9,"defense":4,"mobility":10,"recapture":1.15},
    "germanic": {"name":"Лесная война","attack":10,"defense":4,"mobility":9,"recapture":1.20},
    "iberian": {"name":"Манёвренная война","attack":8,"defense":6,"mobility":10,"recapture":1.12},
    "italic": {"name":"Италийская дисциплина","attack":7,"defense":8,"mobility":5,"recapture":1.08},
    "armenian": {"name":"Горная конная война","attack":9,"defense":8,"mobility":9,"recapture":1.10},
    "judaean": {"name":"Оборона общин","attack":4,"defense":12,"mobility":3,"recapture":1.10},
    "anatolian": {"name":"Анатолийская оборона","attack":7,"defense":8,"mobility":7,"recapture":1.08},
    "thracian": {"name":"Фракийский натиск","attack":10,"defense":4,"mobility":10,"recapture":1.14},
    "dacian": {"name":"Дакийский прорыв","attack":12,"defense":5,"mobility":7,"recapture":1.16},
    "illyrian": {"name":"Иллирийский рейд","attack":8,"defense":5,"mobility":12,"recapture":1.12},
}


def _nation_module(ctx: dict) -> Any: return ctx.get("NATIONS") or NATIONS_FALLBACK

def _nation(ctx: dict, key: str) -> dict:
    module = _nation_module(ctx)
    if module is not None and hasattr(module, "get_nation"):
        try: return _dict(module.get_nation(key))
        except Exception: pass
    return {"key":key,"name":key,"region":key,"capital":key,"military_archetype":"hellenistic","icon":"⚔"}


def _resolve_key(ctx: dict, key: str) -> str:
    module = _nation_module(ctx)
    if module is not None and hasattr(module, "resolve_power_key"):
        try: return str(module.resolve_power_key(key))
        except Exception: pass
    return str(key)


def _world(ctx: dict) -> Any: return ctx.get("WORLD_REGIONS") or WORLD_REGIONS

def _ai(ctx: dict) -> Any: return ctx.get("AI_CIVILIZATION") or AI_CIVILIZATION

def _armies(ctx: dict) -> Any: return ctx.get("ARMY_GROUPS")


def _world_state(player: Any, ctx: dict) -> dict:
    module = _world(ctx)
    if module is not None and hasattr(module, "ensure_state"):
        try: return _dict(module.ensure_state(player, ctx))
        except Exception: pass
    return _dict(getattr(player, "world_regions", {}))


def _world_enqueue(player: Any, ctx: dict, **kwargs: Any) -> bool:
    council = ctx.get("WORLD_COUNCIL")
    if council is None or not hasattr(council, "enqueue"): return False
    try: return council.enqueue(player, ctx=ctx, **kwargs) is not None
    except Exception: return False


def _record(player: Any, state: dict, title: str, text: str, power: str | None, ctx: dict, severity: int = 3) -> None:
    item = {"turn":_i(getattr(player,"turn",1),1),"power":power,"title":title,"text":text}
    state.setdefault("history", []).append(item); state["history"] = state["history"][-MAX_HISTORY:]
    log = ctx.get("log_event")
    if callable(log):
        try: log(player, f"{title}: {text}")
        except Exception: pass
    annales = ctx.get("ANNALES")
    if annales is not None and hasattr(annales, "record_event"):
        try: annales.record_event(player, category="military", title=title, text=text, reason="Стратегическая война иностранных держав.", severity=severity, data={"power":power,"system":"bella_regnorum_v4"})
        except Exception: pass


def _mirror_enemy_armies(player: Any, key: str, ctx: dict) -> list[dict]:
    ai = _ai(ctx)
    if ai is None or not hasattr(ai, "get_power_state"): return []
    try: power = _dict(ai.get_power_state(player, key, ctx))
    except Exception: return []
    result = []
    for army in _list(power.get("armies")):
        if not isinstance(army, dict): continue
        try: strength = _i(ai.land_power(player, key, ctx, army.get("id")), 0)
        except Exception: strength = 0
        result.append({
            "id":army.get("id"), "name":army.get("name"), "commander":army.get("commander"),
            "units":list(_list(army.get("units"))), "strength":strength, "morale":_i(army.get("cohesion",70),70),
            "experience":_i(army.get("experience",0),0), "front":army.get("location"), "status":army.get("stance","field"),
        })
    return result


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx); state = getattr(player, "foreign_warfare", None)
    if not isinstance(state, dict): state = {}; player.foreign_warfare = state
    state.setdefault("schema", SCHEMA_VERSION); state.setdefault("version", MODULE_VERSION); state.setdefault("wars", {}); state.setdefault("history", []); state.setdefault("last_tick_turn", 0)
    fixed = {}
    for raw_key, war in _dict(state.get("wars")).items():
        if not isinstance(war, dict): continue
        key = _resolve_key(ctx, str(war.get("power", raw_key)))
        war["power"] = key; war.setdefault("id", "WAR-"+uuid.uuid4().hex[:10]); war.setdefault("status","active"); war.setdefault("started_turn",_i(getattr(player,"turn",1),1)); war.setdefault("reason","war")
        war.setdefault("war_score",0); war.setdefault("roman_weariness",0); war.setdefault("enemy_weariness",0); war.setdefault("campaigns",0); war.setdefault("next_campaign_turn",_i(getattr(player,"turn",1),1)); war.setdefault("last_result","война продолжается"); war.setdefault("strategic_history",[])
        nation = _nation(ctx,key); war.setdefault("front", nation.get("region", nation.get("capital",key))); war["enemy_armies"] = _mirror_enemy_armies(player,key,ctx)
        fixed[key] = war
    state["wars"] = fixed; state["history"] = [x for x in _list(state.get("history")) if isinstance(x,dict)][-MAX_HISTORY:]; state["schema"] = SCHEMA_VERSION; state["version"] = MODULE_VERSION
    player.foreign_warfare = state
    return state


def declare_war(player: Any, power_key: str, ctx: dict | None = None, reason: str = "roman_declaration") -> dict | None:
    ctx = _ctx(ctx); key = _resolve_key(ctx, power_key); state = ensure_state(player,ctx)
    diplomacy = getattr(player,"diplomacy",None)
    if not isinstance(diplomacy,dict): diplomacy={}; player.diplomacy=diplomacy
    nation = _nation(ctx,key); row = diplomacy.get(key) if isinstance(diplomacy.get(key),dict) else {"name":nation.get("name",key),"disposition":50,"strength":5}
    diplomacy[key]=row
    if key in state["wars"]: return state["wars"][key]
    row["at_war"]=True; row["alliance"]=False; row["trade_pact"]=False; row["client"]=False; row["non_aggression"]=False; row["tension"]=100; row["disposition"]=min(_i(row.get("disposition",50),50),12); row["trust"]=min(_i(row.get("trust",40),40),8)
    war={"id":"WAR-"+uuid.uuid4().hex[:10],"power":key,"status":"active","started_turn":_i(getattr(player,"turn",1),1),"reason":reason,"war_score":0,"roman_weariness":0,"enemy_weariness":0,"front":nation.get("region",key),"enemy_armies":_mirror_enemy_armies(player,key,ctx),"campaigns":0,"next_campaign_turn":_i(getattr(player,"turn",1),1),"last_result":"объявлена война","strategic_history":[]}
    state["wars"][key]=war; _record(player,state,"Началась межгосударственная война",f"Рим и {nation.get('name',key)} вступили в открытую войну.",key,ctx,5); return war


def _sync_wars(player: Any, ctx: dict, state: dict) -> None:
    diplomacy = _dict(getattr(player,"diplomacy",{}))
    for raw,row in diplomacy.items():
        if not isinstance(row,dict): continue
        key=_resolve_key(ctx,str(raw))
        if row.get("at_war") and key not in state["wars"]: declare_war(player,key,ctx,reason="foreign_escalation")
        elif not row.get("at_war") and key in state["wars"]: state["wars"].pop(key,None)


def _native_regions(player: Any, key: str, ctx: dict) -> list[dict]:
    world = _world_state(player,ctx); result=[]
    for region in _dict(world.get("regions")).values():
        if isinstance(region,dict) and str(region.get("native_power"))==str(key): result.append(region)
    return result


def _roman_occupied_native(player: Any, key: str, ctx: dict) -> list[tuple[str,str,dict]]:
    result=[]
    for region in _native_regions(player,key,ctx):
        for cname,city in _dict(region.get("cities")).items():
            if _dict(city).get("owner")=="rome": result.append((str(region.get("name")),str(cname),city))
    return result


def _roman_frontier_targets(player: Any, key: str, ctx: dict) -> list[tuple[str,str,dict]]:
    world=_world(ctx); state=_world_state(player,ctx); result=[]
    if world is None: return result
    controlled=set()
    try: controlled=set(world.controlled_regions(player,key,ctx))
    except Exception: pass
    for pname,region in _dict(state.get("regions")).items():
        if not isinstance(region,dict): continue
        if not (set(_list(region.get("neighbors"))) & controlled): continue
        for cname,city in _dict(region.get("cities")).items():
            if _dict(city).get("owner")=="rome": result.append((str(pname),str(cname),city))
    return result


def _target_score(item: tuple[str,str,dict], key: str, player: Any, ctx: dict) -> float:
    province,city,cstate=item; score=20.0
    region=_dict(_world_state(player,ctx).get("regions",{}).get(province)); g=_dict(cstate.get("garrison")); score -= _i(g.get("strength",0),0)*0.25
    if city==region.get("capital"): score += 35
    if cstate.get("original_owner")==key: score += 30
    score += _i(region.get("prosperity",50),50)*0.08
    return score


def _choose_ai_target(player: Any, key: str, ctx: dict) -> tuple[str,str,str] | None:
    occupied=_roman_occupied_native(player,key,ctx)
    if occupied:
        p,c,_=max(occupied,key=lambda x:_target_score(x,key,player,ctx)); return ("counterattack",p,c)
    frontier=_roman_frontier_targets(player,key,ctx)
    if frontier:
        p,c,_=max(frontier,key=lambda x:_target_score(x,key,player,ctx)); return ("invasion",p,c)
    return None


def _choose_ai_army(player: Any, key: str, ctx: dict, objective: str | None = None) -> dict | None:
    ai=_ai(ctx)
    if ai is None or not hasattr(ai,"choose_field_army"): return None
    try: army=ai.choose_field_army(player,key,ctx,objective=objective)
    except Exception: army=None
    if army: return army
    if hasattr(ai,"mobilize_emergency_army"):
        try: return ai.mobilize_emergency_army(player,key,ctx)
        except Exception: return None
    return None


def _set_war_score(war: dict, delta: int) -> None:
    war["war_score"]=_i(war.get("war_score",0)+delta,0,-100,100)
    if delta>0: war["enemy_weariness"]=_clamp(war.get("enemy_weariness",0)+max(1,delta//3),0,100,0)
    elif delta<0: war["roman_weariness"]=_clamp(war.get("roman_weariness",0)+max(1,-delta//3),0,100,0)


def _best_local_group(player: Any, province: str, city: str, ctx: dict) -> dict | None:
    module=_armies(ctx)
    if module is None or not hasattr(module,"available_groups"): return None
    try: groups=list(module.available_groups(player,ctx,naval=False))
    except Exception: groups=[]
    local=[g for g in groups if str(g.get("location")) in {str(city),str(province)}]
    if local:
        try: return max(local,key=lambda g: module.group_power(player,g,ctx).get("defense",0))
        except Exception: return local[0]
    return None


def _resolve_counterattack(player: Any, key: str, army_id: str, province: str, city: str, ctx: dict, *, group: dict | None = None, abandon: bool = False) -> dict:
    state=ensure_state(player,ctx); war=_dict(state.get("wars",{}).get(key)); world=_world(ctx); ai=_ai(ctx); army_mod=_armies(ctx)
    cstate=_dict(_dict(_world_state(player,ctx).get("regions",{}).get(province)).get("cities",{}).get(city)); garrison=_dict(cstate.get("garrison")); fort=_i(cstate.get("fortification",30),30)
    if abandon:
        if world is not None and hasattr(world,"set_city_owner"): world.set_city_owner(player,province,city,key,ctx,reason="roman_abandonment")
        _set_war_score(war,-8); war["last_result"]=f"Рим оставил {city}"; return {"won":True,"city_fell":True,"margin":0}
    enemy_power=80
    if ai is not None and hasattr(ai,"land_power"):
        try: enemy_power=max(1,_i(ai.land_power(player,key,ctx,army_id),80))
        except Exception: pass
    doctrine=ARCHETYPE_DOCTRINES.get(str(_nation(ctx,key).get("military_archetype")),{})
    enemy_score=enemy_power/4.5 + _i(doctrine.get("attack",5),5) + random.randint(3,18)
    roman_score=_i(garrison.get("strength",0),0)*0.75 + fort*0.30 + _i(garrison.get("morale",70),70)*0.12 + random.randint(3,18)
    if group and army_mod is not None and hasattr(army_mod,"group_power"):
        try:
            gp=army_mod.group_power(player,group,ctx); roman_score += gp.get("defense",0)/4.0 + gp.get("readiness",0)*0.10
        except Exception: pass
    margin=enemy_score-roman_score; ai_won=margin>=0
    severity=min(45,max(7,int(abs(margin)//2)+8))
    if ai is not None and hasattr(ai,"apply_land_losses"):
        try: ai.apply_land_losses(player,key,army_id,severity,ai_won,ctx)
        except Exception: pass
    if group and army_mod is not None and hasattr(army_mod,"apply_battle_result"):
        try: army_mod.apply_battle_result(player,group,not ai_won,severity,ctx,naval=False)
        except Exception: pass
    else:
        if ai_won: garrison["strength"]=max(0,_i(garrison.get("strength",0),0)-max(8,severity))
        else: garrison["strength"]=max(0,_i(garrison.get("strength",0),0)-max(2,severity//3))
        cstate["garrison"]=garrison
    if ai_won:
        if world is not None and hasattr(world,"set_city_owner"): world.set_city_owner(player,province,city,key,ctx,reason="foreign_counterattack")
        _set_war_score(war,-12); war["last_result"]=f"{_nation(ctx,key).get('name',key)} отбила {city}"
    else:
        _set_war_score(war,5); war["last_result"]=f"Контрнаступление на {city} отбито"
    war["campaigns"]=_i(war.get("campaigns",0),0)+1
    war.setdefault("strategic_history",[]).append({"turn":_i(getattr(player,"turn",1),1),"action":"counterattack","province":province,"city":city,"result":"enemy_victory" if ai_won else "roman_victory","margin":round(margin,1)})
    war["strategic_history"]=war["strategic_history"][-120:]
    return {"won":ai_won,"city_fell":ai_won,"margin":round(margin,1),"enemy":round(enemy_score,1),"roman":round(roman_score,1)}


def _queue_counterattack(player: Any, key: str, war: dict, ctx: dict) -> bool:
    target=_choose_ai_target(player,key,ctx)
    if not target: return False
    action,province,city=target; army=_choose_ai_army(player,key,ctx,objective=f"{city}, {province}")
    if not army: return False
    ai=_ai(ctx)
    if ai is not None and hasattr(ai,"move_army"):
        try: ai.move_army(player,key,str(army.get("id")),province,ctx,objective=f"{city}, {province}",stance=action)
        except Exception: pass
    nation=_nation(ctx,key); war["front"]=province
    queued=_world_enqueue(player,ctx,event_type="war.counterattack",title=f"Контрнаступление: {nation.get('name',key)}",summary=f"Армия {army.get('name','противника')} идёт на {city} ({province}). Цель — отбить город у Рима." if action=="counterattack" else f"Армия {army.get('name','противника')} вторгается в {province} и движется к {city}.",payload={"army_id":army.get("id"),"province":province,"city":city,"action":action},power=key,severity=5,expires_in=2,dedupe=f"war.counterattack:{key}:{province}:{city}")
    if not queued:
        _resolve_counterattack(player,key,str(army.get("id")),province,city,ctx,group=_best_local_group(player,province,city,ctx))
    return True


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx=_ctx(ctx); state=ensure_state(player,ctx); turn=_i(getattr(player,"turn",1),1)
    if _i(state.get("last_tick_turn",0),0)>=turn: return state
    state["last_tick_turn"]=turn; _sync_wars(player,ctx,state)
    for key,war in list(state["wars"].items()):
        war["enemy_armies"]=_mirror_enemy_armies(player,key,ctx)
        war["roman_weariness"]=_clamp(war.get("roman_weariness",0)+1+max(0,-_i(war.get("war_score",0),0))//35,0,100,0)
        war["enemy_weariness"]=_clamp(war.get("enemy_weariness",0)+1+max(0,_i(war.get("war_score",0),0))//35,0,100,0)
        council=ctx.get("WORLD_COUNCIL"); pending=False
        if council is not None and hasattr(council,"has_pending"):
            try: pending=bool(council.has_pending(player,"war.counterattack",key) or council.has_pending(player,"war.peace",key))
            except Exception: pending=False
        if pending: continue
        if turn < _i(war.get("next_campaign_turn",turn),turn): continue
        if abs(_i(war.get("war_score",0),0))>=68 or war["roman_weariness"]>=78 or war["enemy_weariness"]>=78:
            _world_enqueue(player,ctx,event_type="war.peace",title=f"Мирные переговоры: {_nation(ctx,key).get('name',key)}",summary="Обе стороны оценивают цену продолжения войны.",payload={},power=key,severity=5,expires_in=4,dedupe=f"war.peace:{key}")
        else:
            _queue_counterattack(player,key,war,ctx)
        war["next_campaign_turn"]=turn+random.randint(1,2)
    return state


def _end_war(player: Any, key: str, war: dict, ctx: dict, outcome: str, tribute: int = 0, client: bool = False) -> None:
    row=_dict(_dict(getattr(player,"diplomacy",{})).get(key)); row["at_war"]=False; row["war_ended_turn"]=_i(getattr(player,"turn",1),1); row["tension"]=45 if outcome=="roman_victory" else 55 if outcome=="white_peace" else 65; row["non_aggression"]=True
    if tribute: row["tribute"]=tribute
    if client: row["client"]=True; row["alliance"]=True; row["disposition"]=42; row["trust"]=28
    ensure_state(player,ctx)["wars"].pop(key,None)


def _counterattack_event(player: Any, event: dict, ctx: dict, ui: UI) -> bool:
    key=_resolve_key(ctx,str(event.get("power"))); payload=_dict(event.get("payload")); province=str(payload.get("province")); city=str(payload.get("city")); army_id=str(payload.get("army_id")); nation=_nation(ctx,key)
    cstate=_dict(_dict(_world_state(player,ctx).get("regions",{}).get(province)).get("cities",{}).get(city)); g=_dict(cstate.get("garrison")); local=_best_local_group(player,province,city,ctx)
    ui.screen(); ui.header(f"КОНТРНАСТУПЛЕНИЕ НА {city.upper()}","⚔",f"{nation.get('name',key)} • {province}")
    ui.wrap(event.get("summary","Вражеская армия пытается вернуть город.")); ui.info(f"Римский гарнизон: сила {g.get('strength',0)}, мораль {g.get('morale',70)}; укрепления {cstate.get('fortification',0)}.","CYAN")
    valid=["G","A"]
    print("  G. Гарнизон держит город самостоятельно")
    if local:
        valid.insert(0,"L"); print(f"  L. Ввести местную полевую армию: {local.get('name')}")
    print("  A. Оставить город и сохранить силы")
    pick=ui.choice("\n  Решение: ",valid)
    result=_resolve_counterattack(player,key,army_id,province,city,ctx,group=local if pick=="L" else None,abandon=pick=="A")
    if pick=="A": ui.wrap(f"Рим покинул {city}; город вернулся под власть {nation.get('name',key)}.","GOLD")
    elif result["won"]: ui.wrap(f"Противник прорвал оборону. {city} потеряна.","RED")
    else: ui.wrap(f"Контрнаступление разбито. {city} остаётся под властью Рима.","GREEN")
    ui.pause(); return True


def _peace_event(player: Any, event: dict, ctx: dict, ui: UI) -> bool:
    key=_resolve_key(ctx,str(event.get("power"))); war=_dict(ensure_state(player,ctx).get("wars",{}).get(key))
    if not war: return True
    score=_i(war.get("war_score",0),0); nation=_nation(ctx,key)
    ui.screen(); ui.header("МИРНАЯ КОНФЕРЕНЦИЯ","🕊",nation.get("name",key)); ui.wrap(f"Счёт войны: {score}. Усталость Рима/противника: {war.get('roman_weariness',0)}/{war.get('enemy_weariness',0)}.")
    options=["C","W"]; print("  C. Продолжить войну"); print("  W. Белый мир")
    if score>=45: options.append("T"); print("  T. Потребовать дань")
    if score>=65: options.append("V"); print("  V. Навязать клиентский статус")
    pick=ui.choice("\n  Решение: ",options)
    if pick=="C": war["next_campaign_turn"]=_i(getattr(player,"turn",1),1)+1; return True
    if pick=="W": _end_war(player,key,war,ctx,"white_peace")
    elif pick=="T": _end_war(player,key,war,ctx,"roman_victory",tribute=max(5,score//4))
    elif pick=="V": _end_war(player,key,war,ctx,"roman_victory",client=True)
    ui.info("Война завершена договором.","GREEN"); ui.pause(); return True


def handle_council_event(player: Any, event: dict, ctx: dict | None, ui: Any) -> bool:
    context=_ctx(ctx); etype=str(event.get("type",event.get("event_type","")))
    local_ui=ui if ui is not None else UI(context)
    if etype=="war.counterattack": return _counterattack_event(player,event,context,local_ui)
    if etype=="war.peace": return _peace_event(player,event,context,local_ui)
    if etype=="war.campaign":
        # Старые события кампаний из сейвов переводятся в новую стратегическую фазу.
        key=_resolve_key(context,str(event.get("power"))); war=_dict(ensure_state(player,context).get("wars",{}).get(key))
        if war: _queue_counterattack(player,key,war,context)
        return True
    return True


def expire_council_event(player: Any, event: dict, ctx: dict | None = None) -> None:
    context=_ctx(ctx); etype=str(event.get("type",event.get("event_type","")))
    if etype!="war.counterattack": return
    key=_resolve_key(context,str(event.get("power"))); payload=_dict(event.get("payload"))
    _resolve_counterattack(player,key,str(payload.get("army_id")),str(payload.get("province")),str(payload.get("city")),context,group=None)


def open_province_menu(player: Any, province_name: str, ctx: dict | None = None) -> None:
    ctx=_ctx(ctx); ui=UI(ctx); world=_world_state(player,ctx); region=_dict(_dict(world.get("regions")).get(str(province_name)))
    ui.screen(); ui.header(str(province_name).upper(),"🗺","Военно-политический контроль")
    if not region: ui.info("Регион отсутствует в Regiones Orbis.","RED"); ui.pause(); return
    rows=[]
    for cname,city in _dict(region.get("cities")).items():
        g=_dict(_dict(city).get("garrison")); rows.append((str(cname),str(_dict(city).get("owner")),str(g.get("strength",0)),str(_dict(city).get("fortification",0))))
    ui.table("Города",["Город","Владелец","Гарнизон","Укрепления"],rows,"CYAN")
    ui.info(f"Политический контроль региона: {region.get('owner')}; исконная держава: {region.get('native_power')}.","GOLD"); ui.pause()


def open_menu(player: Any, ctx: dict | None = None) -> None:
    ctx=_ctx(ctx); ui=UI(ctx); state=ensure_state(player,ctx)
    ui.screen(); ui.header("BELLA REGNORUM","⚔",f"Региональные войны — {MODULE_VERSION}")
    rows=[]
    for key,war in state.get("wars",{}).items(): rows.append((_nation(ctx,key).get("name",key),war.get("front"),war.get("war_score"),f"{war.get('roman_weariness',0)}/{war.get('enemy_weariness',0)}",len(war.get("enemy_armies",[])),war.get("last_result")))
    ui.table("Активные войны",["Противник","Фронт","Счёт","Усталость","Армии","Последнее"],rows,"RED") if rows else ui.info("Активных межгосударственных войн нет.","GRAY")
    ui.pause()

# ─── PACKAGE II: SIEGES, RELIEF AND CAPITULATION ──────────────────────────
# Поздние определения намеренно заменяют фасад первого пакета, сохраняя его API.
_ensure_state_package1 = ensure_state


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    state = _ensure_state_package1(player, ctx)
    state["schema"] = max(_i(state.get("schema", 0), 0), 3)
    state["version"] = "5.0.0-siege-counterwar"
    for war in _dict(state.get("wars")).values():
        if not isinstance(war, dict): continue
        war.setdefault("sieges", {})
        fixed = {}
        for sid, siege in _dict(war.get("sieges")).items():
            if not isinstance(siege, dict): continue
            siege.setdefault("id", str(sid)); siege.setdefault("status", "active")
            siege.setdefault("progress", 0); siege.setdefault("turns", 0); siege.setdefault("breach", 0)
            siege.setdefault("started_turn", _i(getattr(player,"turn",1),1)); siege.setdefault("last_tick_turn", 0)
            fixed[str(siege.get("id", sid))] = siege
        war["sieges"] = fixed
    player.foreign_warfare = state
    return state


def _conquest(ctx: dict) -> Any:
    return ctx.get("CONQUEST")


def _native_under_roman_siege(player: Any, key: str, ctx: dict) -> list[tuple[str,str,dict,int]]:
    damage_state = _dict(getattr(player, "city_siege_damage", {})); world = _world_state(player, ctx); result=[]
    for province, cities in damage_state.items():
        region = _dict(_dict(world.get("regions")).get(str(province)))
        if str(region.get("native_power")) != str(key): continue
        for city, damage in _dict(cities).items():
            cstate = _dict(_dict(region.get("cities")).get(str(city)))
            if cstate and str(cstate.get("owner")) == str(key) and _i(damage,0,0) > 0:
                result.append((str(province), str(city), cstate, _i(damage,0,0,100)))
    return result


def _choose_ai_target_v2(player: Any, key: str, ctx: dict) -> tuple[str,str,str] | None:
    threatened = _native_under_roman_siege(player, key, ctx)
    if threatened:
        p,c,_,damage=max(threatened,key=lambda x:x[3] + (30 if x[1]==_dict(_dict(_world_state(player,ctx).get("regions")).get(x[0])).get("capital") else 0))
        if damage >= 12: return ("relieve_siege", p, c)
    occupied = _roman_occupied_native(player,key,ctx)
    if occupied:
        p,c,_=max(occupied,key=lambda x:_target_score(x,key,player,ctx)); return ("counterattack",p,c)
    frontier = _roman_frontier_targets(player,key,ctx)
    if frontier:
        p,c,_=max(frontier,key=lambda x:_target_score(x,key,player,ctx)); return ("invasion",p,c)
    return None


def _siege_id(key: str, province: str, city: str) -> str:
    return f"{key}:{province}:{city}"


def _start_foreign_siege(player: Any, key: str, army: dict, province: str, city: str, war: dict, ctx: dict) -> dict:
    sid = _siege_id(key, province, city); sieges = war.setdefault("sieges", {})
    siege = _dict(sieges.get(sid))
    if not siege:
        siege = {
            "id": sid, "power": key, "province": province, "city": city, "army_id": army.get("id"),
            "status": "active", "progress": 0, "breach": 0, "turns": 0,
            "started_turn": _i(getattr(player,"turn",1),1), "last_tick_turn": 0,
        }
        sieges[sid] = siege
    else:
        siege["army_id"] = army.get("id"); siege["status"] = "active"
    ai = _ai(ctx)
    if ai is not None and hasattr(ai,"move_army"):
        try: ai.move_army(player,key,str(army.get("id")),province,ctx,objective=f"Осада {city}",stance="siege")
        except Exception: pass
    war["front"] = province
    return siege


def _finish_siege(war: dict, siege: dict, status: str) -> None:
    siege["status"] = status
    war.setdefault("strategic_history", []).append({
        "turn": siege.get("last_tick_turn"), "action":"siege", "province":siege.get("province"),
        "city":siege.get("city"), "result":status, "progress":siege.get("progress",0),
    })
    war["strategic_history"] = war["strategic_history"][-120:]
    war.setdefault("sieges", {}).pop(str(siege.get("id")), None)


def _resolve_siege_tick(player: Any, key: str, siege: dict, ctx: dict, *, sortie: bool = False, abandon: bool = False) -> dict:
    state=ensure_state(player,ctx); war=_dict(state.get("wars",{}).get(key)); world=_world(ctx); ai=_ai(ctx)
    province=str(siege.get("province")); city=str(siege.get("city")); army_id=str(siege.get("army_id"))
    cstate=_dict(_dict(_world_state(player,ctx).get("regions",{}).get(province)).get("cities",{}).get(city))
    if not cstate or str(cstate.get("owner")) != "rome":
        _finish_siege(war,siege,"target_lost"); return {"ended":True,"city_fell":False,"reason":"target_lost"}
    if abandon:
        if world is not None and hasattr(world,"set_city_owner"): world.set_city_owner(player,province,city,key,ctx,reason="roman_abandonment_during_siege")
        _set_war_score(war,-10); war["last_result"]=f"Рим оставил {city}"; _finish_siege(war,siege,"roman_abandonment")
        return {"ended":True,"city_fell":True,"reason":"abandonment"}
    enemy_power=70
    if ai is not None and hasattr(ai,"land_power"):
        try: enemy_power=max(1,_i(ai.land_power(player,key,ctx,army_id),70))
        except Exception: pass
    g=_dict(cstate.get("garrison")); fort=_i(cstate.get("fortification",30),30,0,100); gstr=_i(g.get("strength",0),0,0)
    doctrine=ARCHETYPE_DOCTRINES.get(str(_nation(ctx,key).get("military_archetype")),{})
    if gstr <= 0:
        if world is not None and hasattr(world,"set_city_owner"): world.set_city_owner(player,province,city,key,ctx,reason="foreign_siege_unopposed")
        _set_war_score(war,-10); war["last_result"]=f"{city} пал без постоянного гарнизона"; _finish_siege(war,siege,"city_fell")
        return {"ended":True,"city_fell":True,"reason":"no_garrison"}
    if sortie:
        roman = gstr*0.85 + _i(g.get("morale",70),70)*0.20 + random.randint(3,18)
        enemy = enemy_power/4.2 + _i(doctrine.get("defense",5),5) + random.randint(3,18)
        margin=roman-enemy; won=margin>=0; severity=min(40,max(8,int(abs(margin)//2)+8))
        if ai is not None and hasattr(ai,"apply_land_losses"):
            try: ai.apply_land_losses(player,key,army_id,severity,not won,ctx)
            except Exception: pass
        if won:
            siege["progress"] = max(0,_i(siege.get("progress",0),0)-25); siege["breach"] = max(0,_i(siege.get("breach",0),0)-10)
            g["morale"] = min(100,_i(g.get("morale",70),70)+5); _set_war_score(war,4)
            war["last_result"] = f"Удачная вылазка из {city}"
            cstate["garrison"] = g
            return {"ended":False,"city_fell":False,"sortie_won":True,"margin":round(margin,1)}
        g["strength"] = max(0,gstr-max(8,severity)); g["morale"] = max(20,_i(g.get("morale",70),70)-8)
        cstate["garrison"] = g; siege["progress"]=_i(siege.get("progress",0),0)+12
    attack=_i(doctrine.get("attack",5),5); siege_bonus=_i(doctrine.get("siege", doctrine.get("discipline",5)),5)
    gain=max(5, int(enemy_power/42) + attack//3 + siege_bonus//3 + random.randint(2,8) - fort//22)
    loss=max(2, gain//2 + random.randint(0,4)); breach=max(1,gain//3)
    siege["progress"]=_i(siege.get("progress",0)+gain,0,0,120); siege["breach"]=_i(siege.get("breach",0)+breach,0,0,120)
    siege["turns"]=_i(siege.get("turns",0),0)+1; siege["last_tick_turn"]=_i(getattr(player,"turn",1),1)
    g["strength"]=max(0,_i(g.get("strength",0),0)-loss); g["morale"]=max(15,_i(g.get("morale",70),70)-max(1,gain//8)); cstate["garrison"]=g
    if siege["progress"]>=100 or siege["breach"]>=100 or g["strength"]<=0:
        if world is not None and hasattr(world,"set_city_owner"): world.set_city_owner(player,province,city,key,ctx,reason="foreign_siege_capture")
        _set_war_score(war,-12); war["last_result"]=f"После осады пал {city}"; _finish_siege(war,siege,"city_fell")
        return {"ended":True,"city_fell":True,"gain":gain,"loss":loss}
    war["last_result"] = f"Осада {city}: {siege['progress']}%"
    return {"ended":False,"city_fell":False,"gain":gain,"loss":loss,"progress":siege["progress"],"garrison":g["strength"]}


def _resolve_field_relief(player: Any, key: str, siege: dict, group: dict, ctx: dict) -> dict:
    war=_dict(ensure_state(player,ctx).get("wars",{}).get(key)); ai=_ai(ctx); army_mod=_armies(ctx); army_id=str(siege.get("army_id"))
    enemy=80
    if ai is not None and hasattr(ai,"land_power"):
        try: enemy=max(1,_i(ai.land_power(player,key,ctx,army_id),80))
        except Exception: pass
    gp={}
    if army_mod is not None and hasattr(army_mod,"group_power"):
        try: gp=_dict(army_mod.group_power(player,group,ctx))
        except Exception: pass
    roman=_i(gp.get("attack",gp.get("land",70)),70)+_i(gp.get("mobility",0),0)//3+random.randint(4,22)
    hostile=enemy/3.8+random.randint(4,22); margin=roman-hostile; won=margin>=0; severity=min(50,max(8,int(abs(margin)//2)+10))
    if ai is not None and hasattr(ai,"apply_land_losses"):
        try: ai.apply_land_losses(player,key,army_id,severity,not won,ctx)
        except Exception: pass
    if army_mod is not None and hasattr(army_mod,"apply_battle_result"):
        try: army_mod.apply_battle_result(player,group,won,severity,ctx,naval=False)
        except Exception: pass
    if won:
        _set_war_score(war,8); war["last_result"]=f"Осада {siege.get('city')} снята"; _finish_siege(war,siege,"relieved")
    else:
        _set_war_score(war,-5); siege["progress"]=_i(siege.get("progress",0)+15,0,0,120); war["last_result"]=f"Попытка деблокировать {siege.get('city')} отбита"
    return {"won":won,"margin":round(margin,1),"ended":won}


def _clear_roman_siege_damage(player: Any, province: str, city: str, ctx: dict, fraction: float = 1.0) -> int:
    damage_state=_dict(getattr(player,"city_siege_damage",{})); prow=_dict(damage_state.get(province)); old=_i(prow.get(city,0),0,0,100)
    if old<=0: return 0
    new=max(0,int(round(old*(1.0-max(0.0,min(1.0,fraction))))))
    if new>0: prow[city]=new
    else: prow.pop(city,None)
    if prow: damage_state[province]=prow
    else: damage_state.pop(province,None)
    player.city_siege_damage=damage_state
    return old-new


def _resolve_ai_relief(player: Any, key: str, army_id: str, province: str, city: str, ctx: dict, *, group: dict | None = None) -> dict:
    war=_dict(ensure_state(player,ctx).get("wars",{}).get(key)); ai=_ai(ctx); army_mod=_armies(ctx); enemy=80
    if ai is not None and hasattr(ai,"land_power"):
        try: enemy=max(1,_i(ai.land_power(player,key,ctx,army_id),80))
        except Exception: pass
    if group is None:
        cleared=_clear_roman_siege_damage(player,province,city,ctx,1.0); _set_war_score(war,-4)
        war["last_result"]=f"{_nation(ctx,key).get('name',key)} деблокировала {city} без полевого боя"
        return {"enemy_won":True,"cleared":cleared,"margin":0}
    gp={}
    if army_mod is not None and hasattr(army_mod,"group_power"):
        try: gp=_dict(army_mod.group_power(player,group,ctx))
        except Exception: pass
    roman=_i(gp.get("defense",gp.get("land",70)),70)+random.randint(4,22); hostile=enemy/3.8+random.randint(4,22)
    margin=hostile-roman; enemy_won=margin>=0; severity=min(50,max(8,int(abs(margin)//2)+10))
    if ai is not None and hasattr(ai,"apply_land_losses"):
        try: ai.apply_land_losses(player,key,army_id,severity,enemy_won,ctx)
        except Exception: pass
    if army_mod is not None and hasattr(army_mod,"apply_battle_result"):
        try: army_mod.apply_battle_result(player,group,not enemy_won,severity,ctx,naval=False)
        except Exception: pass
    if enemy_won:
        cleared=_clear_roman_siege_damage(player,province,city,ctx,1.0); _set_war_score(war,-7); war["last_result"]=f"Римская осада {city} сорвана"
    else:
        cleared=0; _set_war_score(war,6); war["last_result"]=f"Армия деблокады у {city} разбита"
    return {"enemy_won":enemy_won,"cleared":cleared,"margin":round(margin,1)}


def _queue_siege_event(player: Any, key: str, war: dict, siege: dict, ctx: dict) -> bool:
    nation=_nation(ctx,key); city=str(siege.get("city")); province=str(siege.get("province"))
    queued=_world_enqueue(player,ctx,event_type="war.siege",title=f"Осада: {city}",summary=f"{nation.get('name',key)} ведёт осаду римского города {city} ({province}).",payload={"siege_id":siege.get("id")},power=key,severity=5,expires_in=2,dedupe=f"war.siege:{siege.get('id')}:{getattr(player,'turn',1)}")
    if not queued: _resolve_siege_tick(player,key,siege,ctx)
    return True


def _queue_strategy_v2(player: Any, key: str, war: dict, ctx: dict) -> bool:
    target=_choose_ai_target_v2(player,key,ctx)
    if not target: return False
    action,province,city=target; army=_choose_ai_army(player,key,ctx,objective=f"{city}, {province}")
    if not army: return False
    ai=_ai(ctx)
    if ai is not None and hasattr(ai,"move_army"):
        try: ai.move_army(player,key,str(army.get("id")),province,ctx,objective=f"{city}, {province}",stance=action)
        except Exception: pass
    nation=_nation(ctx,key); war["front"]=province
    if action=="relieve_siege":
        queued=_world_enqueue(player,ctx,event_type="war.relief",title=f"Деблокада: {city}",summary=f"{nation.get('name',key)} направляет полевую армию, чтобы снять римскую осаду {city}.",payload={"army_id":army.get("id"),"province":province,"city":city},power=key,severity=5,expires_in=2,dedupe=f"war.relief:{key}:{province}:{city}")
        if not queued: _resolve_ai_relief(player,key,str(army.get("id")),province,city,ctx,group=_best_local_group(player,province,city,ctx))
        return True
    cstate=_dict(_dict(_world_state(player,ctx).get("regions",{}).get(province)).get("cities",{}).get(city)); g=_dict(cstate.get("garrison"))
    # Пустой город можно взять быстрым контрударом; нормальный гарнизон требует осады.
    if _i(g.get("strength",0),0)<=5:
        return _queue_counterattack(player,key,war,ctx)
    siege=_start_foreign_siege(player,key,army,province,city,war,ctx)
    return _queue_siege_event(player,key,war,siege,ctx)


def _pending_war_event(council: Any, player: Any, key: str) -> bool:
    if council is None or not hasattr(council,"has_pending"): return False
    for etype in ("war.counterattack","war.siege","war.relief","war.peace","conquest.capitulation"):
        try:
            if council.has_pending(player,etype,key): return True
        except Exception: pass
    return False


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx=_ctx(ctx); state=ensure_state(player,ctx); turn=_i(getattr(player,"turn",1),1)
    if _i(state.get("last_tick_turn",0),0)>=turn: return state
    state["last_tick_turn"]=turn; _sync_wars(player,ctx,state)
    for key,war in list(state["wars"].items()):
        war["enemy_armies"]=_mirror_enemy_armies(player,key,ctx)
        war["roman_weariness"]=_clamp(war.get("roman_weariness",0)+1+max(0,-_i(war.get("war_score",0),0))//35,0,100,0)
        war["enemy_weariness"]=_clamp(war.get("enemy_weariness",0)+1+max(0,_i(war.get("war_score",0),0))//35,0,100,0)
        council=ctx.get("WORLD_COUNCIL")
        if _pending_war_event(council,player,key): continue
        active=[s for s in _dict(war.get("sieges")).values() if isinstance(s,dict) and s.get("status")=="active"]
        if active:
            _queue_siege_event(player,key,war,active[0],ctx); continue
        conquest=_conquest(ctx)
        if conquest is not None and hasattr(conquest,"should_offer_capitulation"):
            try: surrender=bool(conquest.should_offer_capitulation(player,key,war,ctx))
            except Exception: surrender=False
            if surrender:
                queued=_world_enqueue(player,ctx,event_type="conquest.capitulation",title=f"Капитуляция: {_nation(ctx,key).get('name',key)}",summary="Правитель просит Рим определить судьбу государства.",payload={},power=key,severity=5,expires_in=4,dedupe=f"conquest.capitulation:{key}")
                if queued: continue
        if turn < _i(war.get("next_campaign_turn",turn),turn): continue
        if abs(_i(war.get("war_score",0),0))>=72 or war["roman_weariness"]>=82 or war["enemy_weariness"]>=82:
            _world_enqueue(player,ctx,event_type="war.peace",title=f"Мирные переговоры: {_nation(ctx,key).get('name',key)}",summary="Обе стороны оценивают цену продолжения войны.",payload={},power=key,severity=5,expires_in=4,dedupe=f"war.peace:{key}")
        else:
            _queue_strategy_v2(player,key,war,ctx)
        war["next_campaign_turn"]=turn+random.randint(1,2)
    return state


def _siege_event(player: Any, event: dict, ctx: dict, ui: UI) -> bool:
    key=_resolve_key(ctx,str(event.get("power"))); payload=_dict(event.get("payload")); war=_dict(ensure_state(player,ctx).get("wars",{}).get(key)); siege=_dict(_dict(war.get("sieges")).get(str(payload.get("siege_id"))))
    if not siege: return True
    province=str(siege.get("province")); city=str(siege.get("city")); cstate=_dict(_dict(_world_state(player,ctx).get("regions",{}).get(province)).get("cities",{}).get(city)); g=_dict(cstate.get("garrison")); local=_best_local_group(player,province,city,ctx)
    ui.screen(); ui.header(f"ОСАДА {city.upper()}","🏰",f"{_nation(ctx,key).get('name',key)} • {province}")
    ui.info(f"Гарнизон: {g.get('strength',0)}/{g.get('max_strength',g.get('strength',0))}; мораль {g.get('morale',70)}; укрепления {cstate.get('fortification',0)}.","CYAN")
    ui.info(f"Ход осады: {siege.get('progress',0)}%; пролом: {siege.get('breach',0)}%; длительность: {siege.get('turns',0)}.","GOLD")
    valid=["H","O","A"]; print("  H. Держать стены и переждать следующий штурм"); print("  O. Сделать вылазку гарнизоном")
    if local: valid.insert(0,"R"); print(f"  R. Деблокировать город полевой армией: {local.get('name')}")
    print("  A. Оставить город")
    pick=ui.choice("\n  Решение: ",valid)
    if pick=="R" and local:
        result=_resolve_field_relief(player,key,siege,local,ctx); ui.wrap("Армия Рима сняла осаду." if result.get("won") else "Армия деблокады отбита; осада продолжается.","GREEN" if result.get("won") else "RED")
    else:
        result=_resolve_siege_tick(player,key,siege,ctx,sortie=pick=="O",abandon=pick=="A")
        if result.get("city_fell"): ui.wrap(f"{city} потеряна.","RED")
        elif pick=="O": ui.wrap("Вылазка завершена; положение под стенами изменилось.","GOLD")
        else: ui.wrap(f"Осада продолжается. Прогресс противника: {result.get('progress',siege.get('progress',0))}%.","GOLD")
    ui.pause(); return True


def _relief_event(player: Any, event: dict, ctx: dict, ui: UI) -> bool:
    key=_resolve_key(ctx,str(event.get("power"))); payload=_dict(event.get("payload")); province=str(payload.get("province")); city=str(payload.get("city")); army_id=str(payload.get("army_id")); local=_best_local_group(player,province,city,ctx)
    ui.screen(); ui.header(f"ДЕБЛОКАДА {city.upper()}","⚔",_nation(ctx,key).get("name",key)); ui.wrap("Вражеская полевая армия пытается сорвать римскую осаду города.")
    if local:
        print(f"  F. Принять полевое сражение: {local.get('name')}"); print("  W. Отступить и снять осаду")
        pick=ui.choice("\n  Решение: ",["F","W"])
        result=_resolve_ai_relief(player,key,army_id,province,city,ctx,group=local if pick=="F" else None)
    else:
        ui.info("У осады нет доступной оперативной армии. Рим вынужден отойти.","RED"); result=_resolve_ai_relief(player,key,army_id,province,city,ctx,group=None)
    ui.wrap("Осада сорвана." if result.get("enemy_won") else "Армия деблокады разбита; римская осада продолжается.","RED" if result.get("enemy_won") else "GREEN"); ui.pause(); return True


_handle_council_event_package1 = handle_council_event

def handle_council_event(player: Any, event: dict, ctx: dict | None, ui: Any) -> bool:
    context=_ctx(ctx); etype=str(event.get("type",event.get("event_type",""))); local_ui=ui if ui is not None else UI(context)
    if etype=="war.siege": return _siege_event(player,event,context,local_ui)
    if etype=="war.relief": return _relief_event(player,event,context,local_ui)
    return _handle_council_event_package1(player,event,context,local_ui)


_expire_council_event_package1 = expire_council_event

def expire_council_event(player: Any, event: dict, ctx: dict | None = None) -> None:
    context=_ctx(ctx); etype=str(event.get("type",event.get("event_type","")))
    if etype=="war.siege":
        key=_resolve_key(context,str(event.get("power"))); war=_dict(ensure_state(player,context).get("wars",{}).get(key)); sid=str(_dict(event.get("payload")).get("siege_id")); siege=_dict(_dict(war.get("sieges")).get(sid))
        if siege: _resolve_siege_tick(player,key,siege,context)
        return
    if etype=="war.relief":
        key=_resolve_key(context,str(event.get("power"))); p=_dict(event.get("payload")); _resolve_ai_relief(player,key,str(p.get("army_id")),str(p.get("province")),str(p.get("city")),context,group=None); return
    return _expire_council_event_package1(player,event,context)


def open_province_menu(player: Any, province_name: str, ctx: dict | None = None) -> None:
    ctx=_ctx(ctx); ui=UI(ctx); world_module=_world(ctx)
    while True:
        world=_world_state(player,ctx); region=_dict(_dict(world.get("regions")).get(str(province_name)))
        ui.screen(); ui.header(str(province_name).upper(),"🗺","Контроль, гарнизоны и осадная обстановка")
        if not region: ui.info("Регион отсутствует в Regiones Orbis.","RED"); ui.pause(); return
        rows=[]; roman=[]
        for cname,city in _dict(region.get("cities")).items():
            g=_dict(_dict(city).get("garrison")); rows.append((str(cname),str(_dict(city).get("owner")),f"T{g.get('tier',0)} / {g.get('strength',0)}",str(_dict(city).get("fortification",0))))
            if str(_dict(city).get("owner"))=="rome": roman.append(str(cname))
        ui.table("Города",["Город","Владелец","Гарнизон","Укрепления"],rows,"CYAN")
        ui.info(f"Политический контроль региона: {region.get('owner')}; исконная держава: {region.get('native_power')}.","GOLD")
        print("\n  G. Купить/изменить римский гарнизон" if roman else "\n  Римских городов для размещения гарнизона нет.")
        print("  Q. Назад")
        pick=ui.choice("\n  Выбор: ",["G","Q"] if roman else ["Q"])
        if pick=="Q": return
        ui.screen(); ui.header("PRAESIDIUM","🛡",f"{province_name} — покупка гарнизона")
        for idx,name in enumerate(roman,1): print(f"  {idx}. {name}")
        valid=[str(i) for i in range(1,len(roman)+1)]+["Q"]; cpick=ui.choice("\n  Город: ",valid)
        if cpick=="Q": continue
        city=roman[int(cpick)-1]
        if world_module is None or not hasattr(world_module,"roman_garrison_cost") or not hasattr(world_module,"buy_roman_garrison"):
            ui.info("Модуль гарнизонов недоступен.","RED"); ui.pause(); continue
        print("\n  0. Убрать постоянный гарнизон")
        for tier in (1,2,3):
            try: cost=world_module.roman_garrison_cost(player,tier,ctx)
            except Exception: cost=0
            row=getattr(world_module,"GARRISON_TIERS",{}).get(tier,{})
            print(f"  {tier}. {row.get('name','Гарнизон')} — сила {row.get('strength',0)}, полная стоимость {cost}")
        tpick=ui.choice("\n  Уровень: ",["0","1","2","3"])
        result=world_module.buy_roman_garrison(player,province_name,city,int(tpick),ctx)
        if result.get("ok"):
            ui.info(f"Гарнизон изменён. Уплачено: {result.get('paid',0)}; возврат: {result.get('refund',0)}; золото Рима: {getattr(player,'gold',0)}.","GREEN")
        else:
            ui.info(f"Не удалось разместить гарнизон: {result.get('reason')}; требуется {result.get('need',0)} золота.","RED")
        ui.pause()
