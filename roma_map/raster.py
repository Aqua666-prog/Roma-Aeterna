"""Растеризация карты в символьную сетку — для терминального UI игры.

Это мост к существующему стеку Roma Aeterna: та же геометрия, что и в SVG,
но результат — сетка «какая провинция в этой ячейке», которую Rich или
Textual красит в свои цвета. Никаких зависимостей.
"""

from __future__ import annotations

from .geometry import Atlas
from .state import MODES, World

# Полублок: в одной строке терминала помещаются две строки карты.
HALF_BLOCK = "\u2580"


def rasterize(atlas: Atlas, cols: int = 118, rows: int | None = None) -> list[list[str | None]]:
    """Сетка rows×cols с именем провинции в каждой ячейке (или None — море).

    rows по умолчанию считается из пропорций карты, чтобы она не сплющивалась;
    итоговых строк терминала будет вдвое меньше — используются полублоки.

    Строится один раз при запуске и переиспользуется: перекраска карты
    меняет только цвета, не саму сетку.
    """
    project = atlas.projection(width=float(cols))
    height = project.height
    if rows is None:
        rows = max(2, int(round(height)))
    rows += rows % 2
    cells = [[None] * cols for _ in range(rows)]

    boxes = []
    for prov in atlas:
        lon0, lat0, lon1, lat1 = prov.bbox()
        x0, y1 = project(lon0, lat0)
        x1, y0 = project(lon1, lat1)
        boxes.append((prov, x0, y0, x1, y1))

    for row in range(rows):
        py = (row + 0.5) * height / rows
        for col in range(cols):
            px = col + 0.5
            for prov, x0, y0, x1, y1 in boxes:
                if not (x0 - 1 <= px <= x1 + 1 and y0 - 1 <= py <= y1 + 1):
                    continue
                lon, lat = _unproject(project, px, py)
                if prov.contains(lon, lat):
                    cells[row][col] = prov.name
                    break
    return cells


def _unproject(project, px: float, py: float) -> tuple[float, float]:
    import math

    x = (px - project.padding) / project.scale + project.x0
    y = project.y0 - (py - project.padding) / project.scale
    lon = math.degrees(x)
    lat = math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)
    return lon, lat


def to_rich_lines(
    cells: list[list[str | None]],
    world: World,
    mode: str = "control",
    sea: str = "#0e1a24",
    selected: str | None = None,
) -> list[str]:
    """Строки с Rich-разметкой: две строки карты на одну строку терминала.

    Использование в игре:

        from rich.console import Console
        for line in to_rich_lines(cells, world, "religion"):
            console.print(line, highlight=False)
    """
    map_mode = MODES[mode]
    colors: dict[str | None, str] = {None: sea}
    for prov in world:
        colors[prov.name] = map_mode.fill(prov)
    if selected:
        colors[selected] = "#f2d98a"

    lines: list[str] = []
    for top in range(0, len(cells) - 1, 2):
        parts: list[str] = []
        for col in range(len(cells[top])):
            fg = colors.get(cells[top][col], sea)
            bg = colors.get(cells[top + 1][col], sea)
            parts.append(f"[{fg} on {bg}]{HALF_BLOCK}[/]")
        lines.append("".join(parts))
    return lines


def cell_at(cells: list[list[str | None]], col: int, row_half: int) -> str | None:
    """Провинция под курсором. row_half — строка карты, не строка терминала."""
    if 0 <= row_half < len(cells) and 0 <= col < len(cells[0]):
        return cells[row_half][col]
    return None
