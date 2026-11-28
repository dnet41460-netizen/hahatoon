# BoviID — цифровой паспорт КРС

Русскоязычный MVP для кейса 1 AI Industry Hackathon by SKO Hub. Прототип импортирует девять рабочих листов, ведёт паспорта животных и историю событий, помогает находить проблемы качества данных.

## Запуск локально

Нужны Python 3.10+ и доступ к индексу Python-пакетов при первой установке.

```powershell
python -m pip install -r requirements.txt
python server.py
```

Откройте <http://127.0.0.1:8000>. На пустой базе сервер автоматически загрузит обезличенную выборку из 300 животных с связанными записями из `data/sample/workbook.json`. Для своего набора выберите Excel в разделе импорта; исходная книга обрабатывается локально.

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

В Git включена только выборка примерно из 300 голов: клички, ИНЖ, инвентарные номера, быки, специалисты и текстовые заметки заменены псевдонимами; пустоты, разнобой написания и типы ошибок сохранены. Исходная книга не включена. `.gitignore` исключает исходные Excel/PDF/презентации, локальные БД, `.env` и среду Python.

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

Для Render подключите GitHub repository и примените `render.yaml`: он создаёт Docker web service, PostgreSQL и постоянный диск. После деплоя возьмите публичный URL сервиса и запустите `python scripts/smoke_test.py https://your-service-url`. Демо-пароль остаётся открытым только для хакатона. GitHub remote и URL прототипа пока не настроены.

Health endpoint `/health` возвращает версию сборки, доступность БД и число карточек. CI запускает тесты и проверку компиляции Python после push и pull request.


Уточнение DIM: кривая удоя группирует контрольные дойки в сегменты при снижении DIM. Эта группировка не заменяет даты отёлов; таймлайн показывает их отдельно. Если DIM нет, график не строится. Связь с родителями открывается только при единственном точном совпадении имени, ИНЖ или инвентарного номера; неоднозначные связи не создаются автоматически.



## Walkthrough and task queue

The header offers a short ?Case? mode and a full mode. The selection is saved per demo profile in browser storage; it changes visibility only and does not change permissions or API data. ?Demo in 2 minutes? uses the loaded data. Its veterinarian step switches to the demo veterinarian and opens a vaccine form for the first animal; the user must explicitly save the event. Closing the tour returns to the profile that started it.

A responsible specialist can manually close a verified queue item and add an optional note. The database stores the author and time, scoped to the import batch. A later workbook import therefore creates a fresh task queue. Closing a task does not remove source rows or change data-quality calculations. Managers can view the queue but cannot close items.

The new-event form can filter animals by name, inventory number, or INJ before the user selects a card.


## ???????? ??????? ????????

??? ????? ???????? ?????? ?????? `prev_hash` ? SHA-256 `entry_hash`; ? ??????? ??????? ????????? ????? ????????? ????????????? ??????? ? ??????? ?????? ?????? ? ??????????. ???????? 0004 ??????????? ??????? ??? ??? ??????????? ???????. ??? tamper-evident ??????? ?????: ??? ???????? ????????? ??? ???????? ?????? ???????, ?? ?? ???????? ?????????? ? ?? ???????? ?? ??????????????, ??????? ????? ?????????? ??? ???? ? ???????? ???.

???????? ???????? ???????? ????????????? ?? `GET /api/audit/verify`; ????? ???????? ?????????? ??????????? ??????? ? ID ?????? ?????????? ??????.
