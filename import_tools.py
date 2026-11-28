"""Workbook import mapping and dependency-free XLSX template generation."""
from __future__ import annotations

import difflib
import io
import re
import zipfile
from collections.abc import Mapping
from xml.sax.saxutils import escape

from domain import EXPECTED_SHEETS, analyze_book, key_text


IMPORT_SCHEMA: dict[str, dict[str, tuple[str, ...]]] = {
    "Реестр": {
        "Инв. №": ("Инв №", "Inventory ID", "Animal ID", "Номер животного", "ID животного"),
        "ИНЖ": ("Индивидуальный номер", "Tag", "Animal tag", "Тег", "Код ИНЖ"),
        "Кличка": ("Имя", "Name", "Кличка животного"),
        "Пол": ("Sex", "Пол животного"),
        "Порода": ("Breed", "Порода животного"),
        "Дата рождения": ("Дата рожд.", "Birth date", "DOB", "Рождение"),
        "Мать": ("Mother", "Номер матери", "ИНЖ матери"),
        "Отец": ("Father", "Бык-отец", "ИНЖ отца"),
        "Происхождение": ("Origin", "Источник происхождения"),
        "Номер страны происхождения": ("Country origin number", "Country number"),
        "Дата поступления": ("Arrival date", "Date received"),
        "Группа": ("Group", "Производственная группа"),
        "Статус": ("Status", "Состояние"),
        "Примечание": ("Note", "Комментарий"),
    },
    "Осеменения": {
        "Дата": ("Дата осеменения", "Insemination date", "Date"),
        "Инв. №": ("Инв №", "Animal ID", "Inventory ID", "Номер коровы"),
        "Бык": ("Bull", "Семенной бык"),
        "Семя с заданным полом": ("Sexed semen", "Sex sorted"),
        "Техник": ("Technician", "Inseminator"),
        "Как выявили готовность": ("Heat detection", "Estrus detection"),
        "Дата УЗИ": ("УЗИ дата", "Ultrasound date", "Дата проверки стельности"),
        "Результат УЗИ": ("УЗИ результат", "Ultrasound result", "Результат проверки"),
    },
    "Отёлы": {
        "Дата отёла": ("Отёл", "Дата отела", "Date", "Calving date"),
        "Инв. № коровы": ("Коровы", "Animal ID", "Номер коровы", "Cow ID"),
        "№ лактации": ("Лактация", "Lactation number"),
        "Ход отёла": ("Calving course", "Течение отёла"),
        "Пол телёнка": ("Пол", "Sex", "Пол теленка", "Calf sex"),
        "Вес телёнка, кг": ("Вес теленка", "Calf weight"),
        "Инв. № телёнка": ("Номер телёнка", "Calf ID", "Номер теленка"),
        "Примечание": ("Note", "Комментарий"),
    },
    "Контрольные дойки": {
        "Animal ID": ("Инв. №", "Inventory ID", "Номер животного"),
        "Test date": ("Дата", "Дата контрольной дойки", "Milk test date"),
        "Milk (kg)": ("Удой за сутки", "Удой", "Milk", "Молоко, кг"),
        "Fat (%)": ("Жир", "Жирность", "Fat"),
        "Protein (%)": ("Белок", "Protein"),
        "SCC (x1000/ml)": ("Соматические клетки", "SCC", "КСК"),
        "DIM": ("Days in Milk", "День лактации"),
    },
    "Ветжурнал": {
        "Дата": ("Date", "Дата лечения"),
        "Животное": ("Animal", "Номер животного", "Кличка или инв. номер"),
        "Диагноз": ("Diagnosis", "Заболевание"),
        "Препарат": ("Medicine", "Лекарство"),
        "Доза": ("Dose",),
        "Способ введения": ("Route", "Метод введения"),
        "Курс, дн.": ("Курс", "Course days", "Длительность курса"),
        "Ожидание по молоку, дн.": ("Ожидание", "Milk withdrawal days"),
        "Ветврач": ("Ветеринар", "Veterinarian", "Врач"),
    },
    "Ветмероприятия": {
        "Дата": ("Date", "Дата вакцинации"),
        "ИНЖ": ("Tag", "Индивидуальный номер"),
        "Мероприятие": ("Мероприятия", "Activity", "Procedure"),
        "Препарат / метод": ("Препарат", "Метод", "Medicine", "Method"),
        "Серия": ("Batch", "Партия"),
        "Результат": ("Result",),
    },
    "Перемещения": {
        "Дата": ("Date", "Дата перемещения"),
        "Инв. №": ("Animal ID", "Inventory ID", "Номер животного"),
        "Откуда": ("Из группы", "From", "Исходная группа"),
        "Куда": ("В группу", "To", "Новая группа"),
        "Основание": ("Причина", "Reason"),
    },
    "Выбытие": {
        "Дата": ("Дата выбытия", "Date", "Exit date"),
        "ИНЖ": ("Tag", "Индивидуальный номер"),
        "Инв. №": ("Animal ID", "Inventory ID", "Номер животного"),
        "Вид выбытия": ("Тип выбытия", "Exit type"),
        "Причина": ("Reason",),
        "Живой вес, кг": ("Вес", "Live weight"),
        "Акт №": ("Номер акта", "Act number"),
    },
    "Быки": {
        "Код": ("Code", "ID быка"),
        "Кличка": ("Имя", "Name", "Bull name"),
        "Порода": ("Breed",),
        "Поставщик": ("Supplier",),
        "Страна": ("Country",),
    },
}

# The animal tag disambiguates reused collar numbers during export/import.
for _event_sheet in ("Осеменения", "Отёлы", "Контрольные дойки", "Ветжурнал", "Ветмероприятия", "Перемещения", "Выбытие"):
    IMPORT_SCHEMA[_event_sheet].setdefault("ИНЖ", ("Animal tag", "Tag"))

SHEET_ALIASES = {
    "Реестр": ("реестр животных", "животные", "коровы", "стадо", "registry", "animals", "herd"),
    "Осеменения": ("осеменение", "осеменения", "случки", "insemination", "inseminations", "breeding"),
    "Отёлы": ("отелы", "отел", "отелы и телята", "calving", "calvings"),
    "Контрольные дойки": ("дойки", "контроль молока", "удой", "milk", "milk tests", "контрольные удои"),
    "Ветжурнал": ("ветеринарный журнал", "лечение", "ветеринария", "vet journal", "treatments"),
    "Ветмероприятия": ("вакцинации", "ветеринарные мероприятия", "вакцины", "vaccinations", "vet actions"),
    "Перемещения": ("движение", "перемещение", "переводы", "movements"),
    "Выбытие": ("списание", "выбракованные", "реализация", "exit", "exits", "culling"),
    "Быки": ("справочник быков", "бык", "быки производители", "bulls", "sires"),
}


def _similarity(left: object, right: object) -> float:
    a, b = key_text(left), key_text(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if a in b or b in a:
        return 0.86 * min(len(a), len(b)) / max(len(a), len(b)) + 0.14
    return difflib.SequenceMatcher(None, a, b).ratio()


def _column_matches(target_sheet: str, headers: list[str]) -> dict[str, dict]:
    result = {}
    claimed: set[str] = set()
    for target, aliases in IMPORT_SCHEMA[target_sheet].items():
        candidates = []
        for header in headers:
            if header in claimed:
                continue
            score = max(_similarity(header, alias) for alias in (target, *aliases))
            candidates.append((score, header))
        score, header = max(candidates, default=(0.0, ""))
        if score < 0.58:
            header = ""
        else:
            claimed.add(header)
        result[target] = {"source": header, "confidence": round(score, 2)}
    return result


def suggest_mapping(book: dict) -> dict:
    raw_sheets = book.get("sheets", {})
    candidates = []
    for source_name, data in raw_sheets.items():
        headers = [str(header) for header in data.get("headers", [])]
        for target in EXPECTED_SHEETS:
            name_score = max(_similarity(source_name, alias) for alias in (target, *SHEET_ALIASES[target]))
            columns = _column_matches(target, headers)
            matched = sum(1 for match in columns.values() if match["source"])
            header_score = matched / max(1, min(4, len(IMPORT_SCHEMA[target])))
            score = 0.58 * name_score + 0.42 * header_score
            candidates.append((score, source_name, target, columns))
    selected: dict[str, tuple] = {}
    used_sources: set[str] = set()
    for score, source_name, target, columns in sorted(candidates, reverse=True, key=lambda item: item[0]):
        if score < 0.18 or target in selected or source_name in used_sources:
            continue
        selected[target] = (score, source_name, columns)
        used_sources.add(source_name)

    sheets = []
    mapping = {}
    for target in EXPECTED_SHEETS:
        selected_row = selected.get(target)
        source_name = selected_row[1] if selected_row else ""
        columns = selected_row[2] if selected_row else {name: {"source": "", "confidence": 0} for name in IMPORT_SCHEMA[target]}
        rows = raw_sheets.get(source_name, {}).get("rows", [])
        sheet_mapping = {name: value["source"] for name, value in columns.items() if value["source"]}
        mapping[target] = {"sheet": source_name, "columns": sheet_mapping}
        sheets.append({"target": target, "source": source_name,
                       "confidence": round(selected_row[0], 2) if selected_row else 0,
                       "columns": [{"target": name, **value} for name, value in columns.items()],
                       "rowCount": len(rows), "preview": rows[:20]})
    return {"mapping": mapping, "sheets": sheets,
            "sourceSheets": [{"name": name, "headers": data.get("headers", []), "rowCount": len(data.get("rows", []))}
                             for name, data in raw_sheets.items()]}


def apply_mapping(book: dict, mapping: Mapping | None = None) -> dict:
    suggestions = suggest_mapping(book)
    supplied = mapping if isinstance(mapping, Mapping) else {}
    result = {"fileName": book.get("fileName", ""), "sheets": {}}
    for target in EXPECTED_SHEETS:
        config = supplied.get(target) if isinstance(supplied.get(target), Mapping) else suggestions["mapping"].get(target, {})
        source_name = str(config.get("sheet") or "")
        source_data = book.get("sheets", {}).get(source_name, {})
        source_headers = [str(header) for header in source_data.get("headers", [])]
        selected_columns = config.get("columns") if isinstance(config.get("columns"), Mapping) else {}
        fallback = suggestions["mapping"].get(target, {}).get("columns", {})
        columns = {}
        for canonical in IMPORT_SCHEMA[target]:
            chosen = selected_columns.get(canonical, fallback.get(canonical, ""))
            columns[canonical] = chosen if chosen in source_headers else ""
        rows = []
        for source_row in source_data.get("rows", []):
            row = dict(source_row)
            row["_sourceSheet"] = source_name or target
            for canonical, source_column in columns.items():
                if source_column:
                    row[canonical] = source_row.get(source_column, "")
            rows.append(row)
        result["sheets"][target] = {"headers": list(dict.fromkeys(source_headers + list(columns))), "rows": rows}
    return result


def analyze_preview(book: dict, mapping: Mapping | None = None) -> dict:
    suggestions = suggest_mapping(book)
    normalized = apply_mapping(book, mapping or suggestions["mapping"])
    result = analyze_book(normalized)
    events = sum(len(animal.get("history", [])) for animal in result.get("animals", []))
    return {"fileName": result["fileName"], "mapping": mapping or suggestions["mapping"],
            "mappingSuggestions": suggestions["sheets"], "sourceSheets": suggestions["sourceSheets"],
            "previewRows": normalized["sheets"]["Реестр"]["rows"][:20],
            "summary": result["diagnostics"]["summary"], "sheets": result["diagnostics"]["sheets"],
            "normalizationReport": result["normalizationReport"], "warnings": result["warnings"],
            "animalsToCreate": len(result["animals"]), "eventsToCreate": events,
            "reviewCount": result["normalizationReport"]["reviewRows"]}


def mapping_preview(book: dict) -> dict:
    """Return workbook structure and suggested mappings without analyzing all rows."""
    suggestions = suggest_mapping(book)
    registry_sheet = suggestions["mapping"].get("Реестр", {}).get("sheet", "")
    preview_rows = book.get("sheets", {}).get(registry_sheet, {}).get("rows", [])[:20]
    return {"fileName": book.get("fileName", ""), "mapping": suggestions["mapping"],
            "mappingSuggestions": suggestions["sheets"], "sourceSheets": suggestions["sourceSheets"],
            "previewRows": preview_rows}


def _column_name(index: int) -> str:
    value = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        value = chr(65 + remainder) + value
    return value


def _worksheet_xml(rows: list[list[object]]) -> str:
    output = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
    for row_index, row in enumerate(rows, 1):
        output.append(f'<row r="{row_index}">')
        for col_index, value in enumerate(row, 1):
            ref = f"{_column_name(col_index)}{row_index}"
            content = escape(str(value if value is not None else ""))
            output.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{content}</t></is></c>')
        output.append('</row>')
    output.append('</sheetData></worksheet>')
    return "".join(output)


TEMPLATE_EXAMPLES = {
    "Реестр": ["Пример-001", "KZT000000001", "Пример коровы", "Корова", "Голштинская", "15.04.2022", "", "", "Хозяйство", "KZ", "01.06.2022", "Дойное 1", "В стаде", "Пример — удалить перед импортом"],
    "Осеменения": ["01.03.2026", "Пример-001", "Пример быка", "Нет", "", "", "30.03.2026", "Ожидает"],
    "Отёлы": ["01.12.2025", "Пример-001", "2", "Без осложнений", "Тёлочка", "38", "ТЕЛ-001", "Пример — удалить перед импортом"],
    "Контрольные дойки": ["Пример-001", "15.10.2026", "28.5", "3.8", "3.2", "150", "120"],
    "Ветжурнал": ["15.10.2026", "Пример-001", "Осмотр", "Пример препарата", "По назначению", "Перорально", "3", "0", "Ветеринар"],
    "Ветмероприятия": ["15.10.2026", "KZT000000001", "Вакцинация", "Пример препарата", "Серия-001", "Выполнено"],
    "Перемещения": ["15.10.2026", "Пример-001", "Дойное 1", "Раздой", "Плановое перемещение"],
    "Выбытие": ["15.10.2026", "KZT000000001", "Пример-001", "Реализация", "Пример причины", "500", "Акт-001"],
    "Быки": ["B-001", "Пример быка", "Голштинская", "Пример поставщика", "Казахстан"],
}


def template_xlsx() -> bytes:
    sheet_headers = {
        "Реестр": ["Инв. №", "ИНЖ", "Кличка", "Пол", "Порода", "Дата рождения", "Мать", "Отец", "Происхождение", "Номер страны происхождения", "Дата поступления", "Группа", "Статус", "Примечание"],
        "Осеменения": ["Дата", "Инв. №", "ИНЖ", "Бык", "Семя с заданным полом", "Техник", "Как выявили готовность", "Дата УЗИ", "Результат УЗИ"],
        "Отёлы": list(IMPORT_SCHEMA["Отёлы"]),
        "Контрольные дойки": list(IMPORT_SCHEMA["Контрольные дойки"]),
        "Ветжурнал": list(IMPORT_SCHEMA["Ветжурнал"]),
        "Ветмероприятия": list(IMPORT_SCHEMA["Ветмероприятия"]),
        "Перемещения": list(IMPORT_SCHEMA["Перемещения"]),
        "Выбытие": list(IMPORT_SCHEMA["Выбытие"]),
        "Быки": list(IMPORT_SCHEMA["Быки"]),
    }
    descriptions = {
        "Инв. №": "Идентификатор на ошейнике; может повторяться со временем. Не заменяет ИНЖ.",
        "ИНЖ": "Идентификатор животного. Рекомендуемый формат KZ/T + 9 цифр; исходное значение сохраняется.",
        "Дата": "Дата в формате ДД.ММ.ГГГГ или ячейка Excel типа Дата.",
        "Дата рождения": "Дата в формате ДД.ММ.ГГГГ или ячейка Excel типа Дата.",
        "Статус": "Пример: В стаде, Карантин, Выбыло. Допускаются исходные варианты написания.",
        "Группа": "Пример: Дойное 1, Дойное 2, Раздой, Сухостой, Нетели.",
        "Пол телёнка": "Пример: Тёлочка или Бычок; допустимы исходные варианты.",
        "Milk (kg)": "Число в кг. Пустое значение, 0 и аномальные значения попадут в проверку.",
    }
    instruction_rows = [["Лист", "Колонка", "Обязательность", "Формат / допустимые значения", "Пример", "Пояснение"]]
    for sheet, headers in sheet_headers.items():
        for index, header in enumerate(headers):
            required = "Ключевая" if (sheet, header) in {("Реестр", "ИНЖ"), ("Реестр", "Инв. №")} else "Необязательная"
            guidance = descriptions.get(header, "Текст или число; пустые и нестандартные значения будут показаны в отчёте.")
            example = TEMPLATE_EXAMPLES[sheet][index] if index < len(TEMPLATE_EXAMPLES[sheet]) else ""
            instruction_rows.append([sheet, header, required, guidance, example,
                                     "Оставьте исходное значение: автоматические преобразования и сомнения отображаются в отчёте."])
    instruction_rows.extend([
        ["Все листы", "Строка заголовков", "Да", "Заголовки в первой строке", "Инв. №", "Сопоставление можно скорректировать в мастере импорта."],
        ["Все листы", "Строка-пример", "Удалить", "Удалите пример перед загрузкой", "Пример коровы", "Примеры нужны только для ориентира и не являются данными хозяйства."],
        ["Все листы", "Даты", "—", "ДД.ММ.ГГГГ, ДД.ММ.ГГ или дата Excel", "15.04.2022", "Нераспознанные даты не исправляются молча и отмечаются для сверки."],
    ])
    sheet_data = {name: [headers, TEMPLATE_EXAMPLES[name]] for name, headers in sheet_headers.items()}
    sheet_data["Инструкция"] = instruction_rows
    return _serialize_xlsx(sheet_data)


def export_xlsx(snapshot: dict, animals: list[dict], records: dict[str, list[dict]]) -> bytes:
    """Build a workbook from imported source rows plus app-entered changes."""
    sheet_data = {}
    imported_sheets = snapshot.get("sheets", {}) if isinstance(snapshot, dict) else {}
    for name in EXPECTED_SHEETS:
        source = imported_sheets.get(name) or {}
        headers = list(source.get("headers") or IMPORT_SCHEMA.get(name, {}).keys())
        rows = [dict(row) for row in source.get("rows", [])]
        sheet_data[name] = [headers] + [[row.get(header, "") for header in headers] for row in rows]

    event_sheets = {"Осеменения", "Отёлы", "Контрольные дойки", "Ветжурнал", "Ветмероприятия", "Перемещения", "Выбытие"}
    animal_by_uid = {animal.get("uid"): animal for animal in animals}
    source_tags = {}
    for animal in snapshot.get("animals", []):
        tag = animal.get("injOriginal") or animal.get("inj", "")
        for event in animal.get("history", []):
            sheet, row_number = event.get("sourceSheet"), event.get("sourceRow", event.get("row"))
            if sheet and row_number is not None and tag:
                source_tags[(sheet, str(row_number))] = tag
    for sheet in event_sheets:
        rows = imported_sheets.get(sheet, {}).get("rows", [])
        headers = sheet_data[sheet][0]
        if "ИНЖ" not in headers:
            headers.append("ИНЖ")
        for row in rows:
            row_number = row.get("_row")
            row["ИНЖ"] = source_tags.get((sheet, str(row_number)), "")
        sheet_data[sheet] = [headers] + [[row.get(header, "") for header in headers] for row in rows]

    registry = sheet_data["Реестр"]
    registry_headers = registry[0]
    imported_uids = {item.get("uid") for item in snapshot.get("animals", [])}
    for animal in animals:
        if animal.get("uid") not in imported_uids:
            values = {"Инв. №": animal.get("id"), "ИНЖ": animal.get("injOriginal") or animal.get("inj"),
                      "Кличка": animal.get("name"), "Пол": animal.get("sex"), "Порода": animal.get("breed"),
                      "Дата рождения": animal.get("birth"), "Группа": animal.get("group"), "Статус": animal.get("status")}
            registry.append([values.get(header, "") for header in registry_headers])

    mappings = {
        "insemination": ("Осеменения", {"Дата": "date", "Инв. №": "inventory", "ИНЖ": "inj", "Бык": "bull", "Семя с заданным полом": "sexedSemen", "Техник": "technician", "Как выявили готовность": "heatDetection", "Дата УЗИ": "ultrasoundDate", "Результат УЗИ": "ultrasoundResult"}),
        "calving": ("Отёлы", {"Дата отёла": "date", "Инв. № коровы": "inventory", "ИНЖ": "inj", "№ лактации": "lactation", "Ход отёла": "calvingCourse", "Пол телёнка": "calfSex", "Вес телёнка, кг": "calfWeight", "Инв. № телёнка": "calfId", "Примечание": "note"}),
        "milk": ("Контрольные дойки", {"Animal ID": "inventory", "Test date": "date", "Milk (kg)": "milk", "Fat (%)": "fat", "Protein (%)": "protein", "SCC (x1000/ml)": "scc", "DIM": "dim", "ИНЖ": "inj"}),
        "vet": ("Ветжурнал", {"Дата": "date", "Животное": "inventory", "ИНЖ": "inj", "Диагноз": "diagnosis", "Препарат": "medicine", "Доза": "dose", "Курс, дней": "courseDays", "Ожидание по молоку, дней": "milkWaitDays"}),
        "vaccine": ("Ветмероприятия", {"Дата": "date", "ИНЖ": "inj", "Мероприятие": "activity", "Препарат / метод": "method", "Серия": "batch", "Результат": "result"}),
        "movement": ("Перемещения", {"Дата": "date", "Инв. №": "inventory", "ИНЖ": "inj", "Откуда": "from", "Куда": "to", "Основание": "reason"}),
        "exit": ("Выбытие", {"Дата": "date", "Инв. №": "inventory", "ИНЖ": "inj", "Вид выбытия": "exitType", "Причина": "reason", "Живой вес, кг": "weight", "Акт №": "act"}),
    }
    for uid, items in records.items():
        animal = animal_by_uid.get(uid, {})
        for item in items:
            target = mappings.get(item.get("type"))
            if not target:
                continue
            sheet, fields = target
            headers = sheet_data[sheet][0]
            values = {header: item.get(key, "") for header, key in fields.items()}
            for header in ("Инв. №", "Инв. № коровы", "Animal ID"):
                if header in headers and not values.get(header):
                    values[header] = animal.get("id", "")
            for header in ("ИНЖ",):
                if header in headers and not values.get(header):
                    values[header] = animal.get("injOriginal") or animal.get("inj", "")
            if "Животное" in headers and not values.get("Животное"):
                values["Животное"] = animal.get("id") or animal.get("name", "")
            sheet_data[sheet].append([values.get(header, "") for header in headers])
    return _serialize_xlsx(sheet_data)


def _serialize_xlsx(sheet_data: dict[str, list[list]]) -> bytes:
    names = list(sheet_data)
    workbook_sheets = "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(names, 1))
    content_types = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>']
    content_types.extend(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(names) + 1))
    content_types.append('</Types>')
    relationships = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>']
    workbook_relationships = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    workbook_relationships.extend(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(names) + 1))
    workbook_relationships.append('</Relationships>')
    workbook_xml = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>{workbook_sheets}</sheets></workbook>'
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "".join(content_types))
        archive.writestr("_rels/.rels", "".join(relationships))
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", "".join(workbook_relationships))
        for index, (name, rows) in enumerate(sheet_data.items(), 1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _worksheet_xml(rows))
    return output.getvalue()

