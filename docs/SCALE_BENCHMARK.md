# Проверка на синтетическом объёме

Дата прогона: 29 ноября 2026. Окружение: Windows, локальный SQLite, локальный Chrome в headless-режиме. Это воспроизводимый ориентир разработки, не характеристика Render.

Команда: `python scripts/benchmark_scale.py`. Скрипт генерирует временную книгу и отдельную локальную БД, затем измеряет импорт, API, браузерные экраны и удаляет временные файлы.

Набор содержит 2 255 животных и ровно 80 000 связанных событий: 19 000 контрольных доек, 29 000 записей ветжурнала, 20 000 перемещений, 6 000 осеменений, 2 000 отёлов, 3 000 ветмероприятий и 1 000 выбытий.

| Операция | Результат последнего полного прогона | Цель <2 с |
|---|---:|---|
| Импорт: разбор, нормализация, запись и ответ | 50,25 с | Нет |
| API полного состояния, холодная загрузка снимка | 6,71 с | Нет |
| API полного состояния, кэшированный снимок | 4,13 с | Нет |
| Первый экран после входа, Chrome | 5,70 с | Нет |
| Реестр, 15 отображённых строк | 0,14 с | Да |
| Таймлайн первого животного | 2,68 с | Нет |
| Качество данных | 0,41 с | Да |
| Календарь | 0,28 с | Да |

Это один локальный прогон; время включает накладные расходы среды Windows и SQLite, поэтому не экстраполируется на Render. Полный снимок API большой и передаётся как JSON; HTTP-сжатие не включено в байтовый подсчёт скрипта. Повторное состояние ускорено кэшированием распарсенного снимка по content hash, а длинный список задач теперь строится при открытии соответствующей страницы. Цель по импорту, первому экрану, таймлайну и повторному чтению полного состояния не достигнута; эти участки остаются оптимизационной задачей.

Тестовые синтетические файлы и локальная БД не сохраняются в репозитории. Исходный файл организаторов не использовался при этом нагрузочном прогоне.



## Latest rerun after lazy rendering (30 Nov 2026)

Same synthetic dataset (2,255 animals, 80,000 events), Windows/SQLite/Chrome headless:

| Operation | Time | Under 2 s |
|---|---:|---|
| Import (parse, normalize, persist, response) | 42.59 s | No |
| Full state API, cold | 5.81 s, 2,086,664 B | No |
| Full state API, cached | 4.32 s, 2,086,664 B | No |
| First screen after login click | 6.47 s | No |
| Registry, 15 visible rows | 0.14 s | Yes |
| First animal history | 2.78 s | No |
| Data quality | 0.44 s | Yes |
| Calendar | 0.31 s | Yes |

The frontend now renders only the active section during a state refresh. The large state API remains; further work should split compact startup summaries from paginated registry data while testing summary consistency and permissions. The speed target is not met for import, state API, first screen, or history.
