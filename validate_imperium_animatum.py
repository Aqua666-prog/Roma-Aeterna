#!/usr/bin/env python3
from __future__ import annotations

import base64
import importlib.util
import re
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GAME = ROOT / "roma_aeterna.py"
MAP = ROOT / "roma_map_asciimatics.py"
PROVINCES = ROOT / "provinces.lua"


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location("_roma_map_asciimatics_validation", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def main() -> int:
    errors: list[str] = []
    for path in (GAME, MAP, PROVINCES):
        if not path.is_file():
            errors.append(f"нет файла {path.name}")
    if errors:
        print("\n".join(errors)); return 1

    for path in (GAME, MAP):
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except SyntaxError as exc:
            errors.append(f"{path.name}: SyntaxError {exc.lineno}: {exc.msg}")

    game_source = GAME.read_text(encoding="utf-8")
    map_source = MAP.read_text(encoding="utf-8")
    match = re.search(r'^_EMBEDDED_ASCIIMATICS_MAP = "([^"]*)"$', game_source, re.M)
    if not match:
        errors.append("нет _EMBEDDED_ASCIIMATICS_MAP")
    else:
        restored = zlib.decompress(base64.b64decode(match.group(1))).decode("utf-8")
        if restored != map_source:
            errors.append("embedded Asciimatics source не совпадает с отдельным файлом")

    if '"roma_map_asciimatics": ("ASCIIMATICS_MAP_AVAILABLE", "run_asciimatics_map")' not in game_source:
        errors.append("нет контракта embedded loader")
    if "prefer_asciimatics = mobile_console_ui_active()" not in game_source:
        errors.append("мобильный dispatch не выбирает Asciimatics")
    if "SAVE_CRYPTO_KEY_VERSION = \"roma-save-portable-v2\"" not in game_source:
        errors.append("стабильный ключ сейва потерян")

    module = load_module(MAP)
    lua_names = re.findall(r'^        name = "([^"]+)",$', PROVINCES.read_text(encoding="utf-8"), re.M)
    map_names = [name for theatre in module.THEATRES for name in theatre["provinces"]]
    if set(lua_names) != set(map_names) or len(lua_names) != len(map_names):
        missing = sorted(set(lua_names) - set(map_names))
        extra = sorted(set(map_names) - set(lua_names))
        errors.append(f"география не синхронизирована: missing={missing}, extra={extra}")
    for theatre in module.THEATRES:
        layout = module.THEATRE_POS.get(theatre["id"], {})
        missing = sorted(set(theatre["provinces"]) - set(layout))
        if missing:
            errors.append(f"{theatre['id']}: нет координат {missing}")

    class Player:
        year = 702; turn = 3; gold = 223; grain = 494
        provinces = [{"name": "Latium"}, {"name": "Campania"}]
        legions = []
        enemy_armies = [{"name": "Hostes", "province": "Etruria", "strength": 50, "morale": 70}]
        enemy_ai_sieges = []
        annals_state = {"history": [{"summary": "Враг замечен у границы."}]}
        barbarian_world = {"frontiers": {"rhein": {"pressure": 62}}, "camps": [{}], "migrations": []}

    definitions = [
        {"name": name, "neighbors": [], "cities": [{"name": name + " City", "population": 10}]}
        for name in map_names
    ]
    ctx = {"GAME_VERSION": "TEST", "PROVINCES_DATA": definitions}
    session = module.MapSession(Player(), ctx)

    class FakeScreen:
        width = 72; height = 42
        def clear(self): pass
        def clear_buffer(self, *args, **kwargs): pass
        def print_at(self, text, x, y, *args):
            assert 0 <= x < self.width, (x, y, text)
            assert 0 <= y < self.height, (x, y, text)

    fake = FakeScreen()
    module._draw(fake, session)
    session.key(ord("1")); assert session.view == "theatre"
    module._draw(fake, session)
    session.key(ord("2")); assert session.view == "province" and session.province_index == 1
    module._draw(fake, session)
    session.key(ord("T")); assert session.mode == "military"
    snapshot = module.render_text_snapshot(Player(), ctx)
    if "Италия" not in snapshot or "HOSTES" not in snapshot:
        errors.append("текстовый snapshot неполон")

    if errors:
        print("VALIDATION FAILED")
        for item in errors:
            print(" -", item)
        return 1
    print("VALIDATION OK")
    print(f" provinces: {len(lua_names)}")
    print(f" embedded source: {len(map_source)} chars")
    print(" keyboard navigation: OK")
    print(" 72x42 mobile render: OK")
    print(" save crypto key: stable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
