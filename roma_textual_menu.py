# -*- coding: utf-8 -*-
"""
roma_textual_menu.py — современный командный интерфейс Roma Aeterna.

Дизайн «TABVLARIVM IMPERATORIS» (v8)
================================
Экран перестроен как античное государственное табулярий-ведомство:

* порфирно-бордовая, бронзовая и мраморная палитра;
* верхняя лента ресурсов, даты, эпохи и сложности;
* пять ведомств с карточками приказов и тревожными печатями;
* отдельные панели Consilium, Imperium и Orbis Terrarum;
* сенсорное управление, горячие клавиши, поиск и мобильная компоновка;
* плавное появление интерфейса и анимированная смена ведомств.

Контракт с игрой не изменился:
    TEXTUAL_AVAILABLE : bool
    run_textual_menu(player, sections, ctx=None, caller_globals=None) -> str|None

Функция возвращает тот же приказ ("1", "M", "P", ... "Q") либо "CHEAT".
None означает, что вызывающий код должен перейти к Rich/ANSI fallback.
"""

from __future__ import annotations

import os
import sys
import logging
from string import Template

log = logging.getLogger("roma.textual_menu")

DESIGN_ID = "tabularium-imperium-mobile-v9"

# ─── Мягкий импорт Textual ─────────────────────────────────────────────────
try:
    from textual.app import App, ComposeResult
    from textual.containers import Horizontal, Vertical
    try:
        from textual.containers import VerticalScroll
    except Exception:  # старые Android-сборки Textual
        VerticalScroll = Vertical
    from textual.widgets import Button, Input, Static
    TEXTUAL_AVAILABLE = True
except Exception as _e:  # ImportError и всё, что Pydroid может подкинуть
    log.info("Textual недоступен: %s", _e)
    TEXTUAL_AVAILABLE = False

try:  # Binding появился рано, но подстрахуемся: без него — 3-кортежи.
    from textual.binding import Binding
    _HAS_BINDING = True
except Exception:  # pragma: no cover
    Binding = None  # type: ignore
    _HAS_BINDING = False

try:
    from rich.markup import escape as _esc
except Exception:  # pragma: no cover
    def _esc(text):  # type: ignore
        return str(text).replace("[", r"\[")


# ─── Палитра: TABVLARIVM IMPERATORIS ──────────────────────────────────────
# Бордовый порфир, патинированная бронза, тёмный мрамор и слоновая кость.
# Это не буквальная копия чужого интерфейса, а самостоятельная TUI-композиция
# в эстетике античной grand strategy.
PALETTE = {
    "bg":             "#0d090a",
    "topbar":         "#180d10",
    "rail":           "#120a0c",
    "panel":          "#1d1415",
    "panel_high":     "#2a1b1d",
    "focus":          "#3a2024",
    "line":           "#4b3430",
    "line_hot":       "#8d6437",
    "primary":        "#b88a45",
    "primary_bright": "#efd58c",
    "text":           "#eadfca",
    "muted":          "#aa9380",
    "success":        "#7faa79",
    "warning":        "#d6a84f",
    "danger":         "#ce5b55",
    "violet":         "#a77694",
    "economy":        "#b9a15f",
    "research":       "#6fa8a1",
    "system":         "#9b8f82",
    "crimson_dark":   "#4d121c",
    "crimson":        "#7a1f2c",
    "marble":         "#d8c9ad",
    "bronze":         "#9a6b3a",
}

# Старые ключи палитры оставлены для внешних тестов и вспомогательных функций.
PALETTE.update({
    "gold": PALETTE["warning"],
    "gold_bright": PALETTE["primary_bright"],
    "parchment": PALETTE["text"],
    "dim": PALETTE["muted"],
    "crimson": PALETTE["danger"],
    "green": PALETTE["success"],
    "red": PALETTE["danger"],
    "amber": PALETTE["warning"],
    "cyan": PALETTE["research"],
    "purple": PALETTE["violet"],
    "footer_bg": PALETTE["topbar"],
    "panel_alt": PALETTE["focus"],
    "rule": PALETTE["line"],
    "rule_hot": PALETTE["line_hot"],
})

# Обратная совместимость со старыми именами.
GOLD      = PALETTE["warning"]
CRIMSON   = PALETTE["danger"]
PARCHMENT = PALETTE["text"]
BLUE      = PALETTE["primary"]
CYAN      = PALETTE["research"]
GREEN     = PALETTE["success"]
PURPLE    = PALETTE["violet"]
GREY      = PALETTE["muted"]
BG        = PALETTE["bg"]

# Акцент раздела: и заголовок, и левая линейка карточки.
_SECTION_ACCENTS = {
    "Кампания":           PALETTE["primary"],
    "Государство":        PALETTE["violet"],
    "Экономика":          PALETTE["economy"],
    "Развитие и события": PALETTE["research"],
    "Развитие":           PALETTE["research"],
    "Система":            PALETTE["system"],
}
_SECTION_TITLE_COLORS = _SECTION_ACCENTS  # старое имя

# Латинские девизы разделов — атмосфера без ущерба ясности.
_SECTION_LATIN = {
    "Кампания":           "RES MILITARIS",
    "Государство":        "RES PVBLICA",
    "Экономика":          "AERARIVM",
    "Развитие и события":  "STVDIA ET FATA",
    "Развитие":           "STVDIA",
    "Система":            "TABVLARIVM",
}

SECRET_WORD = "FORTUNA"
SECRET_RETURN = "CHEAT"


# ─── Режим глифов ──────────────────────────────────────────────────────────
def ascii_mode() -> bool:
    """True → эмодзи и рамочные символы заменяются на ASCII.

    Pydroid и часть Android-терминалов рисуют эмодзи двойной шириной или
    квадратами, что рвёт выравнивание. Включается ROMA_ASCII=1 либо
    автоматически, если поток вывода не UTF-8.
    """
    flag = str(os.environ.get("ROMA_ASCII", "")).strip().lower()
    if flag in ("1", "true", "yes", "on"):
        return True
    if flag in ("0", "false", "no", "off"):
        return False
    enc = (getattr(sys.stdout, "encoding", "") or "").lower()
    return "utf" not in enc


class Glyphs:
    """Набор символов под текущий режим."""

    def __init__(self, ascii_only: bool):
        self.ascii = ascii_only
        if ascii_only:
            self.marker, self.dot, self.sep = ">", "*", "-"
            self.orn_l, self.orn_r = "<<", ">>"
            self.warn, self.crit, self.info = "!", "!!", "i"
            self.up, self.down = "+", "-"
        else:
            self.marker, self.dot, self.sep = "▌", "●", "·"
            self.orn_l, self.orn_r = "✦", "✦"
            self.warn, self.crit, self.info = "▲", "⬢", "◆"
            self.up, self.down = "▲", "▼"

    def icon(self, raw: str) -> str:
        """Иконку пункта в ASCII-режиме просто убираем: ключ и так виден."""
        return "" if self.ascii else (raw or "")


# ─── Утилиты, не зависящие от Textual (тестируются напрямую) ────────────────
def safe_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def safe_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _terminal_columns(default: int = 80) -> int:
    try:
        return os.get_terminal_size().columns
    except OSError:
        return default


def _as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def sections_to_plain(sections) -> list[dict]:
    """MenuSection/MenuItem (frozen dataclass) → простые dict.

    Модуль не импортирует классы игры, поэтому тестируется автономно.
    """
    plain = []
    for sec in sections or ():
        items = []
        for it in getattr(sec, "items", ()):
            key = str(getattr(it, "key", "")).strip().upper()
            if not key:
                continue
            items.append({
                "key": key,
                "title": str(getattr(it, "title", "") or ""),
                "hint": str(getattr(it, "hint", "") or ""),
                "icon": str(getattr(it, "icon", "") or ""),
            })
        if not items:
            continue
        title = str(getattr(sec, "title", "") or "")
        plain.append({
            "title": title,
            "icon": str(getattr(sec, "icon", "") or "•"),
            "latin": _SECTION_LATIN.get(title, ""),
            "accent": _SECTION_ACCENTS.get(title, PALETTE["gold"]),
            "items": items,
        })
    return plain


def all_valid_keys(plain_sections) -> list[str]:
    return [it["key"] for sec in plain_sections for it in sec["items"]]


def _slug(key: str) -> str:
    """Безопасный id виджета: id в Textual не может начинаться с цифры."""
    return "k_" + "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in key)


# ─── Сбор состояния державы ────────────────────────────────────────────────
def collect_state(player, ctx: dict) -> dict:
    """Собирает всё, что нужно панелям, одним проходом.

    Каждое обращение защищено getattr/get с дефолтом: неполный player не
    роняет рендер (важно на раннем старте партии и в тестах).
    """
    ctx = ctx or {}
    status_fn      = ctx.get("player_status_display", lambda p: getattr(p, "name", "Рим"))
    get_era        = ctx.get("get_era", lambda p: {"name": "—"})
    difficulty_map = _as_dict(ctx.get("DIFFICULTY_PRESETS"))
    religion_map   = _as_dict(ctx.get("RELIGION_CHOICES"))
    provinces_data = ctx.get("PROVINCES_DATA") or []
    tech_tree      = _as_dict(ctx.get("TECH_TREE"))
    doctrine_map   = _as_dict(ctx.get("FOREIGN_POLICY_DOCTRINES"))
    prophecy_step  = safe_int(ctx.get("PROPHECY_INTERVAL", 10), 10) or 10

    st: dict = {"version": str(ctx.get("GAME_VERSION", "?"))}

    try:
        gi, gri = player.income()
        gc, grc = player.upkeep()
    except Exception as e:
        log.warning("income/upkeep недоступны: %s", e)
        gi = gri = gc = grc = 0
    st["net_gold"] = safe_int(gi) - safe_int(gc)
    st["net_grain"] = safe_int(gri) - safe_int(grc)

    try:
        st["consuls"] = str(status_fn(player))
    except Exception:
        st["consuls"] = str(getattr(player, "name", "Рим"))

    try:
        era = get_era(player) or {}
    except Exception:
        era = {}
    st["era"] = era.get("name", "—") if isinstance(era, dict) else "—"

    diff_key = getattr(player, "difficulty", "normal")
    diff_entry = _as_dict(difficulty_map.get(diff_key)) or _as_dict(difficulty_map.get("normal"))
    st["difficulty"] = diff_entry.get("label", str(diff_key))

    religion = getattr(player, "religion", None)
    st["religion_chosen"] = bool(religion and religion in religion_map)
    st["religion"] = (_as_dict(religion_map.get(religion)).get("name", "выбрана")
                      if st["religion_chosen"] else "не выбрана")

    factions = [f for f in (getattr(player, "ai_factions", None) or [])
                if not getattr(f, "defeated", False)]
    if factions:
        threat = max(factions, key=lambda f: safe_int(getattr(f, "influence", 0)))
        st["threat"] = f"{getattr(threat, 'name', 'враг')}: {safe_int(getattr(threat, 'influence', 0))}"
        st["threat_power"] = safe_int(getattr(threat, "influence", 0))
    else:
        st["threat"] = "угроз нет"
        st["threat_power"] = 0
    st["rivals"] = len(factions)

    st["gold"]  = safe_int(getattr(player, "gold", 0))
    st["grain"] = safe_int(getattr(player, "grain", 0))
    st["glory"] = safe_int(getattr(player, "glory", 0))
    st["faith"] = safe_int(getattr(player, "faith", 0))
    st["year"]  = safe_int(getattr(player, "year", 0))
    st["turn"]  = safe_int(getattr(player, "turn", 0))
    st["unrest"] = safe_int(getattr(player, "unrest", 0))
    st["senate_rep"] = safe_int(getattr(player, "senate_rep", 50), 50)
    st["people_rep"] = safe_int(getattr(player, "people_rep", 50), 50)
    st["civil_war"] = bool(getattr(player, "civil_war_active", False))
    st["researching"] = getattr(player, "researching", None)
    st["science"] = safe_int(getattr(player, "science_points", 0))

    st["provinces"] = len(getattr(player, "provinces", None) or [])
    st["provinces_all"] = len(provinces_data) if provinces_data else st["provinces"]
    st["legions"] = len(getattr(player, "legions", None) or [])
    legion_limit_fn = ctx.get("legion_force_limit")
    try:
        st["legion_limit"] = max(st["legions"], safe_int(legion_limit_fn(player), st["legions"])) if callable(legion_limit_fn) else max(st["legions"], safe_int(getattr(player, "legion_limit", st["legions"]), st["legions"]))
    except Exception:
        st["legion_limit"] = max(st["legions"], 1)
    st["tech"] = len(getattr(player, "tech_researched", None) or [])
    st["tech_all"] = len(tech_tree) if tech_tree else st["tech"]

    navy_state = _as_dict(getattr(player, "navy_system", None))
    navy_fleet = _as_dict(navy_state.get("fleet"))
    if not navy_fleet:
        navy_fleet = _as_dict(_as_dict(getattr(player, "v24", None)).get("fleet"))
    st["squadrons"] = len(_as_list(navy_fleet.get("squadrons")))
    st["sea_control"] = safe_int(navy_fleet.get("sea_control", 0))
    st["pirate_threat"] = safe_int(navy_fleet.get("pirate_threat", 0))

    resource_state = _as_dict(getattr(player, "resource_economy", None))
    stockpiles = _as_dict(resource_state.get("stockpiles"))
    st["resource_kinds"] = sum(1 for value in stockpiles.values() if safe_float(value, 0.0) > 0)

    fp = _as_dict(getattr(player, "foreign_policy", None))
    doctrine_key = str(fp.get("doctrine", "balance"))
    st["doctrine"] = _as_dict(doctrine_map.get(doctrine_key)).get("name", doctrine_key)
    st["dip_capital"] = safe_int(fp.get("capital", 0))
    st["dip_capital_max"] = safe_int(fp.get("capital_max", 0))
    st["missions"] = len(_as_list(fp.get("active_missions")))
    st["tension"] = safe_int(fp.get("global_tension", 0))

    annals = _as_dict(getattr(player, "annals_state", None))
    st["annals_done"] = len(_as_list(annals.get("history")))
    pending = len(_as_list(annals.get("pending")))
    current = len(_as_list(annals.get("current"))) if annals.get("active") else 0
    st["annals_open"] = pending + current

    eco = _as_dict(getattr(player, "economy", None))
    st["inflation"] = safe_float(eco.get("inflation", 0.0))
    st["debt"] = safe_int(eco.get("debt", 0))
    st["confidence"] = safe_float(eco.get("confidence", 0.0))
    st["banking"] = safe_float(_as_dict(eco.get("financial")).get("banking_health", 0.0))
    st["trade_balance"] = safe_float(_as_dict(eco.get("trade")).get("trade_balance", 0.0))

    last_proph = safe_int(getattr(player, "last_prophecy_turn", 0))
    if st["turn"] < prophecy_step:
        st["prophecy_in"] = prophecy_step - st["turn"]
    else:
        nxt = ((st["turn"] // prophecy_step) + 1) * prophecy_step
        st["prophecy_in"] = 0 if last_proph != st["turn"] and st["turn"] % prophecy_step == 0 else nxt - st["turn"]

    return st


def build_dashboard_text(player, ctx: dict) -> str:
    """Совместимость с v4: плоский многострочный статус.

    Внутри игры больше не используется (панели строятся из collect_state),
    но функция сохранена — на неё могли ссылаться тесты и внешние модули.
    """
    s = collect_state(player, ctx)
    return (
        f"{s['consuls']}  •  {s['year']} AUC  •  Ход {s['turn']}  •  {s['era']}  •  {s['difficulty']}\n"
        f"Казна {s['gold']} ({s['net_gold']:+}/ход)   Зерно {s['grain']} ({s['net_grain']:+}/ход)   Слава {s['glory']}\n"
        f"Провинции {s['provinces']}/{s['provinces_all']}   Легионы {s['legions']}   Технологии {s['tech']}/{s['tech_all']}\n"
        f"Религия: {s['religion']}   Вера: {s['faith']}   Угроза: {s['threat']}\n"
        f"{s['doctrine']}   ДК {s['dip_capital']}/{s['dip_capital_max']}   Миссии {s['missions']}   Напряжённость {s['tension']}/100\n"
        f"Инфляция {s['inflation']:+.1%}   Долг {s['debt']}   Банки {s['banking']:.0%}   "
        f"Торг. баланс {s['trade_balance']:+.0f}   Доверие {s['confidence']:.0%}\n"
        f"Летопись: {s['annals_done']} завершённых ходов   Текущих записей: {s['annals_open']}"
    )


# ─── CONSILIVM: тревоги и бейджи ───────────────────────────────────────────
_LEVEL_ORDER = {"crit": 0, "warn": 1, "info": 2}


def _plural(n: int, one: str, few: str, many: str) -> str:
    """Русское склонение: 1 запись / 2 записи / 5 записей."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return few
    return many


def build_consilium(state: dict, valid_keys=None) -> list[dict]:
    """Формирует список тревог: [{key, level, text}].

    Правила опираются только на поля, которые в игре гарантированно есть.
    Тревога с ключом, отсутствующим в текущем меню, отбрасывается — так
    список не может «указать в никуда» после правки состава разделов.
    """
    s = state
    out: list[dict] = []

    def add(key, level, text):
        out.append({"key": str(key).upper(), "level": level, "text": text})

    if s.get("civil_war"):
        add("P", "crit", "Гражданская война: Республика расколота")

    net_gold = s.get("net_gold", 0)
    if net_gold < 0:
        turns_left = (s.get("gold", 0) // abs(net_gold)) if net_gold else 99
        if turns_left <= 3:
            add("5", "crit", f"Казна иссякнет через {max(turns_left, 0)} х.: {net_gold:+}/ход")
        else:
            add("5", "warn", f"Казна убывает: {net_gold:+}/ход")

    net_grain = s.get("net_grain", 0)
    if net_grain < 0:
        turns_left = (s.get("grain", 0) // abs(net_grain)) if net_grain else 99
        if turns_left <= 3:
            add("5", "crit", f"Голод через {max(turns_left, 0)} х.: зерно {net_grain:+}/ход")
        else:
            add("5", "warn", f"Зерно убывает: {net_grain:+}/ход")

    unrest = s.get("unrest", 0)
    if unrest >= 70:
        add("M", "crit", f"Смута {unrest}/100: города на грани мятежа")
    elif unrest >= 40:
        add("M", "warn", f"Недовольство {unrest}/100")

    if s.get("people_rep", 50) <= 30:
        add("M", "warn", f"Народ отвернулся: {s['people_rep']}/100")
    if s.get("senate_rep", 50) <= 30:
        add("P", "warn", f"Сенат враждебен: {s['senate_rep']}/100")

    if not s.get("religion_chosen"):
        add("D", "warn", "Догмат не выбран — храмы простаивают")

    if not s.get("researching"):
        add("7", "warn", "Исследование не назначено")

    tension = s.get("tension", 0)
    if tension >= 70:
        add("6", "crit", f"Напряжённость {tension}/100: война на пороге")
    elif tension >= 50:
        add("6", "warn", f"Напряжённость {tension}/100")

    dip_max = s.get("dip_capital_max", 0)
    if dip_max and s.get("dip_capital", 0) >= dip_max:
        add("6", "info", "Дипломатический капитал полон — тратьте")

    if s.get("debt", 0) > 0:
        add("5", "warn", f"Долг {s['debt']}: проценты съедают казну")
    if s.get("inflation", 0.0) >= 0.15:
        add("5", "warn", f"Инфляция {s['inflation']:+.0%}")
    if 0.0 < s.get("banking", 1.0) < 0.4:
        add("5", "warn", f"Банки шатаются: {s['banking']:.0%}")

    if s.get("annals_open", 0) > 0:
        n = s["annals_open"]
        add("N", "info",
            f"Летопись: {n} {_plural(n, 'нерешённая запись', 'нерешённые записи', 'нерешённых записей')}")

    if s.get("prophecy_in", 99) <= 1:
        add("Y", "info", "Знамение вот-вот явится")

    if valid_keys is not None:
        allowed = {str(k).upper() for k in valid_keys}
        out = [a for a in out if a["key"] in allowed]

    out.sort(key=lambda a: _LEVEL_ORDER.get(a["level"], 9))
    return out


def badges_by_key(alerts: list[dict]) -> dict[str, dict]:
    """{ключ: {count, level}} — для значков на пунктах меню."""
    acc: dict[str, dict] = {}
    for a in alerts:
        cur = acc.setdefault(a["key"], {"count": 0, "level": "info"})
        cur["count"] += 1
        if _LEVEL_ORDER.get(a["level"], 9) < _LEVEL_ORDER.get(cur["level"], 9):
            cur["level"] = a["level"]
    return acc


def build_status_cards(state: dict) -> list[dict]:
    """Карточки правой колонки: [{title, latin, rows:[(label, value, color)]}]."""
    s = state
    good, bad, gold, parch = (PALETTE["green"], PALETTE["red"],
                              PALETTE["gold"], PALETTE["parchment"])

    def delta(v: int) -> tuple[str, str]:
        return (f"{v:+}", good if v > 0 else bad if v < 0 else PALETTE["dim"])

    g_txt, g_col = delta(s["net_gold"])
    r_txt, r_col = delta(s["net_grain"])

    cards = [
        {"title": "Казна", "latin": "AERARIVM", "rows": [
            ("Золото", f"{s['gold']:,}".replace(",", " "), gold),
            ("  за ход", g_txt, g_col),
            ("Зерно", f"{s['grain']:,}".replace(",", " "), parch),
            ("  за ход", r_txt, r_col),
            ("Слава", str(s["glory"]), gold),
        ]},
        {"title": "Держава", "latin": "IMPERIVM", "rows": [
            ("Провинции", f"{s['provinces']}/{s['provinces_all']}", parch),
            ("Легионы", str(s["legions"]), parch),
            ("Технологии", f"{s['tech']}/{s['tech_all']}", parch),
            ("Смута", f"{s['unrest']}/100",
             bad if s["unrest"] >= 70 else PALETTE["amber"] if s["unrest"] >= 40 else good),
        ]},
        {"title": "Мир", "latin": "ORBIS", "rows": [
            ("Доктрина", s["doctrine"], PALETTE["cyan"]),
            ("Напряжённость", f"{s['tension']}/100",
             bad if s["tension"] >= 70 else PALETTE["amber"] if s["tension"] >= 50 else good),
            ("Соперники", str(s["rivals"]), parch),
            ("Главная угроза", s["threat"],
             bad if s["threat_power"] >= 60 else parch),
        ]},
        {"title": "Культ", "latin": "SACRA", "rows": [
            ("Догмат", s["religion"],
             gold if s["religion_chosen"] else PALETTE["amber"]),
            ("Вера", str(s["faith"]), parch),
            ("Знамение через", f"{s['prophecy_in']} х.", PALETTE["purple"]),
        ]},
    ]
    return cards


# ─── CSS: TABVLARIVM IMPERATORIS v8 / RESPONSIVE ──────────────────────────
_CSS_TEMPLATE = Template(r"""
Screen {
    background: $bg;
    color: $text;
}

#topbar {
    height: 6;
    padding: 0 2;
    background: $topbar;
    border-bottom: heavy $primary;
}
#brand {
    width: 1fr;
    height: 100%;
    content-align: left middle;
}
#meta {
    width: 38;
    min-width: 31;
    height: 100%;
    text-align: right;
    content-align: right middle;
    color: $muted;
}
#resource-strip {
    height: 4;
    padding: 0 2;
    background: $crimson_dark;
    border-bottom: solid $line_hot;
    content-align: left middle;
}

#workspace { height: 1fr; }

#section-rail {
    width: 28;
    min-width: 25;
    height: 100%;
    padding: 1 1;
    background: $rail;
    border-right: solid $line_hot;
}
#rail-seal {
    height: 5;
    margin-bottom: 1;
    padding: 0 1;
    text-align: center;
    content-align: center middle;
    background: $crimson_dark;
    border: tall $primary;
}
.nav-item {
    height: 5;
    margin-bottom: 1;
    padding: 0 1;
    background: $panel;
    border-left: thick $line;
    color: $muted;
    content-align: left middle;
}
.nav-item:hover, .nav-item:focus {
    background: $panel_high;
    border-left: thick $primary;
}
.nav-item.-active {
    background: $focus;
    border-left: thick $primary_bright;
}
#authority-card {
    height: auto;
    min-height: 8;
    margin-top: 1;
    padding: 1;
    background: $panel;
    border-top: solid $bronze;
    color: $muted;
}

#command-area {
    width: 1fr;
    height: 100%;
    padding: 1 1;
}
#section-header {
    height: 5;
    padding: 0 1;
    background: $panel;
    border-top: heavy $primary;
    border-bottom: solid $line;
    content-align: left middle;
}
#mobile-tabs {
    display: none;
    height: 4;
    margin-top: 1;
}
.section-tab {
    width: 1fr;
    min-width: 8;
    height: 3;
    margin-right: 1;
    background: $panel;
    color: $muted;
    border: solid $line;
}
.section-tab.-active {
    background: $crimson;
    color: $primary_bright;
    border: solid $primary;
}
#command-deck {
    height: 1fr;
    margin-top: 1;
}
.command-panel {
    width: 100%;
    height: 100%;
    layout: grid;
    grid-size: 2;
    grid-columns: 1fr 1fr;
    grid-rows: 7 7 7;
    grid-gutter: 1 1;
}
.command-card {
    width: 100%;
    height: 7;
    min-height: 7;
    padding: 1 1;
    background: $panel;
    border: solid $line;
    border-left: thick $bronze;
    content-align: left middle;
}
.command-card:hover, .command-card:focus {
    background: $focus;
    border: solid $primary;
    border-left: thick $primary_bright;
}
#pagebar {
    height: 4;
    margin-top: 1;
}
.page-button {
    width: 14;
    height: 3;
    background: $panel;
    color: $primary_bright;
    border: solid $line_hot;
}
.page-button:hover { background: $panel_high; border: solid $primary; }
#page-indicator {
    width: 1fr;
    height: 3;
    text-align: center;
    content-align: center middle;
    color: $muted;
}
#selection-detail {
    height: 6;
    margin-top: 1;
    padding: 0 1;
    background: $panel;
    border-left: thick $primary;
    border-top: solid $line;
    color: $muted;
    content-align: left middle;
}

#intel-pane {
    width: 38;
    min-width: 33;
    height: 100%;
    padding: 1 1 0 0;
    background: $bg;
}
.intel-card {
    height: auto;
    min-height: 8;
    margin-bottom: 1;
    padding: 1;
    background: $panel;
    border: solid $line;
}
#consilium { border-top: heavy $danger; }
#campaign-status { border-top: heavy $primary; }
#world-status { border-top: heavy $bronze; }

#bottom-bar {
    dock: bottom;
    height: 5;
    padding: 0 2;
    background: $topbar;
    border-top: heavy $primary;
}
#endturn {
    width: 28;
    height: 4;
    background: $crimson;
    color: $primary_bright;
    border: tall $primary;
    text-style: bold;
}
#endturn:hover, #endturn:focus { background: $focus; border: tall $primary_bright; }
#quick-map {
    width: 18;
    height: 4;
    margin-left: 1;
    background: $panel_high;
    color: $primary_bright;
    border: solid $line_hot;
}
.touch-action {
    width: 12;
    height: 4;
    margin-left: 1;
    background: $panel;
    color: $text;
    border: solid $line;
}
.touch-action:hover { background: $panel_high; border: solid $primary; }
#keyhelp {
    width: 1fr;
    height: 100%;
    padding: 0 1;
    color: $muted;
    content-align: right middle;
    text-align: right;
}
#command-line {
    dock: bottom;
    display: none;
    height: 4;
    padding: 0 1;
    background: $panel_high;
    color: $text;
    border: tall $primary;
}

Screen.-compact #intel-pane { display: none; }
Screen.-compact #section-rail { width: 25; min-width: 23; }
Screen.-compact .command-panel { grid-rows: 7 7 7; }

Screen.-phone #topbar {
    layout: vertical;
    height: 7;
    padding: 0 1;
}
Screen.-phone #brand, Screen.-phone #meta {
    width: 100%;
    min-width: 0;
    height: 3;
    text-align: left;
    content-align: left middle;
}
Screen.-phone #resource-strip { height: 6; padding: 0 1; }
Screen.-phone #workspace { layout: vertical; }
Screen.-phone #section-rail, Screen.-phone #intel-pane { display: none; }
Screen.-phone #command-area { width: 100%; height: 1fr; padding: 0 1; }
Screen.-phone #section-header { height: 5; }
Screen.-phone #mobile-tabs { display: block; }
Screen.-phone .command-panel {
    grid-size: 1;
    grid-columns: 1fr;
    grid-rows: 6 6 6 6;
    grid-gutter: 1;
}
Screen.-phone .command-card { height: 6; min-height: 6; padding: 0 1; }
Screen.-phone #selection-detail { height: 5; margin-top: 0; }
Screen.-phone #pagebar { margin-top: 0; }
Screen.-phone #bottom-bar { height: 5; padding: 0 1; }
Screen.-phone #endturn { width: 1fr; }
Screen.-phone #quick-map { width: 12; }
Screen.-phone #keyhelp, Screen.-phone #touch-help { display: none; }
Screen.-phone .touch-action { width: 10; }
""")


def build_css() -> str:
    return _CSS_TEMPLATE.substitute(**PALETTE)


_SECTION_CODES = {
    "Кампания": "MIL", "Государство": "SPQR", "Экономика": "AER",
    "Развитие и события": "FATA", "Развитие": "STVD", "Система": "TAB",
}
_SECTION_SUBTITLES = {
    "Кампания": "Провинции, армии, флот и варварские рубежи",
    "Государство": "Сенат, народ, религия и внутренний порядок",
    "Экономика": "Казна, зерно, рынок и государственные счета",
    "Развитие и события": "Наука, дипломатия, чудеса и судьба державы",
    "Развитие": "Наука, дипломатия и долгосрочный курс",
    "Система": "Летопись, сохранение и управление партией",
}


def _fmt_num(value) -> str:
    return f"{safe_int(value):,}".replace(",", " ")


def _delta_markup(value: int) -> str:
    value = safe_int(value)
    if value > 0:
        return f"[{PALETTE['success']}]+{value}[/]"
    if value < 0:
        return f"[{PALETTE['danger']}]{value}[/]"
    return f"[{PALETTE['muted']}]0[/]"


def _bar(value: float, maximum: float = 100, width: int = 12, good_high: bool = True) -> str:
    maximum = maximum or 1
    ratio = max(0.0, min(float(value) / float(maximum), 1.0))
    filled = int(round(width * ratio))
    empty = max(width - filled, 0)
    if good_high:
        color = PALETTE["success"] if ratio >= .65 else PALETTE["warning"] if ratio >= .35 else PALETTE["danger"]
    else:
        color = PALETTE["danger"] if ratio >= .70 else PALETTE["warning"] if ratio >= .40 else PALETTE["success"]
    return f"[{color}]{'█' * filled}[/][{PALETTE['line']}]{'░' * empty}[/]"


def _level_color(level: str) -> str:
    return {
        "crit": PALETTE["danger"],
        "warn": PALETTE["warning"],
        "info": PALETTE["primary"],
    }.get(level, PALETTE["muted"])




# ─── MOBILE TEXTUAL: IMPERIVM MOBILE ───────────────────────────────────────
# На телефоне тема намеренно отличается от настольного Tabularium:
# почти чёрный фон, римское золото как идентичность и семантические цвета.
MOBILE_PALETTE = {
    "bg": "#08090a",
    "top": "#0d0f11",
    "panel": "#111417",
    "panel_hi": "#171b1f",
    "line": "#343a40",
    "gold": "#d6b34c",
    "gold_hi": "#f0d35a",
    "text": "#e8e4da",
    "muted": "#8b9096",
    "green": "#55c878",
    "red": "#d75b5b",
    "cyan": "#55b8d0",
    "purple": "#b56ad9",
    "amber": "#d8a344",
}

_MOBILE_CSS = r"""
Screen {
    background: #08090a;
    color: #e8e4da;
}
#mob-top {
    height: 5;
    padding: 0 1;
    background: #0d0f11;
    border-bottom: heavy #d6b34c;
}
#mob-brand { width: 1fr; height: 100%; content-align: left middle; }
#mob-meta  { width: 18; height: 100%; text-align: right; content-align: right middle; color: #8b9096; }
#mob-status {
    height: 12;
    padding: 1 1;
    margin: 1 1 0 1;
    background: #111417;
    border: solid #343a40;
    border-top: heavy #d6b34c;
    color: #e8e4da;
}
#mob-alert {
    height: 3;
    padding: 0 1;
    margin: 0 1;
    background: #0d0f11;
    border-bottom: solid #343a40;
    content-align: left middle;
}
#mob-section-title {
    height: 4;
    margin: 1 1 0 1;
    padding: 0 1;
    background: #111417;
    border-left: thick #d6b34c;
    content-align: left middle;
}
#mob-tabs {
    height: 4;
    padding: 0 1;
    background: #08090a;
}
.mob-tab {
    width: 1fr;
    min-width: 6;
    height: 3;
    margin-right: 1;
    background: #111417;
    color: #8b9096;
    border: solid #343a40;
}
.mob-tab.-active {
    background: #171b1f;
    color: #f0d35a;
    border: solid #d6b34c;
    text-style: bold;
}
#mob-scroll { height: 1fr; padding: 0 1; }
.mob-panel { width: 100%; height: auto; }
.mob-command {
    width: 100%;
    height: 5;
    margin-bottom: 1;
    padding: 0 1;
    background: #111417;
    color: #e8e4da;
    border: solid #343a40;
    border-left: thick #d6b34c;
    text-align: left;
}
.mob-command:hover, .mob-command:focus {
    background: #171b1f;
    color: #f0d35a;
    border: solid #d6b34c;
    border-left: thick #f0d35a;
}
#mob-detail {
    height: 4;
    padding: 0 1;
    background: #0d0f11;
    border-top: solid #343a40;
    color: #8b9096;
    content-align: left middle;
}
#mob-bottom {
    dock: bottom;
    height: 5;
    padding: 0 1;
    background: #0d0f11;
    border-top: heavy #d6b34c;
}
.mob-action {
    width: 1fr;
    height: 4;
    margin-right: 1;
    background: #111417;
    color: #e8e4da;
    border: solid #343a40;
}
#mob-map { border: solid #55b8d0; color: #55b8d0; }
#mob-end { border: solid #d6b34c; color: #f0d35a; }
#mob-mode { border: solid #b56ad9; color: #b56ad9; }
#mob-search { border: solid #343a40; }
#mob-input {
    dock: bottom;
    display: none;
    height: 4;
    padding: 0 1;
    background: #171b1f;
    color: #e8e4da;
    border: tall #d6b34c;
}
Screen.-tiny #mob-status { height: 10; }
Screen.-tiny #mob-alert { display: none; }
Screen.-tiny #mob-section-title { height: 3; }
Screen.-tiny .mob-command { height: 4; }
"""


def _mobile_color(value: int, *, inverse: bool = False) -> str:
    value = max(0, min(100, safe_int(value)))
    if inverse:
        return MOBILE_PALETTE["red"] if value >= 70 else MOBILE_PALETTE["amber"] if value >= 40 else MOBILE_PALETTE["green"]
    return MOBILE_PALETTE["green"] if value >= 65 else MOBILE_PALETTE["amber"] if value >= 35 else MOBILE_PALETTE["red"]


def _mobile_bar(value: int, width: int = 8, *, inverse: bool = False) -> str:
    value = max(0, min(100, safe_int(value)))
    filled = max(0, min(width, int(round(width * value / 100))))
    color = _mobile_color(value, inverse=inverse)
    return f"[{color}]{'█' * filled}[/][{MOBILE_PALETTE['line']}]{'░' * (width - filled)}[/]"

if TEXTUAL_AVAILABLE:
    class SectionNav(Static):
        can_focus = True

        def __init__(self, section: dict, index: int, alert_count: int = 0, **kwargs):
            super().__init__("", classes="nav-item", **kwargs)
            self.section = section
            self.index = index
            self.alert_count = alert_count
            self.active = False

        def on_mount(self):
            self.refresh_markup()

        def set_active(self, active: bool):
            self.active = bool(active)
            if self.active:
                self.add_class("-active")
            else:
                self.remove_class("-active")
            self.refresh_markup()

        def refresh_markup(self):
            sec = self.section
            accent = sec.get("accent", PALETTE["primary"])
            code = _SECTION_CODES.get(sec.get("title", ""), "CMD")
            latin = sec.get("latin", "")
            count = f"  [{PALETTE['danger']} bold]● {self.alert_count}[/]" if self.alert_count else ""
            marker = "◆" if self.active else "◇"
            title_color = PALETTE["primary_bright"] if self.active or self.has_focus else PALETTE["text"]
            self.update(
                f"[{accent} bold]{marker} {code:<4}[/]  [{title_color} bold]{_esc(sec.get('title','').upper())}[/]{count}\n"
                f"[{PALETTE['muted']}]   {_esc(latin)} · {len(sec.get('items',())):02d} приказов[/]"
            )

        def on_focus(self):
            self.refresh_markup()

        def on_blur(self):
            self.refresh_markup()

        def on_click(self):
            self.app.show_section(self.index, focus_command=False)  # type: ignore[attr-defined]


    class CommandCard(Static):
        can_focus = True

        def __init__(self, item: dict, section_index: int, accent: str, badge: dict | None = None, **kwargs):
            super().__init__("", classes="command-card", **kwargs)
            self.item = item
            self.section_index = section_index
            self.accent = accent
            self.badge = badge
            self.glyphs = Glyphs(ascii_mode())

        def on_mount(self):
            self.refresh_markup()

        def refresh_markup(self):
            accent = PALETTE["primary_bright"] if self.has_focus else self.accent
            pointer = self.glyphs.marker if self.has_focus else " "
            badge = ""
            if self.badge:
                color = _level_color(self.badge.get("level", "info"))
                count = safe_int(self.badge.get("count", 1), 1)
                badge = f"  [{color} bold]●{count if count > 1 else ''}[/]"
            icon = self.glyphs.icon(self.item.get("icon", ""))
            icon = f"{icon} " if icon else ""
            self.update(
                f"[{accent}]{pointer}[/] [{PALETTE['bg']} on {accent} bold] {self.item['key']:^3} [/]  "
                f"[{PALETTE['text']} bold]{icon}{_esc(self.item['title'])}[/]{badge}\n"
                f"[{PALETTE['muted']}]      {_esc(self.item.get('hint') or 'Открыть ведомство')}[/]"
            )

        def on_focus(self):
            self.refresh_markup()
            self.app.show_detail(self.item)  # type: ignore[attr-defined]

        def on_blur(self):
            self.refresh_markup()

        def on_click(self):
            self.focus()
            self.app.action_choose(self.item["key"])  # type: ignore[attr-defined]


    class MobileCommandButton(Button):
        """Крупная сенсорная команда для портретного Android."""
        def __init__(self, item: dict, section_index: int, badge: dict | None = None, **kwargs):
            self.item = item
            self.section_index = section_index
            self.badge = badge or {}
            icon = "" if ascii_mode() else str(item.get("icon", "") or "")
            badge_text = ""
            if self.badge:
                count = safe_int(self.badge.get("count", 1), 1)
                badge_text = f"  !{count if count > 1 else ''}"
            label = f"{item['key']}   {icon + ' ' if icon else ''}{item['title']}{badge_text}\n    {item.get('hint') or 'Открыть ведомство'}"
            super().__init__(label, classes="mob-command", **kwargs)

        def on_focus(self):
            try:
                self.app.show_detail(self.item)
            except Exception:
                pass


    class MobileTextualMenu(App):
        """Самостоятельный сенсорный интерфейс для Termux/Pydroid.

        Это не сжатая desktop-компоновка. У мобильного режима собственная
        приборная панель, крупные карточки и явный возврат в выбор интерфейса.
        """
        TITLE = "ROMA AETERNA — IMPERIVM MOBILE"
        CSS = _MOBILE_CSS
        _ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

        if _HAS_BINDING:
            BINDINGS = (
                [Binding(ch.lower(), f"choose('{ch}')", "", show=False) for ch in _ALPHABET if ch not in {"Q", "U"}]
                + [
                    Binding("q", "choose('Q')", "", show=False),
                    Binding("u", "back_to_selector", "", show=False),
                    Binding("escape", "back_to_selector", "", show=False),
                    Binding("left", "previous_section", "", show=False),
                    Binding("right", "next_section", "", show=False),
                    Binding("slash", "command_line", "", show=False),
                    Binding("colon", "command_line", "", show=False),
                ]
            )
        else:
            BINDINGS = []

        def __init__(self, player, ctx: dict, sections):
            super().__init__()
            self.player = player
            self.ctx = ctx or {}
            self._plain = sections_to_plain(sections)
            self._valid = set(all_valid_keys(self._plain))
            self._state = collect_state(player, self.ctx)
            self._alerts = build_consilium(self._state, self._valid)
            self._badges = badges_by_key(self._alerts)
            self._section_index = 0
            self._panels = []
            self._buttons_by_section = []
            self._tiny = False
            self.choice = None

        def compose(self):
            with Horizontal(id="mob-top"):
                yield Static(self._brand_markup(), id="mob-brand")
                yield Static(self._meta_markup(), id="mob-meta")
            yield Static(self._status_markup(), id="mob-status")
            yield Static(self._alert_markup(), id="mob-alert")
            yield Static(self._section_markup(), id="mob-section-title")
            with Horizontal(id="mob-tabs"):
                for i, sec in enumerate(self._plain):
                    yield Button(_SECTION_CODES.get(sec["title"], str(i + 1)), id=f"mtab_{i}", classes="mob-tab")
            with VerticalScroll(id="mob-scroll"):
                for i, sec in enumerate(self._plain):
                    buttons = []
                    for item in sec["items"]:
                        button = MobileCommandButton(item, i, self._badges.get(item["key"]), id=f"mcmd_{i}_{_slug(item['key'])}")
                        buttons.append(button)
                    self._buttons_by_section.append(buttons)
                    panel = Vertical(*buttons, id=f"mpanel_{i}", classes="mob-panel")
                    self._panels.append(panel)
                    yield panel
            yield Static("", id="mob-detail")
            with Horizontal(id="mob-bottom"):
                if "1" in self._valid:
                    yield Button("КАРТА · 1", id="mob-map", classes="mob-action")
                end = self._end_turn_item()
                if end:
                    yield Button("ХОД · " + end["key"], id="mob-end", classes="mob-action")
                yield Button("ПОИСК", id="mob-search", classes="mob-action")
                if "U" in self._valid:
                    yield Button("РЕЖИМ", id="mob-mode", classes="mob-action")
            yield Input(placeholder="Клавиша или название ведомства…", id="mob-input")

        def on_mount(self):
            self._apply_layout()
            self.show_section(0, focus=False)

        def on_resize(self, event=None):
            self._apply_layout()

        def _apply_layout(self):
            try:
                width = self.size.width or _terminal_columns()
            except Exception:
                width = _terminal_columns()
            self._tiny = width < 48
            try:
                self.screen.remove_class("-tiny")
                if self._tiny:
                    self.screen.add_class("-tiny")
            except Exception:
                pass

        def _brand_markup(self) -> str:
            return (
                f"[{MOBILE_PALETTE['gold_hi']} bold]ROMA AETERNA[/]\n"
                f"[{MOBILE_PALETTE['muted']}]IMPERIVM MOBILE[/]"
            )

        def _meta_markup(self) -> str:
            s = self._state
            return (
                f"[{MOBILE_PALETTE['text']}]{s['year']} AUC · {s['turn']}[/]\n"
                f"[{MOBILE_PALETTE['muted']}]{_esc(s['era'])}[/]"
            )

        def _status_markup(self) -> str:
            s = self._state
            stability = max(0, 100 - s["unrest"])
            legion_limit = max(1, safe_int(s.get("legion_limit", s["legions"]), 1))
            prov_all = max(1, safe_int(s.get("provinces_all", 1), 1))
            prov_pct = int(round(100 * s["provinces"] / prov_all))
            infl = int(round(100 * safe_float(s.get("inflation", 0.0))))
            return (
                f"[{MOBILE_PALETTE['gold']} bold]STATUS REI PVBLICAE[/]  [{MOBILE_PALETTE['muted']}]тапы ниже — приказы[/]\n"
                f"[{MOBILE_PALETTE['gold_hi']}]AVR[/] [{MOBILE_PALETTE['text']} bold]{_fmt_num(s['gold'])}[/] {_delta_markup(s['net_gold'])}    "
                f"[{MOBILE_PALETTE['gold_hi']}]FRV[/] [{MOBILE_PALETTE['text']} bold]{_fmt_num(s['grain'])}[/] {_delta_markup(s['net_grain'])}\n"
                f"[{MOBILE_PALETTE['cyan']}]PROV[/] {s['provinces']}/{s['provinces_all']} {_mobile_bar(prov_pct, 7)}    "
                f"[{MOBILE_PALETTE['gold']}]LEG[/] {s['legions']}/{legion_limit}    [{MOBILE_PALETTE['cyan']}]CLASSIS[/] {s.get('squadrons', 0)}\n"
                f"STABILITAS {_mobile_bar(stability, 9)} [{_mobile_color(stability)} bold]{stability}%[/]\n"
                f"SENATVS    {_mobile_bar(s['senate_rep'], 9)} {s['senate_rep']:>3}%   POPVLVS {s['people_rep']:>3}%\n"
                f"[{MOBILE_PALETTE['gold']}]GLORIA[/] {s['glory']}   [{MOBILE_PALETTE['purple']}]FIDES[/] {s['faith']}   "
                f"[{MOBILE_PALETTE['cyan']}]SCIENTIA[/] {s['science']}\n"
                f"[{MOBILE_PALETTE['muted']}]INFLATIO[/] [{MOBILE_PALETTE['amber'] if infl >= 10 else MOBILE_PALETTE['text']}]{infl}%[/]   "
                f"[{MOBILE_PALETTE['muted']}]DEBTVM[/] {s['debt']}   [{MOBILE_PALETTE['red'] if s['tension'] >= 50 else MOBILE_PALETTE['muted']}]TENSIO {s['tension']}%[/]"
            )

        def _alert_markup(self) -> str:
            if not self._alerts:
                return f"[{MOBILE_PALETTE['green']}]● Res publica tranquilla[/]  [{MOBILE_PALETTE['muted']}]срочных донесений нет[/]"
            alert = self._alerts[0]
            color = {"crit": MOBILE_PALETTE["red"], "warn": MOBILE_PALETTE["amber"]}.get(alert["level"], MOBILE_PALETTE["cyan"])
            extra = max(0, len(self._alerts) - 1)
            tail = f"  [{MOBILE_PALETTE['muted']}]ещё {extra}[/]" if extra else ""
            return f"[{color} bold]● {_esc(alert['text'])}[/]{tail}"

        def _section_markup(self) -> str:
            if not self._plain:
                return ""
            sec = self._plain[self._section_index]
            code = _SECTION_CODES.get(sec["title"], "CMD")
            return (
                f"[{MOBILE_PALETTE['gold_hi']} bold]{code} · {_esc(sec['title'].upper())}[/]\n"
                f"[{MOBILE_PALETTE['muted']}]{_esc(_SECTION_SUBTITLES.get(sec['title'], sec.get('latin','')))}[/]"
            )

        def _end_turn_item(self):
            for sec in self._plain:
                for item in sec["items"]:
                    if item["key"] == "4" or "завершить ход" in item["title"].lower():
                        return item
            return None

        def show_section(self, index: int, focus: bool = False):
            if not self._plain:
                return
            self._section_index = index % len(self._plain)
            for i, panel in enumerate(self._panels):
                panel.display = i == self._section_index
            for i in range(len(self._plain)):
                try:
                    tab = self.query_one(f"#mtab_{i}", Button)
                    if i == self._section_index:
                        tab.add_class("-active")
                    else:
                        tab.remove_class("-active")
                except Exception:
                    pass
            try:
                self.query_one("#mob-section-title", Static).update(self._section_markup())
                self.query_one("#mob-scroll").scroll_home(animate=False)
            except Exception:
                pass
            if focus:
                buttons = self._buttons_by_section[self._section_index] if self._section_index < len(self._buttons_by_section) else []
                if buttons:
                    buttons[0].focus()
                    self.show_detail(buttons[0].item)

        def show_detail(self, item: dict):
            alert = next((a for a in self._alerts if a["key"] == item["key"]), None)
            extra = f" · {alert['text']}" if alert else ""
            try:
                self.query_one("#mob-detail", Static).update(
                    f"[{MOBILE_PALETTE['gold']} bold]{_esc(item['title'])}[/]  [{MOBILE_PALETTE['muted']}]{_esc(item.get('hint') or 'Открыть')}{_esc(extra)}[/]"
                )
            except Exception:
                pass

        def action_choose(self, choice):
            choice = str(choice).strip().upper()
            if choice in self._valid:
                self.choice = choice
                self.exit(choice)

        def action_previous_section(self):
            self.show_section(self._section_index - 1, focus=True)

        def action_next_section(self):
            self.show_section(self._section_index + 1, focus=True)

        def action_back_to_selector(self):
            if "U" in self._valid:
                self.exit("U")
            else:
                self.exit(None)

        def action_command_line(self):
            try:
                inp = self.query_one("#mob-input", Input)
                self.query_one("#mob-bottom").display = False
                inp.display = True
                inp.value = ""
                inp.focus()
            except Exception:
                pass

        def _close_command_line(self):
            try:
                inp = self.query_one("#mob-input", Input)
                inp.value = ""
                inp.display = False
                self.query_one("#mob-bottom").display = True
            except Exception:
                pass

        def on_input_submitted(self, event):
            raw = str(getattr(event, "value", "") or "").strip()
            self._close_command_line()
            if not raw:
                return
            upper = raw.upper()
            if upper == SECRET_WORD:
                self.exit(SECRET_RETURN)
                return
            if upper in self._valid:
                self.action_choose(upper)
                return
            needle = raw.lower()
            for i, sec in enumerate(self._plain):
                for item in sec["items"]:
                    if needle in item["title"].lower() or needle in item.get("hint", "").lower():
                        self.show_section(i, focus=False)
                        self.show_detail(item)
                        return
            try:
                self.query_one("#mob-detail", Static).update(f"[{MOBILE_PALETTE['red']}]Не найдено: {_esc(raw)}[/]")
            except Exception:
                pass

        def on_button_pressed(self, event):
            button = event.button
            button_id = str(getattr(button, "id", "") or "")
            if isinstance(button, MobileCommandButton):
                self.show_detail(button.item)
                self.action_choose(button.item["key"])
                return
            if button_id.startswith("mtab_"):
                self.show_section(int(button_id.split("_")[1]), focus=False)
            elif button_id == "mob-map":
                self.action_choose("1")
            elif button_id == "mob-end":
                item = self._end_turn_item()
                if item:
                    self.action_choose(item["key"])
            elif button_id == "mob-mode":
                self.action_back_to_selector()
            elif button_id == "mob-search":
                self.action_command_line()

    class RomaTextualMenu(App):
        TITLE = "ROMA AETERNA — TABVLARIVM IMPERATORIS"
        CSS = build_css()
        _ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

        if _HAS_BINDING:
            BINDINGS = (
                [Binding(ch.lower(), f"choose('{ch}')", "", show=False) for ch in _ALPHABET if ch != "Q"]
                + [
                    Binding("q", "choose('Q')", "", show=False),
                    Binding("enter", "activate", "", show=False),
                    Binding("up", "focus_previous", "", show=False),
                    Binding("down", "focus_next", "", show=False),
                    Binding("left", "previous_section", "", show=False),
                    Binding("right", "next_section", "", show=False),
                    Binding("tab", "focus_zone", "", show=False),
                    Binding("slash", "command_line", "", show=False),
                    Binding("colon", "command_line", "", show=False),
                    Binding("question_mark", "help", "", show=False),
                    Binding("escape", "escape", "", show=False),
                ]
            )
        else:
            BINDINGS = []

        def __init__(self, player, ctx: dict, sections):
            super().__init__()
            self.player = player
            self.ctx = ctx or {}
            self._plain = sections_to_plain(sections)
            self._valid = set(all_valid_keys(self._plain))
            self._state = collect_state(player, self.ctx)
            self._alerts = build_consilium(self._state, self._valid)
            self._badges = badges_by_key(self._alerts)
            self._section_index = 0
            self._page = 0
            self._phone = False
            self._compact = False
            self._nav_items = []
            self._panels = []
            self._cards_by_section = []
            self.choice = None

        def compose(self):
            with Horizontal(id="topbar"):
                yield Static(self._brand_markup(False), id="brand")
                yield Static(self._meta_markup(False), id="meta")
            yield Static(self._resources_markup(False), id="resource-strip")

            with Horizontal(id="workspace"):
                with Vertical(id="section-rail"):
                    yield Static(self._seal_markup(), id="rail-seal")
                    for i, sec in enumerate(self._plain):
                        count = sum(
                            safe_int(b.get("count", 0))
                            for key, b in self._badges.items()
                            if any(item["key"] == key for item in sec["items"])
                        )
                        nav = SectionNav(sec, i, count, id=f"nav_{i}")
                        self._nav_items.append(nav)
                        yield nav
                    yield Static(self._authority_markup(), id="authority-card")

                with Vertical(id="command-area"):
                    yield Static(self._section_markup(), id="section-header")
                    with Horizontal(id="mobile-tabs"):
                        for i, sec in enumerate(self._plain):
                            yield Button(_SECTION_CODES.get(sec["title"], str(i + 1)), id=f"tab_{i}", classes="section-tab")
                    with Vertical(id="command-deck"):
                        for i, sec in enumerate(self._plain):
                            cards = []
                            for item in sec["items"]:
                                card = CommandCard(
                                    item, i, sec["accent"], self._badges.get(item["key"]), id=_slug(item["key"])
                                )
                                cards.append(card)
                            self._cards_by_section.append(cards)
                            panel = Vertical(*cards, classes="command-panel", id=f"command_panel_{i}")
                            self._panels.append(panel)
                            yield panel
                    with Horizontal(id="pagebar"):
                        yield Button("‹ ПРЕДЫДУЩИЕ", id="page_prev", classes="page-button")
                        yield Static("", id="page-indicator")
                        yield Button("СЛЕДУЮЩИЕ ›", id="page_next", classes="page-button")
                    yield Static("", id="selection-detail")

                with Vertical(id="intel-pane"):
                    yield Static(self._consilium_markup(), classes="intel-card", id="consilium")
                    yield Static(self._campaign_markup(), classes="intel-card", id="campaign-status")
                    yield Static(self._world_markup(), classes="intel-card", id="world-status")

            with Horizontal(id="bottom-bar"):
                if self._end_turn_item():
                    yield Button(self._end_turn_label(), id="endturn")
                if "1" in self._valid:
                    yield Button("КАРТА  //  1", id="quick-map")
                yield Button("ПОИСК", id="touch_search", classes="touch-action")
                yield Button("СПРАВКА", id="touch_help", classes="touch-action")
                yield Static(self._keyhelp_markup(), id="keyhelp")
            yield Input(placeholder="Клавиша приказа или название ведомства…", id="command-line")

        def on_mount(self):
            self._apply_layout()
            self.show_section(0, True)
            try:
                self.call_after_refresh(self._animate_intro)
            except Exception:
                pass

        def on_resize(self, event=None):
            self._apply_layout()

        def _animate(self, widget, prop: str, value, duration: float = .35, easing: str = "out_cubic"):
            try:
                widget.styles.animate(prop, value=value, duration=duration, easing=easing)
            except Exception:
                try:
                    setattr(widget.styles, prop, value)
                except Exception:
                    pass

        def _animate_intro(self):
            ids = ("#section-rail", "#command-area", "#intel-pane", "#bottom-bar")
            offsets = ((-8, 0), (0, 3), (8, 0), (0, 2))
            for selector, offset in zip(ids, offsets):
                try:
                    widget = self.query_one(selector)
                    widget.styles.offset = offset
                    self._animate(widget, "offset", (0, 0), .45, "out_quint")
                except Exception:
                    pass

        def _animate_panel(self, panel):
            try:
                panel.styles.offset = (3, 0)
                self._animate(panel, "offset", (0, 0), .30, "out_cubic")
            except Exception:
                pass

        def _apply_layout(self):
            try:
                width = self.size.width or _terminal_columns()
            except Exception:
                width = _terminal_columns()
            self._phone = width < 70
            self._compact = width < 116
            try:
                for cls in ("-phone", "-compact"):
                    self.screen.remove_class(cls)
                if self._compact:
                    self.screen.add_class("-compact")
                if self._phone:
                    self.screen.add_class("-phone")
            except Exception:
                pass
            try:
                self.query_one("#brand", Static).update(self._brand_markup(self._phone))
                self.query_one("#meta", Static).update(self._meta_markup(self._phone))
                self.query_one("#resource-strip", Static).update(self._resources_markup(self._phone))
                self.query_one("#section-header", Static).update(self._section_markup())
            except Exception:
                pass
            self._refresh_page()

        def _page_size(self):
            return 4 if self._phone else 6

        def show_section(self, index: int, focus_command: bool = True):
            if not self._plain:
                return
            self._section_index = index % len(self._plain)
            self._page = 0
            active_panel = None
            for i, panel in enumerate(self._panels):
                active = i == self._section_index
                panel.display = active
                if active:
                    panel.add_class("-active")
                    active_panel = panel
                else:
                    panel.remove_class("-active")
            for i, nav in enumerate(self._nav_items):
                nav.set_active(i == self._section_index)
            for i in range(len(self._plain)):
                try:
                    tab = self.query_one(f"#tab_{i}", Button)
                    if i == self._section_index:
                        tab.add_class("-active")
                    else:
                        tab.remove_class("-active")
                except Exception:
                    pass
            try:
                self.query_one("#section-header", Static).update(self._section_markup())
            except Exception:
                pass
            self._refresh_page()
            if active_panel is not None:
                self._animate_panel(active_panel)
            if focus_command:
                visible = [card for card in self._current_cards() if card.display]
                if visible:
                    visible[0].focus()
                    self.show_detail(visible[0].item)

        def _current_cards(self):
            if 0 <= self._section_index < len(self._cards_by_section):
                return self._cards_by_section[self._section_index]
            return []

        def _refresh_page(self):
            cards = self._current_cards()
            size = self._page_size()
            pages = max(1, (len(cards) + size - 1) // size)
            self._page = max(0, min(self._page, pages - 1))
            lo = self._page * size
            hi = lo + size
            for i, card in enumerate(cards):
                card.display = lo <= i < hi
            try:
                self.query_one("#page-indicator", Static).update(
                    f"[{PALETTE['muted']}]TABVLA {self._page + 1}/{pages}  ·  {len(cards)} приказов[/]"
                )
                self.query_one("#page_prev", Button).disabled = self._page <= 0
                self.query_one("#page_next", Button).disabled = self._page >= pages - 1
                self.query_one("#pagebar").display = pages > 1
            except Exception:
                pass

        def _seal_markup(self):
            return (
                f"[{PALETTE['primary_bright']} bold]S · P · Q · R[/]\n"
                f"[{PALETTE['muted']}]TABVLARIVM IMPERATORIS[/]"
            )

        def _brand_markup(self, phone):
            if phone:
                return (
                    f"[{PALETTE['primary_bright']} bold]ROMA AETERNA[/]\n"
                    f"[{PALETTE['muted']}]SENATVS POPVLVSQVE ROMANVS[/]"
                )
            return (
                f"[{PALETTE['primary_bright']} bold]✦  ROMA AETERNA  ✦[/]\n"
                f"[{PALETTE['muted']}]IMPERIVM · CONSILIVM · FORTVNA[/]"
            )

        def _meta_markup(self, phone):
            s = self._state
            if phone:
                return (
                    f"[{PALETTE['text']}]{s['year']} AUC · ход {s['turn']} · {_esc(s['era'])}[/]\n"
                    f"[{PALETTE['muted']}]{_esc(s['difficulty'])} · v{s['version']}[/]"
                )
            return (
                f"[{PALETTE['text']} bold]{s['year']} AUC[/]  ·  ХОД {s['turn']}  ·  {_esc(s['era'])}\n"
                f"[{PALETTE['muted']}]{_esc(s['difficulty'])}  ·  v{s['version']}[/]"
            )

        def _resources_markup(self, phone):
            s = self._state
            stability = max(0, 100 - s["unrest"])
            if phone:
                return (
                    f"[{PALETTE['primary_bright']}]AVR[/] [{PALETTE['text']} bold]{_fmt_num(s['gold'])}[/] {_delta_markup(s['net_gold'])}   "
                    f"[{PALETTE['primary_bright']}]FRV[/] [{PALETTE['text']} bold]{_fmt_num(s['grain'])}[/] {_delta_markup(s['net_grain'])}\n"
                    f"[{PALETTE['muted']}]GLORIA[/] [{PALETTE['warning']} bold]{s['glory']}[/]   "
                    f"[{PALETTE['muted']}]FIDES[/] [{PALETTE['text']}]{s['faith']}[/]   "
                    f"[{PALETTE['muted']}]STABILITAS[/] [{PALETTE['success']} bold]{stability}%[/]"
                )
            return (
                f"[{PALETTE['primary_bright']} bold]AVR[/] [{PALETTE['text']} bold]{_fmt_num(s['gold'])}[/] {_delta_markup(s['net_gold'])}   ◆   "
                f"[{PALETTE['primary_bright']} bold]FRV[/] [{PALETTE['text']} bold]{_fmt_num(s['grain'])}[/] {_delta_markup(s['net_grain'])}   ◆   "
                f"[{PALETTE['muted']}]GLORIA[/] [{PALETTE['warning']} bold]{s['glory']}[/]   ◆   "
                f"[{PALETTE['muted']}]FIDES[/] [{PALETTE['text']}]{s['faith']}[/]   ◆   "
                f"[{PALETTE['muted']}]STABILITAS[/] [{PALETTE['success']} bold]{stability}%[/]"
            )

        def _section_markup(self):
            if not self._plain:
                return ""
            sec = self._plain[self._section_index]
            code = _SECTION_CODES.get(sec["title"], "CMD")
            subtitle = _SECTION_SUBTITLES.get(sec["title"], sec.get("latin", ""))
            return (
                f"[{sec['accent']} bold]◆ {code} · {_esc(sec['title'].upper())}[/]  "
                f"[{PALETTE['muted']}]{self._section_index + 1:02d}/{len(self._plain):02d}[/]\n"
                f"[{PALETTE['text']}]{_esc(subtitle)}[/]  [{PALETTE['muted']}]· выберите приказ[/]"
            )

        def _authority_markup(self):
            s = self._state
            return (
                f"[{PALETTE['primary']} bold]AVCTORITAS[/]\n"
                f"[{PALETTE['muted']}]Сенат[/] {_bar(s['senate_rep'], 100, 10)} {s['senate_rep']:>3}\n"
                f"[{PALETTE['muted']}]Народ[/] {_bar(s['people_rep'], 100, 10)} {s['people_rep']:>3}\n"
                f"[{PALETTE['muted']}]Смута[/] {_bar(s['unrest'], 100, 10, False)} {s['unrest']:>3}"
            )

        def _consilium_markup(self):
            head = (
                f"[{PALETTE['danger']} bold]CONSILIVM[/]\n"
                f"[{PALETTE['muted']}]срочные донесения[/]"
            )
            if not self._alerts:
                return head + f"\n\n[{PALETTE['success']}]● Res publica tranquilla — обстановка спокойна[/]"
            lines = [head, ""]
            for alert in self._alerts[:5]:
                lines.append(
                    f"[{_level_color(alert['level'])}]●[/] [{PALETTE['text']}]{_esc(alert['text'])}[/] "
                    f"[{PALETTE['muted']}]KEY {alert['key']}[/]"
                )
            return "\n".join(lines)

        def _campaign_markup(self):
            s = self._state
            province_max = max(s["provinces_all"], 1)
            tech_max = max(s["tech_all"], 1)
            return (
                f"[{PALETTE['primary']} bold]IMPERIVM[/]\n"
                f"[{PALETTE['muted']}]масштаб и военная сила[/]\n\n"
                f"[{PALETTE['text']}]Провинции {s['provinces']}/{s['provinces_all']}[/]  {_bar(s['provinces'], province_max, 11)}\n"
                f"[{PALETTE['text']}]Технологии {s['tech']}/{s['tech_all']}[/]  {_bar(s['tech'], tech_max, 11)}\n"
                f"[{PALETTE['muted']}]Легионы[/] [{PALETTE['primary_bright']} bold]{s['legions']}[/]   "
                f"[{PALETTE['muted']}]Scientia[/] [{PALETTE['text']}]{s['science']}[/]"
            )

        def _world_markup(self):
            s = self._state
            return (
                f"[{PALETTE['bronze']} bold]ORBIS TERRARVM[/]\n"
                f"[{PALETTE['muted']}]мировое положение[/]\n\n"
                f"[{PALETTE['text']}]Напряжённость {s['tension']}/100[/]  {_bar(s['tension'], 100, 11, False)}\n"
                f"[{PALETTE['muted']}]Доктрина[/] [{PALETTE['text']}]{_esc(s['doctrine'])}[/]\n"
                f"[{PALETTE['muted']}]Главная угроза[/] [{PALETTE['danger']}]{_esc(s['threat'])}[/]"
            )

        def _keyhelp_markup(self):
            return f"[{PALETTE['muted']}]Касание/Enter — открыть · ← → — ведомства · / — поиск[/]"

        def show_detail(self, item):
            alert = next((a for a in self._alerts if a["key"] == item["key"]), None)
            extra = ""
            if alert:
                extra = f"\n[{_level_color(alert['level'])}]● {_esc(alert['text'])}[/]"
            try:
                self.query_one("#selection-detail", Static).update(
                    f"[{PALETTE['primary_bright']} bold]DECRETUM · {_esc(item['title'])}[/]  "
                    f"[{PALETTE['bg']} on {PALETTE['primary']} bold] {item['key']} [/]\n"
                    f"[{PALETTE['text']}]{_esc(item.get('hint') or 'Открыть ведомство')}[/]{extra}"
                )
            except Exception:
                pass

        def check_action(self, action, parameters):
            if action == "choose":
                try:
                    inp = self.query_one("#command-line", Input)
                    if inp.display and inp.has_focus:
                        return False
                except Exception:
                    pass
            return True

        def action_choose(self, choice):
            choice = str(choice).strip().upper()
            if choice in self._valid:
                self.choice = choice
                self.exit(choice)

        def action_activate(self):
            focused = self.focused
            if isinstance(focused, SectionNav):
                self.show_section(focused.index, True)
            elif isinstance(getattr(focused, "item", None), dict):
                self.action_choose(focused.item["key"])

        def action_previous_section(self):
            self.show_section(self._section_index - 1, True)

        def action_next_section(self):
            self.show_section(self._section_index + 1, True)

        def action_focus_next(self):
            self._move_focus(1)

        def action_focus_previous(self):
            self._move_focus(-1)

        def _move_focus(self, step):
            if isinstance(self.focused, SectionNav):
                pool = self._nav_items
            else:
                pool = [card for card in self._current_cards() if card.display]
            if not pool:
                return
            try:
                index = pool.index(self.focused)
            except ValueError:
                index = -1 if step > 0 else 0
            pool[(index + step) % len(pool)].focus()

        def action_focus_zone(self):
            cards = [card for card in self._current_cards() if card.display]
            if isinstance(self.focused, SectionNav) and cards:
                cards[0].focus()
            elif self._nav_items and not self._phone:
                self._nav_items[self._section_index].focus()
            elif cards:
                cards[0].focus()

        def action_help(self):
            try:
                self.query_one("#selection-detail", Static).update(
                    f"[{PALETTE['primary_bright']} bold]УПРАВЛЕНИЕ TABVLARIVM[/]\n"
                    f"[{PALETTE['text']}]Нажмите ведомство и карточку приказа. Стрелки меняют выбор, Enter открывает, / ищет по названию. Все прежние горячие клавиши сохранены.[/]"
                )
            except Exception:
                pass

        def action_escape(self):
            try:
                inp = self.query_one("#command-line", Input)
                if inp.display:
                    self._close_command_line()
            except Exception:
                pass

        def action_command_line(self):
            try:
                inp = self.query_one("#command-line", Input)
            except Exception:
                return
            try:
                self.query_one("#bottom-bar").display = False
            except Exception:
                pass
            inp.display = True
            inp.value = ""
            inp.focus()

        def _close_command_line(self):
            try:
                inp = self.query_one("#command-line", Input)
                inp.value = ""
                inp.display = False
            except Exception:
                pass
            try:
                self.query_one("#bottom-bar").display = True
            except Exception:
                pass

        def on_input_submitted(self, event):
            raw = str(getattr(event, "value", "") or "").strip()
            self._close_command_line()
            if not raw:
                return
            upper = raw.upper()
            if upper == SECRET_WORD:
                self.exit(SECRET_RETURN)
                return
            if upper in self._valid:
                self.action_choose(upper)
                return
            needle = raw.lower()
            for section_index, cards in enumerate(self._cards_by_section):
                for card_index, card in enumerate(cards):
                    if needle in card.item["title"].lower() or needle in card.item.get("hint", "").lower():
                        self.show_section(section_index, False)
                        self._page = card_index // self._page_size()
                        self._refresh_page()
                        card.focus()
                        self.show_detail(card.item)
                        return

        def on_button_pressed(self, event):
            button_id = getattr(event.button, "id", "") or ""
            if button_id.startswith("tab_"):
                self.show_section(int(button_id.split("_")[1]), True)
            elif button_id == "page_prev" and self._page > 0:
                self._page -= 1
                self._refresh_page()
            elif button_id == "page_next":
                self._page += 1
                self._refresh_page()
            elif button_id == "touch_search":
                self.action_command_line()
            elif button_id == "touch_help":
                self.action_help()
            elif button_id == "quick-map":
                self.action_choose("1")
            elif button_id == "endturn":
                item = self._end_turn_item()
                if item:
                    self.action_choose(item["key"])

        def _end_turn_item(self):
            for sec in self._plain:
                for item in sec["items"]:
                    if item["key"] == "4" or "завершить ход" in item["title"].lower():
                        return item
            return None

        def _end_turn_label(self):
            item = self._end_turn_item() or {"key": "4"}
            return f"ЗАВЕРШИТЬ ХОД  //  {item['key']}"


def _gather_ctx_from_globals(caller_globals: dict | None) -> dict:
    g=caller_globals or {}; keys=["player_status_display","get_era","DIFFICULTY_PRESETS","RELIGION_CHOICES","PROVINCES_DATA","TECH_TREE","GAME_VERSION","FOREIGN_POLICY_DOCTRINES","PROPHECY_INTERVAL","ensure_all_states","legion_force_limit","UI_RUNTIME_MODE","UI_LAYOUT_MODE"]
    out = {k:g[k] for k in keys if k in g}
    if "UI_LAYOUT_MODE" not in out and "UI_RUNTIME_MODE" in out:
        out["UI_LAYOUT_MODE"] = out["UI_RUNTIME_MODE"]
    return out


def run_textual_menu(player, sections, ctx: dict | None = None, caller_globals: dict | None = None) -> str | None:
    if not TEXTUAL_AVAILABLE:
        return None
    gathered = _gather_ctx_from_globals(caller_globals)
    if ctx:
        gathered.update(ctx)
    ctx = gathered
    ensure = ctx.get("ensure_all_states")
    if callable(ensure):
        try:
            ensure(player)
        except Exception as exc:
            log.warning("ensure_all_states упал: %s", exc)
    raw_mode = str(ctx.get("UI_LAYOUT_MODE") or ctx.get("UI_RUNTIME_MODE") or os.environ.get("ROMA_UI_MODE", "desktop") or "desktop").strip().lower()
    aliases = {"m": "mobile", "phone": "mobile", "touch": "mobile", "d": "desktop", "pc": "desktop"}
    mode = aliases.get(raw_mode, raw_mode)
    if mode not in {"mobile", "desktop"}:
        mode = "mobile" if _terminal_columns() < 80 else "desktop"
    try:
        allowed = set(all_valid_keys(sections_to_plain(sections))) | {SECRET_RETURN}
        app_cls = MobileTextualMenu if mode == "mobile" else RomaTextualMenu
        result = app_cls(player, ctx, sections).run()
        return result if result in allowed else None
    except Exception as exc:
        log.warning("Textual-меню упало, откат на Rich/ANSI: %s", exc, exc_info=True)
        return None
