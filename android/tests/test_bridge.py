"""Tests for the Android bridge and source engine initialization."""
import importlib.util
import json
from pathlib import Path
import tempfile
import sys
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = ROOT / "android/app/src/main/python/roma_android_bridge.py"
sys.path.insert(0, str(BRIDGE.parent))
spec = importlib.util.spec_from_file_location("roma_android_bridge", BRIDGE)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class Player:
    def to_dict(self):
        return {"name": "Roma", "gold": 200, "turn": 1}


class BridgeTest(unittest.TestCase):
    def make_session(self, storage):
        # Test queues/save independently of the real engine worker.
        from unittest.mock import patch
        with patch.object(bridge.Session, "run", lambda _: None):
            return bridge.Session(ROOT, storage)

    def test_choice_rejects_stale_and_duplicate_replies(self):
        with tempfile.TemporaryDirectory() as storage:
            session = self.make_session(storage)
            answers = []
            thread = threading.Thread(target=lambda: answers.append(session.choice("?", ["Y", "N"])), daemon=True)
            thread.start()
            for _ in range(100):
                p = json.loads(session.snapshot())["prompt"]
                if p:
                    break
                time.sleep(0.01)
            self.assertIsNotNone(p)
            self.assertFalse(session.reply(p["id"] + 1, "Y"))
            self.assertFalse(session.reply(p["id"], "X"))
            self.assertTrue(session.reply(p["id"], "y"))
            self.assertFalse(session.reply(p["id"], "N"))
            thread.join(2)
            self.assertEqual(answers, ["Y"])

    def test_new_save_schema_and_atomic_write(self):
        with tempfile.TemporaryDirectory() as storage:
            session = self.make_session(storage)
            self.assertTrue(session.save(Player()))
            payload = json.loads(session.save_path.read_text(encoding="utf-8"))
            self.assertEqual(payload, {"schema": 1, "player": Player().to_dict()})
            self.assertFalse(session.save_path.with_suffix(".tmp").exists())
            self.assertTrue(json.loads(session.snapshot())["hasSave"])

    def test_ansi_cleanup(self):
        self.assertEqual(bridge.plain("\x1b[31mRoma\x1b[0m"), "Roma")

    def test_one_command_at_a_time(self):
        with tempfile.TemporaryDirectory() as storage:
            session = self.make_session(storage)
            session.update(phase="home")
            self.assertFalse(session.submit("4"))
            self.assertTrue(session.submit("new"))
            self.assertFalse(session.submit("new"))
            self.assertEqual(session.commands.get_nowait(), "new")

    def test_original_engine_initializes(self):
        # Uses the real project, not a mock. No save is imported or modified.
        with tempfile.TemporaryDirectory() as storage:
            session = self.make_session(storage)
            session.prepare()
            self.assertEqual(len(session.game.TECH_TREE), 100)
            self.assertTrue(session.game.PROVINCES_DATA)
            for name in ("WORLD_REGIONS", "ADVANCED_ECONOMY", "ARMY_GROUPS", "DYNASTIES", "CIVIL_WARS"):
                self.assertIsNotNone(getattr(session.game, name), name)
            self.assertEqual(session.game.MAP_ENGINE_MODE, "classic")
            from roma_android_atlas import build_map
            game = session.game
            p = game.Player("Roma", "optimates", "normal")
            p.provinces.append(game.captured_province_copy("Latium"))
            game.ensure_all_states(p)
            atlas = build_map(game, p)
            self.assertEqual(len(atlas["regions"]), 44)
            self.assertGreater(atlas["height"], 0)
            self.assertIn("control", {m["key"] for m in atlas["modes"]})
            latium = next(row for row in atlas["regions"] if row["name"] == "Latium")
            self.assertEqual(len(latium["cities"]), 15)
            self.assertGreater(latium["captured"], 0)
            self.assertTrue(latium["path"].startswith("M"))


if __name__ == "__main__":
    unittest.main()
