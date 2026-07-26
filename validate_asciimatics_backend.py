#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static + simulated validation for ROMA AETERNA Asciimatics map backend."""
from __future__ import annotations

import ast
import base64
import importlib.util
import re
import sys
import types
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MAIN = ROOT / "roma_aeterna.py"
MAP = ROOT / "roma_map_asciimatics.py"


def ok(text: str) -> None:
    print(f"[OK] {text}")


def fail(text: str) -> None:
    raise AssertionError(text)


def compile_file(path: Path) -> str:
    source = path.read_text(encoding="utf-8")
    compile(source, str(path), "exec")
    ast.parse(source, filename=str(path))
    ok(f"syntax: {path.name}")
    return source


def install_fake_asciimatics() -> tuple[type, type, type]:
    pkg = types.ModuleType("asciimatics")
    pkg.__version__ = "1.15.0-validator"
    sys.modules["asciimatics"] = pkg

    effects = types.ModuleType("asciimatics.effects")
    class Effect:
        def __init__(self, screen):
            self.screen = screen
    effects.Effect = Effect
    sys.modules["asciimatics.effects"] = effects

    event = types.ModuleType("asciimatics.event")
    class KeyboardEvent:
        def __init__(self, key_code):
            self.key_code = key_code
    class MouseEvent:
        LEFT_CLICK = 1
        DOUBLE_CLICK = 2
        def __init__(self, x=0, y=0, buttons=0):
            self.x, self.y, self.buttons = x, y, buttons
    event.KeyboardEvent = KeyboardEvent
    event.MouseEvent = MouseEvent
    sys.modules["asciimatics.event"] = event

    exceptions = types.ModuleType("asciimatics.exceptions")
    class ResizeScreenError(Exception):
        pass
    class StopApplication(Exception):
        pass
    exceptions.ResizeScreenError = ResizeScreenError
    exceptions.StopApplication = StopApplication
    sys.modules["asciimatics.exceptions"] = exceptions

    scene = types.ModuleType("asciimatics.scene")
    class Scene:
        def __init__(self, effects_, duration, *args, **kwargs):
            self.effects = effects_
            self.duration = duration
            self.name = kwargs.get("name")
    scene.Scene = Scene
    sys.modules["asciimatics.scene"] = scene

    screen_mod = types.ModuleType("asciimatics.screen")
    class Screen:
        COLOUR_BLACK = 0; COLOUR_RED = 1; COLOUR_GREEN = 2; COLOUR_YELLOW = 3
        COLOUR_BLUE = 4; COLOUR_MAGENTA = 5; COLOUR_CYAN = 6; COLOUR_WHITE = 7
        A_NORMAL = 0; A_BOLD = 1; A_REVERSE = 2
        KEY_UP = -1; KEY_DOWN = -2; KEY_LEFT = -3; KEY_RIGHT = -4
        KEY_PAGE_UP = -5; KEY_PAGE_DOWN = -6
        events: list[object] = []
        last_screen = None

        def __init__(self, width=72, height=42):
            self.width, self.height = width, height
            self.buffer = [[" "] * width for _ in range(height)]
            Screen.last_screen = self

        def print_at(self, text, x, y, *args, **kwargs):
            if not 0 <= y < self.height:
                return
            for i, ch in enumerate(str(text)):
                if 0 <= x + i < self.width:
                    self.buffer[y][x + i] = ch

        def clear_buffer(self, *args, **kwargs):
            self.buffer = [[" "] * self.width for _ in range(self.height)]

        def clear(self):
            self.clear_buffer()

        def play(self, scenes, **kwargs):
            for scene_ in scenes:
                for effect_ in scene_.effects:
                    effect_._update(0)
                    try:
                        for item in list(Screen.events):
                            effect_.process_event(item)
                            effect_._update(1)
                    except StopApplication:
                        return

        @classmethod
        def wrapper(cls, func, arguments=None, **kwargs):
            return func(cls(), *(arguments or []))

        def text(self) -> str:
            return "\n".join("".join(row).rstrip() for row in self.buffer)

    screen_mod.Screen = Screen
    sys.modules["asciimatics.screen"] = screen_mod
    return Screen, KeyboardEvent, StopApplication


def load_map_module():
    spec = importlib.util.spec_from_file_location("roma_map_asciimatics_validator", MAP)
    if spec is None or spec.loader is None:
        fail("cannot create module spec")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    main_source = compile_file(MAIN)
    map_source = compile_file(MAP)

    if "from textual" in map_source or "import textual" in map_source:
        fail("Asciimatics map imports Textual")
    ok("map has no Textual dependency")

    match = re.search(r'^_EMBEDDED_ASCIIMATICS_MAP = "([^"]*)"$', main_source, re.M)
    if not match:
        fail("embedded Asciimatics constant missing")
    embedded = zlib.decompress(base64.b64decode(match.group(1))).decode("utf-8")
    if embedded != map_source:
        fail("embedded map differs from roma_map_asciimatics.py")
    ok("embedded map is byte-identical")

    required_main = (
        '"roma_map_asciimatics": ("ASCIIMATICS_MAP_AVAILABLE", "run_asciimatics_map")',
        'map_choice = run_selected_map(player)',
        'UI_RUNTIME_MODE == "desktop" and roma_textual_menu',
        'MAP_ENGINE_MODE = "asciimatics"',
        'SAVE_KEY_VERSION = "roma-aeterna-portable-save-v3"',
    )
    for token in required_main:
        if token not in main_source:
            fail(f"main integration token missing: {token}")
    ok("main routes mobile map through the selected backend")
    ok("mobile menu cannot silently launch Textual")
    ok("stable save-key context is present")

    Screen, KeyboardEvent, StopApplication = install_fake_asciimatics()
    module = load_map_module()
    if not module.ASCIIMATICS_MAP_AVAILABLE:
        fail("fake Asciimatics backend was not detected")

    class Player:
        year = 702; turn = 3; gold = 223; grain = 494; glory = 105; faith = 0
        provinces = [{"name": "Latium"}, {"name": "Campania"}]
        legions = []
        enemy_armies = [{"province": "Etruria", "name": "Etrusci", "strength": 20, "morale": 60}]
        enemy_ai_sieges = []
        barbarian_world = {}
        annals_state = {}
        economy_state = {}

    state = module.MapSession(Player(), {"PROVINCES_DATA": []})
    state.key(ord("1"))
    if state.view != "theatre":
        fail("numeric theatre navigation failed")
    state.key(ord("1"))
    if state.view != "province":
        fail("numeric province navigation failed")
    state.key(ord("3"))
    if state.tab != 2:
        fail("province tab selection failed")
    try:
        state.key(ord("L"))
    except StopApplication:
        pass
    if state.result != "2":
        fail("province-to-army routing failed")
    ok("raw keyboard routing works without Input or Enter")

    Screen.events = [KeyboardEvent(ord("1")), KeyboardEvent(ord("1")), KeyboardEvent(ord("Q"))]
    result = module.run_asciimatics_map(Player(), {"PROVINCES_DATA": [], "GAME_VERSION": "validator"})
    if result is not None or module.LAST_RUNTIME_ERROR:
        fail(f"simulated run failed: result={result!r}, error={module.LAST_RUNTIME_ERROR!r}")
    rendered = Screen.last_screen.text()
    if "IMPERIVM ANIMATVM · ASCIIMATICS" not in rendered:
        fail("distinctive Asciimatics runtime banner not rendered")
    if "Команда карты" in rendered:
        fail("Textual Input leaked into Asciimatics screen")
    ok("simulated 72x42 Screen/Scene/Effect cycle passed")
    ok("runtime banner proves which backend is active")

    print("\nALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
