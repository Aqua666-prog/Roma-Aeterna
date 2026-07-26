#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Проверка пакета Tabula Provinciarum без запуска всей игры."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LUA = ROOT / "map_data" / "provinces.lua"
GEO = ROOT / "roma_map" / "data" / "provinces_geo.json"


def main() -> int:
    print("TABULA PROVINCIARUM — ПРОВЕРКА")
    print("=" * 44)
    try:
        from roma_map import load_atlas, load_world, build_html
    except Exception as exc:
        print(f"ОШИБКА ИМПОРТА: {type(exc).__name__}: {exc}")
        return 1

    if not LUA.is_file():
        print(f"НЕ НАЙДЕН: {LUA}")
        return 1
    if not GEO.is_file():
        print(f"НЕ НАЙДЕН: {GEO}")
        return 1

    try:
        world = load_world(str(LUA))
        atlas = load_atlas(str(GEO))
    except Exception as exc:
        print(f"ОШИБКА ДАННЫХ: {type(exc).__name__}: {exc}")
        return 1

    missing = [p.name for p in world if p.name not in atlas]
    extra = [name for name in atlas.provinces if name not in world]
    print(f"Провинций в Lua:   {len(world)}")
    print(f"Полигонов на карте:{len(atlas)}")
    print(f"Без геометрии:     {len(missing)}")
    print(f"Без данных:        {len(extra)}")

    if "--html" in {a.lower() for a in sys.argv[1:]}:
        out = ROOT / "roma_map_test.html"
        out.write_text(build_html(world, atlas, mode="control"), encoding="utf-8")
        print(f"Тестовая HTML-карта: {out}")

    ok = not missing and not extra and len(world) == len(atlas)
    print("РЕЗУЛЬТАТ:", "ГОТОВО" if ok else "ЕСТЬ ОШИБКИ")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
