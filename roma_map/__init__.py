"""roma_map — карта провинций Roma Aeterna, собираемая прямо из provinces.lua.

Быстрый старт:

    from roma_map import load_world, load_atlas, render_svg, build_html

    world = load_world("data/provinces.lua")
    atlas = load_atlas()

    open("map.svg",  "w", encoding="utf-8").write(render_svg(world, atlas, "religion"))
    open("map.html", "w", encoding="utf-8").write(build_html(world, atlas, "control"))

Терминальный режим (Rich/Textual):

    from roma_map import load_atlas, rasterize, to_rich_lines
    cells = rasterize(load_atlas(), cols=118)          # один раз при старте
    for line in to_rich_lines(cells, world, "unrest"):
        console.print(line, highlight=False)
"""

from .geometry import GEO_PATH, Atlas
from .raster import cell_at, rasterize, to_rich_lines
from .render import legend_rows, render_svg
from .state import MODES, PALETTE, ProvinceState, World
from .viewer import build_html

__version__ = "1.0.0"

__all__ = [
    "Atlas", "World", "ProvinceState", "MODES", "PALETTE", "GEO_PATH",
    "load_world", "load_atlas", "render_svg", "legend_rows", "build_html",
    "rasterize", "to_rich_lines", "cell_at",
]


def load_world(lua_path: str) -> World:
    """Прочитать provinces.lua в состояние карты."""
    return World.from_lua(lua_path)


def load_atlas(geo_path: str = GEO_PATH) -> Atlas:
    """Прочитать геометрию провинций."""
    return Atlas.load(geo_path)
