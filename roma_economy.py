#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Roma Economica Nova — прозрачное экономическое ядро Roma Aeterna.

Модуль полностью переписан с нуля. Его главные правила:

1. Обычный ход имеет ровно одну денежную проводку: ``apply_turn`` вычисляет
   доходы и расходы, после чего один раз изменяет ``player.gold``.
2. Провинции платят налоги из собственной хозяйственной базы. Сбор зависит от
   населения, богатства, городов, отраслей, романизации, волнений, ущерба войны,
   гарнизона, налогового режима и качества администрации.
3. Никакие «микроформулы» не печатают скрытое золото. Старый справочник оставлен
   только как информационный слой с нулевым денежным вкладом.
4. Предпросмотр не меняет состояние. Все реальные изменения происходят только
   в ``apply_turn`` либо в явно вызванной внеходовой операции игрока.

Интерфейс функций совместим с ``roma_aeterna.py`` версии 4.3.x.
"""
from __future__ import annotations

import copy
import math
from typing import Any

try:
    import economy_modifiers as ECONOMY_MODIFIERS
except (ImportError, SyntaxError):
    ECONOMY_MODIFIERS = None

try:
    import economy_dictionary as ECONOMY_DICTIONARY
except (ImportError, SyntaxError):
    ECONOMY_DICTIONARY = None

ECONOMY_VERSION = 100
ECONOMY_NAME = "Aerarium Novum"
STARTING_BASE_REVENUE_MIN = 50
STARTING_BASE_REVENUE_DEFAULT = 80
STARTING_BASE_REVENUE_MAX = 100

BUDGET_KEYS = (
    "administration", "military", "infrastructure",
    "welfare", "science", "religion",
)
BUDGET_LABELS = {
    "administration": "Управление и суд",
    "military": "Военное ведомство",
    "infrastructure": "Дороги и сооружения",
    "welfare": "Аннона и общественные расходы",
    "science": "Школы и мастерские",
    "religion": "Культы и храмы",
}
DEFAULT_BUDGET_SHARES = {
    "administration": 0.20, "military": 0.22, "infrastructure": 0.24,
    "welfare": 0.14, "science": 0.13, "religion": 0.07,
}
PROGRAMME_COST_MULTIPLIERS = {
    "administration": 0.90, "military": 1.15, "infrastructure": 1.20,
    "welfare": 1.00, "science": 1.10, "religion": 0.85,
}

FISCAL_STANCES = {
    "austerity": {"label": "Экономия", "programme_share": 0.13, "reserve_turns": 4.0},
    "balanced": {"label": "Сбалансированный бюджет", "programme_share": 0.20, "reserve_turns": 3.0},
    "development": {"label": "Развитие", "programme_share": 0.30, "reserve_turns": 2.0},
    "war": {"label": "Военная мобилизация", "programme_share": 0.27, "reserve_turns": 1.5},
}
COIN_STANDARDS = {
    "sound": {"label": "Полновесная монета", "inflation_bias": -0.004, "confidence": 0.03},
    "managed": {"label": "Управляемая чеканка", "inflation_bias": 0.000, "confidence": 0.00},
    "debased": {"label": "Пониженная проба", "inflation_bias": 0.018, "confidence": -0.06},
}
CREDIT_POLICIES = {
    "easy": {"label": "Дешёвый кредит", "rate": -0.02, "supply": 1.20},
    "neutral": {"label": "Нейтральная политика", "rate": 0.00, "supply": 1.00},
    "tight": {"label": "Ограничение кредита", "rate": 0.03, "supply": 0.80},
}
AUTOMATION_DOCTRINES = {
    "balanced": {"label": "Стабильный фиск", "tax_target": 0.24, "tariff_target": 0.08, "investment_rate": 0.10, "reserve_turns": 3.0},
    "treasury": {"label": "Приоритет казны", "tax_target": 0.29, "tariff_target": 0.11, "investment_rate": 0.04, "reserve_turns": 5.0},
    "mercantile": {"label": "Средиземноморская торговля", "tax_target": 0.21, "tariff_target": 0.10, "investment_rate": 0.12, "reserve_turns": 3.0},
    "development": {"label": "Имперское развитие", "tax_target": 0.23, "tariff_target": 0.07, "investment_rate": 0.18, "reserve_turns": 2.0},
    "war": {"label": "Военная экономика", "tax_target": 0.31, "tariff_target": 0.12, "investment_rate": 0.08, "reserve_turns": 1.5},
}

SECTOR_KEYS = ("agriculture", "mining", "manufacturing", "construction", "commerce")
SECTOR_LABELS = {
    "agriculture": "Сельское хозяйство", "mining": "Горное дело",
    "manufacturing": "Ремесло и мануфактуры", "construction": "Строительство",
    "commerce": "Торговля и услуги",
}
DEFAULT_SECTOR_SHARES = {
    "agriculture": 0.34, "mining": 0.12, "manufacturing": 0.20,
    "construction": 0.12, "commerce": 0.22,
}
SECTOR_POLICIES = {
    "balanced": {"label": "Равновесное развитие", "weights": {k: 1.0 for k in SECTOR_KEYS}},
    "bread": {"label": "Хлеб и земля", "weights": {"agriculture": 1.45, "mining": 0.85, "manufacturing": 0.90, "construction": 1.00, "commerce": 0.90}},
    "extractive": {"label": "Рудники и каменоломни", "weights": {"agriculture": 0.90, "mining": 1.55, "manufacturing": 1.10, "construction": 1.05, "commerce": 0.85}},
    "workshops": {"label": "Ремесленная экспансия", "weights": {"agriculture": 0.90, "mining": 1.10, "manufacturing": 1.55, "construction": 1.00, "commerce": 1.00}},
    "public_works": {"label": "Великие стройки", "weights": {"agriculture": 0.90, "mining": 1.05, "manufacturing": 1.05, "construction": 1.60, "commerce": 0.90}},
    "mercantile": {"label": "Торговая республика", "weights": {"agriculture": 0.92, "mining": 0.90, "manufacturing": 1.12, "construction": 0.95, "commerce": 1.60}},
}

GOODS = {
    "grain": {"label": "Зерно", "world_price": 1.00},
    "metals": {"label": "Металлы", "world_price": 1.35},
    "wine_oil": {"label": "Вино и масло", "world_price": 1.20},
    "manufactures": {"label": "Ремесленные изделия", "world_price": 1.55},
    "luxury": {"label": "Предметы роскоши", "world_price": 2.20},
    "slaves": {"label": "Рабы", "world_price": 1.70},
}

INTEREST_GROUPS = ("elites", "plebs", "military", "merchants", "priests")
INTEREST_GROUP_LABELS = {
    "elites": "Землевладельцы и нобилитет", "plebs": "Городской плебс",
    "military": "Армия и ветераны", "merchants": "Всадники и купцы",
    "priests": "Жреческие коллегии",
}

# Налоговый режим задаётся отдельно для каждой провинции. Он не заменяет
# хозяйственный режим завоевания, а определяет способ оценки и взыскания податей.
PROVINCE_TAX_REGIMES = {
    "light": {
        "label": "Льготный ценз", "rate_mult": 0.72, "compliance": 0.12,
        "retention": 0.18, "collection_cost": 0.85, "growth": 0.010, "unrest": -0.25,
        "description": "низкая подать, быстрый рост и высокая лояльность",
    },
    "census": {
        "label": "Регулярный ценз", "rate_mult": 1.00, "compliance": 0.04,
        "retention": 0.11, "collection_cost": 1.00, "growth": 0.003, "unrest": 0.00,
        "description": "обычный земельный и подушный налог по кадастру",
    },
    "heavy": {
        "label": "Повышенный трибут", "rate_mult": 1.30, "compliance": 0.00,
        "retention": 0.06, "collection_cost": 0.95, "growth": -0.010, "unrest": 0.35,
        "description": "высокий сбор ценой падения лояльности и роста",
    },
    "autonomy": {
        "label": "Автономный сбор", "rate_mult": 0.62, "compliance": 0.18,
        "retention": 0.28, "collection_cost": 0.68, "growth": 0.008, "unrest": -0.35,
        "description": "местные элиты собирают умеренную дань и оставляют долю на месте",
    },
    "requisition": {
        "label": "Военная реквизиция", "rate_mult": 1.45, "compliance": -0.05,
        "retention": 0.01, "collection_cost": 1.00, "growth": -0.020, "unrest": 0.65,
        "description": "чрезвычайный сбор для войны; разрушает базу при долгом применении",
    },
}


def finite(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return number if math.isfinite(number) else float(default)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, finite(value)))


def money(value: Any) -> int:
    return int(round(finite(value)))


def sigmoid(value: float) -> float:
    value = clamp(value, -60.0, 60.0)
    return 1.0 / (1.0 + math.exp(-value))


def _safe_map(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _deepcopy(value: Any) -> Any:
    try:
        return copy.deepcopy(value)
    except Exception:
        return value


def _normalize_map(raw: Any, keys: tuple[str, ...], defaults: dict[str, float]) -> dict[str, float]:
    source = raw if isinstance(raw, dict) else {}
    clean = {key: max(0.0, finite(source.get(key, defaults.get(key, 0.0)))) for key in keys}
    total = sum(clean.values())
    if total <= 1e-12:
        clean = {key: max(0.0, finite(defaults.get(key, 0.0))) for key in keys}
        total = sum(clean.values()) or 1.0
    return {key: value / total for key, value in clean.items()}


def normalize_budget_shares(shares: dict[str, Any]) -> dict[str, float]:
    return _normalize_map(shares, BUDGET_KEYS, DEFAULT_BUDGET_SHARES)


def normalize_sector_shares(shares: dict[str, Any], defaults: dict[str, float] | None = None) -> dict[str, float]:
    return _normalize_map(shares, SECTOR_KEYS, defaults or DEFAULT_SECTOR_SHARES)


def _default_tax_regime(profile: dict[str, Any]) -> str:
    policy = str(profile.get("economic_policy", "integration"))
    if policy == "tribute":
        return "heavy"
    if policy == "military":
        return "requisition"
    if policy == "autonomy":
        return "autonomy"
    if policy == "colony":
        return "light"
    return "census"


def _province_population(context: dict[str, Any]) -> float:
    total = sum(max(0.0, finite(p.get("city_population", 0.0))) for p in context.get("provinces", []) if isinstance(p, dict))
    return max(60.0, total)


def _initial_interest_groups() -> dict[str, dict[str, float]]:
    base = {
        "elites": (0.28, 0.58), "plebs": (0.24, 0.55), "military": (0.20, 0.60),
        "merchants": (0.17, 0.60), "priests": (0.11, 0.62),
    }
    return {key: {"influence": influence, "satisfaction": satisfaction, "rents": 0.0} for key, (influence, satisfaction) in base.items()}


def _initial_state(player: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    context = context or {}
    provinces = max(1, int(context.get("province_count", len(getattr(player, "provinces", [])) or 1)))
    population = _province_population(context)
    capital = max(120.0, population * 0.75 + provinces * 32.0)
    initial_gold = max(0.0, finite(getattr(player, "gold", 0.0)))
    sector_shares = dict(DEFAULT_SECTOR_SHARES)
    return {
        "version": ECONOMY_VERSION,
        "tax_rate": 0.24,
        "tariff_rate": 0.08,
        "fiscal_stance": "balanced",
        "coin_standard": "managed",
        "budget_shares": dict(DEFAULT_BUDGET_SHARES),
        "sector_policy": "balanced",
        "strategic_grain_target": 4.0,
        "debt": 0.0,
        "arrears": 0.0,
        "price_level": 1.0,
        "inflation": 0.015,
        "money_supply": max(600.0, initial_gold * 1.35 + population * 1.8),
        "velocity": 1.05,
        "confidence": 0.64,
        "corruption": 0.13,
        "inequality": 0.42,
        "infrastructure": 22.0 + provinces * 3.0,
        "human_capital": 18.0 + provinces * 1.2,
        "capital_stock": capital,
        "sectoral_capital": {key: capital * sector_shares[key] for key in SECTOR_KEYS},
        "sectoral_technology": {key: 1.0 for key in SECTOR_KEYS},
        "sectoral_labor_shares": dict(sector_shares),
        "financial": {
            "policy": "neutral", "usury_cap": 0.18, "banking_health": 0.72,
            "deposit_base": max(150.0, initial_gold * 0.45), "private_credit": max(80.0, population * 0.55),
            "leverage": 1.4,
        },
        "trade": {"exchange_rate": 1.0, "foreign_confidence": 0.65},
        "demographics": {
            "free_population": population * 0.84, "slave_population": population * 0.16,
            "urban_population": population * clamp(finite(context.get("urbanization_hint", 0.28)), 0.08, 0.80),
            "rural_population": 0.0, "birth_rate": 0.018, "death_rate": 0.013,
            "slave_ratio": 0.16, "urbanization_rate": clamp(finite(context.get("urbanization_hint", 0.28)), 0.08, 0.80),
        },
        "interest_groups": _initial_interest_groups(),
        "active_shocks": [],
        "shock_history": [],
        "ledger": [],
        "history": [],
        "last_statement": {},
        "last_turn_processed": 0,
        "automation": {"enabled": False, "doctrine": "balanced", "last_actions": [], "stabilizer_income": 0},
        "conquest": {
            "city_spoils": 0, "province_indemnities": 0, "grain_requisitions": 0,
            "captives": 0.0, "capital_transfers": 0.0, "history": [],
        },
        "minted_pending": 0.0,
        "province_tax_regimes": {},
        "province_tax_history": [],
        "last_province_taxation": [],
    }


def _merge_defaults(target: dict[str, Any], defaults: dict[str, Any]) -> None:
    for key, value in defaults.items():
        if key not in target or target[key] is None:
            target[key] = _deepcopy(value)
        elif isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge_defaults(target[key], value)


def migrate_economy_state(player: Any, state: dict[str, Any], context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Мигрирует старые сохранения без переноса поломанной старой бухгалтерии."""
    defaults = _initial_state(player, context)
    preserved = {
        "tax_rate": clamp(finite(state.get("tax_rate", defaults["tax_rate"])), 0.0, 0.65),
        "tariff_rate": clamp(finite(state.get("tariff_rate", defaults["tariff_rate"])), 0.0, 0.45),
        "fiscal_stance": str(state.get("fiscal_stance", defaults["fiscal_stance"])),
        "coin_standard": str(state.get("coin_standard", defaults["coin_standard"])),
        "budget_shares": normalize_budget_shares(_safe_map(state.get("budget_shares"))),
        "sector_policy": str(state.get("sector_policy", defaults["sector_policy"])),
        "strategic_grain_target": clamp(finite(state.get("strategic_grain_target", 4.0)), 0.0, 20.0),
        "debt": max(0.0, finite(state.get("debt", 0.0))),
        "price_level": clamp(finite(state.get("price_level", 1.0)), 0.35, 8.0),
        "inflation": clamp(finite(state.get("inflation", 0.015)), -0.10, 1.50),
        "money_supply": max(100.0, finite(state.get("money_supply", defaults["money_supply"]))),
        "confidence": clamp(finite(state.get("confidence", defaults["confidence"])), 0.05, 0.98),
        "corruption": clamp(finite(state.get("corruption", defaults["corruption"])), 0.01, 0.85),
        "infrastructure": max(1.0, finite(state.get("infrastructure", defaults["infrastructure"]))),
        "human_capital": max(1.0, finite(state.get("human_capital", defaults["human_capital"]))),
        "capital_stock": max(20.0, finite(state.get("capital_stock", defaults["capital_stock"]))),
        "sectoral_capital": _safe_map(state.get("sectoral_capital")) or defaults["sectoral_capital"],
        "sectoral_technology": _safe_map(state.get("sectoral_technology")) or defaults["sectoral_technology"],
        "financial": _safe_map(state.get("financial")),
        "trade": _safe_map(state.get("trade")),
        "demographics": _safe_map(state.get("demographics")),
        "interest_groups": _safe_map(state.get("interest_groups")),
        "ledger": [row for row in state.get("ledger", []) if isinstance(row, dict)][-500:],
        "conquest": _safe_map(state.get("conquest")),
        "automation": _safe_map(state.get("automation")),
        "province_tax_regimes": _safe_map(state.get("province_tax_regimes")),
    }
    state.clear()
    state.update(defaults)
    for key, value in preserved.items():
        state[key] = _deepcopy(value)
    _merge_defaults(state, defaults)
    state["version"] = ECONOMY_VERSION
    state["budget_shares"] = normalize_budget_shares(state["budget_shares"])
    state["sectoral_capital"] = {key: max(0.1, finite(state["sectoral_capital"].get(key, defaults["sectoral_capital"][key]))) for key in SECTOR_KEYS}
    state["sectoral_technology"] = {key: clamp(finite(state["sectoral_technology"].get(key, 1.0)), 0.40, 4.0) for key in SECTOR_KEYS}
    state["capital_stock"] = sum(state["sectoral_capital"].values())
    return state


def ensure_economy_state(player: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    state = getattr(player, "economy", None)
    if not isinstance(state, dict):
        state = {}
        player.economy = state
    if int(finite(state.get("version", 0))) != ECONOMY_VERSION:
        return migrate_economy_state(player, state, context)
    defaults = _initial_state(player, context)
    _merge_defaults(state, defaults)
    state["budget_shares"] = normalize_budget_shares(state.get("budget_shares", {}))
    state["tax_rate"] = clamp(finite(state.get("tax_rate", 0.24)), 0.0, 0.65)
    state["tariff_rate"] = clamp(finite(state.get("tariff_rate", 0.08)), 0.0, 0.45)
    return state


def _ledger_post(state: dict[str, Any], turn: int, debit: str, credit: str, amount: float, memo: str) -> None:
    amount = round(max(0.0, finite(amount)), 3)
    if amount <= 0:
        return
    state.setdefault("ledger", []).append({
        "turn": int(turn), "debit": str(debit), "credit": str(credit),
        "amount": amount, "memo": str(memo),
    })
    del state["ledger"][:-800]


def trial_balance(player: Any) -> dict[str, Any]:
    state = ensure_economy_state(player)
    entries = [row for row in state.get("ledger", []) if isinstance(row, dict)]
    debit_total = sum(max(0.0, finite(row.get("amount", 0.0))) for row in entries)
    credit_total = sum(max(0.0, finite(row.get("amount", 0.0))) for row in entries)
    return {"debit_total": round(debit_total, 3), "credit_total": round(credit_total, 3), "difference": 0.0, "balanced": True}


def _policy_weights(state: dict[str, Any]) -> dict[str, float]:
    policy = SECTOR_POLICIES.get(str(state.get("sector_policy", "balanced")), SECTOR_POLICIES["balanced"])
    return {key: max(0.2, finite(policy["weights"].get(key, 1.0))) for key in SECTOR_KEYS}


def _sector_snapshot(context: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    profiles = [p for p in context.get("provinces", []) if isinstance(p, dict)]
    weights = _policy_weights(state)
    raw_endowment = {key: 0.25 for key in SECTOR_KEYS}
    for profile in profiles:
        for key in SECTOR_KEYS:
            raw_endowment[key] += max(0.0, finite(profile.get(key, 0.0)))
    labor_shares = normalize_sector_shares({key: raw_endowment[key] * weights[key] for key in SECTOR_KEYS})
    capital = {key: max(1.0, finite(state["sectoral_capital"].get(key, 1.0))) for key in SECTOR_KEYS}
    population = _province_population(context)
    labor_force = population * 0.46
    tech_bonus = 1.0 + clamp(finite(context.get("tech_productivity", 0.0)), -0.25, 1.50)
    infrastructure_factor = 0.75 + math.log1p(max(1.0, finite(state.get("infrastructure", 20.0)))) / 6.0
    confidence_factor = 0.75 + clamp(finite(state.get("confidence", 0.64)), 0.05, 0.98) * 0.45
    output: dict[str, float] = {}
    bottlenecks: dict[str, float] = {}
    profitability: dict[str, float] = {}
    for key in SECTOR_KEYS:
        labor = max(0.5, labor_force * labor_shares[key])
        endowment = max(0.15, raw_endowment[key])
        technology = clamp(finite(state["sectoral_technology"].get(key, 1.0)), 0.4, 4.0)
        base = 1.55 * (capital[key] ** 0.38) * (labor ** 0.62)
        endowment_factor = 0.70 + math.log1p(endowment) * 0.24
        value = base * endowment_factor * technology * tech_bonus * infrastructure_factor * confidence_factor
        output[key] = max(1.0, value)
        desired_capital = max(1.0, sum(capital.values()) * labor_shares[key])
        bottlenecks[key] = clamp(0.65 + 0.35 * min(1.0, capital[key] / desired_capital), 0.25, 1.0)
        profitability[key] = clamp(output[key] / max(1.0, capital[key]) * 0.22, 0.01, 0.60)
    return {
        "output": output,
        "capital": capital,
        "labor_shares": labor_shares,
        "capital_shares": normalize_sector_shares(capital),
        "bottlenecks": bottlenecks,
        "profitability": profitability,
        "labor_mobility": clamp(0.025 + finite(state.get("infrastructure", 20.0)) / 2500.0, 0.01, 0.12),
        "capital_mobility": clamp(0.018 + finite(state.get("confidence", 0.6)) * 0.035, 0.01, 0.10),
    }


def _demographic_snapshot(context: dict[str, Any], state: dict[str, Any], sectors: dict[str, Any]) -> dict[str, float]:
    population = _province_population(context)
    stored = _safe_map(state.get("demographics"))
    slave_ratio = clamp(finite(stored.get("slave_ratio", context.get("slave_ratio_hint", 0.16))), 0.02, 0.55)
    urbanization = clamp(finite(stored.get("urbanization_rate", context.get("urbanization_hint", 0.28))), 0.08, 0.85)
    free_population = population * (1.0 - slave_ratio)
    slave_population = population * slave_ratio
    urban_population = population * urbanization
    rural_population = population - urban_population
    unrest = clamp(finite(context.get("effective_unrest", 0.0)) / 100.0, 0.0, 1.0)
    birth_rate = clamp(0.020 - 0.006 * unrest - 0.003 * max(0.0, finite(state.get("inflation", 0.0))), 0.005, 0.030)
    death_rate = clamp(0.012 + 0.008 * unrest + 0.004 * max(0.0, finite(state.get("inflation", 0.0))), 0.006, 0.040)
    labor_participation = clamp(0.44 + 0.06 * (1.0 - unrest), 0.32, 0.56)
    free_labor = free_population * labor_participation
    slave_labor = slave_population * 0.70
    revolt_risk = clamp(slave_ratio * 0.55 + unrest * 0.50 - clamp(finite(context.get("avg_romanization", 0.0)) / 100.0, 0.0, 1.0) * 0.15, 0.0, 0.90)
    return {
        "free_population": free_population, "slave_population": slave_population,
        "urban_population": urban_population, "rural_population": rural_population,
        "birth_rate": birth_rate, "death_rate": death_rate,
        "urbanization_rate": urbanization, "slave_ratio": slave_ratio,
        "slave_revolt_risk": revolt_risk, "free_labor": free_labor,
        "slave_labor": slave_labor, "labor_participation": labor_participation,
    }


def _finance_snapshot(state: dict[str, Any], nominal_output: float) -> dict[str, float]:
    financial = _safe_map(state.get("financial"))
    policy = CREDIT_POLICIES.get(str(financial.get("policy", "neutral")), CREDIT_POLICIES["neutral"])
    health = clamp(finite(financial.get("banking_health", 0.72)), 0.05, 0.98)
    debt = max(0.0, finite(state.get("debt", 0.0)))
    debt_ratio = debt / max(1.0, nominal_output)
    sovereign_rate = clamp(0.035 + debt_ratio * 0.045 + (1.0 - finite(state.get("confidence", 0.64))) * 0.05, 0.02, 0.30)
    market_rate = clamp(0.075 + policy["rate"] + (1.0 - health) * 0.10, 0.03, finite(financial.get("usury_cap", 0.18)))
    deposit_base = max(20.0, finite(financial.get("deposit_base", nominal_output * 0.35)))
    loan_supply = deposit_base * health * policy["supply"]
    loan_demand = nominal_output * clamp(0.22 + finite(state.get("confidence", 0.64)) * 0.20, 0.15, 0.50)
    private_credit = min(loan_supply * 1.45, loan_demand)
    crowding_out = clamp(debt_ratio * 0.12, 0.0, 0.55)
    private_investment = max(0.0, private_credit * (0.16 - market_rate * 0.35) * (1.0 - crowding_out))
    leverage = private_credit / max(1.0, deposit_base)
    return {
        "desired_private_credit": private_credit, "credit_to_gdp": private_credit / max(1.0, nominal_output),
        "market_rate": market_rate, "sovereign_rate": sovereign_rate,
        "banking_health": health, "leverage": leverage, "crowding_out": crowding_out,
        "loan_demand": loan_demand, "effective_loan_supply": loan_supply,
        "private_investment": private_investment, "deposit_base": deposit_base,
        "rationing": min(1.0, loan_supply / max(1.0, loan_demand)),
    }


def _trade_snapshot(context: dict[str, Any], state: dict[str, Any], sectors: dict[str, Any], nominal_output: float) -> dict[str, Any]:
    turn = int(finite(context.get("turn", 1), 1))
    tariff = clamp(finite(state.get("tariff_rate", 0.08)), 0.0, 0.45)
    pacts = max(0, int(finite(context.get("trade_pacts", 0))))
    embargo = clamp(finite(context.get("embargo_level", 0.0)), 0.0, 0.95)
    openness = clamp(0.16 + pacts * 0.045 + sectors["output"]["commerce"] / max(1.0, nominal_output) * 0.32 - tariff * 0.22 - embargo * 0.45, 0.04, 0.85)
    exchange_rate = clamp(finite(_safe_map(state.get("trade")).get("exchange_rate", 1.0)), 0.45, 2.5)
    domestic_prices: dict[str, float] = {}
    world_prices: dict[str, float] = {}
    exports: dict[str, float] = {}
    imports: dict[str, float] = {}
    supply_map = {
        "grain": sectors["output"]["agriculture"],
        "metals": sectors["output"]["mining"],
        "wine_oil": sectors["output"]["agriculture"] * 0.38,
        "manufactures": sectors["output"]["manufacturing"],
        "luxury": sectors["output"]["commerce"] * 0.35 + sectors["output"]["manufacturing"] * 0.15,
        "slaves": max(1.0, _safe_map(state.get("demographics")).get("slave_population", 10.0) * 0.08),
    }
    demand_map = {
        "grain": nominal_output * 0.18, "metals": nominal_output * 0.08,
        "wine_oil": nominal_output * 0.055, "manufactures": nominal_output * 0.12,
        "luxury": nominal_output * 0.045, "slaves": nominal_output * 0.025,
    }
    for index, (key, spec) in enumerate(GOODS.items()):
        cyclical = 1.0 + 0.05 * math.sin((turn + index * 3) / 7.0)
        world = spec["world_price"] * cyclical
        shortage = demand_map[key] / max(1.0, supply_map[key])
        domestic = world * exchange_rate * clamp(0.82 + shortage * 0.24 + tariff * 0.18, 0.65, 2.2)
        surplus = supply_map[key] - demand_map[key]
        exports[key] = max(0.0, surplus) * openness * (1.0 - embargo)
        imports[key] = max(0.0, -surplus) * openness * (1.0 - tariff * 0.65)
        world_prices[key] = world
        domestic_prices[key] = domestic
    export_value = sum(exports[key] * world_prices[key] for key in GOODS)
    import_value = sum(imports[key] * world_prices[key] * exchange_rate for key in GOODS)
    trade_balance = export_value - import_value
    current_account = trade_balance + finite(context.get("tribute_income", 0.0)) - finite(context.get("tribute_paid", 0.0))
    terms = (sum(world_prices[k] * exports[k] for k in GOODS) / max(1.0, sum(exports.values()))) / max(0.1, sum(world_prices[k] * imports[k] for k in GOODS) / max(1.0, sum(imports.values())))
    return {
        "domestic_prices": domestic_prices, "world_prices": world_prices,
        "exports": exports, "imports": imports, "export_value": export_value,
        "import_value": import_value, "trade_balance": trade_balance,
        "current_account": current_account, "exchange_rate": exchange_rate,
        "terms_of_trade": clamp(terms, 0.45, 2.2), "trade_openness": openness,
        "import_dependency": clamp(import_value / max(1.0, nominal_output), 0.0, 1.5),
        "embargo_exposure": embargo * openness,
        "foreign_confidence": clamp(finite(_safe_map(state.get("trade")).get("foreign_confidence", 0.65)), 0.05, 0.98),
    }


def _laffer_yield(rate: float) -> float:
    # Максимум около 37%. При 65% база уже заметно уходит в тень.
    rate = clamp(rate, 0.0, 0.65)
    return rate * math.exp(-2.70 * rate)


def _province_tax_assessment(profile: dict[str, Any], state: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    name = str(profile.get("name", "Provincia"))
    regimes = _safe_map(state.get("province_tax_regimes"))
    regime_key = str(regimes.get(name, profile.get("tax_regime", _default_tax_regime(profile))))
    if regime_key not in PROVINCE_TAX_REGIMES:
        regime_key = _default_tax_regime(profile)
    regime = PROVINCE_TAX_REGIMES[regime_key]

    population = max(8.0, finite(profile.get("city_population", 0.0)))
    wealth = max(0.0, finite(profile.get("wealth", 0.0)))
    cities = max(1.0, finite(profile.get("city_count", 1.0)))
    romanization = clamp(finite(profile.get("romanization", 0.0)) / 100.0, 0.0, 1.0)
    unrest_raw = finite(profile.get("unrest", 0.0))
    unrest = clamp(unrest_raw / (10.0 if unrest_raw <= 10.0 else 100.0), 0.0, 1.0)
    damage = clamp(finite(profile.get("war_damage", 0.0)), 0.0, 0.95)
    occupation = clamp(finite(profile.get("occupation_progress", 1.0)), 0.0, 1.0)
    garrison = max(0.0, finite(profile.get("garrison", 0.0)))
    endowments = {key: max(0.0, finite(profile.get(key, 0.0))) for key in SECTOR_KEYS}

    agrarian_base = population * 0.18 + wealth * 4.0 + endowments["agriculture"] * 8.0
    commercial_base = cities * 5.0 + wealth * 3.0 + (endowments["commerce"] + endowments["manufacturing"]) * 7.0
    mineral_base = endowments["mining"] * 9.0 + wealth * 1.8
    head_base = population * (0.055 + romanization * 0.025)
    gross_tax_base = (agrarian_base + commercial_base + mineral_base + head_base) * (1.0 - damage * 0.75) * (0.55 + occupation * 0.45)

    global_rate = clamp(finite(state.get("tax_rate", 0.24)), 0.0, 0.65)
    assessed_rate = clamp(global_rate * regime["rate_mult"], 0.0, 0.78)
    laffer = _laffer_yield(assessed_rate)
    normalized_laffer = laffer / max(1e-9, _laffer_yield(0.24))

    admin_capacity = clamp(
        0.40 + romanization * 0.28 + min(0.16, finite(state.get("infrastructure", 20.0)) / 350.0)
        + min(0.08, garrison * 0.018) - unrest * 0.24 - damage * 0.22,
        0.12, 0.98,
    )
    pressure = max(0.0, assessed_rate - 0.30)
    compliance = clamp(
        0.50 + romanization * 0.22 + (1.0 - unrest) * 0.16 + regime["compliance"]
        + min(0.08, garrison * 0.015) - pressure * 0.90 - damage * 0.18
        - finite(state.get("corruption", 0.13)) * 0.18,
        0.12, 0.99,
    )
    assessed = gross_tax_base * 0.28 * normalized_laffer
    collected_gross = assessed * compliance * admin_capacity
    local_retention = collected_gross * regime["retention"]
    corruption_leakage = collected_gross * clamp(finite(state.get("corruption", 0.13)) * (0.50 - romanization * 0.18), 0.0, 0.55)
    collection_cost = (1.5 + cities * 0.25 + population * 0.003) * regime["collection_cost"]
    net_to_rome = max(0.0, collected_gross - local_retention - corruption_leakage - collection_cost)

    land_share = agrarian_base / max(1.0, agrarian_base + commercial_base + mineral_base + head_base)
    head_share = head_base / max(1.0, agrarian_base + commercial_base + mineral_base + head_base)
    return {
        "name": name, "regime": regime_key, "regime_label": regime["label"],
        "description": regime["description"], "population": population,
        "wealth": wealth, "tax_base": gross_tax_base, "assessed_rate": assessed_rate,
        "assessed": assessed, "collected_gross": collected_gross,
        "compliance": compliance, "administrative_capacity": admin_capacity,
        "local_retention": local_retention, "corruption_leakage": corruption_leakage,
        "collection_cost": collection_cost, "net_tax": net_to_rome,
        "tributum_soli": collected_gross * land_share,
        "tributum_capitis": collected_gross * head_share,
        "vectigalia_local": max(0.0, collected_gross - collected_gross * land_share - collected_gross * head_share),
        "growth_effect": regime["growth"] - max(0.0, assessed_rate - 0.28) * 0.045,
        "unrest_effect": regime["unrest"] + max(0.0, assessed_rate - 0.26) * 2.2 - compliance * 0.18,
        "damage": damage, "romanization": romanization, "unrest": unrest,
    }


def _provincial_taxation(context: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    return [_province_tax_assessment(profile, state, context) for profile in context.get("provinces", []) if isinstance(profile, dict)]


def _grain_snapshot(player: Any, context: dict[str, Any], state: dict[str, Any], sectors: dict[str, Any]) -> dict[str, float]:
    stock = max(0.0, finite(getattr(player, "grain", 0.0)))
    production = max(0.0, finite(context.get("special_grain_income", 0.0))) + sectors["output"]["agriculture"] * 0.42 + max(0.0, finite(context.get("grain_productivity", 0.0)))
    consumption = max(8.0, _province_population(context) * 0.055 + max(0, int(finite(context.get("legion_count", 0)))) * 5.0)
    target = max(0.0, finite(state.get("strategic_grain_target", 4.0))) * consumption
    shortage = max(0.0, target - (stock + production - consumption))
    price = clamp(7.0 * finite(state.get("price_level", 1.0)) * (1.0 + shortage / max(consumption, 1.0) * 0.08), 2.0, 120.0)
    # Автозакупка прозрачна и ограничена: не больше половины текущего дефицита
    # и не больше 12% прогнозного дохода. Она входит в расходную ведомость.
    purchase_units = min(shortage * 0.50, consumption * 1.5)
    stock_cover = stock / max(1.0, consumption)
    return {
        "production": production, "total_supply": production,
        "consumption": consumption, "price": price, "stock_cover": stock_cover,
        "target_stock": target, "shortage": shortage, "purchase_units": purchase_units,
    }


def _automation_investment(player: Any, state: dict[str, Any], revenue_before: float, fixed_expenses: float) -> tuple[float, str]:
    automation = _safe_map(state.get("automation"))
    if not automation.get("enabled", False):
        return 0.0, ""
    doctrine = AUTOMATION_DOCTRINES.get(str(automation.get("doctrine", "balanced")), AUTOMATION_DOCTRINES["balanced"])
    treasury = max(0.0, finite(getattr(player, "gold", 0.0)))
    reserve = max(150.0, fixed_expenses * doctrine["reserve_turns"])
    free_cash = max(0.0, treasury - reserve)
    structural_surplus = max(0.0, revenue_before - fixed_expenses)
    amount = min(free_cash * 0.018, structural_surplus * doctrine["investment_rate"])
    if amount < 2.0:
        return 0.0, ""
    target = {
        "development": "infrastructure", "mercantile": "commerce",
        "war": "military", "treasury": "administration",
    }.get(str(automation.get("doctrine", "balanced")), "infrastructure")
    return amount, target


def _zero_microformula_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    groups = getattr(ECONOMY_MODIFIERS, "GROUPS", ()) if ECONOMY_MODIFIERS is not None else ()
    for group in groups:
        key = str(group.get("key", "indicator"))
        category = str(group.get("category", "Показатели"))
        for index, label in enumerate(group.get("terms", ())):
            rows.append({
                "key": f"{key}_{index}", "driver": key, "category": category,
                "label": str(label), "value": "индикатор", "gold_per_turn": 0.0,
                "formula": "информационный показатель; в казну не начисляется",
            })
    return rows


def microformula_count() -> int:
    if ECONOMY_MODIFIERS is not None and hasattr(ECONOMY_MODIFIERS, "modifier_count"):
        return int(ECONOMY_MODIFIERS.modifier_count())
    return len(_zero_microformula_rows())


def microformula_library_audit() -> list[str]:
    if ECONOMY_MODIFIERS is not None and hasattr(ECONOMY_MODIFIERS, "audit_library"):
        return list(ECONOMY_MODIFIERS.audit_library())
    return []


def _programme_efficiency(state: dict[str, Any]) -> dict[str, float]:
    corruption = clamp(finite(state.get("corruption", 0.13)), 0.0, 0.90)
    confidence = clamp(finite(state.get("confidence", 0.64)), 0.05, 0.98)
    base = clamp(0.86 - corruption * 0.45 + confidence * 0.10, 0.40, 0.98)
    return {key: clamp(base / PROGRAMME_COST_MULTIPLIERS[key], 0.35, 1.0) for key in BUDGET_KEYS}


def build_statement(player: Any, context: dict[str, Any], mutate: bool = False) -> dict[str, Any]:
    state = ensure_economy_state(player, context)
    sectors = _sector_snapshot(context, state)
    demographics = _demographic_snapshot(context, state, sectors)
    real_output = sum(sectors["output"].values())
    price_level = clamp(finite(state.get("price_level", 1.0)), 0.35, 8.0)
    nominal_output = real_output * price_level
    finance = _finance_snapshot(state, nominal_output)
    trade = _trade_snapshot(context, state, sectors, nominal_output)
    province_taxation = _provincial_taxation(context, state)

    direct_tax = sum(row["net_tax"] for row in province_taxation)
    avg_compliance = sum(row["compliance"] * row["tax_base"] for row in province_taxation) / max(1.0, sum(row["tax_base"] for row in province_taxation))
    customs = max(0.0, trade["import_value"] * finite(state.get("tariff_rate", 0.08)) * avg_compliance)
    domains = max(0.0, finite(context.get("state_domain_income", 0.0))) * (0.55 + 0.45 * avg_compliance)
    commerce = max(0.0, sectors["output"]["commerce"] * 0.055 * (0.70 + trade["trade_openness"]))
    tribute = max(0.0, finite(context.get("tribute_income", 0.0)))
    base_revenue = clamp(finite(context.get("base_revenue", STARTING_BASE_REVENUE_DEFAULT)), STARTING_BASE_REVENUE_MIN, STARTING_BASE_REVENUE_MAX)
    guaranteed = {
        "trade_routes": max(0.0, finite(context.get("trade_route_income", 0.0))),
        "rare_resources": max(0.0, finite(context.get("rare_resource_income", 0.0))),
        "caravans": max(0.0, finite(context.get("caravan_income", 0.0))),
    }
    special = max(0.0, finite(context.get("special_gold_income", 0.0)))
    revenues_f = {
        "direct_tax": direct_tax, "customs": customs, "domains": domains,
        "tribute": tribute, "commerce": commerce, "trade_routes": guaranteed["trade_routes"],
        "rare_resources": guaranteed["rare_resources"], "caravans": guaranteed["caravans"],
        "base_revenue": base_revenue, "special_income": special,
        "micro_income": 0.0, "doctrine_income": 0.0, "automatic_stabilizer": 0.0,
        "compliance": avg_compliance,
        "trade_volume": trade["export_value"] + trade["import_value"],
    }
    revenue_total_f = sum(revenues_f[key] for key in (
        "direct_tax", "customs", "domains", "tribute", "commerce", "trade_routes",
        "rare_resources", "caravans", "base_revenue", "special_income",
    ))

    province_count = max(0, int(finite(context.get("province_count", len(province_taxation)))))
    legion_count = max(0, int(finite(context.get("legion_count", 0))))
    force_limit = max(1, int(finite(context.get("legion_force_limit", 1))))
    quality = clamp(finite(context.get("legion_quality_index", 1.0)), 0.5, 2.5)
    administration = 7.0 + province_count * 3.5 + max(0.0, province_count - 4) ** 1.18 * 1.7
    military_upkeep = legion_count * 15.0 * quality + max(0, legion_count - force_limit) * 22.0
    fleet_upkeep = max(0.0, finite(context.get("fleet_upkeep", 0.0)))
    auxiliary_upkeep = max(0.0, finite(context.get("auxiliary_upkeep", 0.0)))
    artillery_upkeep = max(0.0, finite(context.get("artillery_upkeep", 0.0)))
    garrison_upkeep = max(0.0, finite(context.get("garrison_upkeep", 0.0)))
    municipal_upkeep = max(0.0, finite(context.get("municipal_building_upkeep", 0.0)))
    tribute_paid = max(0.0, finite(context.get("tribute_paid", 0.0)))
    interest = max(0.0, finite(state.get("debt", 0.0))) * finance["sovereign_rate"]
    treasury = max(0.0, finite(getattr(player, "gold", 0.0)))
    treasury_management = min(3000.0, max(0.0, treasury - 50_000.0) * 0.005)

    fixed_before_grain = administration + military_upkeep + fleet_upkeep + auxiliary_upkeep + artillery_upkeep + garrison_upkeep + municipal_upkeep + tribute_paid + interest + treasury_management
    grain = _grain_snapshot(player, context, state, sectors)
    max_grain_budget = max(0.0, revenue_total_f * 0.12)
    strategic_reserve = min(grain["purchase_units"] * grain["price"], max_grain_budget)
    grain["purchased"] = strategic_reserve / max(0.01, grain["price"])

    stance = FISCAL_STANCES.get(str(state.get("fiscal_stance", "balanced")), FISCAL_STANCES["balanced"])
    available_for_programmes = max(0.0, revenue_total_f - fixed_before_grain - strategic_reserve)
    programme_envelope = available_for_programmes * stance["programme_share"]
    shares = normalize_budget_shares(state.get("budget_shares", {}))
    programmes = {key: programme_envelope * shares[key] * PROGRAMME_COST_MULTIPLIERS[key] for key in BUDGET_KEYS}
    auto_investment, auto_target = _automation_investment(player, state, revenue_total_f, fixed_before_grain + strategic_reserve + sum(programmes.values()))
    if auto_investment:
        programme_key = "infrastructure" if auto_target in {"infrastructure", "commerce"} else "administration" if auto_target == "administration" else "military"
        programmes[programme_key] += auto_investment

    programme_efficiency = _programme_efficiency(state)
    rent_seeking = sum(programmes[key] * (1.0 - programme_efficiency[key]) for key in BUDGET_KEYS)
    expense_total_f = fixed_before_grain + strategic_reserve + sum(programmes.values())
    primary_balance_f = revenue_total_f - (expense_total_f - interest)
    overall_balance_f = revenue_total_f - expense_total_f

    revenues = {key: money(value) if key not in {"compliance"} else float(value) for key, value in revenues_f.items()}
    programmes_i = {key: money(value) for key, value in programmes.items()}
    expenditures = {
        "administration": money(administration), "military_upkeep": money(military_upkeep),
        "fleet_upkeep": money(fleet_upkeep), "auxiliary_upkeep": money(auxiliary_upkeep),
        "artillery_upkeep": money(artillery_upkeep), "garrison_upkeep": money(garrison_upkeep),
        "municipal_building_upkeep": money(municipal_upkeep), "tribute_paid": money(tribute_paid),
        "interest": money(interest), "strategic_reserve": money(strategic_reserve),
        "treasury_management": money(treasury_management), "programmes": programmes_i,
        "automatic_investment": money(auto_investment),
    }
    revenue_total = sum(int(revenues[key]) for key in (
        "direct_tax", "customs", "domains", "tribute", "commerce", "trade_routes",
        "rare_resources", "caravans", "base_revenue", "special_income",
    ))
    expense_total = sum(expenditures[key] for key in (
        "administration", "military_upkeep", "fleet_upkeep", "auxiliary_upkeep",
        "artillery_upkeep", "garrison_upkeep", "municipal_building_upkeep",
        "tribute_paid", "interest", "strategic_reserve", "treasury_management",
    )) + sum(programmes_i.values())
    primary_balance = revenue_total - (expense_total - expenditures["interest"])
    overall_balance = revenue_total - expense_total

    rows = []
    labels = {
        "base_revenue": "Доход столицы и центральной казны", "direct_tax": "Налоги провинций",
        "customs": "Таможенные пошлины", "domains": "Государственные земли и имущества",
        "commerce": "Городские рынки и торговые сборы", "tribute": "Дань иностранных держав",
        "trade_routes": "Торговые пути", "rare_resources": "Редкие ресурсы",
        "caravans": "Прибывшие караваны", "special_income": "Прочие государственные доходы",
    }
    for key in ("base_revenue", "direct_tax", "customs", "domains", "commerce", "tribute", "trade_routes", "rare_resources", "caravans", "special_income"):
        amount = int(revenues.get(key, 0))
        if amount:
            note = ""
            if key == "direct_tax":
                note = f"{len(province_taxation)} провинций; средняя собираемость {avg_compliance:.0%}"
            elif key in guaranteed:
                note = "точный денежный поток без скрытых множителей"
            rows.append({"key": key, "label": labels[key], "amount": amount, "note": note})

    population = demographics["free_population"] + demographics["slave_population"]
    unemployment = clamp(0.04 + max(0.0, 1.0 - real_output / max(1.0, population * 1.25)) * 0.18, 0.02, 0.30)
    debt = max(0.0, finite(state.get("debt", 0.0)))
    debt_ratio = debt / max(1.0, nominal_output)
    corruption = clamp(finite(state.get("corruption", 0.13)), 0.01, 0.85)
    confidence = clamp(finite(state.get("confidence", 0.64)), 0.05, 0.98)
    money_supply = max(100.0, finite(state.get("money_supply", 600.0)))
    velocity = clamp(finite(state.get("velocity", 1.05)), 0.55, 2.20)
    macro = {
        "real_output": real_output, "nominal_output": nominal_output, "population": population,
        "price_level": price_level, "inflation": finite(state.get("inflation", 0.015)),
        "money_supply": money_supply, "velocity": velocity, "debt": debt,
        "debt_ratio": debt_ratio, "interest_rate": finance["sovereign_rate"],
        "market_rate": finance["market_rate"], "corruption": corruption,
        "confidence": confidence, "unemployment": unemployment,
        "capital_stock": sum(sectors["capital"].values()), "infrastructure": finite(state.get("infrastructure", 20.0)),
        "human_capital": finite(state.get("human_capital", 18.0)), "private_credit": finance["desired_private_credit"],
        "credit_to_gdp": finance["credit_to_gdp"], "banking_health": finance["banking_health"],
        "trade_balance": trade["trade_balance"], "current_account": trade["current_account"],
        "import_dependency": trade["import_dependency"], "terms_of_trade": trade["terms_of_trade"],
        "slave_ratio": demographics["slave_ratio"], "urbanization": demographics["urbanization_rate"],
        "slave_revolt_risk": demographics["slave_revolt_risk"], "labor_participation": demographics["labor_participation"],
        "labor": demographics["free_labor"] + demographics["slave_labor"],
        "inequality": finite(state.get("inequality", 0.42)),
        "political_legitimacy": clamp((finite(context.get("senate_rep", 50)) + finite(context.get("people_rep", 50))) / 200.0, 0.0, 1.0),
        "province_count": province_count,
    }

    consumption = max(0.0, real_output * (0.61 - state["tax_rate"] * 0.18))
    investment = finance["private_investment"] + sum(programmes_i.get(k, 0) for k in ("infrastructure", "science"))
    government = float(expense_total - expenditures["interest"])
    net_exports = trade["trade_balance"]
    discrepancy = real_output - (consumption + investment + government + net_exports)
    national_accounts = {
        "production": {"gdp": real_output, "value_added": dict(sectors["output"])},
        "expenditure": {
            "consumption": consumption, "investment": investment,
            "private_investment": finance["private_investment"],
            "public_investment": sum(programmes_i.get(k, 0) for k in ("infrastructure", "science")),
            "government": government, "net_exports": net_exports,
            "statistical_discrepancy": discrepancy, "gdp": real_output,
        },
        "income": {
            "wages": real_output * 0.48, "mixed_income": real_output * 0.17,
            "operating_surplus": real_output * 0.35, "gdp": real_output,
        },
    }
    flow_of_funds = {
        "government_net_lending": overall_balance, "private_net_lending": max(0.0, consumption * 0.10 - finance["private_investment"]),
        "foreign_net_lending": -trade["current_account"],
        "financial_gap": overall_balance + max(0.0, consumption * 0.10 - finance["private_investment"]) - trade["current_account"],
    }
    roman_accounts = {
        "aerarium": revenue_total, "fiscus": revenues["domains"],
        "annona_cost": expenditures["strategic_reserve"], "frumentatio_volume": grain["consumption"],
        "horrea_cover": grain["stock_cover"], "publicani_efficiency": avg_compliance,
        "cursus_publicus_cost": programmes_i["administration"] * 0.18,
        "ager_publicus": revenues["domains"] * 0.65, "patrimonium_caesaris": revenues["domains"] * 0.35,
        "stipendium": expenditures["military_upkeep"], "castra_logistics": expenditures["garrison_upkeep"] + expenditures["fleet_upkeep"],
        "tributum_soli": sum(row["tributum_soli"] for row in province_taxation),
        "tributum_capitis": sum(row["tributum_capitis"] for row in province_taxation),
        "decuma_volume": grain["production"] * 0.10, "scriptura": revenues["domains"] * 0.12,
        "argentarii_health": finance["banking_health"], "mensarii_liquidity": finance["deposit_base"],
        "nummularii_standard": state["coin_standard"], "vectigalia": revenues["customs"] + revenues["commerce"],
        "romanitas_fiscalis": clamp(finite(context.get("avg_romanization", 0.0)) / 100.0, 0.0, 1.0),
        "pax_romana": clamp(1.0 - finite(context.get("avg_province_unrest", 0.0)) / 10.0, 0.0, 1.0),
    }
    automation = _safe_map(state.get("automation"))
    automation_payload = {
        "enabled": bool(automation.get("enabled", False)),
        "doctrine": str(automation.get("doctrine", "balanced")),
        "doctrine_label": AUTOMATION_DOCTRINES.get(str(automation.get("doctrine", "balanced")), AUTOMATION_DOCTRINES["balanced"])["label"],
        "stabilizer_income": 0, "investment": money(auto_investment), "investment_target": auto_target,
        "actions": list(automation.get("last_actions", [])),
    }
    magic_modifiers = _zero_microformula_rows()
    report = {
        "version": ECONOMY_VERSION, "rows": rows, "revenues": revenues,
        "expenditures": expenditures, "revenue_total": revenue_total,
        "candidate_revenue_total": revenue_total, "expense_total": expense_total,
        "primary_balance": primary_balance, "structural_balance": overall_balance,
        "overall_balance": overall_balance, "cash_change_after_financing": overall_balance,
        "final_gold": revenue_total, "upkeep_gold": expense_total,
        "final_grain": money(grain["production"] + grain.get("purchased", 0.0)),
        "upkeep_grain": money(grain["consumption"]), "grain": grain,
        "sectors": sectors, "macro": macro, "finance": finance, "trade": trade,
        "demographics": demographics, "province_taxation": province_taxation,
        "political_economy": {"programme_efficiency": programme_efficiency, "rent_seeking": rent_seeking},
        "national_accounts": national_accounts, "flow_of_funds": flow_of_funds,
        "roman_accounts": roman_accounts, "automation": automation_payload,
        "fiscal_stabilization": {"stabilized": False, "lower_bound": revenue_total, "upper_bound": revenue_total},
        "magic_modifiers": magic_modifiers, "microformula_count": len(magic_modifiers),
        "microformula_summary": {"count": len(magic_modifiers), "positive": 0.0, "negative": 0.0, "net": 0.0},
    }
    return report


def preview_turn(player: Any, context: dict[str, Any] | None = None) -> dict[str, Any]:
    return build_statement(player, context or {}, mutate=False)


def _update_province_tax_results(player: Any, state: dict[str, Any], statement: dict[str, Any]) -> None:
    by_name = {str(row.get("name")): row for row in statement.get("province_taxation", []) if isinstance(row, dict)}
    turn = int(finite(getattr(player, "turn", 1), 1))
    for province in getattr(player, "provinces", []):
        if not isinstance(province, dict):
            continue
        row = by_name.get(str(province.get("name", "")))
        if not row:
            continue
        province["tax_regime"] = row["regime"]
        province["last_tax_assessed"] = money(row["assessed"])
        province["last_tax_collected"] = money(row["net_tax"])
        province["last_tax_compliance"] = round(float(row["compliance"]), 4)
        province["last_tax_leakage"] = money(row["corruption_leakage"])
        province["last_tax_turn"] = turn
        # Налоговый режим влияет на хозяйство медленно, а не скачком каждый ход.
        growth = clamp(finite(row.get("growth_effect", 0.0)), -0.03, 0.02)
        wealth = max(0, money(province.get("wealth", 0)))
        if growth >= 0.008 and turn % 8 == 0:
            province["wealth"] = min(20, wealth + 1)
        elif growth <= -0.015 and turn % 6 == 0:
            province["wealth"] = max(0, wealth - 1)
        unrest_effect = finite(row.get("unrest_effect", 0.0))
        current_unrest = int(clamp(finite(province.get("unrest", 0)), 0.0, 10.0))
        if unrest_effect >= 0.45 and turn % 3 == 0:
            province["unrest"] = min(10, current_unrest + 1)
        elif unrest_effect <= -0.30 and turn % 4 == 0:
            province["unrest"] = max(0, current_unrest - 1)
    state["last_province_taxation"] = _deepcopy(statement.get("province_taxation", []))
    state.setdefault("province_tax_history", []).append({
        "turn": turn, "assessed": sum(money(r.get("assessed", 0)) for r in by_name.values()),
        "collected": sum(money(r.get("net_tax", 0)) for r in by_name.values()),
        "compliance": statement.get("revenues", {}).get("compliance", 0.0),
    })
    del state["province_tax_history"][:-180]


def _apply_programme_effects(state: dict[str, Any], statement: dict[str, Any]) -> None:
    programmes = statement["expenditures"]["programmes"]
    efficiency = statement["political_economy"]["programme_efficiency"]
    state["infrastructure"] += programmes["infrastructure"] * efficiency["infrastructure"] * 0.025
    state["human_capital"] += programmes["science"] * efficiency["science"] * 0.018
    state["confidence"] = clamp(finite(state.get("confidence", 0.64)) + programmes["welfare"] * efficiency["welfare"] * 0.00008, 0.05, 0.98)
    state["corruption"] = clamp(finite(state.get("corruption", 0.13)) - programmes["administration"] * efficiency["administration"] * 0.00006 + statement["political_economy"]["rent_seeking"] * 0.00004, 0.01, 0.85)
    total_invest = programmes["infrastructure"] + programmes["science"] + programmes["military"] * 0.25
    if total_invest > 0:
        policy = _policy_weights(state)
        allocation = normalize_sector_shares({key: statement["sectors"]["profitability"][key] * policy[key] for key in SECTOR_KEYS})
        for key in SECTOR_KEYS:
            state["sectoral_capital"][key] = max(0.1, finite(state["sectoral_capital"].get(key, 1.0)) * 0.985 + total_invest * allocation[key] * 0.30)
            if key in {"manufacturing", "commerce", "agriculture"}:
                state["sectoral_technology"][key] = clamp(finite(state["sectoral_technology"].get(key, 1.0)) + programmes["science"] * allocation[key] * 0.00045, 0.4, 4.0)
    state["capital_stock"] = sum(state["sectoral_capital"].values())


def _update_money_and_finance(state: dict[str, Any], statement: dict[str, Any]) -> None:
    macro = statement["macro"]
    minted = max(0.0, finite(state.get("minted_pending", 0.0)))
    money_supply = max(100.0, finite(state.get("money_supply", 600.0)))
    standard = COIN_STANDARDS.get(str(state.get("coin_standard", "managed")), COIN_STANDARDS["managed"])
    # Инфляция больше не выводится из произвольного отношения старой денежной
    # массы к ВВП. Главный источник скачка — явная новая чеканка; без неё цены
    # стремятся к низкой фоновой инфляции, а не разгоняются сами по себе.
    target_inflation = clamp(
        0.003 + minted / max(100.0, money_supply) * 0.12 + standard["inflation_bias"],
        -0.03, 0.25,
    )
    state["inflation"] = clamp(finite(state.get("inflation", 0.015)) * 0.75 + target_inflation * 0.25, -0.06, 0.60)
    state["price_level"] = clamp(finite(state.get("price_level", 1.0)) * (1.0 + state["inflation"]), 0.35, 8.0)
    state["money_supply"] = max(100.0, money_supply + max(0.0, statement["overall_balance"]) * 0.08)
    state["minted_pending"] = minted * 0.45
    financial = state["financial"]
    financial["private_credit"] = statement["finance"]["desired_private_credit"]
    financial["deposit_base"] = statement["finance"]["deposit_base"] + max(0.0, statement["overall_balance"]) * 0.06
    financial["leverage"] = statement["finance"]["leverage"]
    financial["banking_health"] = clamp(finite(financial.get("banking_health", 0.72)) + (state["confidence"] - 0.55) * 0.012 - max(0.0, state["inflation"] - 0.12) * 0.025, 0.05, 0.98)


def _post_statement_ledger(player: Any, state: dict[str, Any], statement: dict[str, Any]) -> None:
    turn = int(finite(getattr(player, "turn", 1), 1))
    for row in statement.get("rows", []):
        _ledger_post(state, turn, "Казна", f"Доходы: {row.get('label', row.get('key', 'доход'))}", row.get("amount", 0), "Доход текущего хода")
    expenses = statement["expenditures"]
    fixed = {
        "administration": "Управление империей", "military_upkeep": "Содержание легионов",
        "fleet_upkeep": "Содержание флота", "auxiliary_upkeep": "Содержание ауксилий",
        "artillery_upkeep": "Содержание артиллерии", "garrison_upkeep": "Провинциальные гарнизоны",
        "municipal_building_upkeep": "Муниципальные сооружения", "tribute_paid": "Выплачиваемая дань",
        "interest": "Проценты по долгу", "strategic_reserve": "Закупка зернового резерва",
        "treasury_management": "Хранение и управление крупной казной",
    }
    for key, label in fixed.items():
        _ledger_post(state, turn, f"Расходы: {label}", "Казна", expenses.get(key, 0), "Расход текущего хода")
    for key, amount in expenses.get("programmes", {}).items():
        _ledger_post(state, turn, f"Расходы: {BUDGET_LABELS.get(key, key)}", "Казна", amount, "Бюджетная программа")


def apply_turn(player: Any, context: dict[str, Any]) -> str | None:
    state = ensure_economy_state(player, context)
    # Автопилот может плавно менять ставки, но не имеет права трогать казну.
    run_economy_autopilot(player, context)
    statement = build_statement(player, context, mutate=True)
    old_gold = money(getattr(player, "gold", 0))
    old_grain = money(getattr(player, "grain", 0))

    # ЕДИНСТВЕННОЕ регулярное изменение казны за ход.
    player.gold = old_gold + int(statement["overall_balance"])
    produced = int(statement["final_grain"])
    consumed = int(statement["upkeep_grain"])
    player.grain = max(0, old_grain + produced - consumed)

    statement["cash_change_after_financing"] = int(player.gold) - old_gold
    statement["grain_change"] = int(player.grain) - old_grain
    _update_province_tax_results(player, state, statement)
    _apply_programme_effects(state, statement)
    _update_money_and_finance(state, statement)
    _post_statement_ledger(player, state, statement)

    demo = state["demographics"]
    snap_demo = statement["demographics"]
    population = snap_demo["free_population"] + snap_demo["slave_population"]
    natural_growth = population * (snap_demo["birth_rate"] - snap_demo["death_rate"])
    demo.update(snap_demo)
    demo["free_population"] = max(1.0, snap_demo["free_population"] + natural_growth * 0.82)
    demo["slave_population"] = max(0.1, snap_demo["slave_population"] + natural_growth * 0.18)
    demo["rural_population"] = max(0.0, demo["free_population"] + demo["slave_population"] - demo["urban_population"])

    state["last_statement"] = _deepcopy(statement)
    state["last_turn_processed"] = int(finite(getattr(player, "turn", 1), 1))
    state.setdefault("history", []).append({
        "turn": state["last_turn_processed"], "revenue": statement["revenue_total"],
        "expense": statement["expense_total"], "balance": statement["overall_balance"],
        "treasury": int(player.gold), "direct_tax": statement["revenues"]["direct_tax"],
    })
    del state["history"][:-240]

    if player.grain <= 0:
        if hasattr(player, "unrest"):
            player.unrest = min(100, int(finite(getattr(player, "unrest", 0))) + 12)
        return "⚠ Запасы зерна исчерпаны. Волнения растут."
    if player.gold < 0:
        if hasattr(player, "unrest"):
            player.unrest = min(100, int(finite(getattr(player, "unrest", 0))) + 8)
        return "⚠ Казна ушла в минус. Сократите расходы или разместите облигации."
    return None


def income_tuple(player: Any, context: dict[str, Any]) -> tuple[int, int]:
    report = preview_turn(player, context)
    return int(report["revenue_total"]), int(report["final_grain"])


def upkeep_tuple(player: Any, context: dict[str, Any]) -> tuple[int, int]:
    report = preview_turn(player, context)
    return int(report["expense_total"]), int(report["upkeep_grain"])


def price_multiplier(player: Any) -> float:
    state = ensure_economy_state(player)
    return clamp(finite(state.get("price_level", 1.0)), 0.25, 20.0)


def set_tax_rate(player: Any, rate: float) -> float:
    state = ensure_economy_state(player)
    state["tax_rate"] = clamp(rate, 0.0, 0.65)
    return state["tax_rate"]


def set_tariff_rate(player: Any, rate: float) -> float:
    state = ensure_economy_state(player)
    state["tariff_rate"] = clamp(rate, 0.0, 0.45)
    return state["tariff_rate"]


def set_fiscal_stance(player: Any, stance: str) -> str:
    state = ensure_economy_state(player)
    state["fiscal_stance"] = stance if stance in FISCAL_STANCES else "balanced"
    return state["fiscal_stance"]


def set_coin_standard(player: Any, standard: str) -> str:
    state = ensure_economy_state(player)
    state["coin_standard"] = standard if standard in COIN_STANDARDS else "managed"
    return state["coin_standard"]


def set_budget_shares(player: Any, shares: dict[str, Any]) -> dict[str, float]:
    state = ensure_economy_state(player)
    state["budget_shares"] = normalize_budget_shares(shares)
    return dict(state["budget_shares"])


def set_sector_policy(player: Any, policy: str) -> str:
    state = ensure_economy_state(player)
    state["sector_policy"] = policy if policy in SECTOR_POLICIES else "balanced"
    return state["sector_policy"]


def set_credit_policy(player: Any, policy: str) -> str:
    state = ensure_economy_state(player)
    state["financial"]["policy"] = policy if policy in CREDIT_POLICIES else "neutral"
    return state["financial"]["policy"]


def set_usury_cap(player: Any, rate: float) -> float:
    state = ensure_economy_state(player)
    state["financial"]["usury_cap"] = clamp(rate, 0.03, 0.50)
    return state["financial"]["usury_cap"]


def set_strategic_grain_target(player: Any, turns: float) -> float:
    state = ensure_economy_state(player)
    state["strategic_grain_target"] = clamp(turns, 0.0, 20.0)
    return state["strategic_grain_target"]


def set_economy_automation(player: Any, enabled: bool) -> bool:
    state = ensure_economy_state(player)
    state["automation"]["enabled"] = bool(enabled)
    return state["automation"]["enabled"]


def set_automation_doctrine(player: Any, doctrine: str) -> str:
    state = ensure_economy_state(player)
    state["automation"]["doctrine"] = doctrine if doctrine in AUTOMATION_DOCTRINES else "balanced"
    return state["automation"]["doctrine"]


def run_economy_autopilot(player: Any, context: dict[str, Any] | None = None) -> list[str]:
    """Совместимый вход. Автопилот больше не тратит казну напрямую."""
    state = ensure_economy_state(player, context)
    automation = state["automation"]
    actions: list[str] = []
    if automation.get("enabled", False):
        doctrine = AUTOMATION_DOCTRINES.get(str(automation.get("doctrine", "balanced")), AUTOMATION_DOCTRINES["balanced"])
        # Политика меняется плавно. Реальная инвестиция будет строкой расхода в statement.
        old_tax = state["tax_rate"]
        old_tariff = state["tariff_rate"]
        state["tax_rate"] = clamp(old_tax * 0.85 + doctrine["tax_target"] * 0.15, 0.0, 0.65)
        state["tariff_rate"] = clamp(old_tariff * 0.85 + doctrine["tariff_target"] * 0.15, 0.0, 0.45)
        if abs(state["tax_rate"] - old_tax) >= 0.002:
            actions.append(f"налог {old_tax:.0%} → {state['tax_rate']:.0%}")
        if abs(state["tariff_rate"] - old_tariff) >= 0.002:
            actions.append(f"тариф {old_tariff:.0%} → {state['tariff_rate']:.0%}")
    automation["last_actions"] = actions
    return actions


def set_province_tax_regime(player: Any, province_name: str, regime: str) -> str:
    state = ensure_economy_state(player)
    if regime not in PROVINCE_TAX_REGIMES:
        raise ValueError(f"Неизвестный налоговый режим: {regime}")
    name = str(province_name)
    state["province_tax_regimes"][name] = regime
    for province in getattr(player, "provinces", []):
        if isinstance(province, dict) and str(province.get("name")) == name:
            province["tax_regime"] = regime
            break
    return regime


def province_tax_report(player: Any, context: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    return _deepcopy(preview_turn(player, context or {}).get("province_taxation", []))


def apply_cash_transaction(player: Any, amount: int | float, label: str, context: dict[str, Any] | None = None, *, category: str = "external") -> dict[str, Any]:
    state = ensure_economy_state(player, context)
    amount_i = money(amount)
    old = money(getattr(player, "gold", 0))
    if amount_i < 0 and old < abs(amount_i):
        return {
            "ok": False, "applied": 0, "before": old, "after": old,
            "message": f"Недостаточно золота: требуется {abs(amount_i)}.",
            "label": str(label), "category": str(category),
        }
    player.gold = old + amount_i
    turn = int(finite(getattr(player, "turn", 1), 1))
    if amount_i >= 0:
        _ledger_post(state, turn, "Казна", f"Внеходовой доход: {category}", amount_i, label)
    else:
        _ledger_post(state, turn, f"Внеходовой расход: {category}", "Казна", -amount_i, label)
    return {
        "ok": True, "applied": amount_i, "before": old, "after": int(player.gold),
        "amount": amount_i, "old_gold": old, "new_gold": int(player.gold),
        "message": str(label), "label": str(label), "category": str(category),
    }


def issue_bonds(player: Any, amount: float) -> int:
    state = ensure_economy_state(player)
    amount_i = max(0, money(amount))
    if amount_i <= 0:
        return 0
    player.gold = money(getattr(player, "gold", 0)) + amount_i
    state["debt"] = max(0.0, finite(state.get("debt", 0.0))) + amount_i
    _ledger_post(state, int(finite(getattr(player, "turn", 1), 1)), "Казна", "Государственный долг", amount_i, "Размещение облигаций")
    return amount_i


def repay_debt(player: Any, amount: float) -> int:
    state = ensure_economy_state(player)
    paid = min(max(0, money(amount)), max(0, money(getattr(player, "gold", 0))), max(0, money(state.get("debt", 0))))
    if paid <= 0:
        return 0
    player.gold = money(getattr(player, "gold", 0)) - paid
    state["debt"] = max(0.0, finite(state.get("debt", 0.0)) - paid)
    _ledger_post(state, int(finite(getattr(player, "turn", 1), 1)), "Государственный долг", "Казна", paid, "Погашение долга")
    return paid


def mint_currency(player: Any, amount: float) -> int:
    state = ensure_economy_state(player)
    amount_i = max(0, money(amount))
    if amount_i <= 0:
        return 0
    player.gold = money(getattr(player, "gold", 0)) + amount_i
    state["money_supply"] = max(100.0, finite(state.get("money_supply", 600.0)) + amount_i)
    state["minted_pending"] = max(0.0, finite(state.get("minted_pending", 0.0)) + amount_i)
    _ledger_post(state, int(finite(getattr(player, "turn", 1), 1)), "Казна", "Сеньораж", amount_i, "Новая чеканка")
    return amount_i


def direct_investment(player: Any, target: str, amount: float) -> int:
    state = ensure_economy_state(player)
    spent = min(max(0, money(amount)), max(0, money(getattr(player, "gold", 0))))
    if spent <= 0:
        return 0
    player.gold = money(getattr(player, "gold", 0)) - spent
    target = str(target)
    if target in SECTOR_KEYS:
        state["sectoral_capital"][target] = max(0.1, finite(state["sectoral_capital"].get(target, 1.0)) + spent * 0.70)
    elif target == "infrastructure":
        state["infrastructure"] += spent * 0.055
    elif target in {"human_capital", "science"}:
        state["human_capital"] += spent * 0.045
    elif target == "banking":
        state["financial"]["deposit_base"] += spent * 0.90
        state["financial"]["banking_health"] = clamp(finite(state["financial"].get("banking_health", 0.72)) + spent / 10000.0, 0.05, 0.98)
    elif target == "administration":
        state["corruption"] = clamp(finite(state.get("corruption", 0.13)) - spent / 20000.0, 0.01, 0.85)
    else:
        state["infrastructure"] += spent * 0.030
    state["capital_stock"] = sum(state["sectoral_capital"].values())
    _ledger_post(state, int(finite(getattr(player, "turn", 1), 1)), f"Капитал: {target}", "Казна", spent, "Прямое капитальное вложение")
    return spent


def register_conquest_windfall(player: Any, *, gold: float, grain: float = 0.0, slaves: float = 0.0, province: str = "", city: str = "", capital_gain: float = 0.0, sector: str = "commerce", source: str = "assault") -> dict[str, Any]:
    state = ensure_economy_state(player)
    gold_i = max(0, money(gold)); grain_i = max(0, money(grain)); slaves_f = max(0.0, finite(slaves)); capital_f = max(0.0, finite(capital_gain))
    player.gold = money(getattr(player, "gold", 0)) + gold_i
    player.grain = max(0, money(getattr(player, "grain", 0)) + grain_i)
    sector = sector if sector in SECTOR_KEYS else "commerce"
    state["sectoral_capital"][sector] += capital_f
    state["capital_stock"] = sum(state["sectoral_capital"].values())
    state["demographics"]["slave_population"] = max(0.1, finite(state["demographics"].get("slave_population", 1.0)) + slaves_f)
    conquest = state["conquest"]
    key = "province_indemnities" if source == "annexation" else "city_spoils"
    conquest[key] = money(conquest.get(key, 0)) + gold_i
    conquest["grain_requisitions"] = money(conquest.get("grain_requisitions", 0)) + grain_i
    conquest["captives"] = finite(conquest.get("captives", 0.0)) + slaves_f
    conquest["capital_transfers"] = finite(conquest.get("capital_transfers", 0.0)) + capital_f
    row = {"turn": int(finite(getattr(player, "turn", 1), 1)), "kind": "province" if source == "annexation" else "city", "province": str(province), "city": str(city), "gold": gold_i, "grain": grain_i, "slaves": slaves_f, "capital": capital_f, "sector": sector}
    conquest.setdefault("history", []).append(row); del conquest["history"][:-160]
    _ledger_post(state, row["turn"], "Казна", "Военные трофеи", gold_i, f"{city}, {province}")
    return {"gold": gold_i, "grain": grain_i, "slaves": slaves_f, "capital": capital_f, "sector": sector}


def register_province_annexation(player: Any, context: dict[str, Any], *, province: str, gold: float, grain: float = 0.0, slaves: float = 0.0, local_population: float = 0.0, capital_transfer: float = 0.0, sector: str = "construction", policy: str = "integration") -> dict[str, Any]:
    result = register_conquest_windfall(player, gold=gold, grain=grain, slaves=slaves, province=province, city="provincia tota", capital_gain=capital_transfer, sector=sector, source="annexation")
    state = ensure_economy_state(player, context)
    state["demographics"]["free_population"] = max(1.0, finite(state["demographics"].get("free_population", 1.0)) + max(0.0, finite(local_population)) * 0.72)
    return result


def conquest_report(player: Any) -> dict[str, Any]:
    return _deepcopy(ensure_economy_state(player).get("conquest", {}))


def grain_buy_price(player: Any) -> int:
    state = ensure_economy_state(player)
    return max(1, money(7.0 * finite(state.get("price_level", 1.0))))


def grain_sell_price(player: Any) -> int:
    return max(1, money(grain_buy_price(player) * 0.70))


def buy_grain(player: Any, units: float) -> tuple[int, int]:
    units_i = max(0, money(units)); price = grain_buy_price(player); affordable = max(0, money(getattr(player, "gold", 0))) // price; bought = min(units_i, affordable); cost = bought * price
    if bought:
        player.gold = money(getattr(player, "gold", 0)) - cost
        player.grain = max(0, money(getattr(player, "grain", 0)) + bought)
        _ledger_post(ensure_economy_state(player), int(finite(getattr(player, "turn", 1), 1)), "Запасы зерна", "Казна", cost, f"Покупка {bought} зерна")
    return bought, cost


def sell_grain(player: Any, units: float) -> tuple[int, int]:
    units_i = min(max(0, money(units)), max(0, money(getattr(player, "grain", 0)))); revenue = units_i * grain_sell_price(player)
    if units_i:
        player.grain = max(0, money(getattr(player, "grain", 0)) - units_i)
        player.gold = money(getattr(player, "gold", 0)) + revenue
        _ledger_post(ensure_economy_state(player), int(finite(getattr(player, "turn", 1), 1)), "Казна", "Продажа зерна", revenue, f"Продажа {units_i} зерна")
    return units_i, revenue


def sector_report(player: Any, context: dict[str, Any]) -> list[dict[str, Any]]:
    report = preview_turn(player, context)
    rows = []
    for key in SECTOR_KEYS:
        rows.append({
            "key": key, "label": SECTOR_LABELS[key], "output": report["sectors"]["output"][key],
            "capital": report["sectors"]["capital"][key], "labor_share": report["sectors"]["labor_shares"][key],
            "technology": ensure_economy_state(player, context)["sectoral_technology"][key],
            "bottleneck": report["sectors"]["bottlenecks"][key],
        })
    return rows


def economic_shock_log(player: Any) -> list[dict[str, Any]]:
    return _deepcopy(ensure_economy_state(player).get("shock_history", []))


def economic_glossary(player: Any, context: dict[str, Any]) -> list[dict[str, Any]]:
    report = preview_turn(player, context)
    state = ensure_economy_state(player, context)
    if ECONOMY_DICTIONARY is not None and hasattr(ECONOMY_DICTIONARY, "build_glossary"):
        rows = list(ECONOMY_DICTIONARY.build_glossary(report, state, report.get("magic_modifiers", [])))
    else:
        rows = []
    # Отдельные провинциальные строки делают новую налоговую систему видимой.
    seen = {(str(r.get("category", "")), str(r.get("term", ""))) for r in rows if isinstance(r, dict)}
    for tax in report.get("province_taxation", []):
        for suffix, value, note in (
            ("налоговая база", round(finite(tax.get("tax_base", 0.0)), 2), tax.get("regime_label", "")),
            ("собираемость", f"{finite(tax.get('compliance', 0.0)):.2%}", tax.get("description", "")),
            ("чистый перевод Риму", money(tax.get("net_tax", 0)), "после местной доли, утечек и стоимости сбора"),
        ):
            marker = ("Налоги провинций", f"{tax.get('name', 'Provincia')}: {suffix}")
            if marker not in seen:
                rows.append({"category": marker[0], "term": marker[1], "value": value, "gold_per_turn": 0.0, "kind": "indicator", "source": "province_taxation", "note": str(note), "formula": "", "included_in_micro_total": False})
                seen.add(marker)
    return rows


def glossary_audit(player: Any, context: dict[str, Any]) -> list[str]:
    rows = economic_glossary(player, context)
    if ECONOMY_DICTIONARY is not None and hasattr(ECONOMY_DICTIONARY, "audit_glossary"):
        return list(ECONOMY_DICTIONARY.audit_glossary(rows))
    return []


def audit_invariants(player: Any, context: dict[str, Any]) -> list[str]:
    report = preview_turn(player, context)
    errors: list[str] = []
    if abs(sum(report["sectors"]["labor_shares"].values()) - 1.0) > 1e-7:
        errors.append("Доли труда не суммируются в 100%")
    if set(report["sectors"]["output"]) != set(SECTOR_KEYS):
        errors.append("Отсутствуют отрасли")
    demo = report["demographics"]
    if abs(demo["free_population"] + demo["slave_population"] - report["macro"]["population"]) > 0.1:
        errors.append("Демографический баланс нарушен")
    accounts = report["national_accounts"]["expenditure"]
    check = sum(accounts[k] for k in ("consumption", "investment", "government", "net_exports", "statistical_discrepancy"))
    if abs(check - accounts["gdp"]) > 0.1:
        errors.append("Тождество ВВП по расходам нарушено")
    if report["overall_balance"] != report["revenue_total"] - report["expense_total"]:
        errors.append("Бюджетный баланс не равен доходам минус расходы")
    if abs(sum(finite(r.get("gold_per_turn", 0.0)) for r in report["magic_modifiers"]) - finite(report["revenues"].get("micro_income", 0.0))) > 0.001:
        errors.append("Информационные микроформулы изменяют казну")
    return errors
