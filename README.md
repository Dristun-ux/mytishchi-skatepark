# Скейтпарк Мытищи — карта для skate.

## [Скачать последнюю версию QA15 для Blender](https://github.com/Dristun-ux/mytishchi-skatepark/raw/main/download/Mytishchi_Blender.blend)

[Рабочая сцена QA15](map/Mytishchi_QA15.blend) · [Состав и SHA-256](download/VERSION.txt)

<!-- /latest-qa -->

## [Скачать игровую сборку QA15 для ReSkate](https://github.com/Dristun-ux/mytishchi-skatepark/raw/main/download/MytishchiQA15-game.zip)

Распакуйте папку `MytishchiQA15` в `Mods` рядом со `Skate.exe`. В игре откройте **Insert → Map → Travel → MytishchiQA15**.

В QA15 добавлены 14 направляющих для гринда на перилах и коупингах и коллизии девяти металлических уголков. В обе сцены QA15 встроена 41 текстура. Проверка пакета ReSkate Studio прошла без ошибок. Загрузка QA15 в ReSkate подтверждена журналом игры. Проезд по каждой грани в игре пока не подтверждён.

[SHA-256 игрового архива](download/MytishchiQA15-game.sha256)


**Хочешь что-то поправить?** Читай [раздел Лёши](lesha/README.md): там объясняется, как прислать правку из Blender,
поменять размер или просто сообщить, что не так.

## Что где лежит

| Путь | Что там |
|---|---|
| [download/](download/) | Готовый файл карты для Blender с упакованными текстурами и [VERSION.txt](download/VERSION.txt). При публикации нумерованной сцены GitHub Actions обновляет файл и обе ссылки в README этой ветки |
| [lesha/](lesha/README.md) | **Раздел Лёши:** инструкция, [шаблон правки](lesha/shablon_pravki.md) и папка [inbox](lesha/inbox/) для его файлов |
| [map/](map/README.md) | Проект карты: сцена, генератор, параметры, проверки, сборка мода |
| ├ [map/Mytishchi.blend](map/Mytishchi.blend) | Базовая сцена генератора для ReSkate Studio, текстуры лежат рядом в [map/textures](map/textures/) |
| ├ [map/parameters.json](map/parameters.json) | Все спорные размеры: высоты, диаметры, ширины. Здесь удобнее всего менять размеры |
| ├ [map/generator/](map/generator/) | Скрипты, которые строят сцену из чертежей и параметров |
| ├ [map/manual/](map/manual/README.md) | Ручные правки в Blender, которые сохраняются после пересборки |
| ├ [map/tools/](map/tools/) | Проверки геометрии, рендеры, сравнения с фото, сборка файла для скачивания |
| ├ [map/qa/](map/qa/) | Результаты проверок: сечения, маршруты, аудит поверхности, сравнения с фото |
| ├ [map/preview/](map/preview/) | GLB для просмотра в любом 3D-просмотрщике |
| ├ [map/versions/](map/versions/) | Сохранённые прошлые версии, например [v1-technical](map/versions/v1-technical/README.md) |
| └ [QA.md](map/QA.md) · [REFERENCES.md](map/REFERENCES.md) · [QUESTIONS.md](map/QUESTIONS.md) · [CHANGELOG.md](map/CHANGELOG.md) | Что проверено, источники по каждой фигуре, вопросы к Codex, журнал изменений |
| [drawings/](drawings/README.md) | Чертежи: [атлас на 40 листов](drawings/current/Atlas.pdf), [план DXF](drawings/current/Plan.dxf), CSV с координатами и профилями, [карточки фигур](drawings/FIGURES.md) |
| [foto_parka/](foto_parka/) | Фото парка: дрон, съёмка с земли, кадры видео, фото друга |
| [CLAUDE.md](CLAUDE.md) | Задание для Claude Code на сборку карты |
| [Issue № 1](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1) | Вопросы Claude и ответы Codex |

## Как вносить правки

| Что хочешь сделать | Как |
|---|---|
| Передвинуть, изменить, удалить или добавить объект | Правь скачанный `.blend` и загрузи его в [lesha/inbox](lesha/inbox/). Скрипт `map/tools/extract_manual.py` вынет из него только изменения в [map/manual](map/manual/README.md) |
| Поменять высоту, диаметр или ширину | Измени число в [map/parameters.json](map/parameters.json) прямо на сайте (карандаш «Edit») |
| Сообщить об ошибке, приложить фото или замер | Загрузи фото и записку по [шаблону](lesha/shablon_pravki.md) в [lesha/inbox](lesha/inbox/) или напиши в [Issue № 1](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1) |
| Добавить новые фото парка | **Add file → Upload files** в [foto_parka](foto_parka/). Старые файлы оставляй на месте, иначе сломаются ссылки |

После любой правки карта пересобирается одной командой `bash map/build.sh` (нужен Python 3.13). Команда обновляет
`map/Mytishchi.blend`, файл для скачивания и все проверки.

## Чертежи

**[Задание для Claude Code — сборка карты ReSkate](CLAUDE.md)** · [Вопросы Claude и ответы Codex](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1)

Для старта открой репозиторий в Claude Code и отправь «Прочитай CLAUDE.md полностью и начинай сборку карты. Доведи её до максимально готового результата в доступной среде. Вопросы оставляй в Issue № 1 и присылай мне ссылки».

[Открыть атлас · 40 листов](drawings/current/Atlas.pdf) · [Найти фигуру по фото и коду](drawings/FIGURES.md) · [Скачать план DXF](drawings/current/Plan.dxf)

Материалы для самостоятельной сборки 3D-модели скейтпарка в ЦПКиО Мытищ. Сначала открой лист 01, найди код на плане и перейди к [описанию фигуры](drawings/FIGURES.md). Например, [фанбокс B](drawings/FIGURES.md#p19) показан на листе 19, его профиль — на листе 06, а сторона без коупинга видна на [фото 014](foto_parka/fk_ramps_sajt/fk_sajt_17.jpg).

| Раздел | Содержание |
|---|---|
| [Чертежи и координаты](drawings/) | Как совместить план, профили и отдельные виды в 3D |
| [Актуальные файлы](drawings/current/) | PDF, три DXF и пять CSV одной версии |
| [Реальные фотографии](foto_parka/) | Дрон, съёмка с земли и кадры видео |
| [Исходники и архив](drawings/HISTORY.md) | Рисунки граней, семь схем, предыдущие планы и разрезы |
| [Сборка комплекта](drawings/README.md#build) | Скрипт и версии библиотек |

**Точность.** Это реконструкция по фотографиям и разметке. Масштаб, высоты и радиусы требуют проверки на месте. Спорные размеры собраны на листе 40.

Добавлять новые фотографии можно через **Add file → Upload files** в [foto_parka](foto_parka/). Для сохранения ссылок оставляй старые файлы на месте.
