#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lexicon Oeconomicum for the transparent economy.

The glossary is intentionally descriptive.  It exposes values and formulas used
by the engine but never adds income on its own.
"""
from __future__ import annotations
from typing import Any

try:
    import economy_modifiers
except Exception:
    economy_modifiers = None

DICTIONARY_VERSION = "2.0.0-lexicon-360"

CORE_TERMS = (
    ("Макроэкономика", "Реальный выпуск", "macro.real_output", "объём производства в постоянных ценах"),
    ("Макроэкономика", "Номинальный выпуск", "macro.nominal_output", "реальный выпуск, умноженный на уровень цен"),
    ("Макроэкономика", "Уровень цен", "macro.price_level", "индекс общего уровня цен"),
    ("Макроэкономика", "Инфляция", "macro.inflation", "темп изменения уровня цен"),
    ("Макроэкономика", "Безработица", "macro.unemployment", "доля доступного труда без применения"),
    ("Макроэкономика", "Население", "macro.population", "свободные и рабы вместе"),
    ("Финансы", "Государственный долг", "macro.debt", "накопленные обязательства казны"),
    ("Финансы", "Долг к ВВП", "macro.debt_ratio", "долг относительно номинального выпуска"),
    ("Финансы", "Суверенная ставка", "macro.interest_rate", "цена заимствования государства"),
    ("Финансы", "Рыночная ставка", "macro.market_rate", "ориентир стоимости частного кредита"),
    ("Финансы", "Здоровье банков", "macro.banking_health", "устойчивость банковской системы от 0 до 1"),
    ("Финансы", "Кредит к ВВП", "macro.credit_to_gdp", "объём кредита относительно выпуска"),
    ("Торговля", "Торговый баланс", "macro.trade_balance", "экспорт минус импорт"),
    ("Торговля", "Текущий счёт", "macro.current_account", "внешний баланс с учётом текущих потоков"),
    ("Торговля", "Импортозависимость", "macro.import_dependency", "доля внутреннего спроса, покрываемая импортом"),
    ("Торговля", "Условия торговли", "macro.terms_of_trade", "соотношение экспортных и импортных цен"),
    ("Общество", "Доля рабов", "macro.slave_ratio", "доля рабского населения"),
    ("Общество", "Урбанизация", "macro.urbanization", "доля населения городов"),
    ("Общество", "Неравенство", "macro.inequality", "концентрация доходов и собственности"),
    ("Общество", "Политическая легитимность", "macro.political_legitimacy", "сводная опора власти"),
    ("Капитал", "Совокупный капитал", "macro.capital_stock", "запас производственного капитала"),
    ("Капитал", "Инфраструктура", "macro.infrastructure", "дороги, вода, порты и иные публичные фонды"),
    ("Капитал", "Человеческий капитал", "macro.human_capital", "образование и квалификация населения"),
    ("Бюджет", "Доходы", "revenue_total", "все денежные доходы государства за ход"),
    ("Бюджет", "Расходы", "expense_total", "все денежные расходы государства за ход"),
    ("Бюджет", "Общий баланс", "overall_balance", "доходы минус расходы"),
    ("Бюджет", "Первичный баланс", "primary_balance", "баланс до процентных расходов"),
    ("Зерно", "Производство зерна", "grain.production", "выпуск продовольствия за ход"),
    ("Зерно", "Потребление зерна", "grain.consumption", "потребность населения и армии"),
    ("Зерно", "Покрытие запасом", "grain.stock_cover", "сколько ходов потребления покрывает резерв"),
    ("Национальные счета", "Потребление", "national_accounts.expenditure.consumption", "частное конечное потребление"),
    ("Национальные счета", "Инвестиции", "national_accounts.expenditure.investment", "частное и государственное накопление"),
    ("Национальные счета", "Государственные расходы", "national_accounts.expenditure.government", "покупки и программы государства"),
    ("Национальные счета", "Чистый экспорт", "national_accounts.expenditure.net_exports", "экспорт минус импорт"),
    ("Римские счета", "Aerarium", "roman_accounts.aerarium", "совокупные государственные доходы"),
    ("Римские счета", "Fiscus", "roman_accounts.fiscus", "доход государственных земель и имущества"),
    ("Римские счета", "Annona", "roman_accounts.annona_cost", "стоимость стратегического продовольственного обеспечения"),
    ("Римские счета", "Publicani", "roman_accounts.publicani_efficiency", "средняя эффективность налогового сбора"),
    ("Римские счета", "Stipendium", "roman_accounts.stipendium", "расходы на военное содержание"),
    ("Римские счета", "Pax Romana", "roman_accounts.pax_romana", "обратный индикатор провинциальных волнений"),
)


def _path(data: Any, path: str, default: Any = "—") -> Any:
    cur = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def build_glossary(report: dict[str, Any], state: dict[str, Any], magic_modifiers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for category, term, path, note in CORE_TERMS:
        rows.append({
            "category": category, "term": term, "value": _path(report, path),
            "gold_per_turn": 0.0, "kind": "indicator", "source": path,
            "note": note, "formula": path, "included_in_micro_total": False,
        })
    # 320 informational Microformulae from the engine's catalogue.
    for item in magic_modifiers:
        if not isinstance(item, dict):
            continue
        rows.append({
            "category": str(item.get("category", "Microformulae")),
            "term": str(item.get("label", item.get("key", "Индикатор"))),
            "value": item.get("value", "индикатор"),
            "gold_per_turn": 0.0,
            "kind": "microformula",
            "source": str(item.get("driver", item.get("key", ""))),
            "note": "Информационная микроформула; не создаёт скрытого дохода.",
            "formula": str(item.get("formula", "информационный показатель")),
            "included_in_micro_total": False,
        })
    return rows


def audit_glossary(rows: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    if len(rows) < 350:
        errors.append(f"справочник содержит только {len(rows)} строк")
    seen: set[tuple[str, str]] = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append(f"строка {index} не является словарём")
            continue
        key = (str(row.get("category", "")), str(row.get("term", "")))
        if not key[1]:
            errors.append(f"строка {index} не имеет термина")
        if key in seen:
            errors.append(f"повтор термина: {key[0]} / {key[1]}")
        seen.add(key)
        if abs(float(row.get("gold_per_turn", 0.0) or 0.0)) > 1e-9:
            errors.append(f"словарная строка {key[1]} меняет казну")
    return errors
