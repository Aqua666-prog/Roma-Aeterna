#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Opera Publica — deterministic 200-building catalogue.

The catalogue is data-driven: twenty civic families, ten development grades each.
It is intentionally compact in source while materialising exactly 200 stable
building records for saves, menus and audits.
"""
from __future__ import annotations
from typing import Any

MODULE_VERSION = "1.0.0-opera-publica-200"
SECTORS = ("agriculture", "mining", "manufacturing", "construction", "commerce")

_FAMILIES = (
    ("forum", "Форум", "commerce", 90, 1, 0),
    ("basilica", "Базилика", "commerce", 100, 1, 0),
    ("horreum", "Зернохранилище", "agriculture", 80, 0, 2),
    ("aqueduct", "Акведук", "construction", 120, 0, 1),
    ("thermae", "Термы", "commerce", 110, 1, 0),
    ("road", "Дорожная станция", "construction", 75, 1, 0),
    ("harbor", "Гавань", "commerce", 135, 2, 0),
    ("shipyard", "Верфь", "manufacturing", 145, 1, 0),
    ("mine", "Рудник", "mining", 115, 1, 0),
    ("quarry", "Каменоломня", "mining", 105, 1, 0),
    ("workshop", "Мастерская", "manufacturing", 95, 1, 0),
    ("armory", "Арсенал", "manufacturing", 125, 0, 0),
    ("market", "Рынок", "commerce", 85, 2, 0),
    ("villa", "Villa rustica", "agriculture", 100, 0, 2),
    ("mill", "Водяная мельница", "agriculture", 105, 0, 3),
    ("temple", "Храмовый комплекс", "construction", 115, 0, 0),
    ("school", "Школа", "commerce", 100, 0, 0),
    ("hospital", "Valetudinarium", "commerce", 115, 0, 0),
    ("fort", "Крепость", "construction", 140, 0, 0),
    ("customs", "Таможня", "commerce", 90, 2, 0),
)


def _catalogue() -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    for family_index, (key, name, sector, base_cost, base_gold, base_grain) in enumerate(_FAMILIES):
        for grade in range(1, 11):
            building_id = f"{key}_{grade:02d}"
            cost = base_cost + grade * 18 + family_index * 3
            rows.append({
                "id": building_id,
                "name": f"{name} — ступень {grade}",
                "family": key,
                "grade": grade,
                "sector": sector,
                "cost": cost,
                "upkeep": max(1, cost // 60),
                "gold_per_turn": base_gold + (grade // 4 if base_gold else 0),
                "grain_per_turn": base_grain + (grade // 4 if base_grain else 0),
                "sector_bonus": round(0.01 + grade * 0.003, 3),
                "resource_input": {},
                "resource_output": {},
            })
    return tuple(rows)


BUILDING_CATALOG = _catalogue()
BY_ID = {row["id"]: row for row in BUILDING_CATALOG}


def get_building(building_id: str) -> dict[str, Any] | None:
    row = BY_ID.get(str(building_id))
    return dict(row) if row else None


def catalogue_audit() -> list[str]:
    errors: list[str] = []
    if len(BUILDING_CATALOG) != 200:
        errors.append(f"каталог содержит {len(BUILDING_CATALOG)} зданий вместо 200")
    ids: set[str] = set()
    for index, row in enumerate(BUILDING_CATALOG):
        bid = str(row.get("id", ""))
        if not bid or bid in ids:
            errors.append(f"пустой или повторяющийся id здания: {bid!r}")
        ids.add(bid)
        if str(row.get("sector")) not in SECTORS:
            errors.append(f"{bid}: неизвестный сектор {row.get('sector')!r}")
        if int(row.get("cost", 0) or 0) <= 0:
            errors.append(f"{bid}: неположительная цена")
    return errors
