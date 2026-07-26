#!/usr/bin/env python3
"""Проверка браузерной карты без запуска всей Roma Aeterna."""
from pathlib import Path

from roma_map import build_html, load_atlas, load_world
from roma_map.mobile_server import run_mobile_map

ROOT = Path(__file__).resolve().parent
LUA = ROOT / "provinces.lua"


def main() -> int:
    world = load_world(str(LUA))
    atlas = load_atlas()
    html = build_html(world, atlas, mode="control")

    def ready(url: str, launched: bool) -> None:
        print("\nTabula Provinciarum — тест браузерного моста")
        print(f"Провинций: {len(world)} | Геометрий: {len(atlas.provinces)}")
        print(f"URL: {url}")
        print("Браузер:", "открыт автоматически" if launched else "открой URL вручную")
        print("Выбери провинцию и нажми «ОТКРЫТЬ В ИГРЕ».\n")

    selected = run_mobile_map(
        html,
        world.order,
        open_browser=True,
        return_to_termux=True,
        on_ready=ready,
    )
    if selected:
        print(f"OK: Python получил провинцию: {selected}")
    else:
        print("Карта закрыта без выбора.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
