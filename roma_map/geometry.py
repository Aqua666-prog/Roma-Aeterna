"""Геометрия карты: полигоны, проекция, центроиды, смежность.

Только stdlib. Всё, что зависит от формы провинций, живёт здесь; рендер
(SVG, HTML, терминал) работает уже с экранными координатами.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
GEO_PATH = os.path.join(DATA_DIR, "provinces_geo.json")


# ---------------------------------------------------------------- проекция


class Mercator:
    """Меркатор. Наружу отдаёт только экранные пиксели."""

    def __init__(self, width: float = 1600.0, padding: float = 26.0) -> None:
        self.width = float(width)
        self.padding = float(padding)
        self.scale = 1.0
        self.x0 = 0.0
        self.y0 = 0.0
        self.height = 0.0

    @staticmethod
    def _raw(lon: float, lat: float) -> tuple[float, float]:
        lat = max(-84.0, min(84.0, lat))
        x = math.radians(lon)
        y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
        return x, y

    def fit(self, points: list[tuple[float, float]]) -> "Mercator":
        raw = [self._raw(lon, lat) for lon, lat in points]
        xs = [p[0] for p in raw]
        ys = [p[1] for p in raw]
        span_x = max(xs) - min(xs)
        span_y = max(ys) - min(ys)
        inner = self.width - 2 * self.padding
        self.scale = inner / span_x if span_x else 1.0
        self.x0 = min(xs)
        self.y0 = max(ys)
        self.height = span_y * self.scale + 2 * self.padding
        return self

    def __call__(self, lon: float, lat: float) -> tuple[float, float]:
        x, y = self._raw(lon, lat)
        return (
            self.padding + (x - self.x0) * self.scale,
            self.padding + (self.y0 - y) * self.scale,
        )


# ---------------------------------------------------------------- полигоны


def ring_area(ring: list[tuple[float, float]]) -> float:
    """Площадь со знаком (shoelace). Знак = направление обхода."""
    a = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        a += x1 * y2 - x2 * y1
    return a / 2.0


def ring_centroid(ring: list[tuple[float, float]]) -> tuple[float, float]:
    a = ring_area(ring)
    if abs(a) < 1e-12:
        n = max(1, len(ring))
        return (sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n)
    cx = cy = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % len(ring)]
        cross = x1 * y2 - x2 * y1
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    return (cx / (6 * a), cy / (6 * a))


def point_in_ring(x: float, y: float, ring: list[tuple[float, float]]) -> bool:
    """Ray casting. Точки на границе считаются внутри непредсказуемо — не важно."""
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            t = (y - y1) / (y2 - y1)
            if x < x1 + t * (x2 - x1):
                inside = not inside
    return inside


@dataclass
class Province:
    """Провинция как геометрия: полигоны в lon/lat + производные величины."""

    name: str
    parts: list[list[tuple[float, float]]]
    label_part: int = 0
    _label_lonlat: tuple[float, float] | None = field(default=None, repr=False)

    @property
    def label_lonlat(self) -> tuple[float, float]:
        if self._label_lonlat is not None:
            return self._label_lonlat
        idx = min(self.label_part, len(self.parts) - 1)
        return ring_centroid(self.parts[idx])

    def bbox(self) -> tuple[float, float, float, float]:
        pts = [p for part in self.parts for p in part]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def contains(self, lon: float, lat: float) -> bool:
        return any(point_in_ring(lon, lat, part) for part in self.parts)

    def svg_path(self, project) -> str:
        chunks = []
        for part in self.parts:
            pts = [project(lon, lat) for lon, lat in part]
            head = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
            tail = "".join(f"L{x:.1f},{y:.1f}" for x, y in pts[1:])
            chunks.append(head + tail + "Z")
        return "".join(chunks)


# ---------------------------------------------------------------- атлас


class Atlas:
    """Набор провинций-полигонов + подписи морей."""

    def __init__(self, geo: dict) -> None:
        self.meta: dict = geo.get("meta", {})
        self.sea_labels: dict = geo.get("sea_labels", {})
        self.provinces: dict[str, Province] = {}
        for name, entry in geo["provinces"].items():
            parts = [[(float(p[0]), float(p[1])) for p in ring] for ring in entry["parts"]]
            label = entry.get("label_at")
            self.provinces[name] = Province(
                name=name,
                parts=parts,
                label_part=int(entry.get("label_part", 0)),
                _label_lonlat=(float(label[0]), float(label[1])) if label else None,
            )

    @classmethod
    def load(cls, path: str = GEO_PATH) -> "Atlas":
        with open(path, encoding="utf-8") as fh:
            return cls(json.load(fh))

    def __iter__(self):
        return iter(self.provinces.values())

    def __len__(self) -> int:
        return len(self.provinces)

    def __contains__(self, name: str) -> bool:
        return name in self.provinces

    def __getitem__(self, name: str) -> Province:
        return self.provinces[name]

    def all_points(self) -> list[tuple[float, float]]:
        return [p for prov in self for part in prov.parts for p in part]

    def projection(self, width: float = 1600.0, padding: float = 26.0) -> Mercator:
        return Mercator(width, padding).fit(self.all_points())

    def locate(self, lon: float, lat: float) -> str | None:
        """Какая провинция накрывает точку. Для клика по карте."""
        for prov in self:
            if prov.contains(lon, lat):
                return prov.name
        return None

    # ---- смежность по геометрии --------------------------------------

    def touching(self, tol: float = 0.35) -> dict[str, set[str]]:
        """Смежность, выведенная из полигонов: есть ли близкие вершины.

        Это независимая проверка поля `neighbors` в provinces.lua.
        """
        keys: dict[str, set[tuple[int, int]]] = {}
        step = tol
        for prov in self:
            cells: set[tuple[int, int]] = set()
            for part in prov.parts:
                for lon, lat in part:
                    gx, gy = int(lon / step), int(lat / step)
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            cells.add((gx + dx, gy + dy))
            keys[prov.name] = cells

        out: dict[str, set[str]] = {n: set() for n in self.provinces}
        names = list(self.provinces)
        for i, a in enumerate(names):
            for b in names[i + 1 :]:
                if keys[a] & keys[b]:
                    out[a].add(b)
                    out[b].add(a)
        return out
