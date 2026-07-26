# -*- coding: utf-8 -*-
"""
check_menu.py — почему меню не изменилось.

Запуск из папки с игрой:

    python check_menu.py

или явно:

    python check_menu.py roma_aeterna.py

Ничего не меняет, только смотрит и объясняет.
"""

from __future__ import annotations

import base64
import importlib.util
import re
import sys
import zlib
from pathlib import Path

CONST = "_EMBEDDED_TEXTUAL_MENU"
OK, BAD, WARN = "  [OK] ", "  [!!] ", "  [??] "


def line(title: str) -> None:
    print(f"\n{title}\n" + "-" * max(len(title), 40))


def main(argv: list[str]) -> int:
    game = Path(argv[1] if len(argv) > 1 else "roma_aeterna.py")
    if not game.is_file():
        print(f"{BAD}не найден {game} — запусти скрипт из папки с игрой")
        return 1

    src = game.read_text(encoding="utf-8", errors="replace")
    problems: list[str] = []

    # ── 1. Что реально вшито в игру ────────────────────────────────────
    line("1. Встроенный модуль меню")
    m = re.search(rf'^{CONST} = "([^"]*)"$', src, re.M)
    if not m:
        print(f"{BAD}константа {CONST} не найдена — файл игры не тот или изменён")
        return 1
    try:
        embedded = zlib.decompress(base64.b64decode(m.group(1))).decode("utf-8")
    except Exception as exc:
        print(f"{BAD}payload не распаковывается: {exc}")
        return 1

    design = re.search(r'^DESIGN_ID = "([^"]+)"', embedded, re.M)
    design_id = design.group(1) if design else "(не указан)"
    print(f"       вшито: {len(embedded)} симв., DESIGN_ID = {design_id}")

    new_design = "tabularium" in design_id
    if new_design:
        print(f"{OK}в игре лежит НОВЫЙ дизайн")
    else:
        print(f"{BAD}в игре лежит СТАРЫЙ дизайн")
        problems.append(
            "Константа не пересобрана. Положи новый roma_textual_menu.py рядом\n"
            "       с roma_aeterna.py и выполни:  python embed_menu.py"
        )

    # ── 2. Файл на диске рядом ─────────────────────────────────────────
    line("2. Отдельный файл roma_textual_menu.py")
    standalone = game.parent / "roma_textual_menu.py"
    if not standalone.is_file():
        print(f"{WARN}рядом нет — это нормально, игра его не читает")
    else:
        disk = standalone.read_text(encoding="utf-8", errors="replace")
        d = re.search(r'^DESIGN_ID = "([^"]+)"', disk, re.M)
        print(f"       на диске: {len(disk)} симв., DESIGN_ID = {d.group(1) if d else '?'}")
        if disk == embedded:
            print(f"{OK}диск и встроенная копия совпадают")
        else:
            print(f"{BAD}диск и встроенная копия РАЗНЫЕ — игра исполняет встроенную")
            if not new_design:
                problems.append("Правки файла на диске не попадут в игру без embed_menu.py")

    # ── 3. Textual ─────────────────────────────────────────────────────
    line("3. Библиотека Textual")
    if importlib.util.find_spec("textual") is None:
        print(f"{BAD}не установлена")
        problems.append(
            "Без textual меню откатывается на классическое ANSI —\n"
            "       новый дизайн не покажется никогда.  pip install textual"
        )
    else:
        try:
            import textual
            ver = getattr(textual, "__version__", "?")
        except Exception as exc:
            ver = f"ошибка импорта: {exc}"
        print(f"{OK}установлена, версия {ver}")

    # ── 4. Порядок определений в игре ──────────────────────────────────
    line("4. Кто рисует меню")
    defs = [(mm.start(), mm.group(1)) for mm in
            re.finditer(r"^def (main_menu)\(", src, re.M)]
    print(f"       определений main_menu(): {len(defs)}")
    if len(defs) > 1:
        print(f"{BAD}их несколько — побеждает последнее, остальные мертвы")
        problems.append("Дубликаты main_menu(): проверь, что последнее зовёт run_textual_menu")
    else:
        print(f"{OK}одно определение")

    if re.search(r"^ *main_menu *=", src, re.M):
        print(f"{BAD}main_menu где-то переприсваивается — это перекроет меню")
        problems.append("Найди строку 'main_menu = ...' и убери её")
    else:
        print(f"{OK}переприсваиваний main_menu нет")

    dead = re.search(r"^ *def textual_main_menu\(", src, re.M)
    if dead and src.count("textual_main_menu") <= 1:
        print(f"{WARN}в файле лежит старый класс RomaTextualMenu + textual_main_menu(),")
        print( "       который никто не вызывает — мёртвый код, можно удалить")

    # ── Итог ───────────────────────────────────────────────────────────
    line("ИТОГ")
    if not problems:
        print(f"{OK}всё на месте: игра должна показывать новый дизайн.")
        print("       Если он всё равно старый — запусти игру и проверь лог:")
        print("       'Textual-меню упало, откат на Rich/ANSI'.")
        return 0
    for i, p in enumerate(problems, 1):
        print(f"  {i}. {p}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
