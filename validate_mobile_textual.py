#!/usr/bin/env python3
from __future__ import annotations
import base64, re, sys, zlib
from pathlib import Path

ROOT=Path(__file__).resolve().parent
GAME=ROOT/'roma_aeterna.py'; MENU=ROOT/'roma_textual_menu.py'; MAP=ROOT/'roma_map_textual.py'
errors=[]

def ok(cond,msg):
    print(('[OK] ' if cond else '[!!] ')+msg)
    if not cond: errors.append(msg)

for path in (GAME,MENU,MAP):
    try: compile(path.read_text(encoding='utf-8'),str(path),'exec'); good=True
    except Exception as exc: good=False; print(f'     {exc}')
    ok(good,f'синтаксис {path.name}')

g=GAME.read_text(encoding='utf-8'); m=MENU.read_text(encoding='utf-8'); mp=MAP.read_text(encoding='utf-8')
for const,src,name in [('_EMBEDDED_TEXTUAL_MENU',m,'меню'),('_EMBEDDED_TEXTUAL_MAP',mp,'карта')]:
    match=re.search(rf'^{const} = "([^"]*)"$',g,re.M)
    restored=''
    if match:
        try: restored=zlib.decompress(base64.b64decode(match.group(1))).decode('utf-8')
        except Exception: pass
    ok(restored==src,f'{name} вшита байт-в-байт')

ok('class MobileTextualMenu(App)' in m,'отдельный мобильный Textual-класс меню')
ok('yield Input(' in m and 'on_input_submitted' in m,'поиск и клавиатурный ввод мобильного меню')
ok('class MobileRomaMapApp(RomaMapApp)' in mp,'сенсорный мобильный Textual-класс карты')
ok('def _submit(self, raw: str)' in mp,'клавиатурный маршрутизатор карты')
ok('GAME_VERSION = "4.8.0-imperium-mobile"' in g,'версия 4.8.0 mobile textual')
ok('app_cls = MobileTextualMenu if mode == "mobile" else RomaTextualMenu' in m,'выбор mobile/desktop меню')
ok('app_cls = MobileRomaMapApp if layout == "mobile" else RomaMapApp' in mp,'выбор mobile/desktop карты')

# Маршрут [M] обязан использовать Textual, а не Asciimatics.
ok('MAP_ENGINE_MODE = "textual" if _textual_backend_ready() else "classic"' in g,'[M] маршрутизирован в Textual-карту')
ok('Мобильный Textual' in g,'селектор интерфейсов показывает Mobile Textual')
ok('elif requested == "mobile":' in g and 'MAP_ENGINE_MODE = "asciimatics" if' not in g[g.find('elif requested == "mobile":'):g.find('elif requested == "desktop":')], '[M] больше не использует Asciimatics')

print('\nИТОГ:', 'ОШИБОК НЕТ' if not errors else f'{len(errors)} ошибок')
raise SystemExit(1 if errors else 0)
