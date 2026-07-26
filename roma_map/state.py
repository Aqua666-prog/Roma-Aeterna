"""Состояние карты: данные provinces.lua + режимы окраски.

Здесь одно место, где решается «какого цвета провинция». Игровая логика
об этом ничего не знает, а рендеры (SVG/HTML/терминал) берут готовый цвет.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import luadata

# --- палитра «Tabularium»: порфир, золото, чернильное море -----------------

PALETTE = {
    "sea": "#0e1a24",
    "sea_deep": "#0a141c",
    "land_void": "#2b2f35",
    "border": "#0b1017",
    "border_gold": "#c9a227",
    "ink": "#e8dfc8",
    "ink_dim": "#8d8674",
}

RELIGION_COLORS = {
    "paganism": "#8a6f3a",
    "judaism": "#2f6d6a",
    "christianity": "#5b4a86",
}
RELIGION_LABELS = {
    "paganism": "язычество",
    "judaism": "иудаизм",
    "christianity": "христианство",
}
ACCESS_COLORS = {
    "land": "#6a6046",
    "coastal": "#3d6b76",
    "island": "#7a4a5e",
}


def _hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def _rgb(color: str) -> tuple[float, float, float]:
    c = color.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def mix(a: str, b: str, t: float) -> str:
    """Линейная смесь двух цветов, t=0 → a, t=1 → b."""
    t = max(0.0, min(1.0, t))
    ra, rb = _rgb(a), _rgb(b)
    return _hex(tuple(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))


def ramp(stops: list[tuple[float, str]], value: float) -> str:
    """Цвет по градиенту с опорными точками [(позиция, цвет), ...]."""
    stops = sorted(stops)
    if value <= stops[0][0]:
        return stops[0][1]
    if value >= stops[-1][0]:
        return stops[-1][1]
    for (p1, c1), (p2, c2) in zip(stops, stops[1:]):
        if p1 <= value <= p2:
            span = p2 - p1
            return mix(c1, c2, 0.0 if span == 0 else (value - p1) / span)
    return stops[-1][1]


# --- провинция ------------------------------------------------------------


@dataclass
class ProvinceState:
    """Одна провинция как её видит карта. Обёртка над словарём из lua."""

    raw: dict

    @property
    def name(self) -> str:
        return self.raw["name"]

    @property
    def wealth(self) -> int:
        return int(self.raw.get("wealth", 0))

    @property
    def unrest(self) -> int:
        return int(self.raw.get("unrest", 0))

    @property
    def religion(self) -> str:
        return self.raw.get("religion", "paganism")

    @property
    def pressure(self) -> dict[str, int]:
        p = self.raw.get("religion_pressure") or {}
        return {k: int(v) for k, v in p.items()}

    @property
    def conversion(self) -> int:
        return int(self.raw.get("conversion_progress", 0))

    @property
    def integrity(self) -> int:
        return int(self.raw.get("religious_integrity", 0))

    @property
    def access(self) -> str:
        return self.raw.get("campaign_access", "land")

    @property
    def sea_access(self) -> bool:
        return bool(self.raw.get("sea_access"))

    @property
    def land_access(self) -> bool:
        return bool(self.raw.get("land_access"))

    @property
    def sea_zone(self) -> str | None:
        return self.raw.get("sea_zone")

    @property
    def landing_difficulty(self) -> int | None:
        v = self.raw.get("landing_difficulty")
        return int(v) if v is not None else None

    @property
    def neighbors(self) -> list[str]:
        return list(self.raw.get("neighbors") or [])

    @property
    def cities(self) -> list[dict]:
        return list(self.raw.get("cities") or [])

    @property
    def population(self) -> int:
        return sum(int(c.get("population", 0)) for c in self.cities)

    @property
    def captured(self) -> int:
        return sum(1 for c in self.cities if c.get("captured"))

    @property
    def control(self) -> float:
        """Доля взятых городов, 0.0–1.0. Это и есть «владение» на карте."""
        n = len(self.cities)
        return (self.captured / n) if n else 0.0

    @property
    def capital(self) -> str | None:
        for c in self.cities:
            if c.get("type") == "столица":
                return c.get("name")
        return self.cities[0].get("name") if self.cities else None


# --- режимы карты ---------------------------------------------------------


class MapMode:
    """Режим карты: имя, подпись и функция цвета."""

    def __init__(self, key: str, title: str, fill, legend: list[tuple[str, str]]):
        self.key = key
        self.title = title
        self._fill = fill
        self.legend = legend

    def fill(self, p: ProvinceState) -> str:
        return self._fill(p)


def _control_fill(p: ProvinceState) -> str:
    return ramp(
        [(0.0, "#3a3f47"), (0.5, "#7d4a33"), (1.0, "#8f2740")],
        p.control,
    )


def _religion_fill(p: ProvinceState) -> str:
    base = RELIGION_COLORS.get(p.religion, PALETTE["land_void"])
    # чем ниже устойчивость, тем бледнее вера на карте
    return mix(PALETTE["land_void"], base, 0.35 + 0.65 * min(1.0, p.integrity / 100))


def _pressure_fill(p: ProvinceState) -> str:
    pr = p.pressure
    total = sum(pr.values()) or 1
    r = g = b = 0.0
    for faith, weight in pr.items():
        cr, cg, cb = _rgb(RELIGION_COLORS.get(faith, "#555555"))
        share = weight / total
        r += cr * share
        g += cg * share
        b += cb * share
    return _hex((r, g, b))


MODES: dict[str, MapMode] = {
    "control": MapMode(
        "control",
        "Контроль",
        _control_fill,
        [("#3a3f47", "не занята"), ("#7d4a33", "частично"), ("#8f2740", "взята")],
    ),
    "religion": MapMode(
        "religion",
        "Религия",
        _religion_fill,
        [(c, RELIGION_LABELS[k]) for k, c in RELIGION_COLORS.items()],
    ),
    "pressure": MapMode(
        "pressure",
        "Религиозное давление",
        _pressure_fill,
        [(c, RELIGION_LABELS[k]) for k, c in RELIGION_COLORS.items()],
    ),
    "unrest": MapMode(
        "unrest",
        "Волнения",
        lambda p: ramp([(0, "#33463c"), (4, "#8a6a2c"), (8, "#a8331f")], p.unrest),
        [("#33463c", "спокойно"), ("#8a6a2c", "напряжение"), ("#a8331f", "мятеж")],
    ),
    "wealth": MapMode(
        "wealth",
        "Богатство",
        lambda p: ramp([(0, "#2f3339"), (5, "#7a6327"), (10, "#c9a227")], p.wealth),
        [("#2f3339", "бедно"), ("#7a6327", "средне"), ("#c9a227", "богато")],
    ),
    "access": MapMode(
        "access",
        "Доступ для похода",
        lambda p: ACCESS_COLORS.get(p.access, PALETTE["land_void"]),
        [
            (ACCESS_COLORS["land"], "сухопутная"),
            (ACCESS_COLORS["coastal"], "прибрежная"),
            (ACCESS_COLORS["island"], "остров"),
        ],
    ),
    "conversion": MapMode(
        "conversion",
        "Обращение",
        lambda p: ramp([(0, "#33383f"), (50, "#4d5c86"), (100, "#8f7ac2")], p.conversion),
        [("#33383f", "0%"), ("#4d5c86", "50%"), ("#8f7ac2", "100%")],
    ),
    "population": MapMode(
        "population",
        "Население",
        lambda p: ramp([(200, "#2f3339"), (500, "#6b5f3c"), (800, "#d8b64a")], p.population),
        [("#2f3339", "мало"), ("#6b5f3c", "средне"), ("#d8b64a", "много")],
    ),
}


# --- загрузка -------------------------------------------------------------


class World:
    """Состояние всех провинций, прочитанное из provinces.lua."""

    def __init__(self, provinces: list[dict]) -> None:
        self.order = [p["name"] for p in provinces]
        self.by_name = {p["name"]: ProvinceState(p) for p in provinces}

    @classmethod
    def from_lua(cls, path: str) -> "World":
        data = luadata.load(path)
        if not isinstance(data, list):
            raise ValueError(f"{path}: ожидался массив провинций")
        return cls(data)

    def __iter__(self):
        return (self.by_name[n] for n in self.order)

    def __len__(self) -> int:
        return len(self.order)

    def __getitem__(self, name: str) -> ProvinceState:
        return self.by_name[name]

    def __contains__(self, name: str) -> bool:
        return name in self.by_name
