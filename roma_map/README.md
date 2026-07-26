# roma_map — карта провинций для Roma Aeterna

Карта строится напрямую из `provinces.lua`. Ни одного дублирующего справочника:
имена, города, вера, богатство, волнения, `campaign_access` берутся из твоего
файла, геометрия — из `roma_map/data/provinces_geo.json`. Меняешь lua — карта
меняется на следующем запуске.

Зависимостей нет: только стандартная библиотека. Работает в Pydroid.

## Что внутри

| файл | зачем |
|---|---|
| `luadata.py` | парсер Lua-таблиц (подходит и для `technologies.lua`, и для остальных дата-файлов) |
| `geometry.py` | полигоны, проекция Меркатора, центроиды, попадание точки, вывод смежности |
| `state.py` | обёртка над данными провинции + 8 режимов карты и палитра |
| `render.py` | SVG |
| `viewer.py` | автономная HTML-карта с зумом и панелью провинции |
| `raster.py` | растеризация в символьную сетку для Rich/Textual |
| `__main__.py` | командная строка |
| `data/provinces_geo.json` | геометрия 44 провинций |

## Командная строка

```bash
python -m roma_map render data/provinces.lua --mode religion --out map.svg
python -m roma_map html   data/provinces.lua --out map.html
python -m roma_map term   data/provinces.lua --mode unrest --cols 90
python -m roma_map check  data/provinces.lua
```

Режимы: `control`, `religion`, `pressure`, `unrest`, `wealth`, `access`,
`conversion`, `population`.

## Встраивание в игру

### Терминал (текущий стек — Rich / Textual)

```python
from roma_map import load_atlas, load_world, rasterize, to_rich_lines

atlas = load_atlas()
cells = rasterize(atlas, cols=110)        # один раз при старте, ~0.02 с

world = load_world("data/provinces.lua")  # перечитывать после хода
for line in to_rich_lines(cells, world, mode="control", selected="Latium"):
    console.print(line, highlight=False)
```

`cells[row][col]` — имя провинции под ячейкой карты (или `None` — море). В
Textual по `on_mouse_move` или `on_click` бери `event.x` и `event.y * 2`
и получай провинцию под курсором: одна строка терминала = две строки карты.

Сетка строится один раз; ход меняет только цвета, не саму сетку.

### Отдельное окно с настоящей картой

```python
from roma_map import load_atlas, load_world, build_html

open("map.html", "w", encoding="utf-8").write(
    build_html(load_world("data/provinces.lua"), load_atlas(), mode="control")
)
```

HTML самодостаточен: без интернета, без шрифтов, без библиотек — открывается
в браузере и на Android. Клик по провинции кладёт имя в `window.__romaSelection`
и шлёт событие `roma:select`, так что через `pywebview` выбор игрока
возвращается в Python:

```python
import webview
window = webview.create_window("Roma Aeterna", "map.html")
def poll():
    return window.evaluate_js("window.__romaSelection")
```

### Клик по координатам

```python
atlas.locate(lon, lat)   # -> "Campania" или None
```

## Проверка данных

`python -m roma_map check` сверяет `neighbors` из lua с реальной смежностью
полигонов и делит расхождения на два класса: **морские связи** (обе провинции
с `sea_access`, суша не соприкасается — это нормально, так работает
`campaign_access`) и **сухопутные соседи без общей границы** — вот это стоит
смотреть.

Сейчас во втором классе три пары:

- `Germania Superior ↔ Illyricum` — между ними Реция и Норик, отдельных провинций для них в твоём списке нет
- `Dacia ↔ Germania Superior` — Верхняя Германия стоит на Рейне и Дакии не касается никак
- `Caledonia ↔ Magna Germania` — через Северное море, но у Каледонии `sea_access = false`

Ошибками игры это не является — просто граф соседства местами описывает
не географию, а игровые маршруты. Решай сам, править данные или оставить.

## Замена геометрии

`provinces_geo.json` — стилизованная ручная геометрия, не картографическая
точность. Формат простой:

```json
{"provinces": {"Latium": {"parts": [[[lon, lat], ...]]}}}
```

`parts` — список колец (несколько нужно только островным группам вроде
`Sardinia et Corsica`). Опционально: `label_at` — своя точка подписи,
`label_part` — в каком куске ставить подпись.

Если захочешь настоящие GIS-границы, готовые открытые датасеты есть у
Ancient World Mapping Center (шейпфайлы провинций на 60 до н.э., 117 и 200 н.э.)
и в Digital Atlas of the Roman Empire. Их придётся укрупнять — там провинций
больше сорока четырёх, а Италия не делится на твои семь регионов. Схема файла
при этом не меняется, код трогать не нужно.

## Android / Termux: живая карта в браузере

В сборке Roma Aeterna 4.8 карта может открываться как настоящий HTML/SVG viewer
через локальный сервер `roma_map.mobile_server`. Сервер слушает только
`127.0.0.1` и не требует интернета или сторонних библиотек.

Поток работы:

1. игра строит HTML из текущего состояния кампании;
2. Python запускает локальный URL вида `http://127.0.0.1:PORT/`;
3. Android открывает его через `termux-open-url` или системный `am`;
4. игрок выбирает провинцию и нажимает «ОТКРЫТЬ В ИГРЕ»;
5. имя провинции возвращается в Python через локальный POST-запрос.

Если браузерный мост недоступен, игра автоматически оставляет терминальный
рендер как резервный режим. Принудительно включить его можно переменной
`ROMA_ATLAS_TERMINAL=1`.
