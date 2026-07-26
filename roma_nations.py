#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — GENTES ET REGNA 4.0.

Политические профили всех 44 регионов provinces.lua. География и список
городов остаются в Lua; этот модуль описывает державу, которая является
исходным политическим центром региона: строй, титул правителя, культуру,
военную традицию, AI-профиль и национальный ростер.

Шесть старых ключей (carthage, numidia, pergamon, parthia, egypt, gauls)
сохранены для совместимости со старыми дипломатическими сейвами.
"""
from __future__ import annotations

import copy
import re
from typing import Any

MODULE_VERSION = "4.0.0-regiones-44"
SCHEMA_VERSION = 2

try:
    import roma_world_regions as WORLD_REGIONS
except Exception:
    WORLD_REGIONS = None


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


def _slug(name: str) -> str:
    if WORLD_REGIONS is not None and hasattr(WORLD_REGIONS, "region_key"):
        try: return str(WORLD_REGIONS.region_key(name))
        except Exception: pass
    legacy = {"Carthago":"carthage", "Numidia":"numidia", "Aegyptus":"egypt", "Gallia":"gauls", "Asia Minor":"pergamon", "Mesopotamia":"parthia"}
    if name in legacy: return legacy[name]
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


# name, capital, polity name, government, ruler title, culture, military archetype, wealth, naval
REGION_BLUEPRINTS = [
    ("Latium","Roma","Латинский союз","городская республика","первый магистрат","italic","italic",62,55),
    ("Campania","Capua","Кампанская лига","союз городов","архонт союза","italic","italic",67,60),
    ("Etruria","Veii","Этрусская лига","аристократическая лига","лукумон","italic","italic",72,52),
    ("Umbria","Spoletium","Умбрийский союз","федерация общин","верховный магистрат","italic","italic",56,15),
    ("Samnium","Bovianum","Самнитская федерация","племенная федерация","меддикс тутикус","italic","italic",51,5),
    ("Apulia","Brundisium","Апулийский союз","союз городов и племён","верховный магистрат","italic","italic",58,62),
    ("Bruttium","Rhegium","Бруттийская лига","племенная лига","архонт","greek","italic",53,60),
    ("Liguria","Genua","Лигурийская конфедерация","племенная конфедерация","верховный вождь","celtic","gallic",46,45),
    ("Gallia","Lugdunum","Галльская конфедерация","союз племён","верховный вождь","celtic","gallic",48,12),
    ("Gallia Narbonensis","Massilia","Массалийско-нарбонская лига","союз полисов и племён","архонт союза","greek","hellenistic",68,72),
    ("Aquitania","Burdigala","Аквитанская конфедерация","племенная конфедерация","верховный вождь","celtic","gallic",45,28),
    ("Belgica","Durocortorum","Белгская конфедерация","военный союз племён","военный вождь","celtic","gallic",47,18),
    ("Germania Inferior","Colonia Agrippina","Нижнерейнский союз","племенной союз","герцог-вождь","germanic","germanic",43,12),
    ("Germania Superior","Argentoratum","Верхнерейнский союз","племенной союз","герцог-вождь","germanic","germanic",42,4),
    ("Magna Germania","Teutoburgium","Германская конфедерация","племенная конфедерация","верховный военный вождь","germanic","germanic",39,0),
    ("Hispania","Tarraco","Кельтиберская конфедерация","союз общин","верховный вождь","iberian","iberian",58,46),
    ("Lusitania","Emerita Augusta","Лузитанский союз","военная конфедерация","военный вождь","iberian","iberian",43,25),
    ("Baetica","Corduba","Турдетанская лига","городская лига","первый магистрат","iberian","iberian",75,58),
    ("Britannia","Londinium","Бриттская конфедерация","союз царств и племён","верховный вождь","celtic","british",48,48),
    ("Caledonia","Trimontium","Каледонская конфедерация","племенная конфедерация","верховный вождь","celtic","british",35,20),
    ("Hibernia","Eblana","Гибернийские туаты","союз туатов","верховный король","celtic","british",34,28),
    ("Sicilia","Syracusae","Сиракузская лига","эллинистическая городская лига","стратег-автократор","greek","hellenistic",73,82),
    ("Sardinia et Corsica","Caralis","Сардинско-корсиканская конфедерация","островная конфедерация","верховный вождь","celtic","iberian",46,55),
    ("Carthago","Carthago","Карфаген","торговая олигархия","суффет","punic","punic",92,100),
    ("Numidia","Cirta","Нумидийское царство","конное царство","царь","african","numidian",60,10),
    ("Mauretania","Caesarea Mauretaniae","Мавретанское царство","царская монархия","царь","african","numidian",55,42),
    ("Cyrenaica","Cyrene","Киренская лига","эллинистическая лига","стратег","greek","hellenistic",69,63),
    ("Aegyptus","Alexandria","Птолемеевский Египет","дворцовая монархия","фараон","egyptian","egyptian",96,82),
    ("Macedonia","Pella","Македонское царство","эллинистическая монархия","царь","greek","hellenistic",72,55),
    ("Achaea","Athenae","Ахейская лига","федерация полисов","стратег","greek","hellenistic",77,66),
    ("Epirus","Ambracia","Эпирское царство","молоссская монархия","царь","greek","hellenistic",49,40),
    ("Illyricum","Salona","Иллирийская конфедерация","племенно-царский союз","царь","celtic","illyrian",50,66),
    ("Thracia","Byzantium","Фракийское царство","племенная монархия","царь","greek","thracian",62,58),
    ("Dacia","Sarmizegetusa","Дакийское царство","военная монархия","царь","celtic","dacian",52,0),
    ("Asia Minor","Ephesus","Пергамское царство","эллинистическая монархия","царь","greek","hellenistic",88,70),
    ("Bithynia","Nicomedia","Вифинское царство","эллинистическая монархия","царь","greek","hellenistic",67,68),
    ("Galatia","Ancyra","Галатская тетрархия","аристократическая тетрархия","тетрарх","celtic","gallic",54,4),
    ("Cappadocia","Caesarea Mazaca","Каппадокийское царство","эллинистическая монархия","царь","greek","anatolian",61,0),
    ("Pontus","Amaseia","Понтийское царство","эллинистическая монархия","царь","greek","anatolian",68,74),
    ("Cilicia","Tarsus","Киликийская держава","городско-династический союз","династ","greek","anatolian",65,76),
    ("Syria","Antiochia","Сирийское царство","эллинистическая монархия","царь","greek","hellenistic",78,70),
    ("Judaea","Jerusalem","Иудея","теократическая этнархия","этнарх и первосвященник","judaean","judaean",57,20),
    ("Armenia","Artaxata","Армянское царство","аристократическая монархия","царь царей","eastern","armenian",66,2),
    ("Mesopotamia","Ctesiphon","Парфянская держава","аристократическая конная монархия","царь царей","eastern","parthian",86,3),
]

ARCHETYPE_UNITS: dict[str, list[dict[str, Any]]] = {
    "italic": [
        {"id":"heavy_spears","name":"Тяжёлая италийская пехота","class":"тяжёлая пехота","attack":15,"defense":17,"mobility":7,"cost":13,"trait":"стойкий строй"},
        {"id":"italian_levy","name":"Городское ополчение","class":"ополчение","attack":10,"defense":12,"mobility":8,"cost":7,"trait":"дешёвое пополнение"},
        {"id":"italian_horse","name":"Италийская конница","class":"средняя конница","attack":14,"defense":10,"mobility":16,"cost":12,"trait":"фланговый удар"},
    ],
    "gallic": [
        {"id":"warband","name":"Дружины знати","class":"тяжёлая пехота","attack":19,"defense":12,"mobility":10,"cost":15,"trait":"яростный натиск"},
        {"id":"levy","name":"Племенное ополчение","class":"ополчение","attack":12,"defense":10,"mobility":10,"cost":7,"trait":"массовость"},
        {"id":"cavalry","name":"Кельтская конница","class":"средняя конница","attack":16,"defense":10,"mobility":18,"cost":13,"trait":"обход фланга"},
    ],
    "british": [
        {"id":"warband","name":"Бриттские дружины","class":"пехота","attack":17,"defense":11,"mobility":11,"cost":12,"trait":"засадная война"},
        {"id":"chariots","name":"Боевые колесницы","class":"лёгкая конница","attack":16,"defense":8,"mobility":22,"cost":14,"trait":"налёт и отход"},
        {"id":"levy","name":"Племенное ополчение","class":"ополчение","attack":11,"defense":10,"mobility":10,"cost":7,"trait":"массовость"},
    ],
    "germanic": [
        {"id":"comitatus","name":"Дружина вождя","class":"тяжёлая пехота","attack":20,"defense":12,"mobility":11,"cost":15,"trait":"высокая мораль"},
        {"id":"spears","name":"Племенные копейщики","class":"пехота","attack":13,"defense":14,"mobility":10,"cost":8,"trait":"лесной бой"},
        {"id":"scouts","name":"Лесные разведчики","class":"разведка","attack":10,"defense":8,"mobility":20,"cost":6,"trait":"засады"},
    ],
    "iberian": [
        {"id":"scutarii","name":"Скутарии","class":"линейная пехота","attack":16,"defense":15,"mobility":10,"cost":12,"trait":"гибкий строй"},
        {"id":"caetrati","name":"Цетраты","class":"лёгкая пехота","attack":13,"defense":9,"mobility":16,"cost":8,"trait":"метательные копья"},
        {"id":"iberian_horse","name":"Иберийская конница","class":"лёгкая конница","attack":15,"defense":9,"mobility":19,"cost":11,"trait":"быстрый рейд"},
    ],
    "hellenistic": [
        {"id":"phalanx","name":"Фаланга сариссофоров","class":"сариссофоры","attack":17,"defense":20,"mobility":5,"cost":15,"trait":"непробиваемый фронт"},
        {"id":"peltasts","name":"Пельтасты","class":"лёгкая пехота","attack":13,"defense":10,"mobility":15,"cost":8,"trait":"экран и метательные копья"},
        {"id":"cavalry","name":"Эллинистическая конница","class":"средняя конница","attack":16,"defense":12,"mobility":16,"cost":13,"trait":"фланговое прикрытие"},
        {"id":"engineers","name":"Царские инженеры","class":"осадные части","attack":12,"defense":12,"mobility":5,"cost":15,"trait":"осадное дело"},
    ],
    "punic": [
        {"id":"sacred_band","name":"Священный отряд","class":"тяжёлая пехота","attack":18,"defense":19,"mobility":5,"cost":18,"trait":"не отступает при высокой морали"},
        {"id":"liby_phoenician","name":"Ливийско-финикийская пехота","class":"линейная пехота","attack":14,"defense":15,"mobility":6,"cost":11,"trait":"строй и дисциплина"},
        {"id":"numidian_horse","name":"Нумидийские всадники","class":"лёгкая конница","attack":13,"defense":7,"mobility":20,"cost":10,"trait":"изматывающие налёты"},
        {"id":"war_elephants","name":"Боевые слоны","class":"ударные звери","attack":22,"defense":9,"mobility":7,"cost":22,"trait":"шок против пехоты"},
        {"id":"quinquereme","name":"Пуническая квинкверема","class":"флот","attack":20,"defense":17,"mobility":15,"cost":20,"trait":"морское превосходство"},
    ],
    "numidian": [
        {"id":"riders","name":"Нумидийские всадники","class":"лёгкая конница","attack":15,"defense":7,"mobility":23,"cost":9,"trait":"круговой обстрел"},
        {"id":"royal_guard","name":"Царская конная дружина","class":"ударная конница","attack":19,"defense":13,"mobility":18,"cost":17,"trait":"решающая погоня"},
        {"id":"scouts","name":"Пустынные разведчики","class":"разведка","attack":9,"defense":8,"mobility":25,"cost":7,"trait":"засады и разведка"},
        {"id":"spears","name":"Племенные копейщики","class":"лёгкая пехота","attack":10,"defense":12,"mobility":10,"cost":7,"trait":"дешёвое ополчение"},
    ],
    "egyptian": [
        {"id":"machimoi","name":"Махимои","class":"египетская пехота","attack":13,"defense":15,"mobility":7,"cost":10,"trait":"стойкость на своей земле"},
        {"id":"cleruch_cavalry","name":"Клерухическая конница","class":"средняя конница","attack":15,"defense":12,"mobility":15,"cost":13,"trait":"землевладельческая элита"},
        {"id":"agema","name":"Царская агема","class":"гвардия","attack":20,"defense":19,"mobility":8,"cost":20,"trait":"дворцовая дисциплина"},
        {"id":"nile_fleet","name":"Нильская эскадра","class":"флот","attack":16,"defense":18,"mobility":13,"cost":16,"trait":"оборона дельты"},
    ],
    "parthian": [
        {"id":"horse_archers","name":"Конные лучники","class":"стрелковая конница","attack":17,"defense":8,"mobility":23,"cost":12,"trait":"парфянский выстрел"},
        {"id":"cataphracts","name":"Катафракты","class":"сверхтяжёлая конница","attack":24,"defense":19,"mobility":13,"cost":24,"trait":"сокрушительный таран"},
        {"id":"noble_retinue","name":"Дружина азатов","class":"тяжёлая конница","attack":20,"defense":16,"mobility":16,"cost":19,"trait":"высокая стойкость"},
        {"id":"eastern_spears","name":"Восточные копейщики","class":"гарнизон","attack":10,"defense":15,"mobility":7,"cost":8,"trait":"удерживает города"},
    ],
    "armenian": [
        {"id":"cataphracts","name":"Армянские катафрактарии","class":"тяжёлая конница","attack":22,"defense":18,"mobility":14,"cost":21,"trait":"удар знати"},
        {"id":"horse_archers","name":"Конные лучники","class":"стрелковая конница","attack":16,"defense":8,"mobility":21,"cost":11,"trait":"манёвренная стрельба"},
        {"id":"mountain_spears","name":"Горные копейщики","class":"пехота","attack":13,"defense":16,"mobility":9,"cost":10,"trait":"горная оборона"},
    ],
    "judaean": [
        {"id":"levy","name":"Иудейское ополчение","class":"пехота","attack":12,"defense":14,"mobility":9,"cost":8,"trait":"оборона земли"},
        {"id":"guards","name":"Храмовая стража","class":"гвардия","attack":15,"defense":18,"mobility":7,"cost":14,"trait":"высокая стойкость"},
        {"id":"slingers","name":"Пращники Иудеи","class":"лёгкая пехота","attack":12,"defense":8,"mobility":15,"cost":7,"trait":"дальний бой"},
    ],
    "anatolian": [
        {"id":"spears","name":"Анатолийская тяжёлая пехота","class":"пехота","attack":15,"defense":17,"mobility":7,"cost":12,"trait":"горный фронт"},
        {"id":"cavalry","name":"Каппадокийская конница","class":"средняя конница","attack":17,"defense":12,"mobility":18,"cost":14,"trait":"быстрый манёвр"},
        {"id":"archers","name":"Восточные лучники","class":"лёгкая пехота","attack":14,"defense":8,"mobility":14,"cost":9,"trait":"дистанционный бой"},
    ],
    "thracian": [
        {"id":"peltasts","name":"Фракийские пельтасты","class":"лёгкая пехота","attack":16,"defense":9,"mobility":17,"cost":10,"trait":"удар из пересечённой местности"},
        {"id":"nobles","name":"Фракийская знать","class":"средняя конница","attack":17,"defense":11,"mobility":17,"cost":13,"trait":"фланговый удар"},
        {"id":"spears","name":"Племенные копейщики","class":"пехота","attack":12,"defense":14,"mobility":10,"cost":8,"trait":"стойкость"},
    ],
    "dacian": [
        {"id":"falx","name":"Воины с фальксами","class":"тяжёлая пехота","attack":20,"defense":11,"mobility":10,"cost":15,"trait":"прорыв тяжёлого строя"},
        {"id":"spears","name":"Дакийские копейщики","class":"пехота","attack":13,"defense":15,"mobility":10,"cost":9,"trait":"горная оборона"},
        {"id":"horse","name":"Дакийская конница","class":"лёгкая конница","attack":14,"defense":9,"mobility":18,"cost":10,"trait":"рейды"},
    ],
    "illyrian": [
        {"id":"raiders","name":"Иллирийские дружины","class":"лёгкая пехота","attack":15,"defense":11,"mobility":16,"cost":9,"trait":"рейды"},
        {"id":"spears","name":"Иллирийские копейщики","class":"пехота","attack":13,"defense":15,"mobility":10,"cost":9,"trait":"горная оборона"},
        {"id":"liburnians","name":"Либурнская эскадра","class":"флот","attack":15,"defense":12,"mobility":22,"cost":14,"trait":"морской перехват"},
    ],
}


def _fallback_units(archetype: str) -> list[dict]:
    return copy.deepcopy(ARCHETYPE_UNITS.get(archetype, ARCHETYPE_UNITS["hellenistic"]))


def _make_nation(row: tuple) -> dict:
    region, capital, name, government, title, culture, archetype, wealth, naval = row
    key = _slug(region)
    units = _fallback_units(archetype)
    if naval >= 45 and not any("флот" in str(u.get("class", "")).lower() for u in units):
        units.append({"id":"regional_fleet","name":f"Флот державы {name}","class":"флот","attack":14 + naval//20,"defense":12 + naval//25,"mobility":14 + naval//18,"cost":14,"trait":"региональная морская традиция"})
    army_bias = 1.15 if archetype in {"gallic","germanic","dacian","parthian","armenian"} else 1.0
    science = 88 if culture == "greek" else 72 if culture in {"egyptian","eastern","judaean"} else 48
    faith = 88 if culture in {"judaean","egyptian","celtic","germanic"} else 62
    religion = "judaism" if region == "Judaea" else "paganism"
    return {
        "key": key, "region": region, "name": name, "demonym": name.lower(), "government": government,
        "ruler_title": title, "capital": capital, "color": "CYAN", "icon": "🌍", "culture": culture,
        "military_archetype": archetype,
        "identity": f"Политический центр региона {region}; строй: {government}.",
        "war_doctrine": {
            "gallic":"Засады, быстрый натиск и массовое ополчение.", "germanic":"Дружины, лесная война и внезапный удар.",
            "british":"Колесницы, рейды и оборона острова.", "iberian":"Манёвренная пехота, засады и конница.",
            "punic":"Флот, наёмники, обходы и истощение.", "numidian":"Конные рейды и отказ от тяжёлой фронтальной войны.",
            "egyptian":"Крепости, зерновые резервы и поддержка флота.", "parthian":"Стратегическая глубина, конные лучники и катафракты.",
            "armenian":"Тяжёлая конница и горная оборона.", "hellenistic":"Фаланга, инженеры и методичная осада.",
            "anatolian":"Смешанная армия горной пехоты и конницы.", "judaean":"Упорная оборона городов и мобилизация общин.",
            "italic":"Дисциплинированная тяжёлая пехота и городское ополчение.", "thracian":"Пельтасты, конница и война в пересечённой местности.",
            "dacian":"Агрессивная тяжёлая пехота и горная оборона.", "illyrian":"Рейды, горная война и быстрые морские силы.",
        }.get(archetype, "Смешанная региональная война."),
        "exclusive_goods": [],
        "trade_bonus": f"Торговые связи региона {region}.",
        "alliance_bonus": f"Союзные контингенты державы {name}.",
        "marriage_bonus": f"Династическая связь с правящим домом державы {name}.",
        "client_bonus": f"Клиентская администрация региона {region}.",
        "modifiers": {"regional_influence": max(2, wealth // 12), "military_support": int(round((army_bias - 1.0) * 100))},
        "units": units,
        "ai_profile": {
            "wealth": wealth, "population": max(35, min(100, 48 + wealth//2)), "naval": naval, "science": science, "faith": faith,
            "religion": religion,
            "tech": {"economic": 0.8 + wealth/160, "military": army_bias, "civil": 0.8 + science/180, "naval": max(0.1, naval/70)},
            "budget": {"army": 0.34, "navy": 0.10 if naval >= 40 else 0.02, "science": 0.14, "faith": 0.10, "infrastructure": 0.32 if naval >= 40 else 0.40},
            "army_prefix": f"Exercitus {region}", "fleet_name": f"Classis {region}",
        },
    }


NATIONS: dict[str, dict[str, Any]] = {_make_nation(row)["key"]: _make_nation(row) for row in REGION_BLUEPRINTS}
REGION_TO_POWER = {nation["region"]: key for key, nation in NATIONS.items()}
POWER_TO_REGION = {key: nation["region"] for key, nation in NATIONS.items()}
ALIASES = {
    "carthago":"carthage", "numidia":"numidia", "aegyptus":"egypt", "gallia":"gauls",
    "asia minor":"pergamon", "mesopotamia":"parthia",
}


def resolve_power_key(key: str) -> str:
    raw = str(key or "").strip()
    if raw in NATIONS: return raw
    if raw in REGION_TO_POWER: return REGION_TO_POWER[raw]
    lower = raw.lower()
    if lower in ALIASES: return ALIASES[lower]
    return _slug(raw)


def get_nation(key: str) -> dict:
    resolved = resolve_power_key(key)
    return copy.deepcopy(NATIONS.get(resolved, {"key": resolved, "region": str(key), "name": str(key), "capital": str(key), "government":"местная держава", "ruler_title":"правитель", "culture":"greek", "military_archetype":"hellenistic", "units": _fallback_units("hellenistic"), "modifiers": {}, "ai_profile": {}}))


def get_roster(key: str) -> list[dict]: return copy.deepcopy(_list(get_nation(key).get("units")))
def unit_by_id(power_key: str, unit_id: str) -> dict: return next((copy.deepcopy(u) for u in get_roster(power_key) if str(u.get("id")) == str(unit_id)), {})
def power_for_region(region: str) -> str: return REGION_TO_POWER.get(str(region), _slug(str(region)))
def region_for_power(power: str) -> str: return POWER_TO_REGION.get(resolve_power_key(power), str(power))


def _resource_state(player: Any, ctx: dict) -> dict | None:
    module = ctx.get("RESOURCE_ECONOMY")
    if module is not None and hasattr(module, "ensure_state"):
        try: return module.ensure_state(player, ctx)
        except Exception: return None
    value = getattr(player, "resource_economy", None)
    return value if isinstance(value, dict) else None


def add_resource(player: Any, ctx: dict | None, resource: str, amount: float) -> float:
    state = _resource_state(player, _ctx(ctx))
    if state is not None and isinstance(state.get("stockpiles"), dict):
        state["stockpiles"][resource] = float(state["stockpiles"].get(resource, 0.0)) + float(amount); return float(amount)
    return 0.0


def remove_resource(player: Any, ctx: dict | None, resource: str, amount: float) -> bool:
    state = _resource_state(player, _ctx(ctx))
    if state is not None and isinstance(state.get("stockpiles"), dict):
        stock = float(state["stockpiles"].get(resource, 0.0))
        if stock + 1e-9 < amount: return False
        state["stockpiles"][resource] = max(0.0, stock - amount); return True
    return False


def _ensure_diplomacy_rows(player: Any) -> None:
    diplomacy = getattr(player, "diplomacy", None)
    if not isinstance(diplomacy, dict): diplomacy = {}; player.diplomacy = diplomacy
    for key, nation in NATIONS.items():
        row = diplomacy.get(key) if isinstance(diplomacy.get(key), dict) else {}
        wealth = _i(_dict(nation.get("ai_profile")).get("wealth", 50), 50)
        strength = max(2, min(10, 3 + wealth // 15))
        row.setdefault("name", nation["name"]); row.setdefault("disposition", 50); row.setdefault("strength", strength)
        row.setdefault("alliance", False); row.setdefault("tribute", 0); row.setdefault("hostage_exchanged", False); row.setdefault("married", False); row.setdefault("trade_pact", False)
        row.setdefault("trust", max(0, _i(row.get("disposition", 50), 50) - 8)); row.setdefault("tension", 20); row.setdefault("intel", 15)
        row.setdefault("client", False); row.setdefault("at_war", False); row.setdefault("non_aggression", False)
        diplomacy[key] = row


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    _ensure_diplomacy_rows(player)
    state = getattr(player, "nation_system", None)
    if not isinstance(state, dict): state = {}; player.nation_system = state
    state.setdefault("schema", SCHEMA_VERSION); state.setdefault("version", MODULE_VERSION); state.setdefault("powers", {}); state.setdefault("modifiers", {}); state.setdefault("history", []); state.setdefault("last_tick_turn", 0)
    for key, nation in NATIONS.items():
        row = state["powers"].get(key) if isinstance(state["powers"].get(key), dict) else {}
        row.setdefault("known", True); row.setdefault("unique_benefits_unlocked", []); row.setdefault("trade_turns", 0); row.setdefault("alliance_turns", 0); row.setdefault("marriage_turns", 0); row.setdefault("client_turns", 0); row.setdefault("wars_fought", 0); row.setdefault("units_encountered", [])
        row["name"] = nation["name"]; row["region"] = nation["region"]
        state["powers"][key] = row
    state["history"] = [x for x in _list(state.get("history")) if isinstance(x, dict)][-240:]
    state["schema"] = SCHEMA_VERSION; state["version"] = MODULE_VERSION
    player.nation_system = state
    return state


def _rebuild_modifiers(player: Any, state: dict) -> None:
    diplomacy = _dict(getattr(player, "diplomacy", {})); totals: dict[str, int] = {}; sources: dict[str, list[str]] = {}
    for key, nation in NATIONS.items():
        row = _dict(diplomacy.get(key)); levels = []
        if row.get("trade_pact"): levels.append(("trade", 0.35))
        if row.get("alliance"): levels.append(("alliance", 0.65))
        if row.get("married"): levels.append(("marriage", 0.80))
        if row.get("client"): levels.append(("client", 1.00))
        for relation, factor in levels:
            for name, value in _dict(nation.get("modifiers")).items():
                gain = int(round(float(value) * factor)); totals[name] = totals.get(name, 0) + gain; sources.setdefault(name, []).append(f"{nation['name']} ({relation}) +{gain}")
    state["modifiers"] = totals; state["modifier_sources"] = sources


def get_modifier(player: Any, name: str, default: int = 0) -> int:
    state = ensure_state(player); _rebuild_modifiers(player, state); return _i(_dict(state.get("modifiers")).get(name, default), default)


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    state = ensure_state(player, ctx); turn = _i(getattr(player, "turn", 1), 1)
    if _i(state.get("last_tick_turn", 0), 0) >= turn: return state
    state["last_tick_turn"] = turn
    for key in NATIONS:
        p = state["powers"][key]; row = _dict(getattr(player, "diplomacy", {}).get(key))
        if row.get("trade_pact"): p["trade_turns"] = _i(p.get("trade_turns", 0), 0) + 1
        if row.get("alliance"): p["alliance_turns"] = _i(p.get("alliance_turns", 0), 0) + 1
        if row.get("married"): p["marriage_turns"] = _i(p.get("marriage_turns", 0), 0) + 1
        if row.get("client"): p["client_turns"] = _i(p.get("client_turns", 0), 0) + 1
    _rebuild_modifiers(player, state)
    return state


def open_menu(player: Any, ctx: dict | None = None) -> None:
    # Тяжёлый UI остаётся в Res Publica Orbis. Этот entrypoint сохраняет контракт.
    context = _ctx(ctx); facade = context.get("WORLD_POLITICS")
    if facade is not None and hasattr(facade, "open_menu"):
        facade.open_menu(player, context, start_section="dossiers"); return
    ensure_state(player, context)
    print(f"\nGENTES ET REGNA {MODULE_VERSION}: держав {len(NATIONS)}")
    for key, nation in NATIONS.items():
        print(f"  • {nation['name']} [{key}] — {nation['government']}; столица {nation['capital']}")
