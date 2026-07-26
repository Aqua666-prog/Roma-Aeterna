#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Aeterna — VITA PROVINCIARUM.

Жизнь всех 44 регионов до и после римского завоевания.

Модуль не хранит географию и не определяет владельцев самостоятельно. Он читает
Regiones Orbis (roma_world_regions.py), изменяет региональные показатели,
сохраняет долговременную память и отправляет только важные римские решения в
Consilium Orbis.

Публичный контракт:
    ensure_state(player, ctx=None)
    process_turn(player, ctx=None)
    handle_council_event(player, event, ctx, ui)
    expire_council_event(player, event, ctx=None)
    region_report(player, region_name, ctx=None)
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

MODULE_VERSION = "1.0.0-vita-provinciarum"
SCHEMA_VERSION = 1
ROME = "rome"
MAX_HISTORY = 600
MAX_REGION_HISTORY = 80

try:
    import roma_world_regions as WORLD_REGIONS
except Exception:
    WORLD_REGIONS = None
try:
    import roma_rulers as RULERS
except Exception:
    RULERS = None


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


def _f(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
        return out if math.isfinite(out) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list:
    return value if isinstance(value, list) else []


def _ctx(ctx: dict | None) -> dict:
    return ctx if isinstance(ctx, dict) else {}


def _stable(*parts: Any, modulo: int = 10_000) -> int:
    raw = ":".join(str(x) for x in parts).encode("utf-8")
    return int(hashlib.sha256(raw).hexdigest()[:16], 16) % max(1, modulo)


def _clamp_metric(region: dict, key: str, delta: int) -> None:
    region[key] = _i(region.get(key, 50), 50, 0, 100) + int(delta)
    region[key] = _i(region[key], 50, 0, 100)


def _world(player: Any, ctx: dict) -> dict:
    module = ctx.get("WORLD_REGIONS") or WORLD_REGIONS
    if module is not None and hasattr(module, "ensure_state"):
        try:
            return _dict(module.ensure_state(player, ctx))
        except Exception:
            pass
    return _dict(getattr(player, "world_regions", {}))


def _ruler(player: Any, power: str, ctx: dict) -> dict:
    module = ctx.get("RULERS") or RULERS
    if module is not None and hasattr(module, "get_ruler"):
        try:
            return _dict(module.get_ruler(player, power, ctx))
        except Exception:
            pass
    return {}


def _roman_share(region: dict) -> float:
    cities = [c for c in _dict(region.get("cities")).values() if isinstance(c, dict)]
    if not cities:
        return 1.0 if region.get("owner") == ROME else 0.0
    return sum(1 for c in cities if c.get("owner") == ROME) / len(cities)


def _native_share(region: dict) -> float:
    cities = [c for c in _dict(region.get("cities")).values() if isinstance(c, dict)]
    if not cities:
        return 0.0
    native = str(region.get("native_power", ""))
    return sum(1 for c in cities if c.get("owner") == native) / len(cities)


def _region_power(region: dict) -> str:
    owner = str(region.get("owner", "") or "")
    if owner and owner not in {"contested", "mixed", ROME}:
        return owner
    return str(region.get("native_power", "") or owner)


def _memory(region: dict) -> dict:
    mem = _dict(region.get("memory"))
    region["memory"] = mem
    return mem


def _mem_add(region: dict, key: str, amount: int = 1) -> None:
    mem = _memory(region)
    mem[key] = _i(mem.get(key, 0), 0) + int(amount)


def _recent_change(region: dict, turn: int, window: int = 8) -> bool:
    for item in reversed(_list(region.get("history"))[-20:]):
        if not isinstance(item, dict):
            continue
        # Only territorial-control history counts as war aftermath. Regional
        # events themselves also live in region["history"] and must not make
        # every following turn look like a fresh conquest.
        if item.get("type") == "region_event":
            continue
        if "from" not in item or "to" not in item:
            continue
        t = _i(item.get("turn", 0), 0)
        if t and turn - t <= window:
            return True
    return False


def _at_war(player: Any, power: str) -> bool:
    fw = _dict(getattr(player, "foreign_warfare", {}))
    wars = _dict(fw.get("wars"))
    row = _dict(wars.get(power))
    if row:
        return bool(row.get("active", row.get("at_war", True)))
    for item in _list(fw.get("active_wars")):
        if isinstance(item, dict) and power in {str(item.get("attacker")), str(item.get("defender")), str(item.get("power"))}:
            return True
    return False


def _foreign_visibility(player: Any, region: dict, ctx: dict, severity: int, event_id: str) -> bool:
    if _roman_share(region) > 0:
        return True
    power = _region_power(region)
    dip = _dict(_dict(getattr(player, "diplomacy", {})).get(power))
    if dip.get("alliance") or dip.get("trade_pact") or _i(dip.get("disposition", 0), 0) >= 60:
        return True
    world = _world(player, ctx)
    for neighbor_name in _list(region.get("neighbors")):
        neighbor = _dict(_dict(world.get("regions")).get(str(neighbor_name)))
        if neighbor and _roman_share(neighbor) > 0:
            return True
    if severity >= 4:
        return True
    turn = _i(getattr(player, "turn", 1), 1)
    return _stable(turn, region.get("name"), event_id, "visibility", modulo=100) < 12


def _annals(player: Any, ctx: dict, title: str, details: str, category: str, severity: int, great: bool = False) -> None:
    annales = ctx.get("ANNALES")
    if annales is not None and hasattr(annales, "record_event"):
        try:
            annales.record_event(
                player,
                title,
                category=category,
                severity=_i(severity, 2, 1, 5),
                great=bool(great),
                details=details,
                source="region_events",
            )
            return
        except TypeError:
            try:
                annales.record_event(player, title, category=category, severity=_i(severity, 2, 1, 5), great=bool(great))
                return
            except Exception:
                pass
        except Exception:
            pass
    log = getattr(player, "event_log", None)
    if isinstance(log, list):
        log.append(f"{title}: {details}")
        del log[:-20]


def _council_enqueue(player: Any, ctx: dict, payload: dict, severity: int) -> bool:
    council = ctx.get("WORLD_COUNCIL")
    if council is None or not hasattr(council, "enqueue"):
        return False
    try:
        event = council.enqueue(
            player,
            "region.decision",
            payload.get("title", "Дело провинции"),
            payload.get("summary", "Провинциальная администрация просит решения."),
            payload=payload,
            power=str(payload.get("power") or "rome"),
            severity=_i(severity, 3, 1, 5),
            expires_in=5,
            dedupe=f"region:{payload.get('region')}:{payload.get('event_id')}:{getattr(player, 'turn', 1)}",
            ctx=ctx,
        )
        return bool(event)
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Event definitions
# Effects apply to regional metrics unless prefixed with player_.
# memory records long-term causes that later systems can inspect.
# ─────────────────────────────────────────────────────────────────────────────

EVENTS: dict[str, dict[str, Any]] = {
    "good_harvest": {
        "category": "economy", "severity": 2, "base": 18,
        "title": "Обильный урожай", "summary": "Амбары наполняются, цены на хлеб снижаются, а сельские общины переживают спокойный сезон.",
        "traits": {"agricultural", "grain_basket", "nile"},
        "auto": {"prosperity": 6, "stability": 2, "contention": -3}, "memory": {"good_harvests": 1},
    },
    "poor_harvest": {
        "category": "economy", "severity": 3, "base": 11,
        "title": "Недород и дорогой хлеб", "summary": "Плохой сбор зерна поднял цены и заставил городские власти просить помощи.",
        "traits": {"agricultural", "grain_basket", "nile"},
        "auto": {"prosperity": -6, "stability": -3, "contention": 7}, "memory": {"food_crises": 1},
        "roman_choices": [
            {"id":"A","label":"Закупить зерно за казённый счёт","effects":{"player_gold":-60,"prosperity":5,"contention":-7,"authority":4},"memory":{"roman_aid":2}},
            {"id":"B","label":"Открыть государственные зернохранилища","effects":{"player_grain":-50,"stability":5,"contention":-8,"authority":3},"memory":{"roman_aid":2}},
            {"id":"C","label":"Оставить снабжение местным элитам","effects":{"prosperity":-5,"contention":6,"authority":-3},"memory":{"roman_neglect":1}},
        ],
    },
    "market_fair": {
        "category": "economy", "severity": 2, "base": 13,
        "title": "Большая ярмарка", "summary": "Купцы из соседних земель наполнили рынки товарами и серебром.",
        "traits": {"ports", "coastal", "wealthy", "merchant_elite", "eastern_crossroads"},
        "auto": {"prosperity":5,"contention":-1}, "memory":{"trade_booms":1},
    },
    "port_investment": {
        "category": "economy", "severity": 3, "base": 7,
        "title": "Порт требует расширения", "summary": "Купеческие коллегии предлагают расширить склады, причалы и погрузочные мощности.",
        "traits": {"ports", "coastal"},
        "auto": {"prosperity":2}, "memory":{"local_investment":1},
        "roman_choices": [
            {"id":"A","label":"Финансировать работы","effects":{"player_gold":-80,"prosperity":9,"authority":3},"memory":{"roman_investment":2}},
            {"id":"B","label":"Разрешить частное финансирование","effects":{"prosperity":5,"local_power":5},"memory":{"elite_privileges":1}},
            {"id":"C","label":"Отказать","effects":{"contention":3,"prosperity":-1},"memory":{"roman_neglect":1}},
        ],
    },
    "mine_discovery": {
        "category": "economy", "severity": 2, "base": 8,
        "title": "Новая рудная жила", "summary": "Разведчики и рудокопы обнаружили перспективный участок разработки.",
        "traits": {"mining"},
        "auto": {"prosperity":6,"local_power":3}, "memory":{"mining_booms":1},
    },
    "mine_accident": {
        "category": "disaster", "severity": 3, "base": 7,
        "title": "Обвал на рудниках", "summary": "Авария остановила добычу и вызвала гнев семей погибших рабочих.",
        "traits": {"mining"},
        "auto": {"prosperity":-4,"stability":-2,"contention":5}, "memory":{"industrial_disasters":1},
        "roman_choices": [
            {"id":"A","label":"Выплатить компенсации и восстановить шахты","effects":{"player_gold":-50,"stability":4,"contention":-5,"prosperity":3},"memory":{"roman_aid":1}},
            {"id":"B","label":"Потребовать от владельцев оплатить ущерб","effects":{"authority":4,"local_power":-4,"contention":-2},"memory":{"elite_conflicts":1}},
            {"id":"C","label":"Не вмешиваться","effects":{"contention":5,"stability":-3},"memory":{"roman_neglect":1}},
        ],
    },
    "local_feud": {
        "category": "politics", "severity": 3, "base": 10,
        "title": "Вражда местной знати", "summary": "Два влиятельных рода втянули клиентов и общины в затяжной конфликт.",
        "traits": {"tribal", "merchant_elite"},
        "auto": {"stability":-5,"contention":7,"local_power":4}, "memory":{"elite_feuds":1},
        "roman_choices": [
            {"id":"A","label":"Посредничать между родами","effects":{"player_gold":-25,"stability":6,"authority":5,"contention":-5},"memory":{"roman_mediation":1}},
            {"id":"B","label":"Поддержать более лояльный род","effects":{"authority":4,"local_power":6,"contention":3},"memory":{"roman_clients":1}},
            {"id":"C","label":"Пусть ослабляют друг друга","effects":{"local_power":-4,"stability":-4,"contention":6},"memory":{"divide_and_rule":1}},
        ],
    },
    "tribal_assembly": {
        "category": "politics", "severity": 2, "base": 13,
        "title": "Собрание племён", "summary": "Старейшины и военные вожди собрались обсуждать налоги, войны и власть верховного правителя.",
        "traits": {"tribal"},
        "auto": {"authority":2,"local_power":3}, "memory":{"tribal_assemblies":1},
    },
    "succession_whispers": {
        "category": "politics", "severity": 3, "base": 5,
        "title": "Слухи о наследовании", "summary": "При дворе обсуждают здоровье правителя и права наследников; элиты начинают выбирать будущую сторону.",
        "auto": {"authority":-3,"contention":5,"local_power":3}, "memory":{"succession_tensions":1},
    },
    "banditry": {
        "category": "military", "severity": 3, "base": 10,
        "title": "Разбой на дорогах", "summary": "Вооружённые отряды грабят дороги и небольшие поселения, нарушая сбор налогов и торговлю.",
        "traits": {"poor", "frontier", "martial", "tribal"},
        "auto": {"prosperity":-4,"stability":-4,"contention":4}, "memory":{"banditry":1},
        "roman_choices": [
            {"id":"A","label":"Отправить карательные отряды","effects":{"player_gold":-35,"stability":6,"contention":2,"authority":5},"memory":{"roman_repression":1}},
            {"id":"B","label":"Амнистия за сдачу оружия","effects":{"player_gold":-20,"stability":3,"contention":-4,"authority":1},"memory":{"roman_clemency":1}},
            {"id":"C","label":"Поручить дело местным властям","effects":{"local_power":5,"authority":-2,"prosperity":-2},"memory":{"elite_privileges":1}},
        ],
    },
    "tax_resistance": {
        "category": "politics", "severity": 3, "base": 8,
        "title": "Сопротивление налоговому сбору", "summary": "Общины задерживают выплаты, а сборщики требуют военной поддержки.",
        "roman_only": True,
        "auto": {"contention":6,"authority":-3,"prosperity":-2}, "memory":{"tax_resistance":1},
        "roman_choices": [
            {"id":"A","label":"Дать временную налоговую льготу","effects":{"player_gold":-45,"contention":-8,"stability":4},"memory":{"tax_relief":2}},
            {"id":"B","label":"Взыскать недоимку силой","effects":{"player_gold":30,"authority":5,"contention":9,"prosperity":-3},"memory":{"roman_repression":2}},
            {"id":"C","label":"Проверить сборщиков и местную администрацию","effects":{"player_gold":-15,"authority":6,"contention":-4},"memory":{"governor_audits":1}},
        ],
    },
    "governor_abuse": {
        "category": "politics", "severity": 4, "base": 5,
        "title": "Жалобы на провинциальную администрацию", "summary": "Делегация городов обвиняет чиновников и откупщиков в незаконных поборах.",
        "roman_only": True,
        "auto": {"authority":-5,"contention":7,"prosperity":-3}, "memory":{"governor_abuses":1},
        "roman_choices": [
            {"id":"A","label":"Начать публичное расследование","effects":{"player_gold":-25,"authority":8,"contention":-6,"local_power":-2},"memory":{"governor_audits":2}},
            {"id":"B","label":"Компенсировать городам часть потерь","effects":{"player_gold":-70,"contention":-8,"prosperity":4},"memory":{"roman_aid":1}},
            {"id":"C","label":"Поддержать администрацию","effects":{"authority":2,"contention":10,"local_power":4},"memory":{"governor_abuses":2,"roman_repression":1}},
        ],
    },
    "religious_dispute": {
        "category": "religion", "severity": 3, "base": 8,
        "title": "Спор вокруг святилища", "summary": "Жрецы, городская знать и простые жители требуют решения по вопросу культовых привилегий.",
        "traits": {"religious_centers", "temple_center", "strong_religious_identity"},
        "auto": {"stability":-2,"contention":5,"local_power":2}, "memory":{"religious_conflicts":1},
        "roman_choices": [
            {"id":"A","label":"Подтвердить местные обычаи","effects":{"authority":2,"contention":-7,"local_power":4},"memory":{"religious_tolerance":2}},
            {"id":"B","label":"Провести компромисс через городской совет","effects":{"player_gold":-15,"stability":5,"contention":-4},"memory":{"roman_mediation":1}},
            {"id":"C","label":"Навязать единый административный порядок","effects":{"authority":6,"contention":9,"local_power":-4},"memory":{"religious_repression":2}},
        ],
    },
    "elite_cooperation": {
        "category": "politics", "severity": 2, "base": 7,
        "title": "Местная знать предлагает сотрудничество", "summary": "Влиятельные семьи готовы поддержать порядок в обмен на признание их статуса.",
        "roman_only": True,
        "auto": {"stability":4,"authority":3,"contention":-3,"local_power":3}, "memory":{"roman_clients":1},
    },
    "reconstruction": {
        "category": "general", "severity": 2, "base": 12,
        "title": "Восстановление после войны", "summary": "Города чинят стены, дороги и хозяйства после недавних боевых действий.",
        "recent_change": True,
        "auto": {"prosperity":3,"stability":2,"contention":-1}, "memory":{"reconstruction":1},
        "roman_choices": [
            {"id":"A","label":"Выделить средства на восстановление","effects":{"player_gold":-60,"prosperity":8,"stability":5,"contention":-5},"memory":{"roman_investment":2}},
            {"id":"B","label":"Освободить города от части повинностей","effects":{"player_gold":-35,"prosperity":5,"contention":-5},"memory":{"tax_relief":1}},
            {"id":"C","label":"Восстанавливать за местный счёт","effects":{"prosperity":1,"contention":4,"local_power":3},"memory":{"roman_neglect":1}},
        ],
    },
    "occupation_resentment": {
        "category": "politics", "severity": 4, "base": 7,
        "title": "Ненависть к оккупации", "summary": "Недавнее завоевание остаётся живой памятью; слухи о сопротивлении распространяются между городами.",
        "roman_only": True, "partial_or_recent_occupation": True,
        "auto": {"stability":-4,"authority":-5,"contention":9}, "memory":{"occupation_resentment":1},
        "roman_choices": [
            {"id":"A","label":"Объявить широкую clementia","effects":{"player_gold":-30,"stability":5,"contention":-8,"authority":2},"memory":{"roman_clemency":2}},
            {"id":"B","label":"Усилить надзор и аресты","effects":{"authority":6,"contention":7,"local_power":-5},"memory":{"roman_repression":2}},
            {"id":"C","label":"Созвать представителей городов","effects":{"player_gold":-20,"authority":5,"contention":-5,"local_power":2},"memory":{"roman_mediation":2}},
        ],
    },
    "revolt_warning": {
        "category": "military", "severity": 5, "base": 3,
        "title": "Провинция на грани восстания", "summary": "Доносчики сообщают о тайных собраниях, запасах оружия и переговорах между недовольными городами.",
        "roman_only": True, "high_contention": 68,
        "auto": {"stability":-6,"authority":-5,"contention":8}, "memory":{"revolt_warnings":1},
        "roman_choices": [
            {"id":"A","label":"Купить лояльность городских элит","effects":{"player_gold":-100,"contention":-12,"authority":5,"local_power":5},"memory":{"roman_clients":2}},
            {"id":"B","label":"Провести силовую зачистку","effects":{"player_gold":-35,"authority":9,"contention":5,"local_power":-9},"memory":{"roman_repression":3}},
            {"id":"C","label":"Отменить спорные поборы и объявить амнистию","effects":{"player_gold":-65,"contention":-14,"stability":7,"authority":1},"memory":{"tax_relief":2,"roman_clemency":2}},
        ],
    },
    "war_levy": {
        "category": "military", "severity": 2, "base": 9,
        "title": "Чрезвычайный военный набор", "summary": "Правитель требует дополнительных людей, лошадей и припасов для продолжающейся войны.",
        "foreign_only": True, "war_only": True,
        "auto": {"prosperity":-3,"contention":4,"authority":2,"local_power":2}, "memory":{"war_levies":1},
    },
    "war_weariness": {
        "category": "military", "severity": 3, "base": 8,
        "title": "Усталость от войны", "summary": "Семьи требуют вернуть людей домой, торговля слабеет, а сбор новых контингентов вызывает сопротивление.",
        "war_only": True,
        "auto": {"prosperity":-4,"stability":-4,"contention":6,"authority":-2}, "memory":{"war_exhaustion":1},
    },
    "nile_flood": {
        "category": "economy", "severity": 2, "base": 18,
        "title": "Высокий разлив Нила", "summary": "Вода покрыла поля ровным слоем и обещает богатый земледельческий год.",
        "traits": {"nile"},
        "auto": {"prosperity":8,"stability":3,"contention":-3}, "memory":{"good_nile_floods":1},
    },
    "nile_failure": {
        "category": "economy", "severity": 4, "base": 7,
        "title": "Слабый разлив Нила", "summary": "Вода не достигла многих полей; хлеб дорожает ещё до жатвы.",
        "traits": {"nile"},
        "auto": {"prosperity":-8,"stability":-4,"contention":8}, "memory":{"bad_nile_floods":1},
        "roman_choices": [
            {"id":"A","label":"Организовать зерновой импорт","effects":{"player_gold":-90,"prosperity":7,"contention":-8},"memory":{"roman_aid":2}},
            {"id":"B","label":"Выдать зерно из римских запасов","effects":{"player_grain":-70,"stability":6,"contention":-9},"memory":{"roman_aid":2}},
            {"id":"C","label":"Сохранить запасы Рима","effects":{"prosperity":-6,"contention":8,"authority":-4},"memory":{"roman_neglect":2}},
        ],
    },
    "caravan_boom": {
        "category": "economy", "severity": 2, "base": 12,
        "title": "Караванный подъём", "summary": "Поток дальних товаров оживил рынки и сделал местных посредников богаче.",
        "traits": {"eastern_crossroads"},
        "auto": {"prosperity":7,"local_power":4}, "memory":{"trade_booms":1},
    },
    "island_piracy": {
        "category": "military", "severity": 3, "base": 9,
        "title": "Пираты у побережья", "summary": "Морские разбойники перехватывают торговые суда и находят убежище в малых бухтах.",
        "traits": {"island", "coastal"},
        "auto": {"prosperity":-4,"stability":-2,"contention":3}, "memory":{"piracy":1},
        "roman_choices": [
            {"id":"A","label":"Оплатить усиленное патрулирование","effects":{"player_gold":-55,"prosperity":4,"stability":4,"contention":-3},"memory":{"roman_security":1}},
            {"id":"B","label":"Возложить охрану на портовые города","effects":{"local_power":5,"prosperity":1,"authority":-2},"memory":{"elite_privileges":1}},
            {"id":"C","label":"Не отвлекать силы","effects":{"prosperity":-4,"contention":4},"memory":{"roman_neglect":1}},
        ],
    },
    "earthquake": {
        "category": "disaster", "severity": 4, "base": 0.18,
        "title": "Сильное землетрясение", "summary": "Толчки повредили дома, стены и дороги; городские власти оценивают потери.",
        "auto": {"prosperity":-7,"stability":-5,"contention":5}, "memory":{"natural_disasters":1},
        "roman_choices": [
            {"id":"A","label":"Выделить помощь из казны","effects":{"player_gold":-100,"prosperity":7,"stability":6,"contention":-6},"memory":{"roman_aid":2}},
            {"id":"B","label":"Освободить пострадавших от налогов","effects":{"player_gold":-50,"prosperity":5,"contention":-5},"memory":{"tax_relief":2}},
            {"id":"C","label":"Ограничиться распоряжением местным властям","effects":{"contention":5,"authority":-3},"memory":{"roman_neglect":1}},
        ],
    },
}


def ensure_state(player: Any, ctx: dict | None = None) -> dict:
    state = getattr(player, "region_events", None)
    if not isinstance(state, dict):
        state = {}
        player.region_events = state
    state.setdefault("schema", SCHEMA_VERSION)
    state.setdefault("version", MODULE_VERSION)
    state.setdefault("last_tick_turn", 0)
    state.setdefault("history", [])
    state.setdefault("regions", {})
    state.setdefault("settings", {})
    settings = state["settings"]
    settings.setdefault("max_events_per_turn", 3)
    settings.setdefault("max_player_decisions", 1)
    settings.setdefault("base_global_chance", 0.48)
    settings.setdefault("cooldown_turns", 6)
    settings.setdefault("foreign_news", True)
    world = _world(player, _ctx(ctx))
    for name in _dict(world.get("regions")):
        row = _dict(state["regions"].get(name))
        row.setdefault("cooldowns", {})
        row.setdefault("history", [])
        row.setdefault("events_total", 0)
        row.setdefault("last_event_turn", 0)
        state["regions"][name] = row
    state["history"] = [x for x in _list(state.get("history")) if isinstance(x, dict)][-MAX_HISTORY:]
    state["schema"] = SCHEMA_VERSION
    state["version"] = MODULE_VERSION
    player.region_events = state
    return state


def _eligible(player: Any, region: dict, event_id: str, event: dict, turn: int, state_row: dict, ctx: dict) -> bool:
    roman = _roman_share(region)
    if event.get("roman_only") and roman <= 0:
        return False
    if event.get("foreign_only") and roman > 0:
        return False
    if event.get("war_only") and not _at_war(player, _region_power(region)):
        return False
    if event.get("recent_change") and not _recent_change(region, turn, 10):
        return False
    if event.get("partial_or_recent_occupation") and not (0 < roman < 1 or _recent_change(region, turn, 12)):
        return False
    if _i(event.get("high_contention", 0), 0) and _i(region.get("contention", 0), 0) < _i(event.get("high_contention"), 0):
        return False
    required = set(event.get("traits") or ())
    traits = set(_list(region.get("traits")))
    if required and not (required & traits):
        return False
    cooldowns = _dict(state_row.get("cooldowns"))
    if _i(cooldowns.get(event_id, 0), 0) > turn:
        return False
    if event_id == "succession_whispers":
        ruler = _ruler(player, _region_power(region), ctx)
        age = _i(ruler.get("age", 40), 40)
        legitimacy = _i(ruler.get("legitimacy", 55), 55)
        if age < 58 and legitimacy > 38:
            return False
    if event_id == "tax_resistance" and _i(region.get("contention", 0), 0) < 28:
        return False
    if event_id == "governor_abuse":
        govs = _dict(getattr(player, "governors", {}))
        if str(region.get("name")) not in govs and _i(region.get("local_power", 50), 50) < 62:
            return False
    if event_id == "elite_cooperation" and (_i(region.get("authority", 50), 50) < 58 or _i(region.get("contention", 50), 50) > 45):
        return False
    if event_id == "revolt_warning" and _i(region.get("contention", 0), 0) < 68:
        return False
    if event_id == "good_harvest" and _i(region.get("prosperity", 50), 50) > 86:
        return False
    if event_id == "poor_harvest" and _i(region.get("prosperity", 50), 50) > 82:
        return False
    return True


def _weight(player: Any, region: dict, event_id: str, event: dict, turn: int) -> float:
    weight = _f(event.get("base", 5), 5.0)
    prosperity = _i(region.get("prosperity", 50), 50)
    stability = _i(region.get("stability", 50), 50)
    contention = _i(region.get("contention", 10), 10)
    authority = _i(region.get("authority", 50), 50)
    if event_id in {"poor_harvest", "banditry", "war_weariness", "mine_accident"}:
        weight *= 1.0 + max(0, 55 - prosperity) / 55
    if event_id in {"local_feud", "occupation_resentment", "revolt_warning", "tax_resistance"}:
        weight *= 1.0 + contention / 70
    if event_id == "elite_cooperation":
        weight *= 1.0 + max(0, authority - 50) / 60
    if event_id == "reconstruction" and _recent_change(region, turn, 5):
        weight *= 1.5
    if event_id == "war_weariness" and _at_war(player, _region_power(region)):
        weight *= 1.7
    if stability < 35 and event_id in {"banditry", "local_feud", "revolt_warning"}:
        weight *= 1.5
    return max(0.05, weight)


def _select_candidates(player: Any, ctx: dict, state: dict, turn: int) -> list[tuple[float, str, str, dict]]:
    world = _world(player, ctx)
    ranked: list[tuple[float, str, str, dict]] = []
    for region_name, region in _dict(world.get("regions")).items():
        if not isinstance(region, dict):
            continue
        row = _dict(_dict(state.get("regions")).get(region_name))
        # Event activity is probabilistic but deterministic for a given turn/save.
        global_roll = _stable(turn, region_name, "activity", modulo=10_000) / 10_000.0
        base_chance = _f(state["settings"].get("base_global_chance", 0.48), 0.48)
        tension_bonus = _i(region.get("contention", 10), 10) / 250.0
        war_bonus = 0.12 if _at_war(player, _region_power(region)) else 0.0
        if global_roll > min(0.92, base_chance + tension_bonus + war_bonus):
            continue

        # Severe Roman unrest is not allowed to hide behind a routine fair or
        # harvest merely because of the lottery: once tension crosses the
        # critical threshold, the revolt warning becomes the region's event.
        forced = EVENTS.get("revolt_warning", {})
        if (_roman_share(region) > 0 and _i(region.get("contention", 0), 0) >= 80
                and _eligible(player, region, "revolt_warning", forced, turn, row, ctx)):
            severity = _i(forced.get("severity", 5), 5, 1, 5)
            urgency = severity * 12.0 + _i(region.get("contention", 0), 0) * 0.10 + 20.0
            ranked.append((urgency, region_name, "revolt_warning", forced))
            continue

        # Weighted deterministic lottery: common events are genuinely common,
        # rare disasters stay rare. Severity influences which already selected
        # events reach the global top, not their raw frequency.
        options: list[tuple[float, float, str, dict]] = []
        for event_id, event in EVENTS.items():
            if not _eligible(player, region, event_id, event, turn, row, ctx):
                continue
            weight = _weight(player, region, event_id, event, turn)
            if event_id == "revolt_warning":
                contention = _i(region.get("contention", 0), 0)
                if contention >= 80:
                    weight *= 8.0
                elif contention >= 72:
                    weight *= 4.0
            u = max(0.0001, _stable(turn, region_name, event_id, "lottery", modulo=9999) / 9999.0)
            race = -math.log(u) / max(0.05, weight)
            options.append((race, weight, event_id, event))
        if not options:
            continue
        options.sort(key=lambda x: x[0])
        _race, weight, event_id, event = options[0]
        severity = _i(event.get("severity", 2), 2, 1, 5)
        contention = _i(region.get("contention", 0), 0)
        roman_bonus = 14.0 if (_roman_share(region) > 0 and severity >= 3) else 0.0
        urgency = severity * 12.0 + contention * 0.10 + min(12.0, weight * 0.35) + roman_bonus
        ranked.append((urgency, region_name, event_id, event))
    ranked.sort(key=lambda x: x[0], reverse=True)
    return ranked


def _apply_effects(player: Any, region: dict, effects: dict) -> list[str]:
    notes: list[str] = []
    labels = {"stability":"стабильность", "prosperity":"процветание", "authority":"авторитет власти", "local_power":"сила местных элит", "contention":"напряжение"}
    for key in ("stability", "prosperity", "authority", "local_power", "contention"):
        delta = _i(effects.get(key, 0), 0)
        if delta:
            before = _i(region.get(key, 50), 50)
            _clamp_metric(region, key, delta)
            actual = _i(region.get(key, 50), 50) - before
            if actual:
                notes.append(f"{labels[key]} {'+' if actual > 0 else ''}{actual}")
    player_fields = {
        "player_gold": ("gold", "золото"),
        "player_grain": ("grain", "зерно"),
        "player_senate_rep": ("senate_rep", "Сенат"),
        "player_people_rep": ("people_rep", "народ"),
        "player_unrest": ("unrest", "волнения в Риме"),
    }
    for effect_key, (attr, label) in player_fields.items():
        delta = _i(effects.get(effect_key, 0), 0)
        if not delta:
            continue
        before = _i(getattr(player, attr, 0), 0)
        after = before + delta
        if attr in {"senate_rep", "people_rep", "unrest"}:
            after = max(0, min(100, after))
        elif attr == "grain":
            after = max(0, after)
        setattr(player, attr, after)
        actual = after - before
        if actual:
            notes.append(f"{label} {'+' if actual > 0 else ''}{actual}")
    return notes


def _can_pay(player: Any, effects: dict) -> bool:
    if _i(effects.get("player_gold", 0), 0) < 0 and _i(getattr(player, "gold", 0), 0) < -_i(effects.get("player_gold", 0), 0):
        return False
    if _i(effects.get("player_grain", 0), 0) < 0 and _i(getattr(player, "grain", 0), 0) < -_i(effects.get("player_grain", 0), 0):
        return False
    return True


def _apply_memory(region: dict, changes: dict) -> None:
    for key, amount in _dict(changes).items():
        _mem_add(region, str(key), _i(amount, 0))


def _record(state: dict, region: dict, event_id: str, event: dict, turn: int, result: str, notes: list[str], visible: bool) -> dict:
    item = {
        "turn": turn, "region": region.get("name"), "event_id": event_id,
        "title": event.get("title"), "category": event.get("category", "general"),
        "severity": _i(event.get("severity", 2), 2, 1, 5), "result": result,
        "effects": list(notes), "visible": bool(visible), "owner": region.get("owner"),
    }
    state["history"].append(item)
    state["history"] = state["history"][-MAX_HISTORY:]
    row = _dict(state["regions"].get(str(region.get("name"))))
    row["history"].append(item)
    row["history"] = row["history"][-MAX_REGION_HISTORY:]
    row["events_total"] = _i(row.get("events_total", 0), 0) + 1
    row["last_event_turn"] = turn
    row.setdefault("cooldowns", {})[event_id] = turn + _i(state["settings"].get("cooldown_turns", 6), 6, 1, 99)
    state["regions"][str(region.get("name"))] = row
    region.setdefault("history", []).append({"turn":turn,"type":"region_event","event_id":event_id,"result":result})
    region["history"] = _list(region.get("history"))[-120:]
    return item


def _resolve_auto(player: Any, region: dict, event_id: str, event: dict, state: dict, ctx: dict, turn: int) -> dict:
    notes = _apply_effects(player, region, _dict(event.get("auto")))
    _apply_memory(region, _dict(event.get("memory")))
    visible = _foreign_visibility(player, region, ctx, _i(event.get("severity",2),2), event_id)
    item = _record(state, region, event_id, event, turn, "auto", notes, visible)
    if visible and bool(state["settings"].get("foreign_news", True)):
        owner = "римской территории" if _roman_share(region) > 0 else "независимой державы"
        details = f"{event.get('summary','')} Событие затронуло {owner} {region.get('name')}."
        if notes:
            details += " Изменения: " + ", ".join(notes) + "."
        _annals(player, ctx, f"{region.get('name')}: {event.get('title')}", details, str(event.get("category","general")), _i(event.get("severity",2),2), _i(event.get("severity",2),2) >= 5)
    return item


def process_turn(player: Any, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx)
    state = ensure_state(player, ctx)
    turn = _i(getattr(player, "turn", 1), 1, 1)
    if _i(state.get("last_tick_turn", 0), 0) >= turn:
        return state
    state["last_tick_turn"] = turn
    world = _world(player, ctx)
    ranked = _select_candidates(player, ctx, state, turn)
    max_events = _i(state["settings"].get("max_events_per_turn", 3), 3, 1, 8)
    max_decisions = _i(state["settings"].get("max_player_decisions", 1), 1, 0, 3)
    selected = ranked[:max_events]
    decisions = 0
    for _score, region_name, event_id, event in selected:
        region = _dict(_dict(world.get("regions")).get(region_name))
        if not region:
            continue
        roman_involved = _roman_share(region) > 0
        choices = _list(event.get("roman_choices"))
        if roman_involved and choices and decisions < max_decisions:
            # Immediate baseline effects represent the problem itself; the later
            # council choice represents Rome's response.
            notes = _apply_effects(player, region, _dict(event.get("auto")))
            _apply_memory(region, _dict(event.get("memory")))
            payload = {
                "region": region_name, "event_id": event_id, "title": f"{region_name}: {event.get('title')}",
                "summary": event.get("summary", ""), "category": event.get("category", "general"),
                "severity": _i(event.get("severity", 3), 3), "choices": choices,
                "power": _region_power(region), "baseline_effects": notes,
            }
            queued = _council_enqueue(player, ctx, payload, _i(event.get("severity",3),3))
            if queued:
                decisions += 1
                _record(state, region, event_id, event, turn, "pending_rome", notes, True)
                _annals(player, ctx, payload["title"], event.get("summary", ""), str(event.get("category","general")), _i(event.get("severity",3),3))
                continue
        _resolve_auto(player, region, event_id, event, state, ctx, turn)
    # Gentle decay: extreme crises and booms should not remain frozen forever.
    for region in _dict(world.get("regions")).values():
        if not isinstance(region, dict):
            continue
        contention = _i(region.get("contention", 10), 10)
        if contention > 25:
            _clamp_metric(region, "contention", -1)
        elif contention < 8:
            _clamp_metric(region, "contention", 1)
        stability = _i(region.get("stability", 60), 60)
        if stability < 35 and contention < 50:
            _clamp_metric(region, "stability", 1)
    player.region_events = state
    return state


def _choice_text(choice: dict, player: Any) -> str:
    label = str(choice.get("label", choice.get("id", "Решение")))
    effects = _dict(choice.get("effects"))
    costs: list[str] = []
    if _i(effects.get("player_gold",0),0) < 0:
        costs.append(f"{-_i(effects.get('player_gold',0),0)} золота")
    if _i(effects.get("player_grain",0),0) < 0:
        costs.append(f"{-_i(effects.get('player_grain',0),0)} зерна")
    suffix = f" [стоимость: {', '.join(costs)}]" if costs else ""
    if not _can_pay(player, effects):
        suffix += " — НЕДОСТУПНО"
    return label + suffix


def handle_council_event(player: Any, event: dict, ctx: dict | None, ui: Any) -> bool:
    ctx = _ctx(ctx)
    payload = _dict(event.get("payload"))
    if str(event.get("type")) != "region.decision":
        return False
    region_name = str(payload.get("region", ""))
    event_id = str(payload.get("event_id", ""))
    definition = _dict(EVENTS.get(event_id))
    world = _world(player, ctx)
    region = _dict(_dict(world.get("regions")).get(region_name))
    if not region or not definition:
        return True
    choices = [c for c in _list(payload.get("choices")) if isinstance(c, dict)]
    ui.screen()
    ui.header(payload.get("title", "VITA PROVINCIARUM"), "🏛", "Провинциальное дело требует решения Рима")
    ui.section("I. Донесение", "CYAN")
    ui.wrap(payload.get("summary", ""), "WHITE")
    ui.section("II. Положение региона", "GOLD")
    ui.table("", ["Показатель", "Значение"], [
        ("Стабильность", region.get("stability", 0)),
        ("Процветание", region.get("prosperity", 0)),
        ("Авторитет власти", region.get("authority", 0)),
        ("Местные элиты", region.get("local_power", 0)),
        ("Напряжение", region.get("contention", 0)),
        ("Римский контроль", f"{int(round(_roman_share(region)*100))}%"),
    ])
    ui.section("III. Решение", "CYAN")
    valid: list[str] = []
    by_id: dict[str, dict] = {}
    for choice in choices:
        cid = str(choice.get("id", "")).upper()
        if not cid:
            continue
        by_id[cid] = choice
        available = _can_pay(player, _dict(choice.get("effects")))
        if available:
            valid.append(cid)
        ui.info(f"{cid}. {_choice_text(choice, player)}", "WHITE" if available else "GRAY")
    if not valid:
        # If Rome cannot afford active measures, resolve with the last/no-cost
        # alternative if possible; otherwise let local administration cope.
        fallback = next((c for c in reversed(choices) if _can_pay(player, _dict(c.get("effects")))), None)
        if fallback is None:
            return True
        chosen = fallback
    else:
        cid = ui.choice("\n  Решение: ", valid)
        chosen = by_id[cid]
    notes = _apply_effects(player, region, _dict(chosen.get("effects")))
    _apply_memory(region, _dict(chosen.get("memory")))
    label = str(chosen.get("label", chosen.get("id", "решение")))
    state = ensure_state(player, ctx)
    item = {
        "turn": _i(getattr(player,"turn",1),1), "region":region_name, "event_id":event_id,
        "title":definition.get("title"), "category":definition.get("category","general"),
        "severity":_i(definition.get("severity",3),3), "result":f"rome:{chosen.get('id')}",
        "choice":label, "effects":notes, "visible":True, "owner":region.get("owner"),
    }
    state["history"].append(item); state["history"] = state["history"][-MAX_HISTORY:]
    row = _dict(state["regions"].get(region_name)); row.setdefault("history",[]).append(item); row["history"] = row["history"][-MAX_REGION_HISTORY:]
    state["regions"][region_name] = row
    _annals(player, ctx, f"{region_name}: решение принято", f"{label}. " + ("Изменения: " + ", ".join(notes) + "." if notes else ""), str(definition.get("category","general")), _i(definition.get("severity",3),3))
    ui.section("IV. Постановление", "GREEN")
    ui.wrap(label, "WHITE")
    if notes:
        ui.info("Последствия: " + ", ".join(notes), "GREEN")
    ui.pause()
    return True


def expire_council_event(player: Any, event: dict, ctx: dict | None = None) -> None:
    """Silence is treated as administrative inaction, not as a free cancellation."""
    payload = _dict(event.get("payload"))
    region_name = str(payload.get("region", ""))
    event_id = str(payload.get("event_id", ""))
    world = _world(player, _ctx(ctx))
    region = _dict(_dict(world.get("regions")).get(region_name))
    if not region:
        return
    _clamp_metric(region, "authority", -3)
    _clamp_metric(region, "contention", 4)
    _mem_add(region, "roman_neglect", 1)
    _annals(player, _ctx(ctx), f"{region_name}: дело оставлено без ответа", "Провинциальный вопрос истёк без решения центральной власти.", "politics", 3)


def region_report(player: Any, region_name: str, ctx: dict | None = None) -> dict:
    ctx = _ctx(ctx)
    state = ensure_state(player, ctx)
    world = _world(player, ctx)
    region = _dict(_dict(world.get("regions")).get(str(region_name)))
    row = _dict(_dict(state.get("regions")).get(str(region_name)))
    return {
        "region": str(region_name),
        "owner": region.get("owner"),
        "roman_control": round(_roman_share(region), 3),
        "stability": _i(region.get("stability", 0), 0),
        "prosperity": _i(region.get("prosperity", 0), 0),
        "authority": _i(region.get("authority", 0), 0),
        "local_power": _i(region.get("local_power", 0), 0),
        "contention": _i(region.get("contention", 0), 0),
        "traits": list(_list(region.get("traits"))),
        "memory": dict(_dict(region.get("memory"))),
        "events_total": _i(row.get("events_total", 0), 0),
        "last_event_turn": _i(row.get("last_event_turn", 0), 0),
        "recent_events": list(_list(row.get("history"))[-8:]),
    }
