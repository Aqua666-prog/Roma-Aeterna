"""Минимальный парсер Lua-таблиц данных (без зависимостей, только stdlib).

Понимает подмножество Lua, в котором пишутся дата-файлы Roma Aeterna:

    -- комментарий
    return {
        { name = "Latium", wealth = 3, cities = { { ... } }, neighbors = { "X", "Y" } },
    }

Поддержано: return, вложенные таблицы, key = value, ["key"] = value,
позиционные элементы, строки в '' и "" с эскейпами, числа (в т.ч. hex и
экспонента), true/false/nil, длинные комментарии --[[ ]], запятые и точки
с запятой как разделители.

Не поддержано (и не нужно): вызовы функций, конкатенация, арифметика,
переменные. При встрече такого выражения бросается LuaSyntaxError с
номером строки — так ошибка в дата-файле находится сразу.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = ["loads", "load", "LuaSyntaxError"]


class LuaSyntaxError(ValueError):
    """Не удалось разобрать Lua-файл данных."""


_NUMBER = re.compile(r"-?(?:0[xX][0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ESCAPES = {
    "a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r",
    "t": "\t", "v": "\v", "\\": "\\", '"': '"', "'": "'", "\n": "\n",
}


class _Parser:
    def __init__(self, text: str) -> None:
        self.s = text
        self.i = 0
        self.n = len(text)

    # ---------- служебное ----------

    def _line(self) -> int:
        return self.s.count("\n", 0, self.i) + 1

    def _fail(self, msg: str) -> None:
        near = self.s[self.i : self.i + 30].replace("\n", "\\n")
        raise LuaSyntaxError(f"строка {self._line()}: {msg} (у «{near}»)")

    def _skip(self) -> None:
        """Пробелы и комментарии."""
        while self.i < self.n:
            c = self.s[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif self.s.startswith("--", self.i):
                if self.s.startswith("--[[", self.i):
                    end = self.s.find("]]", self.i + 4)
                    self.i = self.n if end == -1 else end + 2
                else:
                    nl = self.s.find("\n", self.i)
                    self.i = self.n if nl == -1 else nl + 1
            else:
                return

    def _eat(self, ch: str) -> bool:
        self._skip()
        if self.i < self.n and self.s[self.i] == ch:
            self.i += 1
            return True
        return False

    # ---------- значения ----------

    def parse_chunk(self) -> Any:
        self._skip()
        if self.s.startswith("return", self.i) and not _NAME.match(self.s, self.i + 6):
            self.i += 6
        value = self.parse_value()
        self._skip()
        self._eat(";")
        self._skip()
        if self.i < self.n:
            self._fail("лишние данные после значения")
        return value

    def parse_value(self) -> Any:
        self._skip()
        if self.i >= self.n:
            self._fail("неожиданный конец файла")
        c = self.s[self.i]

        if c == "{":
            return self.parse_table()
        if c in "\"'":
            return self.parse_string()
        if c == "[" and self.s.startswith("[[", self.i):
            return self.parse_long_string()

        m = _NUMBER.match(self.s, self.i)
        if m and (c.isdigit() or c == "-" or c == "."):
            self.i = m.end()
            raw = m.group(0)
            if raw.lower().startswith(("0x", "-0x")):
                return int(raw, 16)
            if any(ch in raw for ch in ".eE"):
                return float(raw)
            return int(raw)

        m = _NAME.match(self.s, self.i)
        if m:
            word = m.group(0)
            if word in ("true", "false", "nil"):
                self.i = m.end()
                return {"true": True, "false": False, "nil": None}[word]
            self._fail(f"неподдерживаемое выражение «{word}»")
        self._fail("не значение")

    def parse_string(self) -> str:
        quote = self.s[self.i]
        self.i += 1
        out: list[str] = []
        while self.i < self.n:
            c = self.s[self.i]
            if c == "\\":
                self.i += 1
                if self.i >= self.n:
                    break
                e = self.s[self.i]
                if e in _ESCAPES:
                    out.append(_ESCAPES[e])
                    self.i += 1
                elif e.isdigit():
                    digits = ""
                    while self.i < self.n and self.s[self.i].isdigit() and len(digits) < 3:
                        digits += self.s[self.i]
                        self.i += 1
                    out.append(chr(int(digits)))
                elif e in ("x", "X"):
                    self.i += 1
                    hx = self.s[self.i : self.i + 2]
                    self.i += 2
                    out.append(chr(int(hx, 16)))
                else:
                    out.append(e)
                    self.i += 1
            elif c == quote:
                self.i += 1
                return "".join(out)
            else:
                out.append(c)
                self.i += 1
        self._fail("не закрытая строка")

    def parse_long_string(self) -> str:
        self.i += 2
        end = self.s.find("]]", self.i)
        if end == -1:
            self._fail("не закрытая длинная строка")
        raw = self.s[self.i : end]
        self.i = end + 2
        return raw.lstrip("\n")

    def parse_table(self) -> Any:
        self.i += 1  # '{'
        items: list[Any] = []
        mapping: dict[Any, Any] = {}

        while True:
            self._skip()
            if self.i >= self.n:
                self._fail("не закрытая таблица")
            if self.s[self.i] == "}":
                self.i += 1
                break

            key: Any = None

            if self.s[self.i] == "[" and not self.s.startswith("[[", self.i):
                self.i += 1
                key = self.parse_value()
                self._skip()
                if not self._eat("]"):
                    self._fail("ожидалась «]»")
                if not self._eat("="):
                    self._fail("ожидалось «=»")
            else:
                m = _NAME.match(self.s, self.i)
                if m:
                    save = self.i
                    self.i = m.end()
                    self._skip()
                    if self.i < self.n and self.s[self.i] == "=" and self.s[self.i + 1 : self.i + 2] != "=":
                        self.i += 1
                        key = m.group(0)
                    else:
                        self.i = save

            value = self.parse_value()
            if key is None:
                items.append(value)
            else:
                mapping[key] = value

            self._skip()
            if self.i < self.n and self.s[self.i] in ",;":
                self.i += 1

        if mapping and items:
            for idx, v in enumerate(items, start=1):
                mapping[idx] = v
            return mapping
        if mapping:
            return mapping
        return items


def loads(text: str) -> Any:
    """Разобрать строку с Lua-таблицей (с ведущим `return` или без)."""
    return _Parser(text).parse_chunk()


def load(path: str) -> Any:
    """Разобрать Lua-файл данных по пути."""
    with open(path, encoding="utf-8") as fh:
        return loads(fh.read())
