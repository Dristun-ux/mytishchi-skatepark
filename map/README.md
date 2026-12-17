# Карта «Скейтпарк ЦПКиО Мытищи» для skate. + ReSkate

## [Скачать последнюю версию QA15 для Blender](https://github.com/Dristun-ux/mytishchi-skatepark/raw/main/download/Mytishchi_Blender.blend)

[Рабочая сцена QA15](../map/Mytishchi_QA15.blend) · [Состав и SHA-256](../download/VERSION.txt)

<!-- /latest-qa -->

## [Скачать игровую сборку QA15 для ReSkate](https://github.com/Dristun-ux/mytishchi-skatepark/raw/main/download/MytishchiQA15-game.zip)

Распакуйте папку `MytishchiQA15` в `Mods` рядом со `Skate.exe`. В игре откройте **Insert → Map → Travel → MytishchiQA15**.

В QA15 добавлены 14 направляющих для гринда на перилах и коупингах и коллизии девяти металлических уголков. В обе сцены QA15 встроена 41 текстура. Проверка пакета ReSkate Studio прошла без ошибок. Загрузка QA15 в ReSkate подтверждена журналом игры. Проезд по каждой грани в игре пока не подтверждён.

[SHA-256 игрового архива](../download/MytishchiQA15-game.sha256)


## Базовая сцена генератора и история проверок

Процедурная сцена Blender в реальном масштабе: обе зоны катания, корт с K1–K4, грани, перила,
трубы, ограды, дорожки и окружение в границах плана. Геометрия строится из
`drawings/current/*.csv` и `map/parameters.json`, ручные правки в генератор не нужны.

| Статус | Состояние | Доказательство или причина |
|---|---|---|
| Сцена создана | да | [Mytishchi.blend](Mytishchi.blend), проверка в чистом процессе: [qa/Mytishchi_report.json](qa/Mytishchi_report.json), 0 ошибок |
| Экспорт проверен | да, для v1 | Codex на Windows (A-002 в [Issue № 1](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1)), коммит 43b6eb5: `convert_map` → `check` без ошибок, предупреждения `opposed_corner_normals_repaired` K1 18, K2 18, K4 3 — устранены в текущей версии (0 по той же проверке) |
| Мод скомпилирован | да, для v1 | Там же: `build --package`, `verify-mod` 0 замечаний, ZIP 38 078 970 Б, SHA-256 EDE12113…0C9B. Текущую версию нужно пересобрать `build_windows.cmd` |
| Запуск в игре подтверждён | нет | Игры в среде сборки нет. Геометрические проверки проездов в [QA.md](QA.md) игровой тест не заменяют |

## Что где

| Путь | Что это |
|---|---|
| `Mytishchi.blend` | Полная сцена: коллекции по зонам, коды плана в именах (`Q2_Coping_Grind`, `K3_Slab` …), материалы `//textures/*.png` |
| `preview/Mytishchi_preview.glb` | Переносимая сцена для просмотра в любом glTF-просмотрщике (19 МБ, текстуры внутри, без коллизии и направляющих). Это не карта и не мод |
| `MytishchiMini.blend` | Тестовая цепочка: фрагмент нижнего стрита с Q4 и N3, перила R4, старт |
| `manual/` | Ручные правки поверх генератора: файлы `*.blend` с заменами, удалениями (`DELETE_<имя>`) и новыми объектами, см. [manual/README.md](manual/README.md) |
| `../download/Mytishchi_Blender.blend` | Копия сцены с упакованными текстурами для скачивания с главной страницы (`tools/make_download.py`) |
| `versions/` | Сохранённые прошлые версии: `v1-technical` (коммит 43b6eb5, мод собран Codex) |
| `parameters.json` | Все неподтверждённые высоты, диаметры, ширины, направления. У каждого значения есть `basis` (`measure`, `author`, `calc`, `visual`, `assumed`) и источник |
| `generator/` | `plan.py` (чтение CSV), `terrain.py` (рельеф и переходы), `build_scene.py` (сцена), `build_mini.py`, `textures.py` (свои процедурные текстуры) |
| `tools/` | Проверки: `qa_scene.py`, `qa_sections.py`, `qa_routes.py`; рендеры `render_views.py`; сравнения с фото `compare_photos.py`; превью `export_preview.py`; файл для скачивания `make_download.py`; правки из копии карты `extract_manual.py`; аудит поверхности `audit_surface.py`, `run_audit.py`, `qa_strips.py`; калибровка камер по фото `camcal.py`, `camtransfer.py`, `grid_crop.py`; перенос муралов `bake_graffiti.py`; приёмка `acceptance.py`; крупные планы и виды райдера `render_closeup.py`; ресурсы `check_resources.py`; иконка `make_icon.py` |
| `qa/` | Отчёты, сечения, маршруты, рендеры `renders/`, сравнения с фото `compare/` |
| `build.sh` | Сборка сцены и проверки одной командой (Linux, macOS) |
| `build_windows.cmd`, `build_windows.ps1` | Экспорт, компиляция мода и архив средствами ReSkate Studio (Windows) |
| `QA.md`, `REFERENCES.md`, `QUESTIONS.md`, `CHANGELOG.md` | Проверки, ведомость фигур и источники, вопросы к Codex, журнал |

## Сборка сцены из чистого клона

Нужен Python 3.13, потому что колесо `bpy` 5.3.1 собрано под 3.13. Blender ставить не нужно.

```bash
bash map/build.sh
```

Скрипт создаёт `map/build/venv`, ставит `map/requirements.txt`, строит обе сцены за 2 минуты, GLB-превью и
прогоняет все проверки. Журнал пишется в `map/build/build.log`. Скрипт падает, если в отчёте сцены есть ошибки.
С флагом `--renders` дополнительно перерисовываются `qa/renders/`.

```bash
bash map/build.sh --renders
```

Готовую площадку без игры можно посмотреть в `map/preview/Mytishchi_preview.glb`. Файл открывается в
«3D Viewer» Windows, в Blender (File → Import → glTF 2.0) или в любом просмотрщике glTF. Это только
превью: в нём нет коллизии и свойств ReSkate, мод собирается из `Mytishchi.blend`.

Чтобы изменить размер, поправь значение в `map/parameters.json` и снова запусти `map/build.sh`.
Повторная сборка с теми же данными даёт ту же геометрию.

## Экспорт и мод (Windows, ПК с игрой)

Нужны skate., ReSkate Studio (`reskate_cli.exe`) и Blender для Studio. Ранее на исходном ПК
использовались Blender 5.3.1 и аддон reskate_studio 3.0.0 — версии нужно подтвердить. Сначала
проверь цепочку на мини-сцене:

```bash
map\build_windows.cmd -Studio "C:\путь\к\ReSkate Studio" -Game "D:\Steam\steamapps\common\skate" -Mini
```

Затем полная карта:

```bash
map\build_windows.cmd -Studio "C:\путь\к\ReSkate Studio" -Game "D:\Steam\steamapps\common\skate"
```

Каждый запуск пишет в отдельный каталог `map\build\win-<дата-время>\`:
`log.txt`, `resources.json`, `stage\` (результат `compile-map`: map.json, meshes, collision,
conversion-report.json), `project\` (проект Studio), `out\` (собранный мод), `<Title>.zip` с SHA-256
и `summary.json`. Без ключа `-Install` в игру ничего не ставится.

Скрипт останавливается на первой ошибке и проверяет:

- до сборки: все текстуры сцены лежат в `map\textures` и подключены относительными путями,
  `scale_length = 1` (`tools\check_resources.py`, запускается в Blender);
- каждый `conversion-report.json`, даже при коде выхода 0: `status` не `ok`, ошибки и предупреждения
  о пропавших или неконвертированных ресурсах (`image_conversion_failed` и т. п.) останавливают
  сборку, остальные предупреждения выводятся в журнал и в `summary.json`;
- все файлы из `map.json` существуют, есть точка старта;
- иконка `map\icon.png` 256 × 256 (делает `tools/make_icon.py`) передаётся через `--icon`, если CLI
  знает этот ключ, иначе кладётся в корень проекта как `icon.png`.

Полная карта собирается как отдельный мод «Mytishchi CPKiO Skatepark v2» (id карты
`mytishchi_cpkio_v2`), поэтому ранее установленная сборка `mytishchi_cpkio` не заменяется.

Шаги скрипта вручную:

```bash
reskate_cli compile-map "<skate.>" map\Mytishchi.blend map\build\stage
```

```bash
reskate_cli new-project map\build\project "Mytishchi CPKiO Skatepark v2" --author "Mytishchi skatepark map project" --version 2.0.0
```

```bash
reskate_cli import map\build\project "<skate.>" map map\Mytishchi.blend --name "Mytishchi CPKiO v2" --id mytishchi_cpkio_v2
```

```bash
reskate_cli check map\build\project
```

```bash
reskate_cli build map\build\project "<skate.>" map\build\work --package map\build\Mytishchi_CPKiO_Skatepark_v2.zip --blender "<blender.exe>"
```

```bash
reskate_cli verify-mod "<папка собранного мода>" "<skate.>"
```

GLB и ZIP не переименовываются в формат мода, мод собирает только Studio.

## Установка, выбор карты, откат

1. Закрой skate.
2. Запусти скрипт с флагом `-Install`. Он вызывает `reskate_cli build … --install`. Studio кладёт
   мод в `<skate.>\Mods\<папка по названию проекта>` и не трогает папки, которые ставила не она.
3. В игре: меню ReSkate → MAP → CUSTOM MAPS → «Mytishchi CPKiO v2» (тестовая — «Mytishchi Mini Test»).
4. Откат последней установки:

```bash
reskate_cli undo-install "<skate.>"
```

Сохранения и другие моды скрипт не меняет. Ранее установленную карту он не заменяет, пока ты сам
не запустишь `-Install` с тем же названием.

## Как устроена сцена

- Оси: метры, X вправо, Y вверх по плану, Z вверх. Начало координат F1. Габарит P0 49 × 44,5 м.
  Преобразование в игровые оси делает конвертер Studio, в сцене оно не применяется.
- Уровни: нижний стрит 0, флэт чаши +0,45, гребень Q3/Q4 у F1 +1,65, верх A +1,55, дека Q1 +1,35,
  северо-восточная дека +1,05. Значения и их основания — в `parameters.json`.
- Рельеф собран из одного согласованного треугольного полотна, разбитого по зонам
  (`U_Bowl_Ground`, `W_Deck_Ground`, `L_Deck_Ground`, `NE_Deck_Ground`, `E4_Niche_Ground`, `C1_Platform_Ground`,
  `P2_Bank_Ground`, `H_Street_Ground`, `Out_Ground`). Внутренних трещин нет, швы сварены по позиции.
- Свойства экспорта (по исходникам конвертера `studio_map_import` 2.12.0 и аддона `sk8_map_export` 2.20.0):
  - пустышка `spawn` — старт на деке над A (3,20; 20,40), лицом к карману и спайну;
  - `TravelPoint.001–004` — нижний стрит, корт, северная дорожка, еврогэп;
  - `sk8_object.collision_mode`: `triangle_mesh` у рельефа и фигур, `convex_parts` у опор, `none` у декора;
  - `sk8_object.round_rail` у 14 труб и перил (гладкий гринд);
  - `sk8_material.collision_material` — бетон, асфальт, металл, металлическая перила, трава, дерево;
  - `sk8_material.invisible` у панелей коллизии оград;
  - `sk8_guide` у направляющих: осей сечений, подошв, контуров.
- Карту паузы Studio рисует сама, своё изображение карты не подкладывается.

## Версии

| Инструмент | Версия | Где проверено |
|---|---|---|
| Python | 3.13 | облачный Linux |
| bpy (Blender как модуль) | 5.3.1 | `bpy.app.version_string` |
| numpy, scipy, shapely, triangle, pillow, matplotlib, opencv | из `requirements.txt` | облачный Linux |
| ReSkate Studio, конвертер `studio_map_import` | 2.12.0 (исходник) | только статическое чтение, запуск не выполнялся |
| Аддон `sk8_map_export` | 2.20.0 (исходник) | только статическое чтение |
| reskate_studio 3.0.0, Blender 5.3.1 на ПК с игрой | не подтверждено | вопрос Q-002 |

Текстуры процедурные и сгенерированы `generator/textures.py`. Граффити — абстрактные пятна,
а не копия чужих работ. Фото парка в мод не входят.
