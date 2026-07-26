"""Командная строка: собрать карту или проверить данные.

    python -m roma_map render  data/provinces.lua --mode religion --out map.svg
    python -m roma_map html    data/provinces.lua --out map.html
    python -m roma_map term    data/provinces.lua --mode unrest
    python -m roma_map check   data/provinces.lua
"""

from __future__ import annotations

import argparse
import sys

from . import load_atlas, load_world
from .raster import rasterize, to_rich_lines
from .render import render_svg
from .state import MODES
from .viewer import build_html


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"записано: {path} ({len(text.encode('utf-8')) / 1024:.0f} КБ)")


def cmd_render(args) -> int:
    world, atlas = load_world(args.lua), load_atlas(args.geo)
    _write(args.out, render_svg(world, atlas, mode=args.mode, width=args.width,
                                labels=not args.no_labels))
    return 0


def cmd_html(args) -> int:
    world, atlas = load_world(args.lua), load_atlas(args.geo)
    _write(args.out, build_html(world, atlas, mode=args.mode, width=args.width))
    return 0


def cmd_term(args) -> int:
    world, atlas = load_world(args.lua), load_atlas(args.geo)
    cells = rasterize(atlas, cols=args.cols, rows=args.rows)
    lines = to_rich_lines(cells, world, mode=args.mode)
    try:
        from rich.console import Console

        console = Console()
        for line in lines:
            console.print(line, highlight=False)
    except ImportError:
        print("rich не установлен — вывожу разметку как есть")
        print("\n".join(lines))
    return 0


def cmd_check(args) -> int:
    """Сверить provinces.lua с геометрией: покрытие и граф соседей."""
    world, atlas = load_world(args.lua), load_atlas(args.geo)
    problems = 0

    missing = [p.name for p in world if p.name not in atlas]
    extra = [name for name in atlas.provinces if name not in world]
    if missing:
        problems += len(missing)
        print(f"нет геометрии для {len(missing)}: {', '.join(missing)}")
    if extra:
        problems += len(extra)
        print(f"геометрия без данных для {len(extra)}: {', '.join(extra)}")
    if not missing and not extra:
        print(f"покрытие: все {len(world)} провинций имеют геометрию")

    print()
    print("граф соседей против геометрии:")
    touching = atlas.touching()
    sea_links: list[str] = []
    land_gaps: list[str] = []
    for prov in world:
        if prov.name not in atlas:
            continue
        actual = touching.get(prov.name, set())
        for other in sorted(set(prov.neighbors)):
            if other not in atlas:
                problems += 1
                print(f"  {prov.name}: сосед без геометрии — {other}")
                continue
            if other in actual or prov.name > other:
                continue
            if prov.sea_access and world[other].sea_access:
                sea_links.append(f"{prov.name} ↔ {other}")
            else:
                land_gaps.append(f"{prov.name} ↔ {other}")

    if sea_links:
        print(f"  морские связи (обе с sea_access, суша не соприкасается) — {len(sea_links)}:")
        for link in sea_links:
            print(f"    {link}")
    if land_gaps:
        problems += len(land_gaps)
        print(f"  сухопутные соседи без общей границы — {len(land_gaps)}:")
        for link in land_gaps:
            print(f"    {link}")
    if not sea_links and not land_gaps:
        print("  расхождений нет")

    print()
    print("несимметричные связи:")
    asym = 0
    for prov in world:
        for other in prov.neighbors:
            if other in world and prov.name not in world[other].neighbors:
                print(f"  {prov.name} → {other}, но обратной ссылки нет")
                asym += 1
    if not asym:
        print("  нет")
    problems += asym

    print(f"\nвсего замечаний: {problems}")
    return 1 if problems and args.strict else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="roma_map", description="Карта провинций Roma Aeterna")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def common(p, default_out=None):
        p.add_argument("lua", help="путь к provinces.lua")
        p.add_argument("--geo", default=None, help="свой файл геометрии")
        p.add_argument("--mode", default="control", choices=sorted(MODES), help="режим карты")
        if default_out:
            p.add_argument("--out", default=default_out, help="файл результата")
        return p

    p = common(sub.add_parser("render", help="SVG-файл"), "map.svg")
    p.add_argument("--width", type=int, default=1600)
    p.add_argument("--no-labels", action="store_true", help="без названий провинций")
    p.set_defaults(func=cmd_render)

    p = common(sub.add_parser("html", help="интерактивная HTML-карта"), "map.html")
    p.add_argument("--width", type=int, default=1600)
    p.set_defaults(func=cmd_html)

    p = common(sub.add_parser("term", help="предпросмотр в терминале"))
    p.add_argument("--cols", type=int, default=118)
    p.add_argument("--rows", type=int, default=None, help="по умолчанию — из пропорций карты")
    p.set_defaults(func=cmd_term)

    p = sub.add_parser("check", help="сверить данные с геометрией")
    p.add_argument("lua")
    p.add_argument("--geo", default=None)
    p.add_argument("--strict", action="store_true", help="ненулевой код возврата при замечаниях")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    if getattr(args, "geo", None) is None:
        from .geometry import GEO_PATH

        args.geo = GEO_PATH
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
