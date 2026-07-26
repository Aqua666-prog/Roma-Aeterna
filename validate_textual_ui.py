# -*- coding: utf-8 -*-
"""Проверка нового Textual-интерфейса Roma Aeterna без запуска партии.

Запуск из папки игры:
    python validate_textual_ui.py

Скрипт не меняет файлы. Он проверяет синтаксис, embedded-payload, контракты
меню/карты и мост интерактивной карты к игровым ведомствам.
"""
from __future__ import annotations

import base64
import importlib.util
import re
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GAME = ROOT / "roma_aeterna.py"
MENU = ROOT / "roma_textual_menu.py"
MAP = ROOT / "roma_map_textual.py"
OK, BAD, WARN = "[OK]", "[!!]", "[??]"


def decode_payload(source: str, const: str) -> str:
    match = re.search(rf'^{re.escape(const)} = "([^"]*)"$', source, re.M)
    if not match:
        raise ValueError(f"не найдена константа {const}")
    return zlib.decompress(base64.b64decode(match.group(1))).decode("utf-8")


def compile_file(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    compile(source, str(path), "exec")
    return source


def design_id(source: str, name: str) -> str:
    match = re.search(rf'^{name} = "([^"]+)"$', source, re.M)
    return match.group(1) if match else "?"


def main() -> int:
    failed = False
    sources: dict[Path, str] = {}
    print("ROMA AETERNA — TEXTUAL UI VALIDATOR\n")

    for path in (GAME, MENU, MAP):
        try:
            sources[path] = compile_file(path)
            print(f"{OK} синтаксис: {path.name}")
        except Exception as exc:
            print(f"{BAD} {path.name}: {type(exc).__name__}: {exc}")
            failed = True

    if failed:
        return 1

    game_src, menu_src, map_src = sources[GAME], sources[MENU], sources[MAP]
    try:
        embedded_menu = decode_payload(game_src, "_EMBEDDED_TEXTUAL_MENU")
        embedded_map = decode_payload(game_src, "_EMBEDDED_TEXTUAL_MAP")
        if embedded_menu == menu_src:
            print(f"{OK} меню вшито байт-в-байт")
        else:
            print(f"{BAD} встроенное меню отличается от roma_textual_menu.py")
            failed = True
        if embedded_map == map_src:
            print(f"{OK} карта вшита байт-в-байт")
        else:
            print(f"{BAD} встроенная карта отличается от roma_map_textual.py")
            failed = True
    except Exception as exc:
        print(f"{BAD} embedded-payload: {type(exc).__name__}: {exc}")
        failed = True

    menu_design = design_id(menu_src, "DESIGN_ID")
    map_design = design_id(map_src, "MAP_DESIGN_ID")
    print(f"{OK if 'tabularium' in menu_design else BAD} menu design: {menu_design}")
    print(f"{OK if 'interactivum' in map_design else BAD} map design:  {map_design}")
    failed |= "tabularium" not in menu_design or "interactivum" not in map_design

    contracts = (
        (menu_src, "TEXTUAL_AVAILABLE", "def run_textual_menu"),
        (map_src, "TEXTUAL_MAP_AVAILABLE", "def run_textual_map"),
    )
    for source, availability, runner in contracts:
        if availability in source and runner in source:
            print(f"{OK} контракт {availability} / {runner[4:]}")
        else:
            print(f"{BAD} нарушен контракт {availability} / {runner[4:]}")
            failed = True

    main_menu_count = len(re.findall(r"^def main_menu\(", game_src, re.M))
    print(f"{OK if main_menu_count == 1 else BAD} main_menu(): {main_menu_count}")
    failed |= main_menu_count != 1
    if "def textual_main_menu(" in game_src:
        print(f"{WARN} найден старый textual_main_menu()")
    else:
        print(f"{OK} старый мёртвый Textual-класс удалён")

    required_bridge = ('map_choice in {"2", "5", "D", "6", "M", "N"}',
                       'dispatch_main_choice(player, map_choice)')
    if all(token in game_src for token in required_bridge):
        print(f"{OK} карта связана с армией, экономикой, религией, дипломатией, городами и летописью")
    else:
        print(f"{BAD} не найден полный мост команд интерактивной карты")
        failed = True

    dangerous = ("styles.opacity = 0.0", "styles.opacity = .2")
    if any(token in menu_src or token in map_src for token in dangerous):
        print(f"{BAD} найдена рискованная opacity-анимация, способная скрыть UI на Android")
        failed = True
    else:
        print(f"{OK} Android-safe render: критические панели не скрываются через opacity")

    if importlib.util.find_spec("textual") is None:
        print(f"{WARN} Textual не установлен в этой среде; интерфейс откатится на ANSI")
        print("     Установка: python -m pip install textual")
    else:
        import textual
        print(f"{OK} Textual установлен: {getattr(textual, '__version__', '?')}")

    print("\nИТОГ:", "ошибки найдены" if failed else "структура интерфейса корректна")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
