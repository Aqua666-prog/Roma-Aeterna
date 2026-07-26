# -*- coding: utf-8 -*-
"""Вшивает roma_map_textual.py в roma_aeterna.py.

Запуск из папки игры:
    python embed_map.py

Или явно:
    python embed_map.py roma_aeterna.py roma_map_textual.py
"""
from __future__ import annotations

import base64
import re
import sys
import zlib
from pathlib import Path

CONST = "_EMBEDDED_TEXTUAL_MAP"


def main(argv: list[str]) -> int:
    game = Path(argv[1] if len(argv) > 1 else "roma_aeterna.py")
    map_file = Path(argv[2] if len(argv) > 2 else "roma_map_textual.py")

    for path in (game, map_file):
        if not path.is_file():
            print(f"НЕ НАЙДЕН: {path}")
            return 1

    map_src = map_file.read_text(encoding="utf-8")
    try:
        compile(map_src, str(map_file), "exec")
    except SyntaxError as exc:
        print(f"{map_file}: синтаксическая ошибка, строка {exc.lineno}: {exc.msg}")
        return 1

    required = ("TEXTUAL_MAP_AVAILABLE", "def run_textual_map")
    if any(item not in map_src for item in required):
        print(f"{map_file}: не найден контракт TEXTUAL_MAP_AVAILABLE / run_textual_map")
        return 1

    payload = base64.b64encode(zlib.compress(map_src.encode("utf-8"), 9)).decode("ascii")
    game_src = game.read_text(encoding="utf-8")
    pattern = re.compile(rf'^{CONST} = "([^"]*)"$', re.M)
    if not pattern.search(game_src):
        print(f"{game}: константа {CONST} не найдена")
        return 1

    backup = game.with_suffix(game.suffix + ".bak")
    backup.write_text(game_src, encoding="utf-8")
    patched = pattern.sub(f'{CONST} = "{payload}"', game_src, count=1)
    game.write_text(patched, encoding="utf-8")

    check = pattern.search(game.read_text(encoding="utf-8"))
    restored = zlib.decompress(base64.b64decode(check.group(1))).decode("utf-8")
    if restored != map_src:
        game.write_text(game_src, encoding="utf-8")
        print("СВЕРКА НЕ ПРОШЛА — изменения откачены")
        return 1

    print(f"готово: {map_file.name} ({len(map_src)} симв.) вшит в {game.name}")
    print(f"резервная копия: {backup.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
