"""Локальный мост Android/браузер ↔ Python для Tabula Provinciarum.

Модуль поднимает HTTP-сервер только на 127.0.0.1, отдаёт готовую HTML/SVG
карту и принимает подтверждённый пользователем выбор провинции обратно в игру.
Внешних зависимостей нет: только стандартная библиотека Python.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Iterable
from urllib.parse import urlparse

__all__ = [
    "MapBridgeSession",
    "launch_url",
    "bring_termux_to_front",
    "run_mobile_map",
]


_BRIDGE_STYLE = r"""
<style id="roma-python-bridge-style">
  #roma-python-bridge-back {
    margin-left:auto; font:inherit; font-size:12px; letter-spacing:.10em;
    text-transform:uppercase; color:var(--ink); background:#2a0d16;
    border:1px solid var(--gold-dim); padding:6px 10px; border-radius:3px;
    cursor:pointer; white-space:nowrap;
  }
  #roma-python-bridge-back:active { transform:translateY(1px); }
  #roma-python-bridge-open {
    width:100%; margin:18px 0 4px; padding:12px 14px;
    font:inherit; font-size:13px; letter-spacing:.11em; text-transform:uppercase;
    color:#180d10; background:var(--gold); border:1px solid var(--gold);
    border-radius:4px; cursor:pointer; font-weight:bold;
  }
  #roma-python-bridge-open:disabled { opacity:.55; cursor:default; }
  #roma-python-bridge-toast {
    position:fixed; z-index:10000; left:50%; bottom:18px; transform:translate(-50%,18px);
    width:min(92vw,560px); padding:11px 14px; border:1px solid var(--gold-dim);
    border-radius:4px; background:rgba(8,17,26,.96); color:var(--ink);
    text-align:center; font:13px/1.35 ui-monospace,"DejaVu Sans Mono",monospace;
    opacity:0; pointer-events:none; transition:opacity .16s, transform .16s;
    box-shadow:0 8px 28px rgba(0,0,0,.45);
  }
  #roma-python-bridge-toast.show { opacity:1; transform:translate(-50%,0); }
  @media (max-width:820px) {
    header { align-items:center; gap:8px; }
    #roma-python-bridge-back { order:3; margin-left:0; }
    #roma-python-bridge-toast { bottom:10px; }
  }
</style>
"""


def _bridge_script(token: str) -> str:
    token_js = json.dumps(token)
    return rf"""
<script id="roma-python-bridge-script">
(() => {{
  'use strict';
  const TOKEN = {token_js};
  const panel = document.getElementById('panel');
  const header = document.querySelector('header');
  let currentProvince = null;
  let finished = false;

  const toast = document.createElement('div');
  toast.id = 'roma-python-bridge-toast';
  document.body.appendChild(toast);

  function say(text, sticky=false) {{
    toast.textContent = text;
    toast.classList.add('show');
    if (!sticky) setTimeout(() => toast.classList.remove('show'), 2600);
  }}

  async function post(path, payload={{}}) {{
    const response = await fetch(path + '?token=' + encodeURIComponent(TOKEN), {{
      method: 'POST',
      cache: 'no-store',
      headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify(payload),
    }});
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  }}

  async function confirmProvince() {{
    if (!currentProvince || finished) return;
    const button = document.getElementById('roma-python-bridge-open');
    if (button) {{ button.disabled = true; button.textContent = 'ПЕРЕДАЮ В ИГРУ…'; }}
    try {{
      await post('/api/select', {{province: currentProvince}});
      finished = true;
      say('✓ ' + currentProvince + ' передана в Roma Aeterna. Возвращаемся в игру…', true);
      if (button) button.textContent = '✓ ПЕРЕДАНО В ИГРУ';
    }} catch (error) {{
      if (button) {{ button.disabled = false; button.textContent = 'ОТКРЫТЬ В ИГРЕ'; }}
      say('Не удалось связаться с игрой. Вернись в Termux и открой карту заново.', true);
    }}
  }}

  function attachOpenButton(name) {{
    currentProvince = name;
    if (!panel) return;
    let button = document.getElementById('roma-python-bridge-open');
    if (!button) {{
      button = document.createElement('button');
      button.id = 'roma-python-bridge-open';
      button.type = 'button';
      button.addEventListener('click', confirmProvince);
      panel.appendChild(button);
    }}
    button.disabled = false;
    button.textContent = 'ОТКРЫТЬ ' + name + ' В ИГРЕ';
  }}

  window.addEventListener('roma:select', event => {{
    const name = event && event.detail && event.detail.province;
    if (name) attachOpenButton(name);
  }});

  if (header) {{
    const back = document.createElement('button');
    back.id = 'roma-python-bridge-back';
    back.type = 'button';
    back.textContent = '← В ИГРУ';
    back.title = 'Закрыть карту без выбора провинции';
    back.addEventListener('click', async () => {{
      if (finished) return;
      try {{
        await post('/api/cancel');
        finished = true;
        say('Карта закрыта. Возвращаемся в Roma Aeterna…', true);
      }} catch (error) {{
        say('Вернись в Termux вручную.', true);
      }}
    }});
    header.appendChild(back);
  }}

  say('Выбери провинцию на карте. В карточке появится кнопка «Открыть в игре».');
}})();
</script>
"""


def _inject_bridge(html: str, token: str) -> bytes:
    payload = _BRIDGE_STYLE + _bridge_script(token)
    if "</body>" in html:
        html = html.replace("</body>", payload + "\n</body>", 1)
    else:
        html += payload
    return html.encode("utf-8")


class MapBridgeSession:
    """Одна короткоживущая сессия интерактивной карты."""

    def __init__(self, html: str, provinces: Iterable[str]) -> None:
        self.token = secrets.token_urlsafe(24)
        self._html = _inject_bridge(html, self.token)
        self._provinces = {str(name) for name in provinces if str(name).strip()}
        self._event = threading.Event()
        self._result: str | None = None
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        if self._server is None:
            raise RuntimeError("сессия карты ещё не запущена")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/"

    def _finish(self, result: str | None) -> None:
        if self._event.is_set():
            return
        self._result = result
        self._event.set()

    def start(self) -> "MapBridgeSession":
        if self._server is not None:
            return self
        session = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "RomaMap/1.0"

            def log_message(self, fmt: str, *args) -> None:
                return

            def _common_headers(self, status: int, content_type: str, length: int) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(length))
                self.send_header("Cache-Control", "no-store, max-age=0")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Connection", "close")
                self.end_headers()

            def _json(self, status: int, data: dict) -> None:
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self._common_headers(status, "application/json; charset=utf-8", len(body))
                self.wfile.write(body)

            def _valid_token(self) -> bool:
                query = urlparse(self.path).query
                params = {}
                for item in query.split("&"):
                    if "=" in item:
                        key, value = item.split("=", 1)
                        params[key] = value
                # token_urlsafe использует только URL-safe ASCII и не требует decode.
                return secrets.compare_digest(params.get("token", ""), session.token)

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path in ("/", "/index.html"):
                    self._common_headers(200, "text/html; charset=utf-8", len(session._html))
                    self.wfile.write(session._html)
                    return
                if path == "/api/ping":
                    self._json(200, {"ok": True})
                    return
                if path == "/favicon.ico":
                    self._common_headers(204, "image/x-icon", 0)
                    return
                self._json(404, {"ok": False, "error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path not in ("/api/select", "/api/cancel"):
                    self._json(404, {"ok": False, "error": "not found"})
                    return
                if not self._valid_token():
                    self._json(403, {"ok": False, "error": "bad token"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                if length < 0 or length > 4096:
                    self._json(413, {"ok": False, "error": "payload too large"})
                    return
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8")) if raw else {}
                except Exception:
                    self._json(400, {"ok": False, "error": "invalid json"})
                    return

                if path == "/api/cancel":
                    self._json(200, {"ok": True, "cancelled": True})
                    session._finish(None)
                    return

                name = str(data.get("province", "") or "")
                if name not in session._provinces:
                    self._json(400, {"ok": False, "error": "unknown province"})
                    return
                self._json(200, {"ok": True, "province": name})
                session._finish(name)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="roma-map-http",
            daemon=True,
        )
        self._thread.start()
        return self

    def wait(self, timeout: float | None = None) -> str | None:
        if self._server is None:
            raise RuntimeError("сессия карты не запущена")
        if not self._event.wait(timeout):
            raise TimeoutError("ожидание выбора провинции истекло")
        return self._result

    def close(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)

    def __enter__(self) -> "MapBridgeSession":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def _run_quiet(command: list[str]) -> bool:
    try:
        completed = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return completed.returncode == 0
    except Exception:
        return False


def launch_url(url: str) -> bool:
    """Открыть URL; сначала Android/Termux, потом обычный webbrowser."""
    commands: list[list[str]] = []
    if shutil.which("termux-open-url"):
        commands.append(["termux-open-url", url])
    if shutil.which("am"):
        commands.append(["am", "start", "-a", "android.intent.action.VIEW", "-d", url])
    for command in commands:
        if _run_quiet(command):
            return True
    try:
        return bool(webbrowser.open_new_tab(url))
    except Exception:
        return False


def bring_termux_to_front() -> bool:
    """Best effort: вернуть приложение Termux на передний план после выбора."""
    if not shutil.which("am"):
        return False
    candidates = [
        ["am", "start", "-n", "com.termux/.app.TermuxActivity"],
        ["am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", "-p", "com.termux"],
    ]
    return any(_run_quiet(command) for command in candidates)


def run_mobile_map(
    html: str,
    provinces: Iterable[str],
    *,
    open_browser: bool = True,
    return_to_termux: bool = True,
    timeout: float | None = None,
    on_ready=None,
) -> str | None:
    """Открыть карту и ждать подтверждённый выбор провинции или отмену."""
    with MapBridgeSession(html, provinces) as session:
        launched = launch_url(session.url) if open_browser else False
        if callable(on_ready):
            on_ready(session.url, launched)
        try:
            result = session.wait(timeout)
        except KeyboardInterrupt:
            return None
        if return_to_termux and result is not None:
            # Даём fetch() в браузере закончить ответ прежде, чем Android сменит окно.
            time.sleep(0.12)
            bring_termux_to_front()
        return result
