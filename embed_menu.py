# -*- coding: utf-8 -*-
"""
embed_menu.py — вшивает roma_textual_menu.py обратно в roma_aeterna.py.

Меню живёт в основном файле как константа _EMBEDDED_TEXTUAL_MENU
(base64 + zlib). Пока она не обновлена, правка отдельного файла НИ НА ЧТО
не влияет: игра исполняет встроенную копию.

Запуск (из папки с обоими файлами):

    python embed_menu.py

или явно:

    python embed_menu.py roma_aeterna.py roma_textual_menu.py

Что делает:
    1. проверяет, что новый модуль вообще компилируется;
    2. кладёт рядом roma_aeterna.py.bak (резервная копия);
    3. заменяет константу;
    4. распаковывает обратно и сверяет байт в байт.
"""

from __future__ import annotations

import base64
import re
import sys
import zlib
from pathlib import Path

CONST = "_EMBEDDED_TEXTUAL_MENU"


def main(argv: list[str]) -> int:
    game = Path(argv[1] if len(argv) > 1 else "roma_aeterna.py")
    menu = Path(argv[2] if len(argv) > 2 else "roma_textual_menu.py")

    for path in (game, menu):
        if not path.is_file():
            print(f"НЕ НАЙДЕН: {path}")
            return 1

    menu_src = menu.read_text(encoding="utf-8")

    try:
        compile(menu_src, str(menu), "exec")
    except SyntaxError as exc:
        print(f"{menu}: синтаксическая ошибка, строка {exc.lineno}: {exc.msg}")
        return 1

    if "TEXTUAL_AVAILABLE" not in menu_src or "def run_textual_menu" not in menu_src:
        print(f"{menu}: не найден контракт TEXTUAL_AVAILABLE / run_textual_menu")
        return 1

    payload = base64.b64encode(
        zlib.compress(menu_src.encode("utf-8"), 9)
    ).decode("ascii")

    game_src = game.read_text(encoding="utf-8")
    pattern = re.compile(rf'^{CONST} = "([^"]*)"$', re.M)
    if not pattern.search(game_src):
        print(f"{game}: константа {CONST} не найдена")
        return 1

    backup = game.with_suffix(game.suffix + ".bak")
    backup.write_text(game_src, encoding="utf-8")

    patched = pattern.sub(f'{CONST} = "{payload}"', game_src, count=1)
    game.write_text(patched, encoding="utf-8")

    # Контрольная распаковка из уже записанного файла.
    check = re.search(rf'^{CONST} = "([^"]*)"$', game.read_text(encoding="utf-8"), re.M)
    restored = zlib.decompress(base64.b64decode(check.group(1))).decode("utf-8")
    if restored != menu_src:
        game.write_text(game_src, encoding="utf-8")
        print("СВЕРКА НЕ ПРОШЛА — изменения откачены")
        return 1

    print(f"готово: {menu.name} ({len(menu_src)} симв.) вшит в {game.name}")
    print(f"payload: {len(payload)} симв. | резервная копия: {backup.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
