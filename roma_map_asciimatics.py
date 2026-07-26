#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ROMA AETERNA — IMPERIVM ANIMATVM.

Независимая стратегическая карта на Asciimatics.  Модуль не использует
Textual widgets и не требует текстового поля: управление идёт напрямую через
KeyboardEvent, поэтому подходит для Termux и других терминалов, где касание не
порождает mouse events.

Публичный контракт:
    ASCIIMATICS_MAP_AVAILABLE: bool
    run_asciimatics_map(player, ctx=None, caller_globals=None) -> str | None

Возвращаемые команды совместимы с прежней картой:
    "PROVINCE_MENU", "2", "5", "D", "6", "M", "N" или None.
"""
from __future__ import annotations

import logging
import math
import os
import re
from dataclasses import dataclass
from typing import Any, Iterable

log = logging.getLogger("roma.asciimatics_map")
MAP_DESIGN_ID = "imperium-animatum-asciimatics-v2-real-backend"
ASCIIMATICS_MIN_VERSION = "1.15"
LAST_RUNTIME_ERROR = ""
LAST_EXIT_REASON = "not-started"

try:
    from asciimatics.effects import Effect
    from asciimatics.event import KeyboardEvent, MouseEvent
    from asciimatics.exceptions import ResizeScreenError, StopApplication
    from asciimatics.scene import Scene
    from asciimatics.screen import Screen
    ASCIIMATICS_MAP_AVAILABLE = True
    ASCIIMATICS_IMPORT_ERROR = ""
except Exception as exc:  # optional dependency
    Effect = object  # type: ignore
    KeyboardEvent = MouseEvent = object  # type: ignore
    ResizeScreenError = StopApplication = RuntimeError  # type: ignore
    Scene = Screen = None  # type: ignore
    ASCIIMATICS_MAP_AVAILABLE = False
    ASCIIMATICS_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        value = float(value)
        return value if math.isfinite(value) else default
    except (TypeError, ValueError):
        return default


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _name(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("name", "") or "")
    return str(getattr(item, "name", "") or "")


def _clip(text: Any, width: int) -> str:
    text = str(text or "").replace("\n", " ")
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    return text[: max(0, width - 1)] + "…"


def _meter(value: Any, maximum: Any, width: int = 12) -> str:
    maximum = max(1.0, safe_float(maximum, 1.0))
    ratio = max(0.0, min(1.0, safe_float(value) / maximum))
    fill = max(0, min(width, round(width * ratio)))
    return "█" * fill + "░" * (width - fill)


THEATRES = [
    {"id": "italia", "title": "ITALIA", "ru": "Италия", "code": "ITA", "subtitle": "Ядро Республики",
     "provinces": ["Latium", "Campania", "Etruria", "Umbria", "Samnium", "Apulia", "Bruttium", "Liguria"]},
    {"id": "occidens", "title": "OCCIDENS", "ru": "Запад", "code": "OCC", "subtitle": "Галлия и Иберия",
     "provinces": ["Gallia", "Gallia Narbonensis", "Aquitania", "Belgica", "Hispania", "Lusitania", "Baetica"]},
    {"id": "septentrio", "title": "SEPTENTRIO", "ru": "Север", "code": "SEP", "subtitle": "Британия и Германия",
     "provinces": ["Germania Inferior", "Germania Superior", "Magna Germania", "Britannia", "Caledonia", "Hibernia"]},
    {"id": "mare", "title": "MARE NOSTRUM", "ru": "Средиземноморье", "code": "MAR", "subtitle": "Острова, Африка и Египет",
     "provinces": ["Sicilia", "Sardinia et Corsica", "Carthago", "Numidia", "Mauretania", "Cyrenaica", "Aegyptus"]},
    {"id": "balkani", "title": "GRAECIA ET BALKANI", "ru": "Балканы", "code": "BAL", "subtitle": "Греция и дунайский рубеж",
     "provinces": ["Macedonia", "Achaea", "Epirus", "Illyricum", "Thracia", "Dacia"]},
    {"id": "oriens", "title": "ORIENS", "ru": "Восток", "code": "ORI", "subtitle": "Анатолия, Сирия и Междуречье",
     "provinces": ["Asia Minor", "Bithynia", "Galatia", "Cappadocia", "Pontus", "Cilicia", "Syria", "Judaea", "Armenia", "Mesopotamia"]},
]
THEATRE_BY_ID = {x["id"]: x for x in THEATRES}
THEATRE_BY_PROVINCE = {p: t["id"] for t in THEATRES for p in t["provinces"]}
PROVINCE_CODES = {
    "Latium": "LAT", "Campania": "CAM", "Etruria": "ETR", "Umbria": "UMB", "Samnium": "SAM", "Apulia": "APU", "Bruttium": "BRU", "Liguria": "LIG",
    "Gallia": "GAL", "Gallia Narbonensis": "NAR", "Aquitania": "AQU", "Belgica": "BEL", "Hispania": "HIS", "Lusitania": "LUS", "Baetica": "BAE",
    "Germania Inferior": "GIN", "Germania Superior": "GSU", "Magna Germania": "MGE", "Britannia": "BRI", "Caledonia": "CAL", "Hibernia": "HIB",
    "Sicilia": "SIC", "Sardinia et Corsica": "SAR", "Carthago": "CAR", "Numidia": "NUM", "Mauretania": "MAU", "Cyrenaica": "CYR", "Aegyptus": "AEG",
    "Macedonia": "MAC", "Achaea": "ACH", "Epirus": "EPI", "Illyricum": "ILL", "Thracia": "THR", "Dacia": "DAC",
    "Asia Minor": "ASI", "Bithynia": "BIT", "Galatia": "GLT", "Cappadocia": "CAP", "Pontus": "PON", "Cilicia": "CIL", "Syria": "SYR", "Judaea": "JUD", "Armenia": "ARM", "Mesopotamia": "MES",
}

WORLD_POS = {
    "septentrio": (43, 9), "occidens": (14, 39), "italia": (43, 43),
    "balkani": (61, 39), "oriens": (82, 39), "mare": (43, 76),
}
WORLD_LINKS = [("septentrio", "italia"), ("occidens", "italia"), ("italia", "balkani"), ("balkani", "oriens"), ("italia", "mare")]

THEATRE_POS = {
    "italia": {"Liguria": (8, 12), "Etruria": (32, 16), "Umbria": (62, 12), "Latium": (30, 43), "Campania": (55, 45), "Samnium": (82, 35), "Bruttium": (55, 76), "Apulia": (83, 73)},
    "occidens": {"Lusitania": (7, 60), "Hispania": (27, 55), "Baetica": (26, 82), "Aquitania": (48, 47), "Gallia Narbonensis": (57, 68), "Gallia": (70, 35), "Belgica": (89, 20)},
    "septentrio": {"Hibernia": (8, 20), "Caledonia": (30, 14), "Britannia": (28, 52), "Magna Germania": (69, 15), "Germania Inferior": (57, 52), "Germania Superior": (86, 62)},
    "mare": {"Mauretania": (7, 74), "Sardinia et Corsica": (25, 28), "Numidia": (32, 71), "Sicilia": (47, 42), "Carthago": (52, 67), "Cyrenaica": (74, 73), "Aegyptus": (91, 55)},
    "balkani": {"Illyricum": (10, 55), "Epirus": (31, 78), "Macedonia": (42, 49), "Dacia": (53, 12), "Achaea": (66, 71), "Thracia": (80, 33)},
    "oriens": {"Pontus": (10, 13), "Bithynia": (31, 16), "Asia Minor": (55, 18), "Armenia": (15, 48), "Cappadocia": (39, 48), "Galatia": (62, 47), "Cilicia": (79, 55), "Mesopotamia": (18, 80), "Syria": (52, 79), "Judaea": (85, 82)},
}

MODE_ORDER = ("political", "military", "economic", "religion")
MODE_LABELS = {"political": "POLITICA", "military": "MILITIA", "economic": "OECONOMIA", "religion": "RELIGIO"}
STATUS_LABEL = {"owned": "ROMA", "owned_enemy": "CONTEST", "frontier": "LIMES", "enemy": "HOSTES", "unknown": "IGNOTA"}


def _province_defs(ctx: dict) -> list[dict]:
    return [x for x in _list(ctx.get("PROVINCES_DATA")) if isinstance(x, dict) and x.get("name")]


def _base_province(ctx: dict, name: str) -> dict:
    fn = ctx.get("province_by_name")
    if callable(fn):
        try:
            value = fn(name)
            if isinstance(value, dict):
                return value
        except Exception:
            pass
    return next((x for x in _province_defs(ctx) if x.get("name") == name), {})


def _live_province(player: Any, ctx: dict, name: str) -> dict:
    base = dict(_base_province(ctx, name))
    for item in getattr(player, "provinces", None) or ():
        if _name(item) == name:
            live = item if isinstance(item, dict) else vars(item)
            merged = dict(base)
            merged.update(live)
            if not merged.get("cities") and base.get("cities"):
                merged["cities"] = base["cities"]
            return merged
    return base


def _owned_names(player: Any) -> set[str]:
    return {_name(x) for x in getattr(player, "provinces", None) or () if _name(x)}


def _frontier_names(player: Any, ctx: dict, owned: set[str]) -> set[str]:
    fn = ctx.get("frontier_provinces")
    if callable(fn):
        try:
            return {_name(x) for x in fn(player) if _name(x)}
        except Exception:
            pass
    result: set[str] = set()
    for name in owned:
        result.update(str(x) for x in _list(_base_province(ctx, name).get("neighbors")))
    return result - owned


def _enemy_names(player: Any) -> set[str]:
    result: set[str] = set()
    for item in getattr(player, "enemy_armies", None) or ():
        value = item.get("province") if isinstance(item, dict) else getattr(item, "province", None)
        if value:
            result.add(str(value))
    for item in getattr(player, "enemy_ai_sieges", None) or ():
        if isinstance(item, dict) and item.get("province"):
            result.add(str(item["province"]))
    return result


def _status_sets(player: Any, ctx: dict) -> tuple[set[str], set[str], set[str]]:
    owned = _owned_names(player)
    return owned, _frontier_names(player, ctx, owned), _enemy_names(player)


def _status(name: str, owned: set[str], frontier: set[str], enemies: set[str]) -> str:
    if name in owned:
        return "owned_enemy" if name in enemies else "owned"
    if name in enemies:
        return "enemy"
    if name in frontier:
        return "frontier"
    return "unknown"


def _cities(province: dict) -> list[dict]:
    return [x for x in _list(province.get("cities")) if isinstance(x, dict)]


def _legions(player: Any, province: dict, name: str) -> list[Any]:
    locations = {name} | {str(x.get("name")) for x in _cities(province) if x.get("name")}
    if name == "Latium":
        locations.add("Roma")
    return [x for x in getattr(player, "legions", None) or () if str(getattr(x, "location", "")) in locations]


def _enemy_armies(player: Any, name: str) -> list[Any]:
    return [x for x in getattr(player, "enemy_armies", None) or () if str(x.get("province") if isinstance(x, dict) else getattr(x, "province", "")) == name]


def _campaign_progress(player: Any, ctx: dict, province: dict) -> tuple[int, int]:
    fn = ctx.get("city_campaign_progress")
    if callable(fn):
        try:
            a, b = fn(player, province.get("name", ""))
            return max(0, safe_int(a)), max(1, safe_int(b, 1))
        except Exception:
            pass
    cities = _cities(province)
    return sum(bool(x.get("captured")) for x in cities), max(1, len(cities))


def _economy_state(player: Any) -> dict:
    for attr in ("economy_state", "advanced_economy", "economy"):
        value = getattr(player, attr, None)
        if isinstance(value, dict):
            return value
    return {}


def _barbarian_summary(player: Any) -> tuple[int, int, int]:
    world = _dict(getattr(player, "barbarian_world", {}))
    frontiers = [x for x in _dict(world.get("frontiers")).values() if isinstance(x, dict)]
    pressure = max([safe_int(x.get("pressure")) for x in frontiers] or [0])
    camps = len(_list(world.get("camps")))
    migrations = len([x for x in _list(world.get("migrations")) if isinstance(x, dict) and x.get("stage") != "resolved"])
    return pressure, camps, migrations


def _latest_annals(player: Any) -> list[str]:
    state = _dict(getattr(player, "annals_state", {}))
    history = [x for x in _list(state.get("history")) if isinstance(x, dict)]
    if not history:
        return []
    record = history[-1]
    lines: list[str] = []
    for key in ("summary", "narrative", "headline"):
        value = record.get(key)
        if isinstance(value, str) and value.strip():
            lines.append(value.strip())
    for event in _list(record.get("events"))[-3:]:
        if isinstance(event, dict):
            text = event.get("text") or event.get("title") or event.get("message")
            if text:
                lines.append(str(text))
    return lines[:3]


@dataclass
class HitRegion:
    x1: int
    y1: int
    x2: int
    y2: int
    kind: str
    value: str

    def contains(self, x: int, y: int) -> bool:
        return self.x1 <= x <= self.x2 and self.y1 <= y <= self.y2


class MapSession:
    """Pure state/controller.  Rendering backend is deliberately thin."""

    def __init__(self, player: Any, ctx: dict):
        self.player = player
        self.ctx = ctx
        self.result: str | None = None
        self.view = "overview"
        self.mode = "political"
        self.theatre_index = 0
        self.province_index = 0
        self.tab = 0
        self.help = False
        self.notice = "ASCIIMATICS ACTIVE · стрелки/WASD — выбор · Enter — открыть · H — помощь"
        self.hits: list[HitRegion] = []
        self.frame = 0

    @property
    def theatre(self) -> dict:
        return THEATRES[self.theatre_index % len(THEATRES)]

    @property
    def province_name(self) -> str:
        provinces = self.theatre["provinces"]
        return provinces[self.province_index % len(provinces)]

    def cycle_mode(self, delta: int = 1) -> None:
        i = MODE_ORDER.index(self.mode)
        self.mode = MODE_ORDER[(i + delta) % len(MODE_ORDER)]
        self.notice = f"Режим карты: {MODE_LABELS[self.mode]}"

    def back(self) -> None:
        if self.help:
            self.help = False
        elif self.view == "province":
            self.view = "theatre"
        elif self.view == "theatre":
            self.view = "overview"
        else:
            self.result = None
            raise StopApplication("return")

    def open_current(self) -> None:
        if self.view == "overview":
            self.view = "theatre"
            self.province_index = 0
        elif self.view == "theatre":
            self.view = "province"
            self.tab = 0
        else:
            self.tab = (self.tab + 1) % 5

    def move(self, delta: int) -> None:
        if self.view == "overview":
            self.theatre_index = (self.theatre_index + delta) % len(THEATRES)
        elif self.view == "theatre":
            self.province_index = (self.province_index + delta) % len(self.theatre["provinces"])
        else:
            self.tab = (self.tab + delta) % 5

    def finish(self, result: str | None) -> None:
        self.result = result
        raise StopApplication("map command")

    def direct_number(self, number: int) -> None:
        if self.view == "overview" and 1 <= number <= len(THEATRES):
            self.theatre_index = number - 1
            self.open_current()
        elif self.view == "theatre" and 1 <= number <= len(self.theatre["provinces"]):
            self.province_index = number - 1
            self.open_current()
        elif self.view == "province" and 1 <= number <= 5:
            self.tab = number - 1

    def key(self, code: int) -> bool:
        """Handle one raw Asciimatics key code.

        Printable commands execute immediately.  No Textual Input, input() or
        trailing Enter is involved.  Arrow constants are accepted from the
        active Screen backend, while WASD/J/K remain portable fallbacks.
        """
        if code in (27,):
            self.back()
            return True
        if code in (10, 13):
            self.open_current()
            return True
        if Screen is not None:
            if code in (getattr(Screen, "KEY_UP", -999), getattr(Screen, "KEY_LEFT", -998)):
                self.move(-1)
                return True
            if code in (getattr(Screen, "KEY_DOWN", -997), getattr(Screen, "KEY_RIGHT", -996)):
                self.move(1)
                return True
            if code == getattr(Screen, "KEY_PAGE_UP", -995):
                self.move(-1)
                return True
            if code == getattr(Screen, "KEY_PAGE_DOWN", -994):
                self.move(1)
                return True
        try:
            ch = chr(code).upper()
        except (ValueError, OverflowError, TypeError):
            return False

        if self.help:
            if ch in ("H", "?", "B", "Q"):
                self.help = False
                return True
            return True

        if ch in "123456789":
            self.direct_number(int(ch))
            return True
        if ch == "0" and self.view == "theatre":
            self.direct_number(10)
            return True
        if ch in ("W", "A", "K"):
            self.move(-1)
            return True
        if ch in ("S", "J"):
            self.move(1)
            return True
        if ch in ("E", " "):
            self.open_current()
            return True
        if ch == "B":
            self.back()
            return True
        if ch == "T":
            self.cycle_mode()
            return True
        if ch in ("H", "?"):
            self.help = True
            return True
        if ch == "Q":
            self.finish(None)
        if ch == "O":
            self.finish("PROVINCE_MENU")

        # Province dossier shortcuts deliberately use letters, so numeric
        # keys remain unambiguous tab selectors 1..5.
        if self.view == "province":
            commands = {
                "L": "2",   # legions / armies
                "F": "5",   # fiscus / economy
                "R": "D",   # religion
                "P": "6",   # world politics
                "C": "M",   # cities
                "N": "N",   # annals
            }
            if ch in commands:
                self.finish(commands[ch])
        return False

    def click(self, x: int, y: int) -> bool:
        for hit in reversed(self.hits):
            if hit.contains(x, y):
                if hit.kind == "theatre":
                    self.theatre_index = int(hit.value)
                    self.view = "theatre"; self.province_index = 0
                elif hit.kind == "province":
                    self.province_index = int(hit.value)
                    self.view = "province"; self.tab = 0
                elif hit.kind == "command":
                    self.finish(hit.value or None)
                return True
        return False


if ASCIIMATICS_MAP_AVAILABLE:
    class ImperialMapEffect(Effect):
        def __init__(self, screen: Any, session: MapSession):
            super().__init__(screen)
            self.session = session

        @property
        def stop_frame(self) -> int:
            return 0

        @property
        def frame_update_count(self) -> int:
            return 2

        def reset(self) -> None:
            pass

        def _update(self, frame_no: int) -> None:
            self.session.frame = frame_no
            _draw(self.screen, self.session)

        def process_event(self, event: Any) -> Any:
            if isinstance(event, KeyboardEvent):
                return None if self.session.key(event.key_code) else event
            if isinstance(event, MouseEvent):
                left = getattr(MouseEvent, "LEFT_CLICK", 1)
                double = getattr(MouseEvent, "DOUBLE_CLICK", 2)
                if event.buttons & (left | double):
                    return None if self.session.click(event.x, event.y) else event
            return event


def _col(name: str) -> int:
    table = {
        "black": "COLOUR_BLACK", "red": "COLOUR_RED", "green": "COLOUR_GREEN",
        "yellow": "COLOUR_YELLOW", "blue": "COLOUR_BLUE", "magenta": "COLOUR_MAGENTA",
        "cyan": "COLOUR_CYAN", "white": "COLOUR_WHITE",
    }
    return int(getattr(Screen, table.get(name, "COLOUR_WHITE"), 7)) if Screen is not None else 7


def _attr(name: str) -> int:
    return int(getattr(Screen, {"bold": "A_BOLD", "reverse": "A_REVERSE", "normal": "A_NORMAL"}.get(name, "A_NORMAL"), 0)) if Screen is not None else 0


def _print(screen: Any, text: Any, x: int, y: int, width: int | None = None,
           fg: str = "white", bg: str = "black", attr: str = "normal") -> None:
    if y < 0 or y >= screen.height or x >= screen.width:
        return
    if x < 0:
        text = str(text)[-x:]
        x = 0
    limit = screen.width - x
    if width is not None:
        limit = min(limit, width)
    text = _clip(text, max(0, limit))
    if text:
        screen.print_at(text, x, y, _col(fg), _attr(attr), _col(bg))


def _fill(screen: Any, x: int, y: int, w: int, h: int, bg: str = "black") -> None:
    row = " " * max(0, w)
    for yy in range(y, min(screen.height, y + h)):
        _print(screen, row, x, yy, w, "white", bg)


def _box(screen: Any, x: int, y: int, w: int, h: int, title: str = "", fg: str = "yellow", bg: str = "black") -> None:
    if w < 4 or h < 3:
        return
    _fill(screen, x, y, w, h, bg)
    _print(screen, "┌" + "─" * (w - 2) + "┐", x, y, w, fg, bg)
    for yy in range(y + 1, y + h - 1):
        _print(screen, "│", x, yy, 1, fg, bg)
        _print(screen, "│", x + w - 1, yy, 1, fg, bg)
    _print(screen, "└" + "─" * (w - 2) + "┘", x, y + h - 1, w, fg, bg)
    if title:
        _print(screen, f" {title} ", x + 2, y, max(0, w - 4), "white", bg, "bold")


def _line(screen: Any, x1: int, y1: int, x2: int, y2: int, fg: str = "blue", phase: int = 0) -> None:
    dx = abs(x2 - x1); dy = -abs(y2 - y1)
    sx = 1 if x1 < x2 else -1; sy = 1 if y1 < y2 else -1
    err = dx + dy; step = 0
    while True:
        if step % 2 == phase % 2:
            _print(screen, "·", x1, y1, 1, fg)
        if x1 == x2 and y1 == y2:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy; x1 += sx
        if e2 <= dx:
            err += dx; y1 += sy
        step += 1


def _status_colour(status: str) -> str:
    return {"owned": "green", "owned_enemy": "yellow", "frontier": "yellow", "enemy": "red", "unknown": "blue"}.get(status, "white")


def _node(screen: Any, x: int, y: int, label: str, selected: bool, status: str,
          width: int = 7, colour: str | None = None) -> tuple[int, int, int, int]:
    fg = "black" if selected else (colour or _status_colour(status))
    bg = "yellow" if selected else "black"
    attr = "bold" if selected or status in ("enemy", "owned_enemy") else "normal"
    text = f"[{label.center(max(1, width - 2))}]"
    _print(screen, text, x, y, width, fg, bg, attr)
    return x, y, x + min(width, len(text)) - 1, y




def _province_map_colour(s: MapSession, name: str, status: str) -> str:
    if s.mode == "political":
        return _status_colour(status)
    province = _live_province(s.player, s.ctx, name)
    if s.mode == "military":
        if _enemy_armies(s.player, name) or status in ("enemy", "owned_enemy"):
            return "red"
        if _legions(s.player, province, name):
            return "cyan"
        return "yellow" if status == "frontier" else "blue"
    if s.mode == "economic":
        wealth = safe_int(province.get("wealth"))
        population = sum(safe_int(x.get("population")) for x in _cities(province))
        score = wealth * 2 + population / 120
        return "green" if score >= 7 else "yellow" if score >= 3 else "red" if score > 0 else "blue"
    religion = str(province.get("religion", "paganism"))
    return {"paganism": "yellow", "judaism": "cyan", "christianity": "white"}.get(religion, "magenta")


def _theatre_map_colour(s: MapSession, theatre: dict, statuses: list[str]) -> str:
    if s.mode == "political":
        danger = sum(x in ("enemy", "owned_enemy") for x in statuses)
        roman = sum(x in ("owned", "owned_enemy") for x in statuses)
        return "red" if danger else "green" if roman == len(statuses) else "yellow" if roman else "blue"
    colours = [_province_map_colour(s, name, status) for name, status in zip(theatre["provinces"], statuses)]
    priority = ("red", "yellow", "cyan", "green", "white", "magenta", "blue")
    return max(priority, key=lambda c: colours.count(c)) if colours else "blue"

def _header(screen: Any, s: MapSession) -> int:
    width = screen.width
    year = safe_int(getattr(s.player, "year", 700), 700)
    turn = safe_int(getattr(s.player, "turn", 1), 1)
    version = str(s.ctx.get("GAME_VERSION", "?"))
    _fill(screen, 0, 0, width, 4, "black")
    _print(screen, "✦ IMPERIVM ANIMATVM · ASCIIMATICS ✦", 1, 0, width - 2, "yellow", "black", "bold")
    _print(screen, f"{year} AUC · ход {turn} · {MODE_LABELS[s.mode]} · v{version}", 1, 1, width - 2, "white")
    owned, frontier, enemies = _status_sets(s.player, s.ctx)
    pressure, camps, migrations = _barbarian_summary(s.player)
    _print(screen, f"ROMA {len(owned)}   LIMES {len(frontier)}   HOSTES {len(enemies)}   BARBARICVM {pressure}/100", 1, 2, width - 2, "cyan")
    _print(screen, "═" * width, 0, 3, width, "yellow")
    return 4


def _footer(screen: Any, s: MapSession) -> None:
    y = screen.height - 3
    _print(screen, "═" * screen.width, 0, y, screen.width, "yellow")
    if s.view == "overview":
        help_text = "←→/WASD театр · Enter открыть · 1–6 сразу · T режим · H помощь · Q выход"
    elif s.view == "theatre":
        help_text = "↑↓/WASD провинция · Enter досье · цифра сразу · B назад · T режим · Q выход"
    else:
        help_text = "←→/1–5 вкладка · B назад · L армия · F экономика · R религия · P мир · C города · N летопись"
    _print(screen, help_text, 1, y + 1, screen.width - 2, "white")
    _print(screen, s.notice, 1, y + 2, screen.width - 2, "yellow")


def _draw_overview(screen: Any, s: MapSession, y0: int, h: int) -> None:
    owned, frontier, enemies = _status_sets(s.player, s.ctx)
    map_h = max(9, h - 8)
    x0, w = 1, screen.width - 2
    _box(screen, x0, y0, w, map_h, "ORBIS TERRARVM", "yellow")
    positions: dict[str, tuple[int, int]] = {}
    for tid, (px, py) in WORLD_POS.items():
        positions[tid] = (x0 + 2 + int((w - 12) * px / 100), y0 + 2 + int((map_h - 5) * py / 100))
    for a, b in WORLD_LINKS:
        _line(screen, *positions[a], *positions[b], "blue", s.frame // 4)
    s.hits.clear()
    for idx, theatre in enumerate(THEATRES):
        tx, ty = positions[theatre["id"]]
        statuses = [_status(p, owned, frontier, enemies) for p in theatre["provinces"]]
        roman = sum(x in ("owned", "owned_enemy") for x in statuses)
        danger = sum(x in ("enemy", "owned_enemy") for x in statuses)
        state = "enemy" if danger else "owned" if roman == len(statuses) else "frontier" if roman else "unknown"
        region = _node(screen, tx - 4, ty, theatre["code"], idx == s.theatre_index, state, 9,
                       _theatre_map_colour(s, theatre, statuses))
        s.hits.append(HitRegion(*region, "theatre", str(idx)))
    panel_y = y0 + map_h
    selected = s.theatre
    statuses = [_status(p, owned, frontier, enemies) for p in selected["provinces"]]
    roman = sum(x in ("owned", "owned_enemy") for x in statuses)
    danger = sum(x in ("enemy", "owned_enemy") for x in statuses)
    _print(screen, f"{s.theatre_index + 1}. {selected['title']} — {selected['subtitle']}", 2, panel_y, w - 2, "yellow", attr="bold")
    _print(screen, f"ROMA {roman}/{len(statuses)}  LIMES {statuses.count('frontier')}  HOSTES {danger}  {_meter(roman, len(statuses), 18)}", 2, panel_y + 1, w - 2, "white")


def _theatre_coordinates(s: MapSession, x: int, y: int, w: int, h: int) -> dict[str, tuple[int, int]]:
    layout = THEATRE_POS.get(s.theatre["id"], {})
    return {name: (x + 2 + int((w - 10) * px / 100), y + 2 + int((h - 4) * py / 100)) for name, (px, py) in layout.items()}


def _draw_theatre(screen: Any, s: MapSession, y0: int, h: int) -> None:
    owned, frontier, enemies = _status_sets(s.player, s.ctx)
    compact = screen.width < 78
    map_h = max(10, int(h * (0.58 if compact else 0.72)))
    _box(screen, 1, y0, screen.width - 2, map_h, f"THEATRVM · {s.theatre['title']}", "yellow")
    positions = _theatre_coordinates(s, 1, y0, screen.width - 2, map_h)
    names = set(s.theatre["provinces"])
    for name in s.theatre["provinces"]:
        p = _base_province(s.ctx, name)
        for other in _list(p.get("neighbors")):
            other = str(other)
            if other in names and name < other and name in positions and other in positions:
                fg = "red" if name in enemies or other in enemies else "blue"
                _line(screen, *positions[name], *positions[other], fg, s.frame // 3)
    s.hits.clear()
    for idx, name in enumerate(s.theatre["provinces"]):
        if name not in positions:
            continue
        px, py = positions[name]
        status = _status(name, owned, frontier, enemies)
        region = _node(screen, px - 3, py, PROVINCE_CODES.get(name, name[:3].upper()), idx == s.province_index, status, 7,
                       _province_map_colour(s, name, status))
        s.hits.append(HitRegion(*region, "province", str(idx)))
    list_y = y0 + map_h
    available = max(1, screen.height - 3 - list_y)
    cols = 1 if screen.width < 76 else 2
    all_provinces = s.theatre["provinces"]
    start = 0
    if cols == 1 and len(all_provinces) > available:
        start = max(0, min(s.province_index - available // 2, len(all_provinces) - available))
        visible = list(enumerate(all_provinces[start:start + available], start))
        per_col = available
    else:
        visible = list(enumerate(all_provinces))
        per_col = max(1, math.ceil(len(all_provinces) / cols))
    col_w = (screen.width - 4) // cols
    for idx, name in visible:
        local = idx - start if cols == 1 else idx
        col, row = local // per_col, local % per_col
        if row >= available:
            continue
        status = _status(name, owned, frontier, enemies)
        prefix = "▶" if idx == s.province_index else " "
        _print(screen, f"{prefix}{idx + 1:>2}. {_clip(name, col_w - 15):<{max(1,col_w-15)}} {STATUS_LABEL[status]}", 2 + col * col_w, list_y + row, col_w - 1, _status_colour(status), attr="bold" if idx == s.province_index else "normal")


def _province_tab_lines(s: MapSession) -> tuple[str, list[str]]:
    name = s.province_name
    p = _live_province(s.player, s.ctx, name)
    cities = _cities(p)
    population = sum(max(0, safe_int(x.get("population"))) for x in cities)
    done, total = _campaign_progress(s.player, s.ctx, p)
    legions = _legions(s.player, p, name)
    enemies = _enemy_armies(s.player, name)
    tabs = ["STATUS", "URBES", "EXERCITUS", "RELIGIO", "AERARIVM"]
    title = tabs[s.tab]
    lines: list[str] = []
    if s.tab == 0:
        lines = [
            f"Статус: {STATUS_LABEL[_status(name, *_status_sets(s.player, s.ctx))]}",
            f"Города: {len(cities)}   Население: {population}",
            f"Богатство: {safe_int(p.get('wealth'))}   Смута: {safe_int(p.get('unrest'))}",
            f"Кампания: {done}/{total}  {_meter(done, total, 22)}",
            f"Доступ: {p.get('campaign_access', 'land')}   Морская зона: {p.get('sea_zone', '—')}",
            f"Соседи: {', '.join(str(x) for x in _list(p.get('neighbors'))) or 'нет'}",
        ]
    elif s.tab == 1:
        if cities:
            for i, city in enumerate(cities[:14], 1):
                marker = "■" if city.get("captured") else "□"
                lines.append(f"{marker} {i:02}. {city.get('name','Urbs')} · {city.get('type','город')} · POP {safe_int(city.get('population'))} · DEF {safe_int(city.get('difficulty'),1)}")
        else:
            lines = ["Городской реестр пуст."]
    elif s.tab == 2:
        lines = [f"Римские силы: {len(legions)}   Вражеские: {len(enemies)}"]
        for legion in legions[:8]:
            lines.append(f"■ {getattr(legion,'name','Legio')} · STR {getattr(legion,'strength','—')} · MOR {getattr(legion,'morale','—')} · Q {getattr(legion,'quality','—')}")
        for army in enemies[:8]:
            get = army.get if isinstance(army, dict) else lambda k, d='—': getattr(army, k, d)
            lines.append(f"◆ {get('name','Hostes')} · STR {get('strength')} · MOR {get('morale')}")
        if len(lines) == 1:
            lines.append("В области нет полевых армий.")
    elif s.tab == 3:
        pressure = _dict(p.get("religion_pressure"))
        lines = [
            f"Доминирующий культ: {p.get('religion','paganism')}",
            f"Религиозная целостность: {safe_int(p.get('religious_integrity'))}%  {_meter(p.get('religious_integrity'),100,22)}",
            f"Обращение: {safe_int(p.get('conversion_progress'))}%  {_meter(p.get('conversion_progress'),100,22)}",
        ]
        for key, value in pressure.items():
            lines.append(f"{key}: {safe_int(value)}%")
    else:
        eco = _economy_state(s.player)
        lines = [
            f"Провинциальное богатство: {safe_int(p.get('wealth'))}",
            f"Население: {population}",
            f"Казна державы: {safe_int(getattr(s.player,'gold',0))}",
            f"Инфляция: {safe_float(eco.get('inflation',0))*100:.1f}%",
            f"Долг: {safe_float(eco.get('debt',0)):.0f}",
            f"Уверенность: {safe_float(eco.get('confidence',0))*100:.0f}%",
        ]
    return title, lines


def _draw_province(screen: Any, s: MapSession, y0: int, h: int) -> None:
    name = s.province_name
    status = _status(name, *_status_sets(s.player, s.ctx))
    _box(screen, 1, y0, screen.width - 2, h, f"PROVINCIA · {name.upper()} · {STATUS_LABEL[status]}", _status_colour(status))
    tabs = ["STATUS", "URBES", "EXERCITUS", "RELIGIO", "AERARIVM"]
    x = 3
    for i, tab in enumerate(tabs):
        fg, bg = ("black", "yellow") if i == s.tab else ("white", "black")
        label = f" {i+1}:{tab} "
        _print(screen, label, x, y0 + 2, len(label), fg, bg, "bold" if i == s.tab else "normal")
        x += len(label) + 1
        if x >= screen.width - 10:
            break
    title, lines = _province_tab_lines(s)
    _print(screen, title, 3, y0 + 4, screen.width - 6, "yellow", attr="bold")
    max_lines = max(1, h - 7)
    for i, line in enumerate(lines[:max_lines]):
        colour = "red" if line.startswith("◆") else "green" if line.startswith("■") else "white"
        _print(screen, line, 3, y0 + 6 + i, screen.width - 6, colour)
    annals = _latest_annals(s.player)
    if annals and len(lines) < max_lines - 3:
        yy = y0 + 7 + len(lines)
        _print(screen, "ULTIMA ANNALES", 3, yy, screen.width - 6, "cyan", attr="bold")
        for text in annals[:2]:
            yy += 1
            _print(screen, "· " + text, 3, yy, screen.width - 6, "white")


def _draw_help(screen: Any) -> None:
    w = min(screen.width - 4, 68); h = min(screen.height - 6, 22)
    x = (screen.width - w) // 2; y = (screen.height - h) // 2
    _box(screen, x, y, w, h, "AUXILIVM · УПРАВЛЕНИЕ", "yellow", "blue")
    lines = [
        "Стрелки / W A S D / J K — перемещение выбора",
        "Enter / E / пробел — открыть выбранный объект",
        "1–6 — театр; в театре — номер провинции",
        "T — цикл политической, военной, экономической и религиозной карты",
        "B / Esc — назад; Q — выход; O — старое меню провинций",
        "В досье: ←→ или 1–5 меняют вкладку; L армия; F экономика;",
        "R религия; P мировая политика; C города; N летопись.",
        "",
        "Касание работает только в терминалах с SGR mouse mode.",
        "Клавиатура является основным и полностью независимым способом ввода.",
        "",
        "H или ? — закрыть эту справку.",
    ]
    for i, line in enumerate(lines[:h-4]):
        _print(screen, line, x + 2, y + 2 + i, w - 4, "white", "blue")


def _draw(screen: Any, s: MapSession) -> None:
    try:
        screen.clear_buffer(_col("white"), _attr("normal"), _col("black"))
    except Exception:
        try:
            screen.clear()
        except Exception:
            pass
    y0 = _header(screen, s)
    content_h = max(3, screen.height - y0 - 3)
    if screen.width < 44 or screen.height < 18:
        _box(screen, 0, y0, screen.width, content_h, "TERMINALIS PARVA", "red")
        _print(screen, "Увеличьте окно минимум до 44×18.", 2, y0 + 2, screen.width - 4, "white")
    elif s.view == "overview":
        _draw_overview(screen, s, y0, content_h)
    elif s.view == "theatre":
        _draw_theatre(screen, s, y0, content_h)
    else:
        _draw_province(screen, s, y0, content_h)
    _footer(screen, s)
    if s.help:
        _draw_help(screen)


def render_text_snapshot(player: Any, ctx: dict | None = None, width: int = 72) -> str:
    """Тестовый текстовый снимок без Asciimatics/curses."""
    ctx = ctx or {}
    owned, frontier, enemies = _status_sets(player, ctx)
    lines = ["IMPERIVM ANIMATVM · ASCIIMATICS", f"ROMA {len(owned)} · LIMES {len(frontier)} · HOSTES {len(enemies)}"]
    for i, theatre in enumerate(THEATRES, 1):
        statuses = [_status(x, owned, frontier, enemies) for x in theatre["provinces"]]
        lines.append(_clip(f"{i}. {theatre['ru']}: ROMA {sum(x in ('owned','owned_enemy') for x in statuses)}/{len(statuses)} · HOSTES {sum(x in ('enemy','owned_enemy') for x in statuses)}", width))
    return "\n".join(lines)


def run_asciimatics_map(player: Any, ctx: dict | None = None,
                         caller_globals: dict | None = None) -> str | None:
    """Run the genuine Asciimatics backend and return a game command.

    `LAST_EXIT_REASON` and `LAST_RUNTIME_ERROR` make fallback explicit.  The
    caller can therefore distinguish a normal Q/B exit from a backend failure
    and must never silently substitute Textual under the Asciimatics banner.
    """
    global LAST_RUNTIME_ERROR, LAST_EXIT_REASON
    LAST_RUNTIME_ERROR = ""
    LAST_EXIT_REASON = "starting"
    if not ASCIIMATICS_MAP_AVAILABLE:
        LAST_EXIT_REASON = "dependency-missing"
        LAST_RUNTIME_ERROR = ASCIIMATICS_IMPORT_ERROR or "asciimatics is not installed"
        return None
    if ctx is None:
        g = caller_globals or {}
        keys = (
            "PROVINCES_DATA", "GAME_VERSION", "frontier_provinces",
            "city_campaign_progress", "province_by_name", "ensure_all_states",
            "UI_RUNTIME_MODE", "MAP_ENGINE_MODE",
        )
        ctx = {k: g[k] for k in keys if k in g}
    ensure = ctx.get("ensure_all_states")
    if callable(ensure):
        try:
            ensure(player)
        except Exception:
            pass
    session = MapSession(player, ctx)

    def _main(screen: Any, state: MapSession) -> None:
        effect = ImperialMapEffect(screen, state)
        scene = Scene([effect], -1, clear=True, name="imperium-asciimatics")
        screen.play(
            [scene],
            stop_on_resize=True,
            repeat=False,
            allow_int=True,
            unhandled_input=lambda event: None,
        )

    while True:
        try:
            Screen.wrapper(_main, arguments=[session])
            LAST_EXIT_REASON = "user-exit"
            break
        except ResizeScreenError:
            LAST_EXIT_REASON = "resize"
            continue
        except StopApplication:
            # Screen.play normally consumes this exception, but older or
            # patched curses backends may propagate it through wrapper().
            LAST_EXIT_REASON = "user-exit"
            break
        except KeyboardInterrupt:
            session.result = None
            LAST_EXIT_REASON = "interrupt"
            break
        except Exception as exc:
            LAST_EXIT_REASON = "runtime-error"
            LAST_RUNTIME_ERROR = f"{type(exc).__name__}: {exc}"
            log.warning("Asciimatics map failed: %s", LAST_RUNTIME_ERROR, exc_info=True)
            return None
    allowed = {None, "PROVINCE_MENU", "2", "5", "D", "6", "M", "N"}
    if session.result not in allowed:
        LAST_EXIT_REASON = "invalid-result"
        LAST_RUNTIME_ERROR = f"unexpected map result: {session.result!r}"
        return None
    return session.result


if __name__ == "__main__":
    class _P:
        year = 700; turn = 1; gold = 400; provinces = [{"name": "Latium"}, {"name": "Campania"}]
        legions = []; enemy_armies = []; enemy_ai_sieges = []
    print(render_text_snapshot(_P(), {"PROVINCES_DATA": []}))
    if not ASCIIMATICS_MAP_AVAILABLE:
        print("asciimatics unavailable:", ASCIIMATICS_IMPORT_ERROR)
