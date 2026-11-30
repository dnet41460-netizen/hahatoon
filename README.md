# BoviID — цифровой паспорт КРС

Русскоязычный MVP для кейса 1 AI Industry Hackathon by SKO Hub. Прототип импортирует девять рабочих листов, ведёт паспорта животных и историю событий, помогает находить проблемы качества данных.

## Запуск локально

Нужны Python 3.10+ и доступ к индексу Python-пакетов при первой установке.

```powershell
python -m pip install -r requirements.txt
python server.py
```

Откройте <http://127.0.0.1:8000>. Локальная разработка автоматически загружает 300 обезличенных животных из `data/sample/workbook.json`. В production-режиме Render автоматически загружается обезличенный полный кейс: 2 255 карточек и связанные события из `data/sample/full_workbook.json.gz`. Свою книгу Excel можно загрузить в разделе импорта; пустые даты остаются пустыми и попадают в очередь оператора.

Demo login is enabled in the browser. Quick profiles use `zootech`, `vet`, `operator`, and `manager`; the demo password is `boviid123`. The manager profile is read-only. Each role gets its own server-side session; changing roles requires logging in as that account.

## База и импорт

По умолчанию используется SQLite в `.boviid/boviid.sqlite3`. ORM — SQLAlchemy, схема версионируется Alembic-миграциями из `migrations/`. При старте миграции применяются автоматически. Старые данные локального SQLite прототипа импортируются в новую схему; перед первым обновлением резервную копию базы нужно хранить отдельно.

Аудит старых установок выявил, что начальная миграция не добавляла новые поля в уже созданную таблицу SQLite. Миграция `0002_animal_birth_date` добавляет `animals.birth_date` и восстанавливает значение из сохранённого паспорта; она применяется автоматически и сохраняет исходные строки и события. Перед обновлением существующей базы сделайте её резервную копию.

Для PostgreSQL предусмотрен `compose.yaml`:

1. Скопируйте `.env.example` в `.env` и задайте локальный пароль.
2. Выполните `docker compose up -d db`.
3. Установите `BOVIID_DATABASE_URL` в окружении на строку подключения из `.env.example` с вашим паролем.
4. Запустите `python server.py`.

SQLite остаётся вариантом для быстрой локальной демонстрации; Docker и PostgreSQL нужны только если среда их поддерживает.

У импорта есть SHA-256 отпечаток книги: повторная загрузка того же файла не дублирует животных и события. В базе хранятся нормализованные сущности, назначение инвентарного номера, события и исходные строки лист/номер строки. Дата/значения, которые парсер автоматически преобразовал, помечаются; спорные строки остаются в отчёте для проверки.

Канонический ИНЖ индексируется как идентификатор. Уникальность намеренно не навязывается исходным данным: если тег повторяется или повреждён, карточки остаются отдельными и требуют ручной сверки. Инвентарный номер хранится в таблице назначений с полями периода действия; если исходник не сообщает даты назначения/снятия, они остаются пустыми, система их не придумывает.

## Обезличенная выборка

В Git включены обезличенные демо-данные: малая локальная выборка (300 животных) и сжатый полный набор (2 255). Клички, ИНЖ, инвентарные номера, быки и специалисты заменены псевдонимами, пустоты и разнобой написания сохранены. Исходные Excel-файлы в Git не включены. `.gitignore` исключает исходные Excel/PDF/презентации, локальные БД, `.env` и Python-среды.

Чтобы пересобрать выборку из разрешённой исходной книги, используйте `python scripts/build_sample.py path/to/workbook.xlsx`. Скрипт пишет только в `data/sample/workbook.json`; исходная книга остаётся на месте.

## Роли и данные

Демонстрационные роли: зоотехник создаёт карточки, осеменения, перемещения и выбытия; ветеринар — ветзаписи и мероприятия; оператор — контрольные дойки и отёлы; руководитель просматривает сводные данные. События и изменения сохраняют автора и журнал действий. В MVP входовые пароли открыто показаны только на странице входа для демо; для пилота нужны индивидуальные учётные записи, управление паролями, резервные копии и проверка доступа.

Полнота паспорта, число животных по группам и удой считаются из импортированных данных. Подозрительные даты, идентификаторы и показатели не превращаются в ветеринарные назначения.

## Проверки

```powershell
python -m unittest discover -s tests -v
```

Покрыты нормализация, импорт XLSX/CSV, миграция/сохранение API, повторный импорт, авто-загрузка обезличенной выборки, исходные строки, права записи и проверка выбытия.



## Развёртывание

Для Docker Compose скопируйте `.env.example` в `.env`, задайте `POSTGRES_PASSWORD` и случайный `BOVIID_SECRET_KEY` длиной не менее 32 символов, затем выполните:

```powershell
docker compose up --build -d
python scripts/smoke_test.py http://127.0.0.1:8000
```

Приложение использует PostgreSQL с постоянным Docker volume; порт открыт только на loopback компьютера. Для локального запуска Python доступны `BOVIID_HOST` (по умолчанию `127.0.0.1`) и `PORT` (по умолчанию `8000`). В production задайте `BOVIID_ENV=production`, `BOVIID_SECRET_KEY` и `BOVIID_HOST=0.0.0.0`; сервер откажется запускаться без ключа. Cookie помечается `Secure` в production. Все HTML, API и статические ответы получают `Cache-Control: no-store`.

Для бесплатной демо-версии Render использует SQLite в `/tmp`. Полные анонимизированные данные (2 255 животных, 75 984 события) берутся из сжатого `data/sample/full_workbook.json.gz`; в SQLite хранится компактный индекс, а пустые даты отдельно попадают в задачи оператору. После простоя, перезапуска или деплоя SQLite сбрасывается и набор создаётся заново при старте. Локальная база и полный исходник Excel не публикуются.

Health endpoint `/health` возвращает версию сборки, доступность БД и число карточек. CI запускает тесты и проверку компиляции Python после push и pull request.


Уточнение DIM: кривая удоя группирует контрольные дойки в сегменты при снижении DIM. Эта группировка не заменяет даты отёлов; таймлайн показывает их отдельно. Если DIM нет, график не строится. Связь с родителями открывается только при единственном точном совпадении имени, ИНЖ или инвентарного номера; неоднозначные связи не создаются автоматически.



## Walkthrough and task queue

The header offers a short ?Case? mode and a full mode. The selection is saved per demo profile in browser storage; it changes visibility only and does not change permissions or API data. ?Demo in 2 minutes? uses the loaded data. Its veterinarian step switches to the demo veterinarian and opens a vaccine form for the first animal; the user must explicitly save the event. Closing the tour returns to the profile that started it.

A responsible specialist can manually close a verified queue item and add an optional note. The database stores the author and time, scoped to the import batch. A later workbook import therefore creates a fresh task queue. Closing a task does not remove source rows or change data-quality calculations. Managers can view the queue but cannot close items.

The new-event form can filter animals by name, inventory number, or INJ before the user selects a card.


## ???????? ??????? ????????

??? ????? ???????? ?????? ?????? `prev_hash` ? SHA-256 `entry_hash`; ? ??????? ??????? ????????? ????? ????????? ????????????? ??????? ? ??????? ?????? ?????? ? ??????????. ???????? 0004 ??????????? ??????? ??? ??? ??????????? ???????. ??? tamper-evident ??????? ?????: ??? ???????? ????????? ??? ???????? ?????? ???????, ?? ?? ???????? ?????????? ? ?? ???????? ?? ??????????????, ??????? ????? ?????????? ??? ???? ? ???????? ???.

???????? ???????? ???????? ????????????? ?? `GET /api/audit/verify`; ????? ???????? ?????????? ??????????? ??????? ? ID ?????? ?????????? ??????.

## ???-???? ????? ????????

??????? ?????????? ???, ???? ????????, ???? ? ????, ???????? ??????????, ???????? ?????????, ??????? ??????? ?? ????????? ????? ? ?????? ? ?????. ?????? ?????????? ?????? ????? ??? 365 ???? ? `data/rules.json`; ??? ????????? ???????????????? ???????, ??????? ????????? ??????????? ? ????????????? ?????. ???-???? ? ????????? ???????????: ?????????? ??????? ??????? ?????????? ?????????????, ? ??? ????? ???? ???? ?????????? ??????.


## ???????????? ?? ????????????? ??????????

??? ??????? ??? ?????? ????? ???????? ????????? ?????????? ?????? ?? ??????????? ????????? ???????? ??????: ???? ?????? ???????????? ???? ????????, ?????????? ?????? ? ???????????? ??????, ???? ??? ???? ????. ??????? ??????????? ? ??????? ????? ????? ? ??????????. ??? ?????? ??? ????????????? ?????? ??????????? ???????? ??????. ????? ? ?????????? ????? ?????? ?????? ?????????; ??????????????? ??????????? ???.


## Calculated herd calendar

The calendar shows the next 30 days of reminders derived from animal passport histories. Default rules in `data/rules.json` open the ultrasound window 30 to 35 days after insemination, estimate calving at 280 days, and plan dry-off 60 days before expected calving. Every displayed date is marked as calculated; these estimates do not replace a recorded veterinary result. The thresholds are preliminary and must be confirmed by the farm zootechnician and veterinarian before operational use. Calendar reminders are based only on linked source history and are not written back as animal events.

## Public passport QR

A staff member can create a random-token, read-only verification URL from an animal passport. Only the SHA-256 token digest is stored, and creating a new link invalidates the previous one for that animal. The public page exposes INJ, breed, birth date, parents, status, vaccination dates and a SHA-256 fingerprint of that public snapshot; it excludes staff names and internal notes. Public endpoints are rate-limited by client IP. The QR PNG uses the `qrcode` dependency, and the printed passport includes it after link generation. Set `BOVIID_PUBLIC_URL` to the canonical HTTPS origin in deployments behind a proxy.

Calendar entries scheduled for the next 30 days also appear as role-filtered, read-only tasks: ultrasound reminders go to the zootechnician and expected calving or dry-off reminders go to the operator. Their calculated status is visible, they link back to the animal passport, and they cannot be closed as if a real source record had been entered.

## Карта для жюри

Публичный прототип: https://boviid.onrender.com. Полная карта доступна по адресу `/for-experts` и через ссылку «Для жюри» в шапке.

| Критерий | Что проверить | Где |
|---|---|---|
| Попадание в проблему | Паспорт животного, качество исходных данных, обзор стада | Обзор, «Качество данных», паспорт |
| Работоспособность | Быстрый вход четырьмя ролями, тур, серверные права | Вход, «Демо за 2 минуты», профиль |
| Техническое качество | Импорт девяти листов, модель данных, тесты и CI | Импорт, GitHub Actions, `db_models.py`, `migrations/` |
| Готовность к пилоту | Шаблон, мастер, пробный прогон, применение и откат; Docker/Render | Импорт Excel, `compose.yaml`, Render |
| Удобство | Диалог закрытия задачи и мобильная вёрстка | Задачи, узкое окно браузера |

## Шаблон, мастер импорта и экспорт

В разделе импорта скачивается шаблон с девятью листами и инструкцией. Мастер предлагает сопоставление колонок, ручную правку, сохранение профиля, предпросмотр и пробный прогон до записи. Применённый пакет можно откатить. Экспорт базы скачивает XLSX; в события добавляется ИНЖ, чтобы различать животных при повторном использовании номера на ошейнике.

## Воспроизводство и лактация

Показатели рассчитываются по осеменениям, УЗИ, отёлам и контрольным дойкам. В паспорте показываются фактические точки и расчётная модель Вуда, если есть не менее четырёх измерений. Пороги сигналов хранятся в `data/rules.json`. При нехватке данных показатель не подменяется выдуманным значением.

## Проверки и запуск

```powershell
python -m unittest discover -s tests -q
python scripts/smoke_test.py https://boviid.onrender.com
```

Локально: `python -m pip install -r requirements.txt`, затем `python server.py`. В контейнере: `docker compose up --build`

## Проверка на нагрузке (29.11.2026)

`python scripts/benchmark_scale.py` generates a temporary synthetic workbook with 2,255 animals and exactly 80,000 events; it contains no organizer data and is not committed. Latest Windows run (30 Nov 2026): import 42.59 s; full state API 5.81 s cold / 4.32 s cached; Chrome first view 6.47 s; 15-row registry 0.14 s; timeline 2.78 s; data quality 0.44 s; calendar 0.31 s. The 2-second target is not met for import, state API, first view, or timeline. These are local Windows/SQLite measurements, not Render measurements.

Независимая сверка: `python -m pip install -r requirements-audit.txt`, затем `python scripts/reconcile_workbook.py "C:\path\to\Кейс 1.xlsx"`. На исходной книге организаторов pandas и приложение совпали: животных 2 255, в стаде 1 121, ИНЖ требуют проверки 6, повторяющиеся инвентарные номера 66 групп, осеменения без результата УЗИ 274. Исходный файл остаётся вне репозитория.

## Защита входа и запросов

Cookie сессии отмечается `HttpOnly`, `SameSite=Lax` и `Secure` в production. Сервер отклоняет запросы записи с чужим `Origin` или `Sec-Fetch-Site: cross-site`; неудачные входы ограничены десятью попытками с одного адреса за десять минут. API проверяет роль на сервере. Эти меры — защита демонстрационного прототипа, а не замена промышленной схемы идентификации и управления секретами.

Для локальной проверки качества установите `python -m pip install -r requirements-dev.txt`, затем запустите `python -m unittest discover -s tests -q` и `python -m ruff check .`. CI выполняет те же проверки на GitHub Actions.

## Быстрая проверка экранов

Playwright-проверка прошла по доступным разделам для зоотехника, ветеринара, оператора и руководителя при ширине 1440 и 375 px. На телефоне обнаружилось горизонтальное переполнение верхней панели из-за дублирующих бейджа набора данных и роли; на узком экране они скрыты, роль остаётся в карточке пользователя. Повторный проход: горизонтального переполнения нет во всех проверенных разделах. Это проверка навигации и ширины страницы; она не заменяет ручную проверку всех форм и состояний сети.


## Project guides

- Architecture and data model: `docs/ARCHITECTURE.md`
- Pilot deployment and data transfer: `docs/PILOT.md`
- Jury walkthrough: `docs/DEMO_SCRIPT.md`
- Screen audit: `docs/AUDIT.md`
- Scale measurements: `docs/SCALE_BENCHMARK.md`

Screenshots: `docs/screenshots/overview.png`, `docs/screenshots/animals.png`, and `docs/screenshots/data-quality.png`.

## Интерпретация даты и списка «Требуют проверки»

«Дата данных» — максимальная дата события из историй животных и листов событий; даты рождения из реестра не считаются датой активности. Если последняя запись старше 30 дней, относительные расчёты и календарь привязываются к ней. Для свежих данных расчёты идут от текущей даты. Чип в шапке показывает дату последнего события, а не дату выполнения расчёта.

Список «Требуют проверки» в аналитике включает животных, которые числятся в стаде, находятся в применимой группе и не имеют подтверждённой стельности после последнего отёла. Порог берётся из `data/rules.json`. Сначала показаны 50 записей; остальные доступны кнопкой «Показать все». Сводка рядом со списком показывает исключённые записи по причинам: животное не в стаде, группа не указана, группа вне расчёта или стельность подтверждена.
