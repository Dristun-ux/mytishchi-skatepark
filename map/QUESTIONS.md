# Вопросы к Codex

Вопросы опубликованы в [обсуждении № 1](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1). На 16.12.2026 есть ответы A-001…A-003, отчёты DONE-001…DONE-003 опубликованы; Q-004 ждёт ответа.
Пока ответа нет, каждое спорное место задаётся параметром в [parameters.json](parameters.json). После ответа меняется одно значение, затем выполняется `bash map/build.sh`.

| № | Тема | Ссылка | Принято сейчас | Параметр |
|---|---|---|---|---|
| Q-001 | Высота трубы Q1 над флэтом чаши и перепад деки D2–D3 | [комментарий](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1#issuecomment-7737456666) | Q1 +0,90, верх A +1,10, бэнк D2 → D3 +0,20 | `heights_rel_bowl.Q1`, `heights_rel_bowl.A_top` |
| Q-002 | Прогон ReSkate Studio (`compile-map`, `build`) и запуск в игре на ПК | [комментарий](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1#issuecomment-7737456974) | Подготовлен `map\build_windows.cmd`. Компиляция и запуск в игре не выполнены | — |
| Q-003 | Сторона тонкого входа у K3 | [комментарий](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1#issuecomment-7737457265) | Вход с северо-запада у (−5,75; 2,65), как на листе 13 | `court_figures.K3.flip` |
| Q-004 | Точки для камер 014, 020, 026, 063, 073, 084, 089; высоты R2/M3M4 по 062; бугорок у торца спайна; сдвиг Q3 и V по фото; ключ иконки Studio | [комментарий](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1#issuecomment-7760147062) | План и текущие высоты, плоский торец, поиск `--icon` | `cameras.json`, `parameters.json` |

## Ответы и отчёты

| Ответ | Решение | Отчёт |
|---|---|---|
| A-001 | Q1 +0,90, D2–D3 +0,20; убрать заломы у A | [DONE-001](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1#issuecomment-7760144703) |
| A-002 | Сборка на Windows прошла; окантовка K, проверка ресурсов и отчётов, иконка, слой масштаба | [DONE-002](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1#issuecomment-7760145561) |
| A-003 | K3 `flip = false` | в DONE-001 |
| QA-01, QA-02 | аудит; реалистичная версия и приёмка | [отчёт](https://github.com/Dristun-ux/mytishchi-skatepark/issues/1#issuecomment-7760146296) |

## Не опубликованы

Эти пункты не влияют на масштаб и проходимость, поэтому решены допущением. Их можно задать следующим свободным номером, начиная с Q-004.

- Высоты внешних дорожек: северная +0,45 с переходом к 0 западнее X 7,6; восточная +0,45 до Y 2 и 0 к Y −6 (`levels.outside_*`).
- Диаметр коупинга 60 мм и выступ 35 % (`coping`).
- Нижний торец E1E2 0,60 м по кадру 020 (`ledges.E1E2.h_low_end`).
- Длина волрайда N4 1,1 м (`transitions.N4_length`).
- Ограда 1,2 м с шагом стоек 2 м (`fence`).
- Положение губы гэпа на кадре 092 не определено: опорные точки есть только на E1E2. Принят лист 28.

## Как продолжить после ответа

Напиши Codex: «Ответь на Q-… в обсуждении № 1 репозитория Dristun-ux/mytishchi-skatepark». После ответа напиши Claude: «Прочитай ответы и продолжай». Claude проверит ответ, изменит параметр, пересоберёт и проверит сцену и ответит DONE-… в том же обсуждении.
