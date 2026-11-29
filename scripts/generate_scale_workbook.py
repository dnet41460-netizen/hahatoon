"""Generate a deterministic, non-production workbook for scale checks."""
from __future__ import annotations

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from import_tools import IMPORT_SCHEMA, _serialize_xlsx


ANIMAL_COUNT = 2_255
EVENT_COUNTS = {
    "Контрольные дойки": 19_000,
    "Ветжурнал": 29_000,
    "Перемещения": 20_000,
    "Осеменения": 6_000,
    "Отёлы": 2_000,
    "Ветмероприятия": 3_000,
    "Выбытие": 1_000,
}


def build_workbook(seed: int = 20261129) -> bytes:
    """Build 2,255 artificial cows and exactly 80,000 artificial events."""
    rng = random.Random(seed)
    today = date.today()
    date_pool = [(today - timedelta(days=offset)).strftime("%d.%m.%Y") for offset in range(2_200)]
    registry_headers = ["Инв. №", "ИНЖ", "Кличка", "Пол", "Порода", "Дата рождения", "Мать", "Отец",
                        "Происхождение", "Номер страны происхождения", "Дата поступления", "Группа", "Статус", "Примечание"]
    sheet_rows: dict[str, list[list[object]]] = {"Реестр": [registry_headers]}
    # The current vet-journal linker recognizes a leading numeric inventory ID.
    inventories = [str(1_000_000 + index) for index in range(1, ANIMAL_COUNT + 1)]
    tags = [f"KZT{index:09d}" for index in range(1, ANIMAL_COUNT + 1)]
    groups = ("Дойное 1", "Дойное 2", "Раздой", "Сухостой", "Нетели")
    for index, (inventory, tag) in enumerate(zip(inventories, tags), 1):
        birth = today - timedelta(days=rng.randint(100, 2_800))
        sheet_rows["Реестр"].append([inventory, tag, f"Корова {index:04d}", "Корова", "Голштинская",
                                      birth.strftime("%d.%m.%Y"), "", "", "Синтетические данные", "KZ",
                                      birth.strftime("%d.%m.%Y"), groups[index % len(groups)], "В стаде", ""])

    for name, count in EVENT_COUNTS.items():
        headers = list(IMPORT_SCHEMA[name])
        sheet_rows[name] = [headers]
        for row_index in range(count):
            animal_index = rng.randrange(ANIMAL_COUNT)
            inventory, tag = inventories[animal_index], tags[animal_index]
            event_date = date_pool[rng.randrange(len(date_pool))]
            if name == "Контрольные дойки":
                values = {"Animal ID": inventory, "ИНЖ": tag, "Test date": event_date,
                          "Milk (kg)": round(rng.uniform(12, 42), 1), "Fat (%)": 3.8,
                          "Protein (%)": 3.2, "SCC (x1000/ml)": 160, "DIM": rng.randint(1, 305)}
            elif name == "Ветжурнал":
                values = {"Дата": event_date, "Животное": inventory, "ИНЖ": tag, "Диагноз": "Плановый осмотр",
                          "Препарат": "Синтетический препарат", "Доза": "По назначению",
                          "Способ введения": "Перорально", "Курс, дн.": 3,
                          "Ожидание по молоку, дн.": 0, "Ветврач": "Демо"}
            elif name == "Перемещения":
                values = {"Дата": event_date, "Инв. №": inventory, "ИНЖ": tag,
                          "Откуда": groups[animal_index % len(groups)],
                          "Куда": groups[(animal_index + 1) % len(groups)], "Основание": "Плановое"}
            elif name == "Осеменения":
                ultrasound_date = (today - timedelta(days=rng.randint(1, 240))).strftime("%d.%m.%Y")
                values = {"Дата": event_date, "Инв. №": inventory, "ИНЖ": tag, "Бык": "Бык-демо",
                          "Семя с заданным полом": "Нет", "Техник": "Демо", "Как выявили готовность": "Наблюдение",
                          "Дата УЗИ": ultrasound_date if row_index % 10 else "",
                          "Результат УЗИ": "Стельная" if row_index % 10 else ""}
            elif name == "Отёлы":
                values = {"Дата отёла": event_date, "Инв. № коровы": inventory, "ИНЖ": tag,
                          "№ лактации": 1 + row_index % 5, "Ход отёла": "Без осложнений",
                          "Пол телёнка": "Тёлочка", "Вес телёнка, кг": 38,
                          "Инв. № телёнка": f"CALF-{row_index + 1:06d}", "Примечание": "Синтетические данные"}
            elif name == "Ветмероприятия":
                values = {"Дата": event_date, "ИНЖ": tag, "Мероприятие": "Вакцинация",
                          "Препарат / метод": "Вакцина демо", "Серия": "DEMO-001", "Результат": "Выполнено"}
            else:
                values = {"Дата": event_date, "Инв. №": inventory, "ИНЖ": tag,
                          "Вид выбытия": "Выбытие тестовой записи", "Причина": "Синтетические данные",
                          "Живой вес, кг": 500, "Акт №": f"DEMO-{row_index + 1:06d}"}
            sheet_rows[name].append([values.get(header, "") for header in headers])

    bull_headers = list(IMPORT_SCHEMA["Быки"])
    sheet_rows["Быки"] = [bull_headers, ["B-001", "Бык-демо", "Голштинская", "Демо", "Казахстан"]]
    return _serialize_xlsx(sheet_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", default=".boviid/scale-2255.xlsx")
    parser.add_argument("--seed", type=int, default=20261129)
    args = parser.parse_args()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = build_workbook(args.seed)
    output.write_bytes(payload)
    print(f"Created {output}: {ANIMAL_COUNT:,} animals, {sum(EVENT_COUNTS.values()):,} events, {len(payload):,} bytes")


if __name__ == "__main__":
    main()
