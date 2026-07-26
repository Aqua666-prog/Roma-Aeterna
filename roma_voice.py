#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ROMA AETERNA — надёжное неблокирующее воспроизведение готовой озвучки.

Поддерживаются:
    data/quotes/audio_full/<id>.mp3|wav
    audio/tech/<id>.mp3|wav
    audio/great_people/<id>.mp3|wav
    audio/world_wonders/<id>.mp3|wav
    data/quotes/audio/<category>/<id>.mp3|wav

Главное отличие этой версии: запуск плеера проверяется. Игра больше не считает
озвучку успешной, если termux-media-player/mpv/ffplay мгновенно завершились с
ошибкой. При отказе одного backend автоматически пробуется следующий.
"""
from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Final

_AUDIO_DIRS: Final[dict[str, str]] = {
    "tech": "tech",
    "technology": "tech",
    "technologies": "tech",
    "great_people": "great_people",
    "great_person": "great_people",
    "people": "great_people",
    "world_wonders": "world_wonders",
    "world_wonder": "world_wonders",
    "wonders": "world_wonders",
    "wonder": "world_wonders",
}

_BASE_DIR = Path(__file__).resolve().parent
_LOCK = threading.RLock()
_PROCESS: subprocess.Popen | None = None
_ACTIVE_BACKEND: str | None = None
_TEMP_ALIAS: Path | None = None

_LAST_ERROR = ""
_LAST_BACKEND = ""
_LAST_PATH = ""
_LAST_COMMAND: list[str] = []


def _set_last(*, error: str = "", backend: str = "", path: Path | None = None,
              command: list[str] | None = None) -> None:
    global _LAST_ERROR, _LAST_BACKEND, _LAST_PATH, _LAST_COMMAND
    _LAST_ERROR = str(error or "")
    _LAST_BACKEND = str(backend or "")
    _LAST_PATH = str(path) if path is not None else ""
    _LAST_COMMAND = list(command or [])


def last_error() -> str:
    return _LAST_ERROR


def _safe_id(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    return "".join(ch for ch in raw if ch.isalnum() or ch in {"_", "-"})


def _root_candidates() -> list[tuple[Path, bool]]:
    """(каталог, flat): flat=True => <id>.mp3/wav лежит прямо в каталоге."""
    rows: list[tuple[Path, bool]] = []

    env = os.environ.get("ROMA_AUDIO_ROOT", "").strip()
    if env:
        p = Path(env).expanduser()
        rows += [(p, True), (p / "audio_full", True), (p / "audio", False)]

    bases = [_BASE_DIR]
    try:
        cwd = Path.cwd().resolve()
        if cwd != _BASE_DIR:
            bases.append(cwd)
    except OSError:
        pass
    if _BASE_DIR.parent != _BASE_DIR:
        bases.append(_BASE_DIR.parent)

    for base in bases:
        rows += [
            (base / "data" / "quotes" / "audio_full", True),
            (base / "audio", False),
            (base / "data" / "quotes" / "audio", False),
        ]

    # Если патч распаковали в подпапку рядом со старой игрой — подхватим аудио
    # из соседнего каталога без рекурсивного обхода всей библиотеки.
    parent = _BASE_DIR.parent
    try:
        for child in parent.iterdir():
            if child.is_dir() and child != _BASE_DIR:
                rows += [
                    (child / "data" / "quotes" / "audio_full", True),
                    (child / "audio", False),
                ]
    except OSError:
        pass

    out: list[tuple[Path, bool]] = []
    seen: set[tuple[str, bool]] = set()
    for path, flat in rows:
        try:
            key = str(path.resolve())
        except OSError:
            key = str(path)
        marker = (key, flat)
        if marker not in seen:
            seen.add(marker)
            out.append((path, flat))
    return out


def _voiceover_candidates(category: str, entry_id: object) -> list[Path]:
    safe_id = _safe_id(entry_id)
    if not safe_id:
        return []
    folder = _AUDIO_DIRS.get(str(category or "").strip().lower())

    candidates: list[Path] = []
    for root, flat in _root_candidates():
        if flat:
            base = root
        else:
            if not folder:
                continue
            base = root / folder
        candidates += [base / f"{safe_id}.mp3", base / f"{safe_id}.wav"]
    return candidates


def voiceover_path(category: str, entry_id: object) -> Path | None:
    candidates = _voiceover_candidates(category, entry_id)
    for path in candidates:
        try:
            if path.is_file() and path.stat().st_size > 44:
                return path.resolve()
        except OSError:
            continue
    return candidates[0] if candidates else None


def _actual_audio_suffix(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            head = handle.read(16)
    except OSError:
        return path.suffix.lower()

    if head.startswith(b"RIFF") and head[8:12] == b"WAVE":
        return ".wav"
    if head.startswith(b"ID3"):
        return ".mp3"
    if len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0:
        return ".mp3"
    return path.suffix.lower()


def _termux_safe_path(path: Path) -> Path:
    """Делает один реальный alias с правильным расширением для Android MediaPlayer."""
    global _TEMP_ALIAS
    actual = _actual_audio_suffix(path)
    if not actual or actual == path.suffix.lower():
        return path

    cache = _BASE_DIR / ".roma_audio_cache"
    try:
        cache.mkdir(parents=True, exist_ok=True)

        if _TEMP_ALIAS and _TEMP_ALIAS.exists():
            try:
                _TEMP_ALIAS.unlink()
            except OSError:
                pass

        alias = cache / f"voice_current{actual}"
        try:
            alias.unlink(missing_ok=True)
        except OSError:
            pass

        try:
            os.link(path, alias)
        except OSError:
            shutil.copyfile(path, alias)

        _TEMP_ALIAS = alias
        return alias
    except OSError:
        return path


def _available_backends() -> list[str]:
    rows: list[str] = []
    if os.name == "nt":
        try:
            import winsound  # noqa: F401
            rows.append("winsound")
        except ImportError:
            pass

    # mpv/ffplay лучше переживают старые WAV, ошибочно названные *.mp3.
    for name in ("mpv", "ffplay", "termux-media-player", "paplay", "aplay", "play", "afplay"):
        if shutil.which(name):
            rows.append(name)
    return rows


def available_backend() -> str | None:
    rows = _available_backends()
    return rows[0] if rows else None


def _command_for(backend: str, path: Path, volume: int) -> list[str] | None:
    volume = max(0, min(100, int(volume)))
    if backend == "termux-media-player":
        return ["termux-media-player", "play", str(path)]
    if backend == "mpv":
        return ["mpv", "--no-video", "--really-quiet", "--no-terminal",
                f"--volume={volume}", str(path)]
    if backend == "ffplay":
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "error",
                "-volume", str(volume), str(path)]
    if backend == "paplay":
        return ["paplay", f"--volume={int(round(volume / 100 * 65536))}", str(path)]
    if backend == "aplay":
        return ["aplay", "-q", str(path)]
    if backend == "play":
        return ["play", "-q", str(path), "vol", f"{volume / 100:.2f}"]
    if backend == "afplay":
        return ["afplay", "-v", f"{volume / 100:.2f}", str(path)]
    return None


def stop_voiceover() -> None:
    global _PROCESS, _ACTIVE_BACKEND
    with _LOCK:
        backend = _ACTIVE_BACKEND

        if backend == "winsound":
            try:
                import winsound
                winsound.PlaySound(None, 0)
            except Exception:
                pass

        if backend == "termux-media-player" and shutil.which("termux-media-player"):
            try:
                subprocess.run(
                    ["termux-media-player", "stop"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=3,
                    check=False,
                )
            except Exception:
                pass

        proc = _PROCESS
        _PROCESS = None
        _ACTIVE_BACKEND = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def _start_backend(backend: str, path: Path, volume: int) -> tuple[bool, str]:
    global _PROCESS, _ACTIVE_BACKEND

    if backend == "winsound":
        try:
            import winsound
            if _actual_audio_suffix(path) != ".wav":
                return False, "winsound: файл не WAV"
            winsound.PlaySound(
                str(path),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
            _ACTIVE_BACKEND = backend
            _set_last(backend=backend, path=path)
            return True, ""
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"

    playback_path = _termux_safe_path(path) if backend == "termux-media-player" else path
    command = _command_for(backend, playback_path, volume)
    if not command:
        return False, "команда запуска не создана"

    if backend == "termux-media-player":
        try:
            result = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=6,
                check=False,
            )
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"

        if result.returncode == 0:
            _ACTIVE_BACKEND = backend
            _set_last(backend=backend, path=playback_path, command=command)
            return True, ""

        msg = (result.stderr or result.stdout or f"код {result.returncode}").strip()
        return False, msg

    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=(os.name != "nt"),
        )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return False, f"{type(exc).__name__}: {exc}"

    time.sleep(0.18)
    rc = proc.poll()
    if rc is not None and rc != 0:
        return False, f"процесс завершился сразу, код {rc}"

    _PROCESS = proc
    _ACTIVE_BACKEND = backend
    _set_last(backend=backend, path=playback_path, command=command)
    return True, ""


def play_voiceover(
    category: str,
    entry_id: object,
    *,
    enabled: bool = True,
    volume: int = 85,
    interrupt: bool = True,
) -> bool:
    """True возвращается только после проверенного успешного запуска backend."""
    global _PROCESS

    if not enabled:
        _set_last(error="озвучка отключена настройкой")
        return False

    path = voiceover_path(category, entry_id)
    if path is None:
        _set_last(error=f"неизвестная категория: {category!r}")
        return False

    try:
        if not path.is_file() or path.stat().st_size <= 44:
            _set_last(error=f"аудиофайл не найден: {path}", path=path)
            return False
    except OSError as exc:
        _set_last(error=f"ошибка чтения аудиофайла: {exc}", path=path)
        return False

    backends = _available_backends()
    if not backends:
        _set_last(error="не найден аудиоплеер: mpv, ffplay или Termux:API", path=path)
        return False

    with _LOCK:
        if interrupt:
            stop_voiceover()

        errors: list[str] = []
        for backend in backends:
            ok, error = _start_backend(backend, path, volume)
            if ok:
                return True
            errors.append(f"{backend}: {error}")

        _PROCESS = None
        _set_last(error="; ".join(errors), path=path)
        return False


def diagnostics() -> dict[str, object]:
    roots = _root_candidates()
    existing_roots: list[str] = []
    flat_files: set[str] = set()
    cat_files = {"tech": set(), "great_people": set(), "world_wonders": set()}

    for root, flat in roots:
        try:
            if not root.is_dir():
                continue
            existing_roots.append(str(root.resolve()))
            if flat:
                for pat in ("*.mp3", "*.wav"):
                    flat_files.update(p.name for p in root.glob(pat))
            else:
                for folder in cat_files:
                    d = root / folder
                    if d.is_dir():
                        for pat in ("*.mp3", "*.wav"):
                            cat_files[folder].update(p.name for p in d.glob(pat))
        except OSError:
            continue

    return {
        "base_dir": str(_BASE_DIR),
        "audio_roots": existing_roots,
        "audio_root_exists": bool(existing_roots),
        "backends": _available_backends(),
        "backend": available_backend(),
        "audio_full_files": len(flat_files),
        "tech_files": len(cat_files["tech"]) + len(flat_files),
        "great_people_files": len(cat_files["great_people"]) + len(flat_files),
        "world_wonders_files": len(cat_files["world_wonders"]) + len(flat_files),
        "last_backend": _LAST_BACKEND,
        "last_path": _LAST_PATH,
        "last_error": _LAST_ERROR,
        "last_command": list(_LAST_COMMAND),
    }


def _cli(argv: list[str]) -> int:
    import json

    category = argv[1] if len(argv) > 1 else "tech"
    entry_id = argv[2] if len(argv) > 2 else "admiralty"

    print(json.dumps(diagnostics(), ensure_ascii=False, indent=2))
    path = voiceover_path(category, entry_id)
    print(f"\nФайл: {path}")
    if path and path.is_file():
        print(f"Формат: {_actual_audio_suffix(path)} | размер: {path.stat().st_size}")
    print(f"Запуск: {category}/{entry_id}")

    ok = play_voiceover(category, entry_id)
    print("Результат:", "OK" if ok else "FAIL")
    if not ok:
        print("Причина:", last_error())
        return 1
    return 0


atexit.register(stop_voiceover)

__all__ = [
    "available_backend",
    "diagnostics",
    "last_error",
    "play_voiceover",
    "stop_voiceover",
    "voiceover_path",
]

if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv))
