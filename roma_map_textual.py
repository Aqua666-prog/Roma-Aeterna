# -*- coding: utf-8 -*-
"""
roma_map_textual.py — мобильная стратегическая карта Roma Aeterna.

Дизайн «IMPERIVM INTERACTIVVM» (v5)
================================
Карта построена как трёхуровневый интерфейс современной grand strategy:

1. IMPERIUM — обзор шести театров войны на единой схеме мира;
2. THEATRUM — оперативная схема выбранного театра и кликабельные провинции;
3. PROVINCIA — полный инспектор провинции, городов, путей вторжения,
   религии, легионов и хода кампании.

Главная цель — удобство на телефоне. Для основных действий не нужны стрелки:
все театры, провинции, страницы городов и кнопки перехода нажимаются пальцем.

Публичный контракт сохранён:
    TEXTUAL_MAP_AVAILABLE : bool
    run_textual_map(player, ctx=None, caller_globals=None) -> str | None

Возвращаемые команды:
    "PROVINCE_MENU" — открыть старое меню управления провинциями;
    "2"/"5"/"D"/"6"/"M"/"N" — открыть связанное ведомство;
    None — вернуться в игру / выполнить безопасный fallback.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

log = logging.getLogger("roma.textual_map")

MAP_DESIGN_ID = "imperium-interactivum-mobile-touch-v7"

try:
    from textual.app import App, ComposeResult
    from textual.containers import Horizontal, Vertical
    try:
        from textual.containers import VerticalScroll
    except Exception:  # совместимость со старыми сборками Textual
        VerticalScroll = Vertical
    from textual.widgets import Button, Input, Static
    TEXTUAL_MAP_AVAILABLE = True
except Exception as _e:  # ImportError и особенности старых Android-сборок
    log.info("Textual-карта недоступна: %s", _e)
    TEXTUAL_MAP_AVAILABLE = False

try:
    from rich.markup import escape as _esc
except Exception:  # pragma: no cover
    def _esc(value: Any) -> str:
        return str(value).replace("[", r"\[")


# ─── Театры и география ──────────────────────────────────────────────────────

THEATRES = [
    {
        "id": "italia",
        "title": "ITALIA",
        "ru": "Италия",
        "code": "ITA",
        "subtitle": "Ядро Республики",
        "provinces": [
            "Latium", "Campania", "Etruria", "Umbria",
            "Samnium", "Apulia", "Bruttium", "Liguria",
        ],
    },
    {
        "id": "occidens",
        "title": "OCCIDENS",
        "ru": "Запад",
        "code": "WEST",
        "subtitle": "Галлия и Иберия",
        "provinces": [
            "Gallia", "Gallia Narbonensis", "Aquitania", "Belgica",
            "Hispania", "Lusitania", "Baetica",
        ],
    },
    {
        "id": "septentrio",
        "title": "SEPTENTRIO",
        "ru": "Север",
        "code": "NORTH",
        "subtitle": "Британия и Германия",
        "provinces": [
            "Germania Inferior", "Germania Superior", "Magna Germania",
            "Britannia", "Caledonia", "Hibernia",
        ],
    },
    {
        "id": "mare",
        "title": "MARE NOSTRUM",
        "ru": "Средиземноморье",
        "code": "SEA",
        "subtitle": "Острова, Африка и Египет",
        "provinces": [
            "Sicilia", "Sardinia et Corsica", "Carthago", "Numidia",
            "Mauretania", "Cyrenaica", "Aegyptus",
        ],
    },
    {
        "id": "balkani",
        "title": "GRAECIA ET BALKANI",
        "ru": "Балканы",
        "code": "BALK",
        "subtitle": "Греция и дунайский рубеж",
        "provinces": [
            "Macedonia", "Achaea", "Epirus",
            "Illyricum", "Thracia", "Dacia",
        ],
    },
    {
        "id": "oriens",
        "title": "ORIENS",
        "ru": "Восток",
        "code": "EAST",
        "subtitle": "Анатолия, Сирия и Междуречье",
        "provinces": [
            "Asia Minor", "Bithynia", "Galatia", "Cappadocia", "Pontus",
            "Cilicia", "Syria", "Judaea", "Armenia", "Mesopotamia",
        ],
    },
]

THEATRE_BY_ID = {item["id"]: item for item in THEATRES}
THEATRE_BY_PROVINCE = {
    province: item["id"]
    for item in THEATRES
    for province in item["provinces"]
}

# Короткие штабные коды. Они используются только на схеме, полные названия
# всегда остаются на кликабельных карточках и в инспекторе.
PROVINCE_CODES = {
    "Latium": "LAT", "Campania": "CAM", "Etruria": "ETR", "Umbria": "UMB",
    "Samnium": "SAM", "Apulia": "APU", "Bruttium": "BRU", "Liguria": "LIG",
    "Gallia": "GAL", "Gallia Narbonensis": "NAR", "Aquitania": "AQU", "Belgica": "BEL",
    "Hispania": "HIS", "Lusitania": "LUS", "Baetica": "BAE",
    "Germania Inferior": "GIN", "Germania Superior": "GSU", "Magna Germania": "MGE",
    "Britannia": "BRI", "Caledonia": "CAL", "Hibernia": "HIB",
    "Sicilia": "SIC", "Sardinia et Corsica": "SAR", "Carthago": "CAR",
    "Numidia": "NUM", "Mauretania": "MAU", "Cyrenaica": "CYR", "Aegyptus": "AEG",
    "Macedonia": "MAC", "Achaea": "ACH", "Epirus": "EPI", "Illyricum": "ILL",
    "Thracia": "THR", "Dacia": "DAC",
    "Asia Minor": "ASI", "Bithynia": "BIT", "Galatia": "GALa", "Cappadocia": "CAP",
    "Pontus": "PON", "Cilicia": "CIL", "Syria": "SYR", "Judaea": "JUD",
    "Armenia": "ARM", "Mesopotamia": "MES",
}

# Схемы отражают связи из provinces.lua, но остаются намеренно условными:
# это штабная tabula, а не геодезическая карта.
THEATRE_MAP_LINES = {
    "italia": [
        "          <Liguria>──<Etruria>──<Umbria>",
        "             ╲       │       ╱",
        "              <Latium>──<Campania>──<Samnium>",
        "                         ╲       ╲",
        "                          <Bruttium>──<Apulia>",
    ],
    "occidens": [
        "<Lusitania>──<Hispania>──<Gallia Narbonensis>──<Gallia>──<Belgica>",
        "     ╲          │          ╲          ╱",
        "      <Baetica>──┘           <Aquitania>",
    ],
    "septentrio": [
        "<Hibernia>──<Caledonia>──<Magna Germania>",
        "     │          │              │",
        "<Britannia>     └──<Germania Inferior>──<Germania Superior>",
    ],
    "mare": [
        "<Sardinia et Corsica>──<Sicilia>──<Carthago>────────<Aegyptus>",
        "          │                    │              ╲       │",
        "     <Mauretania>──────<Numidia>────────────<Cyrenaica>",
    ],
    "balkani": [
        "              <Dacia>──<Thracia>",
        "                 │      ╱   │",
        "<Illyricum>──<Macedonia>──<Achaea>",
        "       ╲          │       ╱",
        "        └───────<Epirus>",
    ],
    "oriens": [
        "<Pontus>──<Bithynia>──<Asia Minor>",
        "   │          │          │",
        "<Armenia>──<Cappadocia>──<Galatia>──<Cilicia>",
        "   │          ╲                    ╲",
        "<Mesopotamia>──<Syria>────────────<Judaea>",
    ],
}

STATUS_META = {
    "owned": ("ROMAN", "#7faa79"),
    "owned_enemy": ("CONTESTED", "#d6a84f"),
    "frontier": ("FRONTIER", "#d6a84f"),
    "enemy": ("HOSTILE", "#ce5b55"),
    "unknown": ("UNREACHED", "#aa9380"),
}

RELIGION_NAMES = {
    "paganism": "традиционные культы",
    "judaism": "иудаизм",
    "christianity": "христианство",
}

ACCESS_NAMES = {
    "land": "сухопутный",
    "coastal": "прибрежный",
    "island": "островной",
}


# ─── Безопасные помощники ────────────────────────────────────────────────────

def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _slug(value: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]+", "_", str(value)).strip("_").lower()
    return clean or "item"


def _gather_ctx(caller_globals: dict | None) -> dict:
    g = caller_globals or {}
    keys = [
        "PROVINCES_DATA",
        "GAME_VERSION",
        "player_status_display",
        "get_era",
        "frontier_provinces",
        "city_campaign_progress",
        "province_by_name",
        "ensure_all_states",
        "UI_LAYOUT_MODE",
    ]
    return {key: g[key] for key in keys if key in g}


def _province_name_set(items) -> set[str]:
    result: set[str] = set()
    for item in items or ():
        if isinstance(item, dict):
            name = item.get("name")
        else:
            name = getattr(item, "name", None)
        if name:
            result.add(str(name))
    return result


def _province_defs(ctx: dict) -> list[dict]:
    return [
        item for item in _as_list(ctx.get("PROVINCES_DATA"))
        if isinstance(item, dict) and item.get("name")
    ]


def _base_province(ctx: dict, name: str) -> dict | None:
    fn = ctx.get("province_by_name")
    if callable(fn):
        try:
            value = fn(name)
            if isinstance(value, dict):
                return value
        except Exception:
            pass
    for item in _province_defs(ctx):
        if item.get("name") == name:
            return item
    return None


def _live_province(player, ctx: dict, name: str) -> dict | None:
    """Статическая запись + изменяемое состояние игрока без потери cities."""
    base = dict(_base_province(ctx, name) or {})
    live = None
    for item in getattr(player, "provinces", None) or ():
        if isinstance(item, dict) and item.get("name") == name:
            live = item
            break
        if getattr(item, "name", None) == name:
            try:
                live = vars(item)
            except TypeError:
                live = None
            break
    if isinstance(live, dict):
        merged = dict(base)
        merged.update(live)
        if not merged.get("cities") and base.get("cities"):
            merged["cities"] = base["cities"]
        return merged
    return base or None


def _frontier_names(player, ctx: dict, owned: set[str]) -> set[str]:
    fn = ctx.get("frontier_provinces")
    if callable(fn):
        try:
            return {
                str(item.get("name"))
                for item in fn(player)
                if isinstance(item, dict) and item.get("name")
            }
        except Exception:
            pass

    result: set[str] = set()
    for name in owned:
        province = _base_province(ctx, name)
        if province:
            result.update(str(x) for x in _as_list(province.get("neighbors")))
    return result - owned


def _enemy_province_names(player) -> set[str]:
    result: set[str] = set()
    for army in getattr(player, "enemy_armies", None) or ():
        name = army.get("province") if isinstance(army, dict) else getattr(army, "province", None)
        if name:
            result.add(str(name))
    for siege in getattr(player, "enemy_ai_sieges", None) or ():
        if isinstance(siege, dict) and siege.get("province"):
            result.add(str(siege["province"]))
    return result


def _status_sets(player, ctx: dict) -> tuple[set[str], set[str], set[str]]:
    owned = _province_name_set(getattr(player, "provinces", None) or ())
    frontier = _frontier_names(player, ctx, owned)
    enemies = _enemy_province_names(player)
    return owned, frontier, enemies


def _status_for(name: str, owned: set[str], frontier: set[str], enemies: set[str]) -> str:
    if name in owned:
        return "owned_enemy" if name in enemies else "owned"
    if name in enemies:
        return "enemy"
    if name in frontier:
        return "frontier"
    return "unknown"


def _status_label(status: str) -> str:
    return STATUS_META.get(status, STATUS_META["unknown"])[0]


def _status_color(status: str) -> str:
    return STATUS_META.get(status, STATUS_META["unknown"])[1]


def _city_list(province: dict | None) -> list[dict]:
    return [item for item in _as_list(_as_dict(province).get("cities")) if isinstance(item, dict)]


def _campaign_progress(player, ctx: dict, province: dict) -> tuple[int, int]:
    name = str(province.get("name", ""))
    fn = ctx.get("city_campaign_progress")
    if callable(fn):
        try:
            done, total = fn(player, name)
            return max(0, safe_int(done)), max(1, safe_int(total, 1))
        except Exception:
            pass
    cities = _city_list(province)
    done = sum(1 for city in cities if bool(city.get("captured", False)))
    return done, max(1, len(cities))


def _legions_in(player, province_name: str, province: dict | None) -> list:
    city_names = {
        str(city.get("name"))
        for city in _city_list(province)
        if city.get("name")
    }
    city_names.add(province_name)
    if province_name == "Latium":
        city_names.add("Roma")
    result = []
    for legion in getattr(player, "legions", None) or ():
        if str(getattr(legion, "location", "")) in city_names:
            result.append(legion)
    return result


def _enemy_armies_in(player, province_name: str) -> list:
    result = []
    for army in getattr(player, "enemy_armies", None) or ():
        name = army.get("province") if isinstance(army, dict) else getattr(army, "province", None)
        if name == province_name:
            result.append(army)
    return result


def _meter(value: int | float, maximum: int | float, width: int = 12,
           danger_high: bool = False) -> str:
    maximum = max(1.0, safe_float(maximum, 1.0))
    ratio = max(0.0, min(safe_float(value) / maximum, 1.0))
    filled = max(0, min(width, int(round(width * ratio))))
    if danger_high:
        color = "#ce5b55" if ratio >= 0.60 else "#d6a84f" if ratio >= 0.30 else "#7faa79"
    else:
        color = "#7faa79" if ratio >= 0.60 else "#b88a45" if ratio >= 0.25 else "#aa9380"
    return f"[{color}]{'█' * filled}[/][#4b3430]{'░' * (width - filled)}[/]"


def _count_theatre(theatre: dict, owned: set[str], frontier: set[str], enemies: set[str]) -> dict:
    result = {"owned": 0, "owned_enemy": 0, "frontier": 0, "enemy": 0, "unknown": 0}
    for name in theatre["provinces"]:
        status = _status_for(name, owned, frontier, enemies)
        result[status] = result.get(status, 0) + 1
    return result


def _theatre_progress(theatre: dict, owned: set[str]) -> tuple[int, int]:
    total = len(theatre["provinces"])
    return sum(1 for name in theatre["provinces"] if name in owned), total


# ─── Тексты экранов ──────────────────────────────────────────────────────────

def build_imperium_schematic(player, ctx: dict) -> str:
    owned, frontier, enemies = _status_sets(player, ctx)

    def theatre_token(theatre_id: str) -> str:
        theatre = THEATRE_BY_ID[theatre_id]
        counts = _count_theatre(theatre, owned, frontier, enemies)
        roman = counts["owned"] + counts["owned_enemy"]
        total = len(theatre["provinces"])
        danger = counts["enemy"] + counts["owned_enemy"]
        color = "#ce5b55" if danger else "#7faa79" if roman == total else "#d6a84f" if counts["frontier"] else "#aa9380"
        return f"[{color} bold]{theatre['code']} {roman}/{total}[/]"

    return "\n".join([
        "[#aa9380]                         СЕВЕРНЫЙ РУБЕЖ[/]",
        f"                         {theatre_token('septentrio')}",
        "                              │",
        f"{theatre_token('occidens')} ─── {theatre_token('italia')} ─── {theatre_token('balkani')} ─── {theatre_token('oriens')}",
        "                              │",
        f"                         {theatre_token('mare')}",
        "[#aa9380]                       MARE NOSTRUM[/]",
    ])


def build_theatre_card(player, ctx: dict, theatre: dict) -> str:
    owned, frontier, enemies = _status_sets(player, ctx)
    counts = _count_theatre(theatre, owned, frontier, enemies)
    roman = counts["owned"] + counts["owned_enemy"]
    total = len(theatre["provinces"])
    danger = counts["enemy"] + counts["owned_enemy"]
    progress = _meter(roman, total, 12)
    return "\n".join([
        f"[bold #efd58c]{theatre['code']}[/]  [bold #eadfca]{theatre['ru'].upper()}[/]",
        f"[#aa9380]{theatre['subtitle']}[/]",
        f"[#7faa79]ROMAN {roman}/{total}[/]  [#d6a84f]FRONTIER {counts['frontier']}[/]  [#ce5b55]THREAT {danger}[/]",
        progress,
    ])


def _map_token(name: str, selected: str | None, owned: set[str], frontier: set[str], enemies: set[str]) -> str:
    status = _status_for(name, owned, frontier, enemies)
    code = PROVINCE_CODES.get(name, name[:3].upper())
    if name == selected:
        return f"[bold #0d090a on #efd58c] {code} [/]"
    color = _status_color(status)
    return f"[bold {color}] {code} [/]"


def build_theatre_schematic(player, ctx: dict, theatre_id: str, selected: str | None = None) -> str:
    theatre = THEATRE_BY_ID.get(theatre_id, THEATRES[0])
    owned, frontier, enemies = _status_sets(player, ctx)
    lines = THEATRE_MAP_LINES.get(theatre["id"], [])

    def replace(match: re.Match) -> str:
        return _map_token(match.group(1), selected, owned, frontier, enemies)

    rendered = [re.sub(r"<([^>]+)>", replace, line) for line in lines]
    rendered.extend([
        "",
        "[#7faa79]■ Рим[/]  [#d6a84f]▲ фронтир[/]  [#ce5b55]◆ враг[/]  [#aa9380]□ неизвестно[/]",
    ])
    return "\n".join(rendered)


def build_province_tile(player, ctx: dict, name: str, selected: bool = False,
                        mode: str = "political") -> tuple[str, str]:
    """Короткая карточка провинции для выбранного режима карты."""
    province = _live_province(player, ctx, name) or {"name": name}
    owned, frontier, enemies = _status_sets(player, ctx)
    status = _status_for(name, owned, frontier, enemies)
    cities = _city_list(province)
    population = sum(max(0, safe_int(city.get("population"))) for city in cities)
    done, total = _campaign_progress(player, ctx, province)
    wealth = safe_int(province.get("wealth"))
    unrest = safe_int(province.get("unrest"))
    legions = _legions_in(player, name, province)
    hostile = _enemy_armies_in(player, name)
    religion = str(province.get("religion", "paganism"))
    integrity = safe_int(province.get("religious_integrity"))
    conversion = safe_int(province.get("conversion_progress"))
    color = "#ffffff" if selected else "#eadfca"

    if mode == "military":
        detail = (
            f"[#aa9380]LEGIONES[/] [#7faa79]{len(legions)}[/]   "
            f"[#aa9380]HOSTES[/] [#ce5b55]{len(hostile)}[/]   "
            f"[#aa9380]кампания {done}/{total}[/]"
        )
        meter = _meter(done, total, 10)
    elif mode == "economic":
        detail = (
            f"[#aa9380]Богатство[/] [#efd58c]{wealth}[/]   "
            f"[#aa9380]Население[/] [#eadfca]{population}[/]   "
            f"[#aa9380]Города[/] [#eadfca]{len(cities)}[/]"
        )
        meter = f"[#aa9380]Смута {unrest}[/]  " + _meter(unrest, 100, 10, False)
    elif mode == "religion":
        detail = (
            f"[#aa9380]Культ[/] [#a77694]{RELIGION_NAMES.get(religion, religion)}[/]   "
            f"[#aa9380]Целостность[/] [#eadfca]{integrity}%[/]"
        )
        meter = f"[#aa9380]Обращение {conversion}%[/]  " + _meter(conversion, 100, 10)
    else:
        detail = (
            f"[#aa9380]{len(cities)} городов · население {population} · богатство {wealth}[/]"
        )
        meter = f"[#aa9380]Кампания[/] [#eadfca]{done}/{total}[/]  {_meter(done, total, 8)}  [#aa9380]смута {unrest}[/]"

    text = "\n".join([
        f"[bold {color}]{_esc(name)}[/]   [bold {_status_color(status)}]{_status_label(status)}[/]",
        detail,
        meter,
    ])
    return text, status


def build_theatre_preview(player, ctx: dict, name: str, mode: str = "political") -> str:
    """Живой правый инспектор в театральном режиме."""
    province = _live_province(player, ctx, name) or {"name": name}
    owned, frontier, enemies = _status_sets(player, ctx)
    status = _status_for(name, owned, frontier, enemies)
    cities = _city_list(province)
    population = sum(max(0, safe_int(city.get("population"))) for city in cities)
    wealth = safe_int(province.get("wealth"))
    unrest = safe_int(province.get("unrest"))
    done, total = _campaign_progress(player, ctx, province)
    legions = _legions_in(player, name, province)
    hostile = _enemy_armies_in(player, name)
    religion = str(province.get("religion", "paganism"))
    neighbours = ", ".join(str(x) for x in _as_list(province.get("neighbors"))) or "нет данных"

    lines = [
        f"[bold #efd58c]{_esc(name.upper())}[/]",
        f"[bold {_status_color(status)}]{_status_label(status)}[/]  [#aa9380]· {THEATRE_BY_ID.get(THEATRE_BY_PROVINCE.get(name,''),{}).get('ru','Провинция')}[/]",
        "",
    ]
    if mode == "military":
        lines.extend([
            "[bold #b88a45]RES MILITARIS[/]",
            f"[#aa9380]Римские силы[/] [#7faa79]{len(legions)}[/]   [#aa9380]Вражеские[/] [#ce5b55]{len(hostile)}[/]",
            f"[#aa9380]Кампания[/] [#eadfca]{done}/{total}[/]  {_meter(done,total,13)}",
        ])
    elif mode == "economic":
        lines.extend([
            "[bold #efd58c]AERARIVM PROVINCIAE[/]",
            f"[#aa9380]Богатство[/] [#efd58c]{wealth}[/]   [#aa9380]Население[/] [#eadfca]{population}[/]",
            f"[#aa9380]Города[/] [#eadfca]{len(cities)}[/]   [#aa9380]Смута[/] [#ce5b55]{unrest}[/]",
        ])
    elif mode == "religion":
        integrity = safe_int(province.get("religious_integrity"))
        conversion = safe_int(province.get("conversion_progress"))
        lines.extend([
            "[bold #a77694]RELIGIO PROVINCIAE[/]",
            f"[#aa9380]Доминирует[/] [#eadfca]{RELIGION_NAMES.get(religion,religion)}[/]",
            f"[#aa9380]Целостность[/] {integrity}%  {_meter(integrity,100,12)}",
            f"[#aa9380]Обращение[/] {conversion}%  {_meter(conversion,100,12)}",
        ])
    else:
        lines.extend([
            "[bold #b88a45]STATUS PROVINCIAE[/]",
            f"[#aa9380]Города[/] [#eadfca]{len(cities)}[/]   [#aa9380]Население[/] [#eadfca]{population}[/]",
            f"[#aa9380]Богатство[/] [#efd58c]{wealth}[/]   [#aa9380]Смута[/] [#ce5b55]{unrest}[/]",
            f"[#aa9380]Кампания[/] [#eadfca]{done}/{total}[/]  {_meter(done,total,12)}",
        ])
    lines.extend(["", f"[#aa9380]Смежные области[/]\n[#eadfca]{_esc(neighbours)}[/]"])
    return "\n".join(lines)


def _army_get(army: Any, key: str, default: Any = "—") -> Any:
    return army.get(key, default) if isinstance(army, dict) else getattr(army, key, default)


def build_province_summary(player, ctx: dict, name: str) -> str:
    province = _live_province(player, ctx, name) or {"name": name}
    owned, frontier, enemies = _status_sets(player, ctx)
    status = _status_for(name, owned, frontier, enemies)
    cities = _city_list(province)
    population = sum(max(0, safe_int(city.get("population"))) for city in cities)
    done, total = _campaign_progress(player, ctx, province)
    wealth = safe_int(province.get("wealth"))
    unrest = safe_int(province.get("unrest"))
    legions = _legions_in(player, name, province)
    hostile = _enemy_armies_in(player, name)
    neighbours = ", ".join(str(x) for x in _as_list(province.get("neighbors"))) or "нет"

    return "\n".join([
        f"[bold #efd58c]{_esc(name.upper())}[/]   [bold {_status_color(status)}]{_status_label(status)}[/]",
        f"[#aa9380]{THEATRE_BY_ID.get(THEATRE_BY_PROVINCE.get(name, ''), {}).get('ru', 'Провинция')}[/]",
        "",
        f"[#aa9380]ГОРОДА[/] [#eadfca]{len(cities):>2}[/]   [#aa9380]НАСЕЛЕНИЕ[/] [#eadfca]{population:>5}[/]",
        f"[#aa9380]БОГАТСТВО[/] [#eadfca]{wealth:>2}[/] {_meter(wealth, 10, 8)}   [#aa9380]СМУТА[/] [#eadfca]{unrest:>2}[/] {_meter(unrest, 10, 8, True)}",
        f"[#aa9380]КАМПАНИЯ[/] [#eadfca]{done}/{total} городов[/]  {_meter(done, total, 16)}",
        f"[#aa9380]РИМСКИЕ СИЛЫ[/] [#b88a45]{len(legions)}[/]   [#aa9380]ВРАЖЕСКИЕ СИЛЫ[/] [#ce5b55]{len(hostile)}[/]",
        "",
        f"[#aa9380]СМЕЖНЫЕ ОБЛАСТИ[/]\n[#eadfca]{_esc(neighbours)}[/]",
    ])


def build_access_and_religion(player, ctx: dict, name: str) -> str:
    province = _live_province(player, ctx, name) or {"name": name}
    access = str(province.get("campaign_access", "land"))
    land_access = bool(province.get("land_access", access != "island"))
    sea_access = bool(province.get("sea_access", access in ("coastal", "island")))
    sea_zone = str(province.get("sea_zone", "—") or "—")
    landing = safe_int(province.get("landing_difficulty"))

    religion = str(province.get("religion", "paganism"))
    pressure = _as_dict(province.get("religion_pressure"))
    integrity = safe_int(province.get("religious_integrity"))
    conversion = safe_int(province.get("conversion_progress"))

    routes = []
    if land_access:
        routes.append("суша")
    if sea_access:
        routes.append("море")
    route_text = " + ".join(routes) or "нет доступного маршрута"

    pressure_parts = []
    for key in ("paganism", "judaism", "christianity"):
        if key in pressure:
            pressure_parts.append(f"{RELIGION_NAMES.get(key, key)} {safe_int(pressure.get(key))}%")

    return "\n".join([
        "[bold #efd58c]ЛОГИСТИКА И ПУТИ ВТОРЖЕНИЯ[/]",
        f"[#aa9380]Тип области[/] [#eadfca]{ACCESS_NAMES.get(access, access)}[/]   [#aa9380]Доступ[/] [#eadfca]{route_text}[/]",
        f"[#aa9380]Морской театр[/] [#eadfca]{_esc(sea_zone)}[/]   [#aa9380]Сложность высадки[/] [#eadfca]{landing}[/]",
        "",
        "[bold #a77694]RELIGIO PROVINCIAE[/]",
        f"[#aa9380]Доминирует[/] [#eadfca]{RELIGION_NAMES.get(religion, religion)}[/]",
        f"[#aa9380]Давление[/] [#eadfca]{_esc(' · '.join(pressure_parts) or 'нет данных')}[/]",
        f"[#aa9380]Целостность[/] [#eadfca]{integrity}%[/] {_meter(integrity, 100, 10)}   [#aa9380]Обращение[/] [#eadfca]{conversion}%[/] {_meter(conversion, 100, 10)}",
    ])


def build_forces(player, ctx: dict, name: str) -> str:
    province = _live_province(player, ctx, name) or {"name": name}
    legions = _legions_in(player, name, province)
    enemies = _enemy_armies_in(player, name)
    lines = ["[bold #efd58c]СИЛЫ В ОБЛАСТИ[/]"]
    if legions:
        for legion in legions[:4]:
            lines.append(
                f"[#7faa79]■[/] [#eadfca]{_esc(getattr(legion, 'name', 'Legio'))}[/]  "
                f"[#aa9380]STR {getattr(legion, 'strength', '—')} · MOR {getattr(legion, 'morale', '—')}[/]"
            )
    else:
        lines.append("[#aa9380]Римских легионов в провинции нет.[/]")

    if enemies:
        lines.append("")
        for army in enemies[:4]:
            lines.append(
                f"[#ce5b55]◆[/] [#eadfca]{_esc(_army_get(army, 'name', 'Hostes'))}[/]  "
                f"[#aa9380]STR {_army_get(army, 'strength')} · MOR {_army_get(army, 'morale')}[/]"
            )
    return "\n".join(lines)


def build_city_page(player, ctx: dict, name: str, page: int, page_size: int = 5) -> tuple[str, int, int]:
    province = _live_province(player, ctx, name) or {"name": name}
    cities = _city_list(province)
    pages = max(1, (len(cities) + page_size - 1) // page_size)
    page = max(0, min(page, pages - 1))
    shown = cities[page * page_size:(page + 1) * page_size]

    lines = ["[bold #efd58c]ГОРОДА ПРОВИНЦИИ[/]"]
    if not shown:
        lines.append("[#aa9380]В реестре нет городов.[/]")
    for index, city in enumerate(shown, page * page_size + 1):
        captured = bool(city.get("captured", False))
        marker = "[#7faa79]■[/]" if captured else "[#aa9380]□[/]"
        city_name = str(city.get("name", "Urbs"))
        city_type = str(city.get("type", "город"))
        population = safe_int(city.get("population"))
        difficulty = safe_int(city.get("difficulty"), 1)
        lines.append(
            f"{marker} [bold #eadfca]{index:02d}  {_esc(city_name)}[/]  "
            f"[#aa9380]{_esc(city_type)} · pop {population} · DEF {difficulty}[/]"
        )
    return "\n".join(lines), page, pages


# ─── Textual widgets: IMPERIVM INTERACTIVVM ────────────────────────────────

MAP_MODES = {
    "political": ("POL", "Политическая"),
    "military": ("MIL", "Военная"),
    "economic": ("ECO", "Экономическая"),
    "religion": ("REL", "Религиозная"),
}
MAP_MODE_ORDER = tuple(MAP_MODES)
MAP_ACTIONS = {
    "action_army": "2",
    "action_economy": "5",
    "action_religion": "D",
    "action_diplomacy": "6",
    "action_cities": "M",
    "action_annals": "N",
}


if TEXTUAL_MAP_AVAILABLE:
    class TouchCard(Button):
        """Сенсорная карточка на базе Button.Pressed.

        Это устраняет Android-регресс, при котором Static-карточка получала
        фокус, но не выполняла действие после тапа.
        """

        def __init__(self, markup: str, *, card_kind: str, card_value: str,
                     id: str | None = None, classes: str | None = None):
            super().__init__(markup, id=id, classes=classes)
            self.card_kind = card_kind
            self.card_value = card_value

        def set_markup(self, markup: str) -> None:
            self.label = markup
            self.refresh(layout=True)

        def _preview(self) -> None:
            handler = getattr(self.app, "preview_card", None)
            if callable(handler):
                handler(self.card_kind, self.card_value)

        def on_focus(self) -> None:
            self._preview()


    class RomaMapApp(App):
        TITLE = "ROMA AETERNA — IMPERIVM INTERACTIVVM"
        CSS = r"""
        Screen { background: #0d090a; color: #eadfca; }

        #topbar {
            height: 6; padding: 0 2; background: #180d10;
            border-bottom: heavy #b88a45;
        }
        #map-title { width: 1fr; height: 100%; content-align: left middle; }
        #map-meta {
            width: 35; min-width: 28; height: 100%; text-align: right;
            content-align: right middle; color: #aa9380;
        }
        #status-strip {
            height: 4; padding: 0 2; background: #4d121c;
            border-bottom: solid #8d6437; content-align: left middle;
        }
        #modebar {
            height: 4; padding: 0 1; background: #120a0c;
            border-bottom: solid #4b3430;
        }
        #mode-caption { width: 20; height: 3; content-align: left middle; color: #aa9380; }
        .mode-button {
            width: 13; height: 3; margin-right: 1; background: #1d1415;
            color: #aa9380; border: solid #4b3430;
        }
        .mode-button.-active {
            background: #7a1f2c; color: #efd58c; border: solid #b88a45;
        }
        #mode-legend { width: 1fr; height: 3; text-align: right; content-align: right middle; color: #aa9380; }

        #workspace { height: 1fr; background: #0d090a; }
        .view { width: 100%; height: 100%; padding: 1; }

        #overview-schematic {
            height: 10; background: #180d10; border: solid #4b3430;
            border-top: heavy #b88a45; padding: 0 2; content-align: center middle;
        }
        #overview-heading { height: 3; content-align: left middle; }
        .theatre-row { height: 7; margin-bottom: 1; }
        .theatre-card {
            width: 1fr; height: 7; margin-right: 1; padding: 1 2; text-align: left;
            background: #1d1415; border: solid #4b3430; border-left: thick #8d6437;
        }
        .theatre-card:hover, .theatre-card:focus {
            background: #3a2024; border: solid #b88a45; border-left: thick #efd58c;
        }
        .card-spacer { width: 1fr; height: 100%; margin-right: 1; }

        #theatre-header {
            height: 4; padding: 0 1; background: #1d1415;
            border-top: heavy #b88a45; border-bottom: solid #8d6437;
            content-align: left middle;
        }
        #theatre-body { height: 1fr; margin-top: 1; }
        #theatre-map-column { width: 1fr; height: 100%; margin-right: 1; }
        #theatre-preview-column { width: 38; min-width: 32; height: 100%; }
        .region-panel { height: 1fr; }
        .theatre-schematic {
            height: 10; margin-bottom: 1; padding: 1 2; background: #180d10;
            border: solid #4b3430; border-top: solid #b88a45; content-align: center middle;
        }
        .province-row { height: 5; margin-bottom: 1; }
        .province-tile {
            width: 1fr; height: 5; margin-right: 1; padding: 0 1; text-align: left;
            background: #1d1415; border: solid #4b3430; border-left: thick #826d5a;
            content-align: left middle;
        }
        .province-tile.owned { border-left: thick #7faa79; }
        .province-tile.owned_enemy { border-left: thick #d6a84f; background: #2c2115; }
        .province-tile.frontier { border-left: thick #d6a84f; }
        .province-tile.enemy { border-left: thick #ce5b55; background: #32151b; }
        .province-tile.unknown { color: #aa9380; }
        .province-tile:hover, .province-tile:focus, .province-tile.selected {
            background: #3a2024; border: solid #b88a45; border-left: thick #efd58c;
        }
        .province-spacer { width: 1fr; height: 5; margin-right: 1; }
        #theatre-preview {
            height: 1fr; padding: 1 2; background: #1d1415;
            border: solid #4b3430; border-top: heavy #b88a45;
        }
        #preview-actions { height: 4; margin-top: 1; }
        #preview-open {
            width: 1fr; height: 3; background: #7a1f2c; color: #efd58c;
            border: tall #b88a45; text-style: bold;
        }
        #preview-manage {
            width: 14; height: 3; margin-left: 1; background: #1d1415;
            color: #eadfca; border: solid #8d6437;
        }

        #province-header { height: 4; padding: 0 1; content-align: left middle; }
        #province-scroll { height: 1fr; }
        #province-columns { height: auto; }
        #province-left { width: 1fr; height: auto; margin-right: 1; }
        #province-right { width: 1fr; height: auto; }
        .dossier-card {
            width: 100%; padding: 1 2; background: #1d1415;
            border: solid #4b3430; border-top: solid #8d6437; margin-bottom: 1;
        }
        #province-summary { height: 14; }
        #access-religion { height: 13; }
        #forces-card { height: 11; }
        #cities-card { height: 14; }
        #city-pagebar { height: 4; }
        .page-button {
            width: 12; height: 3; background: #1d1415; border: solid #8d6437;
            color: #efd58c;
        }
        #city-page { width: 1fr; height: 3; text-align: center; content-align: center middle; color: #aa9380; }
        #province-actions { height: 4; margin-top: 1; }
        .province-action {
            width: 1fr; height: 3; margin-right: 1; background: #1d1415;
            color: #eadfca; border: solid #4b3430;
        }
        .province-action:hover, .province-action:focus { background: #3a2024; border: solid #b88a45; color: #efd58c; }

        #bottom {
            dock: bottom; height: 5; padding: 0 1; background: #180d10;
            border-top: heavy #b88a45;
        }
        #nav-primary {
            width: 18; height: 4; background: #3a2024; border: solid #8d6437; color: #eadfca;
        }
        #manage {
            width: 1fr; height: 4; margin-left: 1; background: #7a1f2c;
            color: #efd58c; border: tall #b88a45; text-style: bold;
        }
        #back {
            width: 14; height: 4; margin-left: 1; background: #1d1415;
            color: #eadfca; border: solid #4b3430;
        }

        Screen.-compact #theatre-preview-column { display: none; }
        Screen.-phone #topbar { height: 7; padding: 0 1; layout: vertical; }
        Screen.-phone #map-title, Screen.-phone #map-meta {
            width: 100%; height: 3; min-width: 0; text-align: left; content-align: left middle;
        }
        Screen.-phone #status-strip { height: 6; padding: 0 1; }
        Screen.-phone #modebar { height: 7; layout: grid; grid-size: 4; grid-columns: 1fr 1fr 1fr 1fr; }
        Screen.-phone #mode-caption, Screen.-phone #mode-legend { display: none; }
        Screen.-phone .mode-button { width: 1fr; min-width: 7; margin: 0 1 0 0; }
        Screen.-phone .view { padding: 0 1; }
        Screen.-phone #overview-schematic { height: 8; padding: 0 1; }
        Screen.-phone .theatre-row { height: 6; margin-bottom: 0; }
        Screen.-phone .theatre-card { height: 6; padding: 0 1; }
        Screen.-phone #theatre-body { layout: vertical; }
        Screen.-phone #theatre-map-column { width: 100%; margin: 0; }
        Screen.-phone .theatre-schematic { height: 8; padding: 0 1; }
        Screen.-phone .province-row { height: 5; margin-bottom: 0; }
        Screen.-phone .province-tile { height: 5; padding: 0 1; }
        Screen.-phone #province-columns { layout: vertical; }
        Screen.-phone #province-left, Screen.-phone #province-right { width: 100%; margin: 0; }
        Screen.-phone #province-summary { height: 12; }
        Screen.-phone #access-religion { height: 11; }
        Screen.-phone #forces-card { height: 9; }
        Screen.-phone #cities-card { height: 11; }
        Screen.-phone .dossier-card { padding: 0 1; margin-bottom: 0; }
        Screen.-phone #province-actions { height: 4; }
        Screen.-phone .province-action.optional { display: none; }
        Screen.-phone #bottom { height: 5; }
        Screen.-phone #nav-primary { width: 13; }
        Screen.-phone #back { width: 10; }

        Screen.-tiny .theatre-row, Screen.-tiny .province-row { layout: vertical; height: 10; }
        Screen.-tiny .theatre-card, Screen.-tiny .province-tile,
        Screen.-tiny .card-spacer, Screen.-tiny .province-spacer { width: 100%; margin: 0; }
        """

        BINDINGS = [
            ("q", "back_to_game", ""),
            ("escape", "context_back", ""),
            ("o", "open_old", ""),
            ("p", "open_old", ""),
            ("b", "context_back", ""),
            ("m", "cycle_mode", ""),
            ("1", "set_mode('political')", ""),
            ("2", "set_mode('military')", ""),
            ("3", "set_mode('economic')", ""),
            ("4", "set_mode('religion')", ""),
        ]

        def __init__(self, player, ctx: dict):
            super().__init__()
            self.player = player
            self.ctx = ctx or {}
            raw_layout = str(self.ctx.get("UI_LAYOUT_MODE", "auto") or "auto").strip().lower()
            aliases = {
                "m": "mobile", "phone": "mobile", "touch": "mobile",
                "d": "desktop", "pc": "desktop", "wide": "desktop",
                "a": "auto", "automatic": "auto",
            }
            self.layout_mode = aliases.get(raw_layout, raw_layout)
            if self.layout_mode not in {"mobile", "desktop", "auto"}:
                self.layout_mode = "auto"
            self.view = "overview"
            self.mode = "political"
            self.theatre_id = "italia"
            self.selected = self._initial_province()
            self.city_page = 0
            self.phone = False
            self.tiny = False
            self.compact = False

        def _initial_province(self) -> str:
            owned = _province_name_set(getattr(self.player, "provinces", None) or ())
            if owned:
                if "Latium" in owned:
                    return "Latium"
                for theatre in THEATRES:
                    for name in theatre["provinces"]:
                        if name in owned:
                            return name
            data = _province_defs(self.ctx)
            return str(data[0].get("name")) if data else "Latium"

        def compose(self) -> ComposeResult:
            ensure = self.ctx.get("ensure_all_states")
            if callable(ensure):
                try:
                    ensure(self.player)
                except Exception:
                    pass

            with Horizontal(id="topbar"):
                yield Static("", id="map-title")
                yield Static("", id="map-meta")
            yield Static("", id="status-strip")
            with Horizontal(id="modebar"):
                yield Static("MODVS TABVLAE", id="mode-caption")
                for mode, (code, label) in MAP_MODES.items():
                    yield Button(f"{code} · {label}", id=f"mode_{mode}", classes="mode-button")
                yield Static("M — сменить режим", id="mode-legend")

            with Vertical(id="workspace"):
                with Vertical(id="overview-view", classes="view"):
                    yield Static("", id="overview-schematic")
                    yield Static("", id="overview-heading")
                    for index in range(0, len(THEATRES), 2):
                        with Horizontal(classes="theatre-row"):
                            for theatre in THEATRES[index:index + 2]:
                                yield TouchCard(
                                    "", card_kind="theatre", card_value=theatre["id"],
                                    id=f"theatre_{theatre['id']}", classes="theatre-card",
                                )
                            if len(THEATRES[index:index + 2]) < 2:
                                yield Static("", classes="card-spacer")

                with Vertical(id="theatre-view", classes="view"):
                    yield Static("", id="theatre-header")
                    with Horizontal(id="theatre-body"):
                        with Vertical(id="theatre-map-column"):
                            for theatre in THEATRES:
                                with Vertical(id=f"region_{theatre['id']}", classes="region-panel"):
                                    yield Static("", id=f"schematic_{theatre['id']}", classes="theatre-schematic")
                                    names = theatre["provinces"]
                                    for index in range(0, len(names), 2):
                                        with Horizontal(classes="province-row"):
                                            for name in names[index:index + 2]:
                                                yield TouchCard(
                                                    "", card_kind="province", card_value=name,
                                                    id=f"province_{_slug(name)}", classes="province-tile",
                                                )
                                            if len(names[index:index + 2]) < 2:
                                                yield Static("", classes="province-spacer")
                        with Vertical(id="theatre-preview-column"):
                            yield Static("", id="theatre-preview")
                            with Horizontal(id="preview-actions"):
                                yield Button("ОТКРЫТЬ ПРОВИНЦИЮ", id="preview-open")
                                yield Button("УПРАВЛЕНИЕ", id="preview-manage")

                with Vertical(id="province-view", classes="view"):
                    yield Static("", id="province-header")
                    with VerticalScroll(id="province-scroll"):
                        with Horizontal(id="province-columns"):
                            with Vertical(id="province-left"):
                                yield Static("", id="province-summary", classes="dossier-card")
                                yield Static("", id="access-religion", classes="dossier-card")
                            with Vertical(id="province-right"):
                                yield Static("", id="forces-card", classes="dossier-card")
                                yield Static("", id="cities-card", classes="dossier-card")
                                with Horizontal(id="city-pagebar"):
                                    yield Button("‹ ГОРОДА", id="city-prev", classes="page-button")
                                    yield Static("", id="city-page")
                                    yield Button("ГОРОДА ›", id="city-next", classes="page-button")
                        with Horizontal(id="province-actions"):
                            yield Button("АРМИЯ", id="action_army", classes="province-action")
                            yield Button("ЭКОНОМИКА", id="action_economy", classes="province-action")
                            yield Button("ГОРОДА", id="action_cities", classes="province-action")
                            yield Button("РЕЛИГИЯ", id="action_religion", classes="province-action optional")
                            yield Button("ДИПЛОМАТИЯ", id="action_diplomacy", classes="province-action optional")
                            yield Button("ЛЕТОПИСЬ", id="action_annals", classes="province-action optional")

            with Horizontal(id="bottom"):
                yield Button("ИМПЕРИЯ", id="nav-primary")
                yield Button("УПРАВЛЕНИЕ ПРОВИНЦИЯМИ", id="manage")
                yield Button("НАЗАД", id="back")

        def on_mount(self) -> None:
            self._apply_layout()
            self._refresh_all()
            self._set_view("overview")
            self._refresh_mode_buttons()
            try:
                self.call_after_refresh(self._animate_intro)
            except Exception:
                pass

        def on_resize(self, event=None) -> None:
            self._apply_layout()

        def _animate(self, widget, prop: str, value, duration: float = .3, easing: str = "out_cubic") -> None:
            try:
                widget.styles.animate(prop, value=value, duration=duration, easing=easing)
            except Exception:
                try:
                    setattr(widget.styles, prop, value)
                except Exception:
                    pass

        def _animate_intro(self) -> None:
            """Безопасное вступление для старых сборок Textual на Android.

            Некоторые версии Textual принимают ``styles.animate("opacity")`` без
            исключения, но не запускают аниматор. Виджет тогда навсегда остаётся с
            opacity=0, и на экране видны только верхние панели. Поэтому критические
            контейнеры никогда предварительно не скрываются. Мы лишь гарантируем их
            конечное положение; визуальные эффекты остаются на hover/focus.
            """
            for selector in ("#modebar", "#workspace", "#bottom"):
                try:
                    widget = self.query_one(selector)
                    widget.styles.opacity = 1.0
                    widget.styles.offset = (0, 0)
                    widget.display = True
                except Exception:
                    pass

        def _animate_view(self, selector: str) -> None:
            """Показывает экран без рискованной opacity-анимации."""
            try:
                widget = self.query_one(selector)
                widget.styles.opacity = 1.0
                widget.styles.offset = (0, 0)
                widget.display = True
            except Exception:
                pass

        def _apply_layout(self) -> None:
            try:
                width = self.size.width
            except Exception:
                width = 80

            if self.layout_mode == "mobile":
                self.phone = True
                self.tiny = width < 56
                self.compact = True
            elif self.layout_mode == "desktop":
                self.phone = False
                self.tiny = False
                self.compact = False
            else:
                self.phone = width < 82
                self.tiny = width < 56
                self.compact = width < 116
            try:
                for cls in ("-phone", "-tiny", "-compact"):
                    self.screen.remove_class(cls)
                if self.phone:
                    self.screen.add_class("-phone")
                if self.tiny:
                    self.screen.add_class("-tiny")
                if self.compact:
                    self.screen.add_class("-compact")
            except Exception:
                pass

        def _refresh_all(self) -> None:
            self._refresh_header()
            self._refresh_overview()
            self._refresh_theatres()
            self._refresh_preview()
            self._refresh_province()

        def _refresh_header(self) -> None:
            version = str(self.ctx.get("GAME_VERSION", "?"))
            era_fn = self.ctx.get("get_era", lambda p: {"name": "—"})
            try:
                era = era_fn(self.player) or {}
                era_name = era.get("name", "—") if isinstance(era, dict) else str(era)
            except Exception:
                era_name = "—"
            breadcrumb = {
                "overview": "IMPERIVM / театры войны",
                "theatre": f"THEATRVM / {THEATRE_BY_ID.get(self.theatre_id, THEATRES[0])['ru']}",
                "province": f"PROVINCIA / {self.selected}",
            }.get(self.view, "IMPERIVM")
            mode_label = MAP_MODES.get(self.mode, ("POL", "Политическая"))[1]
            try:
                self.query_one("#map-title", Static).update(
                    f"[bold #efd58c]✦ IMPERIVM INTERACTIVVM ✦[/]\n[#aa9380]{_esc(breadcrumb)} · {mode_label} карта[/]"
                )
                self.query_one("#map-meta", Static).update(
                    f"{getattr(self.player, 'year', '?')} AUC · ХОД {getattr(self.player, 'turn', '?')}\n"
                    f"{_esc(era_name)} · {self.layout_mode.upper()} · v{_esc(version)}"
                )
            except Exception:
                pass
            owned, frontier, enemies = _status_sets(self.player, self.ctx)
            contested = len(owned & enemies)
            try:
                self.query_one("#status-strip", Static).update(
                    f"[#7faa79 bold]ROMA {len(owned)}[/]   ◆   [#d6a84f bold]LIMES {len(frontier)}[/]   ◆   "
                    f"[#ce5b55 bold]HOSTES {len(enemies)}[/]   ◆   [#d6a84f]CONTESTATAE {contested}[/]\n"
                    f"[#aa9380]Фокус: {_esc(self.selected or '—')} · тап открывает, фокус показывает сведения[/]"
                )
            except Exception:
                pass

        def _refresh_mode_buttons(self) -> None:
            for mode in MAP_MODES:
                try:
                    button = self.query_one(f"#mode_{mode}", Button)
                    if mode == self.mode:
                        button.add_class("-active")
                    else:
                        button.remove_class("-active")
                except Exception:
                    pass

        def _refresh_overview(self) -> None:
            try:
                self.query_one("#overview-schematic", Static).update(build_imperium_schematic(self.player, self.ctx))
                self.query_one("#overview-heading", Static).update(
                    "[bold #efd58c]THEATRA BELLI[/]  [#aa9380]Нажмите театр, затем провинцию. M меняет режим карты.[/]"
                )
            except Exception:
                pass
            for theatre in THEATRES:
                try:
                    self.query_one(f"#theatre_{theatre['id']}", TouchCard).set_markup(
                        build_theatre_card(self.player, self.ctx, theatre)
                    )
                except Exception:
                    pass

        def _refresh_theatres(self) -> None:
            for theatre in THEATRES:
                try:
                    panel = self.query_one(f"#region_{theatre['id']}")
                    panel.display = theatre["id"] == self.theatre_id
                except Exception:
                    pass
                try:
                    self.query_one(f"#schematic_{theatre['id']}", Static).update(
                        build_theatre_schematic(self.player, self.ctx, theatre["id"], self.selected)
                    )
                except Exception:
                    pass
                for name in theatre["provinces"]:
                    try:
                        tile = self.query_one(f"#province_{_slug(name)}", TouchCard)
                        for cls in ("owned", "owned_enemy", "frontier", "enemy", "unknown", "selected"):
                            tile.remove_class(cls)
                        text, status = build_province_tile(
                            self.player, self.ctx, name, name == self.selected, self.mode
                        )
                        tile.set_markup(text)
                        tile.add_class(status)
                        if name == self.selected:
                            tile.add_class("selected")
                    except Exception:
                        pass
            theatre = THEATRE_BY_ID.get(self.theatre_id, THEATRES[0])
            owned, frontier, enemies = _status_sets(self.player, self.ctx)
            counts = _count_theatre(theatre, owned, frontier, enemies)
            roman = counts["owned"] + counts["owned_enemy"]
            try:
                self.query_one("#theatre-header", Static).update(
                    f"[bold #efd58c]{theatre['title']}[/]  [#eadfca]{theatre['ru']}[/]   "
                    f"[#aa9380]{len(theatre['provinces'])} провинций[/]   "
                    f"[#7faa79]ROMA {roman}[/]  [#d6a84f]LIMES {counts['frontier']}[/]  "
                    f"[#ce5b55]HOSTES {counts['enemy'] + counts['owned_enemy']}[/]"
                )
            except Exception:
                pass

        def _refresh_preview(self) -> None:
            if not self.selected:
                return
            try:
                preview = self.query_one("#theatre-preview", Static)
                preview.update(build_theatre_preview(self.player, self.ctx, self.selected, self.mode))
                preview.styles.opacity = 1.0
                preview.styles.offset = (0, 0)
            except Exception:
                pass
            self._refresh_header()

        def _refresh_province(self) -> None:
            if not self.selected:
                return
            try:
                self.query_one("#province-header", Static).update(
                    f"[bold #efd58c]PROVINCIA · {_esc(self.selected.upper())}[/]  "
                    f"[#aa9380]режим: {MAP_MODES.get(self.mode, ('','Политическая'))[1]}[/]"
                )
                self.query_one("#province-summary", Static).update(build_province_summary(self.player, self.ctx, self.selected))
                self.query_one("#access-religion", Static).update(build_access_and_religion(self.player, self.ctx, self.selected))
                self.query_one("#forces-card", Static).update(build_forces(self.player, self.ctx, self.selected))
                city_text, self.city_page, pages = build_city_page(self.player, self.ctx, self.selected, self.city_page)
                self.query_one("#cities-card", Static).update(city_text)
                self.query_one("#city-page", Static).update(f"[#aa9380]TABVLA {self.city_page + 1}/{pages}[/]")
                self.query_one("#city-prev", Button).disabled = self.city_page <= 0
                self.query_one("#city-next", Button).disabled = self.city_page >= pages - 1
            except Exception as exc:
                log.warning("Не удалось обновить инспектор провинции: %s", exc)

        def _set_view(self, view: str) -> None:
            self.view = view if view in ("overview", "theatre", "province") else "overview"
            for name in ("overview", "theatre", "province"):
                try:
                    self.query_one(f"#{name}-view").display = name == self.view
                except Exception:
                    pass
            try:
                primary = self.query_one("#nav-primary", Button)
                if self.view == "overview":
                    primary.label = "ИМПЕРИЯ"
                    primary.disabled = True
                elif self.view == "theatre":
                    primary.label = "‹ ИМПЕРИЯ"
                    primary.disabled = False
                else:
                    primary.label = "‹ К ТЕАТРУ"
                    primary.disabled = False
            except Exception:
                pass
            self._refresh_header()
            if self.view == "overview":
                self._refresh_overview()
            elif self.view == "theatre":
                self._refresh_theatres()
                self._refresh_preview()
            else:
                self._refresh_province()
            self._animate_view(f"#{self.view}-view")

        def preview_card(self, kind: str, value: str) -> None:
            if kind == "province" and value in THEATRE_BY_PROVINCE:
                self.selected = value
                self.theatre_id = THEATRE_BY_PROVINCE[value]
                self._refresh_theatres()
                self._refresh_preview()
            elif kind == "theatre" and value in THEATRE_BY_ID:
                self.theatre_id = value

        def activate_card(self, kind: str, value: str) -> None:
            if kind == "theatre" and value in THEATRE_BY_ID:
                self.theatre_id = value
                theatre = THEATRE_BY_ID[value]
                if self.selected not in theatre["provinces"]:
                    owned = _province_name_set(getattr(self.player, "provinces", None) or ())
                    self.selected = next((name for name in theatre["provinces"] if name in owned), theatre["provinces"][0])
                self.city_page = 0
                self._refresh_theatres()
                self._refresh_preview()
                self._set_view("theatre")
                return
            if kind == "province" and value in THEATRE_BY_PROVINCE:
                self.selected = value
                self.theatre_id = THEATRE_BY_PROVINCE[value]
                self.city_page = 0
                self._refresh_theatres()
                self._refresh_preview()
                self._refresh_province()
                self._set_view("province")

        def _context_back(self) -> None:
            if self.view == "province":
                self._set_view("theatre")
            elif self.view == "theatre":
                self._set_view("overview")
            else:
                self.exit(None)

        def _set_mode(self, mode: str) -> None:
            if mode not in MAP_MODES:
                return
            self.mode = mode
            self._refresh_mode_buttons()
            self._refresh_theatres()
            self._refresh_preview()
            self._refresh_province()
            self._refresh_header()

        def on_button_pressed(self, event) -> None:
            button = event.button
            button_id = button.id or ""
            card_kind = getattr(button, "card_kind", None)
            card_value = getattr(button, "card_value", None)
            if card_kind and card_value:
                try:
                    event.stop()
                except Exception:
                    pass
                self.preview_card(card_kind, card_value)
                self.activate_card(card_kind, card_value)
                return
            if button_id.startswith("mode_"):
                self._set_mode(button_id[5:])
            elif button_id == "back":
                self.exit(None)
            elif button_id in ("manage", "preview-manage"):
                self.exit("PROVINCE_MENU")
            elif button_id == "preview-open" and self.selected:
                self.activate_card("province", self.selected)
            elif button_id == "nav-primary":
                self._context_back()
            elif button_id == "city-prev" and self.city_page > 0:
                self.city_page -= 1
                self._refresh_province()
            elif button_id == "city-next":
                self.city_page += 1
                self._refresh_province()
            elif button_id in MAP_ACTIONS:
                self.exit(MAP_ACTIONS[button_id])

        def action_back_to_game(self) -> None:
            self.exit(None)

        def action_context_back(self) -> None:
            self._context_back()

        def action_open_old(self) -> None:
            self.exit("PROVINCE_MENU")

        def action_cycle_mode(self) -> None:
            index = MAP_MODE_ORDER.index(self.mode) if self.mode in MAP_MODE_ORDER else 0
            self._set_mode(MAP_MODE_ORDER[(index + 1) % len(MAP_MODE_ORDER)])

        def action_set_mode(self, mode: str) -> None:
            self._set_mode(str(mode))


    class MobileRomaMapApp(RomaMapApp):
        """Сенсорная карта для портретного Android.

        Наследует полноценные TouchCard/кнопки desktop-атласа, но принудительно
        включает телефонную компоновку. Строка команд сохранена как резервный
        клавиатурный маршрут для Termux.
        """
        TITLE = "ROMA AETERNA — IMPERIVM MOBILE MAP"
        CSS = RomaMapApp.CSS + r"""
        Screen { background: #08090a; color: #e8e4da; }
        #topbar { background: #0d0f11; border-bottom: heavy #d6b34c; }
        #status-strip { background: #111417; border-bottom: solid #343a40; }
        #modebar { background: #08090a; border-bottom: solid #343a40; }
        .mode-button { background: #111417; color: #8b9096; border: solid #343a40; }
        .mode-button.-active { background: #171b1f; color: #f0d35a; border: solid #d6b34c; }
        #overview-schematic, .theatre-schematic { background: #0d0f11; border: solid #343a40; border-top: heavy #d6b34c; }
        .theatre-card, .province-tile, .dossier-card { background: #111417; border: solid #343a40; }
        .theatre-card:hover, .theatre-card:focus, .province-tile:hover, .province-tile:focus, .province-tile.selected {
            background: #171b1f; border: solid #d6b34c; border-left: thick #f0d35a;
        }
        #bottom { background: #0d0f11; border-top: heavy #d6b34c; }
        #manage { background: #171b1f; color: #f0d35a; border: tall #d6b34c; }
        #nav-primary, #back { background: #111417; border: solid #343a40; color: #e8e4da; }
        """

        def __init__(self, player, ctx: dict):
            forced = dict(ctx or {})
            forced["UI_LAYOUT_MODE"] = "mobile"
            super().__init__(player, forced)

        def on_button_pressed(self, event) -> None:
            button_id = str(getattr(event.button, "id", "") or "")
            if button_id == "back":
                self._context_back()
                return
            super().on_button_pressed(event)

        def _submit(self, raw: str) -> None:
            """Резервная клавиатурная маршрутизация; touch остаётся основным вводом."""
            command = str(raw or "").strip().upper()
            if not command:
                return
            if command in {"Q", "BACK", "EXIT"}:
                self.exit(None)
                return
            if command in {"B", "ESC"}:
                self._context_back()
                return
            if command in {"O", "P"}:
                self.exit("PROVINCE_MENU")
                return
            if command in {"2", "5", "D", "6", "M", "N"}:
                self.exit(command)
                return
            if command in {"T", "MODE"}:
                self.action_cycle_mode()
                return
            if self.view == "overview" and command.isdigit():
                index = int(command) - 1
                if 0 <= index < len(THEATRES):
                    theatre = THEATRES[index]
                    self.activate_card("theatre", theatre["id"])
                    return
            if self.view == "theatre" and command.isdigit():
                theatre = THEATRE_BY_ID.get(self.theatre_id, THEATRES[0])
                index = int(command) - 1
                if 0 <= index < len(theatre["provinces"]):
                    self.activate_card("province", theatre["provinces"][index])
                    return


# ─── Публичный запуск ────────────────────────────────────────────────────────

def run_textual_map(player, ctx: dict | None = None,
                    caller_globals: dict | None = None) -> str | None:
    if not TEXTUAL_MAP_AVAILABLE:
        return None
    if ctx is None:
        ctx = _gather_ctx(caller_globals)
    try:
        ensure = ctx.get("ensure_all_states")
        if callable(ensure):
            ensure(player)
    except Exception:
        pass
    try:
        raw_mode = str(ctx.get("UI_LAYOUT_MODE") or os.environ.get("ROMA_UI_MODE", "auto") or "auto").strip().lower()
        aliases = {"m": "mobile", "phone": "mobile", "touch": "mobile", "d": "desktop", "pc": "desktop"}
        layout = aliases.get(raw_mode, raw_mode)
        if layout == "auto":
            try:
                columns = os.get_terminal_size().columns
            except OSError:
                columns = 80
            layout = "mobile" if columns < 80 else "desktop"
        app_cls = MobileRomaMapApp if layout == "mobile" else RomaMapApp
        result = app_cls(player, ctx).run()
        allowed = {None, "PROVINCE_MENU", "2", "5", "D", "6", "M", "N"}
        return result if result in allowed else None
    except Exception as exc:
        log.warning("Textual-карта упала, безопасный откат: %s", exc, exc_info=True)
        raw_mode = str((ctx or {}).get("UI_LAYOUT_MODE") or os.environ.get("ROMA_UI_MODE", "auto") or "auto").strip().lower()
        return "PROVINCE_MENU" if raw_mode in {"mobile", "m", "phone", "touch"} else None
