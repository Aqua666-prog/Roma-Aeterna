#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — PRINCIPES ET DOMUS.

Правители, династии и наследники иностранных держав. Первый пакет создаёт
стабильных персонажей для всех держав карты и даёт единый API для войны,
дипломатии и будущих событий. Полная политика наследования/переворотов будет
расширяться отдельными цепочками, но состояние уже совместимо с save/load.
"""
from __future__ import annotations

import hashlib
import random
import uuid
from typing import Any

MODULE_VERSION = "1.1.0-principes-domus-dynastic-roster"
SCHEMA_VERSION = 2
MAX_HISTORY = 300

STATUS_VALUES = {
    "ruling", "captive", "deposed", "client", "exiled",
    "triumph_captive", "executed", "dead",
}

# Исторические фигуры используются там, где соответствие надёжно и полезно
# для игрового старта около 700 AUC. Остальные державы получают процедурного
# правителя из культурного пула и помечаются historical=False.
HISTORICAL_STARTERS: dict[str, dict[str, Any]] = {
    "numidia": {"name": "Юба I", "sex": "male", "age": 31, "historical": True, "dynasty": "Нумидийский царский дом"},
    "egypt": {"name": "Птолемей XII Авлет", "sex": "male", "age": 55, "historical": True, "dynasty": "Птолемеи"},
    "cappadocia": {"name": "Ариобарзан II Филопатор", "sex": "male", "age": 39, "historical": True, "dynasty": "Ариобарзаниды"},
    "pontus": {"name": "Фарнак II", "sex": "male", "age": 35, "historical": True, "dynasty": "Митридатиды"},
    "judaea": {"name": "Гиркан II", "sex": "male", "age": 49, "historical": True, "dynasty": "Хасмонеи"},
    "armenia": {"name": "Артавазд II", "sex": "male", "age": 35, "historical": True, "dynasty": "Арташесиды"},
    "parthia": {"name": "Ород II", "sex": "male", "age": 37, "historical": True, "dynasty": "Аршакиды"},
    "britannia": {"name": "Кассивелаун", "sex": "male", "age": 43, "historical": True, "dynasty": "Дом Кассивелауна"},
}

NAME_POOLS = {
    "italic": {
        "male": ["Марций", "Вибий", "Нумерий", "Тит Статий", "Паквий", "Гай Понтий"],
        "female": ["Вибия", "Статия", "Паквия", "Гавия", "Герия", "Нумерия"],
    },
    "greek": {
        "male": ["Никандр", "Деметрий", "Менандр", "Аристоник", "Филон", "Дионисий"],
        "female": ["Стратоника", "Лаодика", "Береника", "Фила", "Никая", "Аристоника"],
    },
    "celtic": {
        "male": ["Луктерий", "Критогнат", "Веркассивеллаун", "Коммий", "Тасгетий", "Думнориг"],
        "female": ["Картимандуя", "Боудикка", "Эппонина", "Камма", "Адобогиона", "Ригантона"],
    },
    "germanic": {
        "male": ["Сегимер", "Ингвиомер", "Ариовист", "Сегест", "Катумер", "Маллованд"],
        "female": ["Туснельда", "Ганна", "Веледа", "Альбруна", "Сигруна", "Хильда"],
    },
    "iberian": {
        "male": ["Тангин", "Каукен", "Олиник", "Корокотта", "Вириат", "Балк"],
        "female": ["Химилька", "Турета", "Илергета", "Кауцена", "Лусана", "Астурия"],
    },
    "punic": {
        "male": ["Ганнон", "Гискон", "Магон", "Бомилькар", "Адгербал", "Гасдрубал"],
        "female": ["Софонисба", "Саламбо", "Элисса", "Абибаал", "Танитбаал", "Астарта"],
    },
    "african": {
        "male": ["Иемпсал", "Мастанабал", "Бокх", "Богуд", "Нарава", "Массив"],
        "female": ["Эвноя", "Софонисба", "Мастения", "Тинисса", "Кира", "Нумидия"],
    },
    "egyptian": {
        "male": ["Птолемей", "Пасер", "Петосирис", "Диоскурид", "Ахилла", "Сосибий"],
        "female": ["Клеопатра", "Береника", "Арсиноя", "Теа", "Хариклея", "Таос"],
    },
    "eastern": {
        "male": ["Митридат", "Ород", "Готарз", "Артабан", "Тигран", "Вардан"],
        "female": ["Родогуна", "Муса", "Лаодика", "Эринна", "Пифодорида", "Эрато"],
    },
    "judaean": {
        "male": ["Гиркан", "Аристобул", "Антигон", "Ионафан", "Маттафия", "Александр"],
        "female": ["Александра", "Мариамна", "Саломея", "Береника", "Кипра", "Шломцион"],
    },
}


def _i(value: Any, default: int = 0, low: int | None = None, high: int | None = None) -> int:
    try: value = int(round(float(value)))
    except (TypeError, ValueError, OverflowError): value = default
    if low is not None: value = max(low, value)
    if high is not None: value = min(high, value)
    return value


def _clamp(value: Any, low: int = 0, high: int = 100, default: int = 0) -> int:
    return _i(value, default, low, high)


def _list(value: Any) -> list: return value if isinstance(value, list) else []
def _dict(value: Any) -> dict: return value if isinstance(value, dict) else {}
def _ctx(ctx: dict | None) -> dict: return ctx if isinstance(ctx, dict) else {}


def _stable(*parts: Any, modulo: int = 100) -> int:
    raw = "|".join(str(x) for x in parts).encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:12], 16) % max(1, modulo)


def _nation_module(ctx: dict) -> Any:
    module = ctx.get("NATIONS")
    if module is not None: return module
    try:
        import roma_nations as module  # type: ignore
        return module
    except Exception:
        return None


def _nation(ctx: dict, key: str) -> dict:
    module = _nation_module(ctx)
    if module is not None and hasattr(module, "get_nation"):
        try: return _dict(module.get_nation(key))
        except Exception: pass
    return {"key": key, "name": key, "government": "местная держава", "ruler_title": "правитель", "culture": "greek"}


def _culture(nation: dict) -> str:
    value = str(nation.get("culture") or nation.get("military_archetype") or "greek")
    aliases = {
        "hellenistic": "greek", "thracian": "greek", "dacian": "celtic",
        "british": "celtic", "gallic": "celtic", "numidian": "african",
        "parthian": "eastern", "armenian": "eastern", "anatolian": "greek",
    }
    return aliases.get(value, value if value in NAME_POOLS else "greek")


def _sex_for(key: str, nation: dict) -> str:
    government = str(nation.get("government", "")).lower()
    female_weight = 28 if any(w in government for w in ("цар", "монарх", "династ")) else 20 if any(w in government for w in ("плем", "союз", "конфедера")) else 12
    return "female" if _stable(key, "sex", modulo=100) < female_weight else "male"


def _procedural_name(key: str, nation: dict, sex: str) -> str:
    pool = NAME_POOLS[_culture(nation)][sex]
    return pool[_stable(key, "name", modulo=len(pool))]


def _make_person(key: str, nation: dict, turn: int, *, heir: bool = False, sex: str | None = None) -> dict:
    base = HISTORICAL_STARTERS.get(key) if not heir else None
    if base:
        sex = str(base.get("sex", "male")); name = str(base.get("name")); age = _i(base.get("age", 40), 40, 16, 90); historical = True; dynasty = str(base.get("dynasty", nation.get("name", key)))
    else:
        sex = sex or _sex_for(key + (":heir" if heir else ""), nation)
        name = _procedural_name(key + (":heir" if heir else ""), nation, sex)
        age = 16 + _stable(key, "age", "heir" if heir else "ruler", modulo=30 if heir else 42)
        if heir: age = min(age, 34)
        historical = False
        dynasty = str(nation.get("dynasty_name") or f"Дом {name.split()[0]}")
    seed = key + (":heir" if heir else ":ruler")
    martial = 38 + _stable(seed, "martial", modulo=55)
    diplomacy = 38 + _stable(seed, "diplomacy", modulo=55)
    stewardship = 38 + _stable(seed, "stewardship", modulo=55)
    intrigue = 35 + _stable(seed, "intrigue", modulo=60)
    return {
        "id": "RUL-" + uuid.uuid4().hex[:12],
        "power": key, "name": name, "sex": sex, "age": age, "historical": historical,
        "dynasty": dynasty, "title": str(nation.get("ruler_title", "правитель")),
        "status": "ruling" if not heir else "heir", "created_turn": turn,
        "martial": _clamp(martial, 0, 100, 60), "diplomacy": _clamp(diplomacy, 0, 100, 60),
        "stewardship": _clamp(stewardship, 0, 100, 60), "intrigue": _clamp(intrigue, 0, 100, 60),
        "ambition": _clamp(35 + _stable(seed, "ambition", modulo=65), 0, 100, 60),
        "courage": _clamp(35 + _stable(seed, "courage", modulo=65), 0, 100, 60),
        "cruelty": _clamp(15 + _stable(seed, "cruelty", modulo=70), 0, 100, 40),
        "honor": _clamp(30 + _stable(seed, "honor", modulo=65), 0, 100, 60),
        "legitimacy": _clamp(58 + _stable(seed, "legitimacy", modulo=35), 0, 100, 72),
        "popularity": _clamp(45 + _stable(seed, "popularity", modulo=45), 0, 100, 60),
        "elite_support": _clamp(45 + _stable(seed, "elite", modulo=45), 0, 100, 60),
        "army_support": _clamp(45 + _stable(seed, "army", modulo=45), 0, 100, 60),
        "memory": [],
    }




def _make_relative(key: str, nation: dict, dynasty: str, turn: int, token: str, sex: str, relation: str, ruler_age: int = 45) -> dict:
    seed = f"{key}:relative:{token}"
    name = _procedural_name(seed, nation, sex)
    if relation == "daughter":
        age = max(16, min(30, ruler_age - 17 - _stable(seed, "age", modulo=10)))
    else:
        age = 18 + _stable(seed, "age", modulo=18)
    person = _make_person(seed, nation, turn, sex=sex)
    person.update({
        "power": key,
        "name": name,
        "age": age,
        "historical": False,
        "dynasty": dynasty,
        "title": "династ",
        "status": "relative",
        "relation": relation,
        "married_to_rome": False,
    })
    return person


def _ensure_relatives(state: dict, key: str, nation: dict, row: dict, turn: int) -> None:
    relatives = state.setdefault("relatives", {}).setdefault(key, [])
    relatives[:] = [x for x in _list(relatives) if isinstance(x, dict) and x.get("status") not in {"dead", "executed"}][:12]
    current = _dict(row.get("current"))
    dynasty = str(current.get("dynasty") or nation.get("dynasty_name") or nation.get("name") or key)
    # Egypt gets two named Ptolemaic women; the rest use culturally appropriate,
    # persistent procedural relatives.  They are members of the *current* house.
    if key == "egypt" and not relatives:
        for name, age, relation in (("Береника IV", 23, "daughter"), ("Клеопатра VII", 16, "daughter")):
            person = _make_relative(key, nation, dynasty, turn, name, "female", relation, _i(current.get("age", 50), 50))
            person.update({"name": name, "age": age, "historical": True})
            relatives.append(person)
    if not any(str(x.get("sex")) == "female" and 16 <= _i(x.get("age", 0), 0) <= 45 and not x.get("married_to_rome") for x in relatives):
        relation = "daughter" if _i(current.get("age", 40), 40) >= 38 else "sister"
        relatives.append(_make_relative(key, nation, dynasty, turn, "female_a", "female", relation, _i(current.get("age", 40), 40)))
    if not any(str(x.get("sex")) == "male" for x in relatives):
        relatives.append(_make_relative(key, nation, dynasty, turn, "male_a", "male", "brother", _i(current.get("age", 40), 40)))


def get_marriage_candidates(player: Any, power_key: str, ctx: dict | None = None, sex: str = "female") -> list[dict]:
    state = ensure_state(player, ctx); key = str(power_key)
    row = _dict(state.get("rulers", {}).get(key)); current = _dict(row.get("current"))
    result: list[dict] = []
    def add(person: dict, role: str) -> None:
        if not person or str(person.get("sex")) != sex or person.get("married_to_rome"): return
        age = _i(person.get("age", 0), 0)
        if not 16 <= age <= 45: return
        item = dict(person); item["dynastic_role"] = role; item["source_person_id"] = person.get("id")
        result.append(item)
    if current.get("status") in {"ruling", "client"}: add(current, "sovereign")
    for heir in _list(row.get("heirs")): add(_dict(heir), "heir")
    for relative in _list(state.get("relatives", {}).get(key)): add(_dict(relative), str(relative.get("relation", "relative")))
    # Prefer named historical candidates, then heirs, then other relatives.
    order = {"sovereign": 0, "heir": 1, "daughter": 2, "sister": 3, "relative": 4}
    result.sort(key=lambda x: (0 if x.get("historical") else 1, order.get(str(x.get("dynastic_role")), 5), -_i(x.get("diplomacy", 0), 0)))
    return result


def register_roman_marriage(player: Any, power_key: str, person_id: str, ctx: dict | None = None, contract: dict | None = None) -> bool:
    state = ensure_state(player, ctx); key = str(power_key); pid = str(person_id or "")
    row = _dict(state.get("rulers", {}).get(key)); targets = []
    if isinstance(row.get("current"), dict): targets.append(row["current"])
    targets.extend(x for x in _list(row.get("heirs")) if isinstance(x, dict))
    targets.extend(x for x in _list(state.get("relatives", {}).get(key)) if isinstance(x, dict))
    target = next((x for x in targets if str(x.get("id")) == pid), None)
    if target is None: return False
    target["married_to_rome"] = True; target["roman_marriage_turn"] = _i(getattr(player, "turn", 1), 1)
    state.setdefault("roman_links", []).append({"turn": _i(getattr(player, "turn", 1), 1), "power": key, "person_id": pid, "type": "marriage", "contract": dict(contract or {})})
    state["roman_links"] = state["roman_links"][-120:]
    return True


def register_roman_child_claim(player: Any, power_key: str, child: dict, ctx: dict | None = None) -> None:
    state = ensure_state(player, ctx)
    state.setdefault("roman_links", []).append({
        "turn": _i(getattr(player, "turn", 1), 1), "power": str(power_key),
        "type": "child_claim", "child_id": child.get("id"), "child": child.get("name"),
        "strength": _i(child.get("claim_strength", 0), 0, 0, 100),
    })
    state["roman_links"] = state["roman_links"][-120:]

def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx)
    state = getattr(player, "ruler_system", None)
    if not isinstance(state, dict): state = {}; player.ruler_system = state
    state.setdefault("schema", SCHEMA_VERSION); state.setdefault("version", MODULE_VERSION)
    state.setdefault("rulers", {}); state.setdefault("dynasties", {}); state.setdefault("relatives", {}); state.setdefault("roman_links", []); state.setdefault("history", []); state.setdefault("last_tick_turn", 0)
    turn = _i(getattr(player, "turn", 1), 1)
    module = _nation_module(ctx)
    keys = list(getattr(module, "NATIONS", {}).keys()) if module is not None else []
    for key in keys:
        nation = _nation(ctx, key)
        row = state["rulers"].get(key) if isinstance(state["rulers"].get(key), dict) else None
        if row is None or row.get("status") in {"dead", "executed"}:
            ruler = _make_person(key, nation, turn)
            heir = _make_person(key, nation, turn, heir=True)
            heir["dynasty"] = ruler["dynasty"]
            state["rulers"][key] = {"current": ruler, "heirs": [heir], "former": []}
            state["dynasties"].setdefault(ruler["dynasty"], {"name": ruler["dynasty"], "power": key, "members": [ruler["id"], heir["id"]], "prestige": 50})
        else:
            row.setdefault("current", _make_person(key, nation, turn)); row.setdefault("heirs", []); row.setdefault("former", [])
            current = _dict(row.get("current")); current.setdefault("title", nation.get("ruler_title", "правитель")); current.setdefault("status", "ruling"); current.setdefault("power", key); current.setdefault("memory", [])
            if not row["heirs"]:
                heir = _make_person(key, nation, turn, heir=True); heir["dynasty"] = current.get("dynasty", heir["dynasty"]); row["heirs"] = [heir]
            row["former"] = [x for x in _list(row.get("former")) if isinstance(x, dict)][-20:]
            row["heirs"] = [x for x in _list(row.get("heirs")) if isinstance(x, dict)][:8]
        _ensure_relatives(state, key, nation, state["rulers"][key], turn)
    state["history"] = [x for x in _list(state.get("history")) if isinstance(x, dict)][-MAX_HISTORY:]
    state["roman_links"] = [x for x in _list(state.get("roman_links")) if isinstance(x, dict)][-120:]
    state["schema"] = SCHEMA_VERSION; state["version"] = MODULE_VERSION
    player.ruler_system = state
    return state


def get_ruler(player: Any, power_key: str, ctx: dict | None = None) -> dict:
    row = _dict(ensure_state(player, ctx).get("rulers", {}).get(str(power_key)))
    return _dict(row.get("current"))


def get_heirs(player: Any, power_key: str, ctx: dict | None = None) -> list[dict]:
    return [x for x in _list(_dict(ensure_state(player, ctx).get("rulers", {}).get(str(power_key))).get("heirs")) if isinstance(x, dict)]


def set_ruler_status(player: Any, power_key: str, status: str, ctx: dict | None = None, reason: str = "") -> bool:
    if status not in STATUS_VALUES: return False
    state = ensure_state(player, ctx); ruler = get_ruler(player, power_key, ctx)
    if not ruler: return False
    old = str(ruler.get("status", "ruling")); ruler["status"] = status
    item = {"turn": _i(getattr(player, "turn", 1), 1), "power": str(power_key), "ruler": ruler.get("name"), "from": old, "to": status, "reason": reason}
    state.setdefault("history", []).append(item); state["history"] = state["history"][-MAX_HISTORY:]
    ruler.setdefault("memory", []).append(item); ruler["memory"] = ruler["memory"][-60:]
    return True


def replace_ruler(player: Any, power_key: str, ctx: dict | None = None, *, reason: str = "succession") -> dict:
    state = ensure_state(player, ctx); row = _dict(state.get("rulers", {}).get(str(power_key))); old = _dict(row.get("current"))
    heirs = [x for x in _list(row.get("heirs")) if isinstance(x, dict)]
    if old:
        old["status"] = "dead" if reason == "death" else "deposed"
        row.setdefault("former", []).append(old)
    if heirs:
        new = heirs.pop(0); new["status"] = "ruling"; new["title"] = _nation(_ctx(ctx), str(power_key)).get("ruler_title", "правитель")
    else:
        new = _make_person(str(power_key), _nation(_ctx(ctx), str(power_key)), _i(getattr(player, "turn", 1), 1))
    row["current"] = new; row["heirs"] = heirs
    if not heirs:
        heir = _make_person(str(power_key), _nation(_ctx(ctx), str(power_key)), _i(getattr(player, "turn", 1), 1), heir=True); heir["dynasty"] = new.get("dynasty", heir["dynasty"]); row["heirs"] = [heir]
    return new


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    state = ensure_state(player, ctx); turn = _i(getattr(player, "turn", 1), 1)
    if _i(state.get("last_tick_turn", 0), 0) >= turn: return state
    state["last_tick_turn"] = turn
    # Один игровой ход не приравнивается автоматически к году. Старение здесь
    # намеренно очень медленное: раз в 8 ходов. Событий смерти в первом пакете нет.
    if turn % 8 == 0:
        for row in state.get("rulers", {}).values():
            if not isinstance(row, dict): continue
            current = _dict(row.get("current"))
            if current.get("status") not in {"dead", "executed"}: current["age"] = _i(current.get("age", 40), 40, 0) + 1
            for heir in _list(row.get("heirs")):
                if isinstance(heir, dict): heir["age"] = _i(heir.get("age", 18), 18, 0) + 1
        for relatives in _dict(state.get("relatives")).values():
            for person in _list(relatives):
                if isinstance(person, dict) and person.get("status") not in {"dead", "executed"}: person["age"] = _i(person.get("age", 18), 18, 0) + 1
    return state
