"""Android alpha bridge: one engine worker, structured prompts, fresh save format.

No simulation rules are reimplemented. The legacy menu presentation is temporary.
Only the engine worker may mutate Player. The UI polls immutable JSON snapshots.
"""
import builtins
import contextlib
import importlib
import io
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import traceback

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_SAVE_SCHEMA = 1

def plain(value):
    return _ANSI.sub("", str(value))

class Output(io.TextIOBase):
    def __init__(self, session):
        self.session = session

    def write(self, text):
        self.session.append(text)
        return len(text)

    def flush(self):
        pass

class Session:
    def __init__(self, runtime_dir, storage_dir):
        self.runtime = Path(runtime_dir).resolve()
        self.storage = Path(storage_dir).resolve()
        self.storage.mkdir(parents=True, exist_ok=True)
        self.save_path = self.storage / "campaign-v1.json"
        self.commands = queue.Queue()
        self.answers = queue.Queue()
        self.lock = threading.RLock()
        self.state = {"phase": "loading", "output": "", "prompt": None,
                      "player": None, "sections": [], "error": None,
                      "hasSave": self.save_path.is_file()}
        self.sequence = 0
        self.player = None
        self.game = None
        self.worker = threading.Thread(target=self.run, name="roma-engine", daemon=True)
        self.worker.start()

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)

    def append(self, text):
        with self.lock:
            self.state["output"] = (self.state["output"] + plain(text))[-120000:]

    def clear(self):
        # Keep the current action's history (including intermediate turn decisions).
        self.append("\n")

    def snapshot(self):
        with self.lock:
            return json.dumps(self.state, ensure_ascii=False)

    def submit(self, command):
        with self.lock:
            if self.state["phase"] not in ("ready", "home"):
                return False
            if self.state["phase"] == "home" and command not in ("new", "continue"):
                return False
            if self.state["phase"] == "ready" and command in ("new", "continue"):
                return False
            self.state.update(phase="busy", output="", error=None)
            self.commands.put(command)
            return True

    def reply(self, request_id, value):
        with self.lock:
            prompt = self.state["prompt"]
            if self.state["phase"] != "prompt" or not prompt or prompt["id"] != request_id:
                return False
            if prompt["kind"] == "choice":
                value = value.strip().upper()
                if value not in prompt["options"]:
                    return False
            self.state.update(phase="busy", prompt=None)
            self.answers.put(value)
            return True

    def ask(self, prompt, options=None, kind="text"):
        with self.lock:
            self.sequence += 1
            self.state.update(phase="prompt", prompt={
                "id": self.sequence, "label": plain(prompt), "kind": kind,
                "options": list(options or [])})
        return self.answers.get()

    def input(self, prompt=""):
        return self.ask(prompt, kind="text" if str(prompt).strip() else "continue")

    def choice(self, prompt, valid_options):
        options = sorted({str(v).strip().upper() for v in valid_options if str(v).strip()},
                         key=lambda v: (len(v), v))
        if not options:
            raise ValueError("Empty choice")
        return self.ask(prompt, options, "choice")

    def pause(self, msg="Нажмите, чтобы продолжить"):
        self.ask(msg, kind="continue")

    def save(self, player, filename=None, *, autosave=False):
        # New Android-only format; no desktop encryption/migration requirement.
        payload = {"schema": _SAVE_SCHEMA, "player": player.to_dict()}
        tmp = self.save_path.with_suffix(".tmp")
        try:
            with tmp.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.save_path)
        finally:
            tmp.unlink(missing_ok=True)
        self.update(hasSave=True)
        return True

    def load(self, filename=None):
        with self.save_path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        if payload.get("schema") != _SAVE_SCHEMA or not isinstance(payload.get("player"), dict):
            raise ValueError("Unsupported Android save format")
        return self.game.Player.from_dict(payload["player"])

    def publish_player(self):
        p = self.player
        sections = []
        for section in self.game._main_menu_sections_v2257():
            items = [{"key": item.key, "title": item.title, "hint": item.hint}
                     for item in section.items if item.key not in ("U", "Q")]
            if items:
                sections.append({"title": section.title, "items": items})
        # The source dispatcher also supports these modules without visible main-menu entries.
        sections.append({"title": "Военное дело", "items": [
            {"key": "F", "title": "Флот", "hint": "Mare Nostrum"},
            {"key": "A", "title": "Ауксилия", "hint": "Провинциальные войска"},
            {"key": "T", "title": "Артиллерия", "hint": "Осадный арсенал"},
            {"key": "B", "title": "Варвары", "hint": "Племена и конфедерации"},
            {"key": "Z", "title": "Разведка", "hint": "Вражеский штаб"}]})
        fields = ("name", "year", "turn", "gold", "grain", "glory",
                  "senate_rep", "people_rep", "morale", "unrest", "faith")
        summary = {k: getattr(p, k, None) for k in fields}
        from roma_android_atlas import build_map
        try:
            atlas = build_map(self.game, p)
            map_error = None
        except Exception as exc:
            atlas = None
            map_error = str(exc)
        self.update(phase="ready", player=summary, sections=sections, prompt=None,
                    atlas=atlas, mapError=map_error)

    @contextlib.contextmanager
    def engine_io(self):
        # Legacy modules call builtin input directly. Route only the worker's input.
        original = builtins.input
        worker = threading.get_ident()
        def route(prompt=""):
            if threading.get_ident() == worker:
                return self.input(prompt)
            return original(prompt)
        builtins.input = route
        try:
            with contextlib.redirect_stdout(Output(self)):
                yield
        finally:
            builtins.input = original

    def prepare(self):
        sys.path.insert(0, str(self.runtime))
        g = importlib.import_module("roma_aeterna")
        self.game = g
        g.RICH_AVAILABLE = False
        g.UI_RUNTIME_MODE = "classic"
        g.MAP_ENGINE_MODE = "classic"
        g.clear = self.clear
        g.pause = self.pause
        g.rui_pause = self.pause
        g.read_choice = self.choice
        g.save_game = self.save
        g.load_game = self.load
        # The old title screen is reused only for its full character creation flow.
        g.SAVE_FILE = str(self.save_path)
        g.setup_logging(log_file=str(self.storage / "engine.log"))
        g.init_runtime_settings(str(self.storage / "settings.json"))
        g.load_lua_content_mods(strict=True)
        g.load_technology_content(strict=True)
        g.load_external_quote_files(strict=True)
        g.validate_technology_quote_sync(strict=True)

    def new_campaign(self):
        # Never destroy the existing save until a new character is fully created.
        g = self.game
        original_path = g.SAVE_FILE
        try:
            g.SAVE_FILE = str(self.storage / ".new-campaign-placeholder")
            p = g.title_screen()
        finally:
            g.SAVE_FILE = original_path
        return p

    def run(self):
        try:
            with self.engine_io():
                self.prepare()
            self.update(phase="home", output="")
        except Exception:
            self.update(phase="fatal", error=traceback.format_exc(), prompt=None)
            return
        while True:
            command = self.commands.get()
            try:
                with self.engine_io():
                    if command == "new":
                        self.player = self.new_campaign()
                    elif command == "continue":
                        self.player = self.load()
                    else:
                        g = self.game
                        allowed = {item["key"] for s in self.state["sections"] for item in s["items"]}
                        if command not in allowed:
                            raise ValueError("Unknown command")
                        if command != "S":
                            g.ensure_all_states(self.player)
                            if not g.dispatch_main_choice(self.player, command):
                                self.update(phase="finished", prompt=None)
                                continue
                    self.game.ensure_all_states(self.player)
                    self.game.anticheat_validate_player(self.player, "android")
                    self.save(self.player)
                    self.publish_player()
            except (Exception, SystemExit):
                # Stop instead of quietly saving a partially executed failing turn.
                self.update(phase="fatal", error=traceback.format_exc(), prompt=None)

_session = None
_session_lock = threading.Lock()

def start(runtime_dir, storage_dir):
    global _session
    with _session_lock:
        if _session is None:
            _session = Session(runtime_dir, storage_dir)
    return _session.snapshot()

def poll():
    return _session.snapshot()

def submit(command):
    return _session.submit(command)

def reply(request_id, value):
    return _session.reply(int(request_id), str(value))
