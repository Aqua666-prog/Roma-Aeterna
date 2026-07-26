"""Отрисовка карты в SVG.

Один вызов `render_svg(world, atlas, mode)` возвращает готовый документ.
Провинции получают id и data-атрибуты — по ним HTML-вьюер вешает клики,
а любой другой потребитель может перекрашивать карту без перерисовки.
"""

from __future__ import annotations

import html

from .geometry import Atlas
from .state import MODES, PALETTE, World


def _esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def _slug(name: str) -> str:
    return "p-" + name.lower().replace(" ", "-")


def render_svg(
    world: World,
    atlas: Atlas,
    mode: str = "control",
    width: int = 1600,
    labels: bool = True,
    seas: bool = True,
    embed_data: bool = True,
) -> str:
    """Собрать SVG-документ карты в выбранном режиме."""
    if mode not in MODES:
        raise KeyError(f"неизвестный режим «{mode}»: есть {', '.join(MODES)}")
    map_mode = MODES[mode]
    project = atlas.projection(width=width)
    height = project.height

    out: list[str] = []
    out.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="{width:.0f}" height="{height:.0f}" font-family="Georgia, \'Times New Roman\', serif">'
    )
    out.append(
        "<defs>"
        '<filter id="coast" x="-20%" y="-20%" width="140%" height="140%">'
        '<feDropShadow dx="0" dy="0" stdDeviation="4" flood-color="#000" flood-opacity="0.55"/>'
        "</filter>"
        "</defs>"
    )
    out.append(f'<rect width="100%" height="100%" fill="{PALETTE["sea"]}"/>')

    if seas:
        out.append(f'<g fill="{PALETTE["ink_dim"]}" opacity="0.5" font-style="italic">')
        for sea in atlas.sea_labels.values():
            x, y = project(*sea["at"])
            size = max(11, width / 105)
            out.append(
                f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size:.0f}" '
                f'text-anchor="middle" letter-spacing="2">{_esc(sea["name"])}</text>'
            )
        out.append("</g>")

    out.append('<g id="provinces" filter="url(#coast)">')
    for prov in atlas:
        st = world[prov.name] if prov.name in world else None
        fill = map_mode.fill(st) if st else PALETTE["land_void"]
        attrs = [
            f'id="{_slug(prov.name)}"',
            'class="province"',
            f'data-name="{_esc(prov.name)}"',
            f'd="{prov.svg_path(project)}"',
            f'fill="{fill}"',
            f'stroke="{PALETTE["border"]}"',
            'stroke-width="1.6"',
            'stroke-linejoin="round"',
        ]
        if st and embed_data:
            attrs += [
                f'data-wealth="{st.wealth}"',
                f'data-unrest="{st.unrest}"',
                f'data-religion="{_esc(st.religion)}"',
                f'data-conversion="{st.conversion}"',
                f'data-integrity="{st.integrity}"',
                f'data-access="{_esc(st.access)}"',
                f'data-population="{st.population}"',
                f'data-cities="{len(st.cities)}"',
                f'data-captured="{st.captured}"',
                f'data-capital="{_esc(st.capital or "")}"',
            ]
        out.append("<path " + " ".join(attrs) + "><title>" + _esc(prov.name) + "</title></path>")
    out.append("</g>")

    if labels:
        size = max(9, width / 145)
        out.append(
            f'<g id="labels" fill="{PALETTE["ink"]}" font-size="{size:.0f}" '
            'text-anchor="middle" letter-spacing="1.6" pointer-events="none">'
        )
        for prov in atlas:
            x, y = project(*prov.label_lonlat)
            text = _esc(prov.name.upper())
            out.append(
                f'<text x="{x:.1f}" y="{y:.1f}" stroke="#000" stroke-width="2.6" '
                f'stroke-linejoin="round" paint-order="stroke" opacity="0.95">{text}</text>'
            )
        out.append("</g>")

    out.append("</svg>")
    return "\n".join(out)


def legend_rows(mode: str) -> list[tuple[str, str]]:
    """Пары (цвет, подпись) для легенды выбранного режима."""
    return MODES[mode].legend
