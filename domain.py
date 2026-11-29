"""Workbook parsing, normalization, identity resolution and data quality checks."""
from __future__ import annotations

import csv
import datetime as dt
import io
import math
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, OrderedDict, defaultdict
from functools import lru_cache
from threading import Lock
from typing import Any

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
DOC_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
EXPECTED_SHEETS = ["Реестр", "Осеменения", "Отёлы", "Контрольные дойки", "Ветжурнал", "Ветмероприятия", "Перемещения", "Выбытие", "Быки"]
DATE_MARKERS = ("дата", "date", "birth", "рождения")


def text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def key_text(value: Any) -> str:
    return _normalized_key(text(value))


@lru_cache(maxsize=4096)
def _normalized_key(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return re.sub(r"[^0-9a-zа-яқңғүұөһі]+", "", value)



def canonical_inj(value: Any) -> tuple[str, str]:
    original = text(value)
    cleaned = re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKC", original).upper())
    if not cleaned:
        return "", "requires_review"
    # Accepted demo/national tag formats. Keep unknown non-empty values searchable,
    # but never silently call them valid.
    if re.fullmatch(r"KZT\d{9}|T\d{9}", cleaned):
        return cleaned, "valid" if original == cleaned else "normalized"
    return cleaned, "requires_review"


def normalize_date(value: Any, *, date_1904: bool = False) -> dict[str, Any]:
    original = value
    if value is None or text(value) == "":
        return {"value": None, "status": "missing", "original": ""}
    if isinstance(value, (int, float)) and 1 <= float(value) <= 100000:
        epoch = dt.datetime(1904, 1, 1) if date_1904 else dt.datetime(1899, 12, 30)
        try:
            result = (epoch + dt.timedelta(days=float(value))).date()
            return {"value": result.isoformat(), "status": "ok", "original": original}
        except (OverflowError, ValueError):
            return {"value": None, "status": "invalid", "original": original}
    raw = text(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return {"value": value.date().isoformat() if isinstance(value, dt.datetime) else value.isoformat(), "status": "ok", "original": original}
    iso = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", raw)
    if iso:
        y, m, d = map(int, iso.groups())
        try:
            return {"value": dt.date(y, m, d).isoformat(), "status": "ok", "original": original}
        except ValueError:
            return {"value": None, "status": "invalid", "original": original}
    dmy = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", raw)
    slash = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", raw)
    match = dmy or slash
    if match:
        first, second, year = map(int, match.groups())
        if year < 100:
            year += 2000 if year < 70 else 1900
        ambiguous = bool(slash and first <= 12 and second <= 12 and first != second)
        # Farm exports are DMY. Ambiguous slash dates use that convention but are
        # explicitly marked for human review.
        day, month = first, second
        try:
            parsed = dt.date(year, month, day)
            return {"value": parsed.isoformat(), "status": "review" if ambiguous else "ok", "original": original}
        except ValueError:
            return {"value": None, "status": "invalid", "original": original}
    return {"value": None, "status": "invalid", "original": original}


_BREED_ALIASES = {
    "голштинская": "Голштинская", "голштинофризская": "Голштино-фризская", "голшт": "Голштинская",
    "чернопестрая": "Чёрно-пёстрая", "чп": "Чёрно-пёстрая", "ангусхголшт": "Помесь (ангус × голштинская)", "ангусxголшт": "Помесь (ангус × голштинская)",
    "помесьангус": "Помесь (ангус × голштинская)", "помесь": "Помесь",
    "абердинангусская": "Абердин-ангусская", "симментальская": "Симментальская",
}
_GROUP_ALIASES = {
    "дойное1": "Дойное 1", "дойнаягр1": "Дойное 1", "дойн1": "Дойное 1",
    "дойное2": "Дойное 2", "дойнаягр2": "Дойное 2", "дойн2": "Дойное 2",
    "сухостойные": "Сухостой", "сухостой": "Сухостой", "телятадо3мес": "Телята до 3 мес.",
    "телкидо3мес": "Телята до 3 мес.", "телки36мес": "Тёлки 3–6 мес.", "телки612мес": "Тёлки 6–12 мес.",
    "телкислучноговозраста": "Тёлки случного возраста", "нетели": "Нетели", "раздой": "Раздой",
    "новотельные": "Новотельные", "профилакторий": "Профилакторий", "госпиталь": "Госпиталь",
}
_CALF_SEX = {"т": "Тёлочка", "телочка": "Тёлочка", "телка": "Тёлочка", "f": "Тёлочка", "б": "Бычок", "бычок": "Бычок", "m": "Бычок"}


def canonical_value(kind: str, value: Any) -> tuple[str, bool]:
    raw = text(value)
    if not raw:
        return "", True
    key = key_text(raw)
    aliases = {"breed": _BREED_ALIASES, "group": _GROUP_ALIASES, "calf_sex": _CALF_SEX}.get(kind, {})
    if key in aliases:
        return aliases[key], True
    if kind == "bull":
        return raw, True  # resolved against the bull register during import
    return raw, False


_COL_INDEX_CACHE: OrderedDict[int, tuple[dict, dict[str, Any]]] = OrderedDict()
_COL_INDEX_CACHE_LIMIT = 8192
_COL_INDEX_CACHE_LOCK = Lock()


def _col(row: dict, aliases: tuple[str, ...] | list[str]) -> Any:
    identity = id(row)
    with _COL_INDEX_CACHE_LOCK:
        cached = _COL_INDEX_CACHE.get(identity)
        if cached is not None and cached[0] is row:
            index = cached[1]
            _COL_INDEX_CACHE.move_to_end(identity)
        else:
            index = {key_text(k): v for k, v in row.items()}
            _COL_INDEX_CACHE[identity] = (row, index)
            if len(_COL_INDEX_CACHE) > _COL_INDEX_CACHE_LIMIT:
                _COL_INDEX_CACHE.popitem(last=False)
    for alias in aliases:
        val = index.get(key_text(alias))
        if val not in (None, ""):
            return val
    for alias in aliases:
        needle = key_text(alias)
        found = next((v for k, v in index.items() if needle and needle in k and v not in (None, "")), None)
        if found is not None:
            return found
    return ""


def parse_xlsx(payload: bytes, filename: str) -> dict:
    try:
        book = zipfile.ZipFile(io.BytesIO(payload))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError("Файл не похож на книгу Excel .xlsx") from exc

    def read_xml(member: str):
        try:
            return ET.fromstring(book.read(member))
        except KeyError as exc:
            raise ValueError("В книге отсутствует обязательная таблица Excel") from exc

    shared = []
    if "xl/sharedStrings.xml" in book.namelist():
        root = read_xml("xl/sharedStrings.xml")
        shared = ["".join(t.text or "" for t in item.iter(f"{{{MAIN_NS}}}t")) for item in root.findall(f"{{{MAIN_NS}}}si")]
    workbook = read_xml("xl/workbook.xml")
    relationships = read_xml("xl/_rels/workbook.xml.rels")
    rel_map = {item.attrib["Id"]: item.attrib["Target"] for item in relationships.findall(f"{{{PKG_REL_NS}}}Relationship")}
    sheets: dict[str, dict] = {}

    def cell_col(ref: str) -> int:
        letters = re.match(r"[A-Z]+", ref.upper())
        if not letters:
            return 0
        result = 0
        for char in letters.group(0):
            result = result * 26 + ord(char) - 64
        return result - 1

    for sheet in workbook.findall(f".//{{{MAIN_NS}}}sheet"):
        name = sheet.attrib.get("name", "Лист")
        rel_id = sheet.attrib.get(f"{{{DOC_REL_NS}}}id")
        target = rel_map.get(rel_id, "")
        member = target.lstrip("/") if target.startswith("/") else "xl/" + target
        member = member.replace("xl/xl/", "xl/")
        if member not in book.namelist():
            continue
        root = read_xml(member)
        elements = root.findall(f".//{{{MAIN_NS}}}sheetData/{{{MAIN_NS}}}row")
        matrix = []
        for row in elements:
            values: list[Any] = []
            for cell in row.findall(f"{{{MAIN_NS}}}c"):
                col = cell_col(cell.attrib.get("r", ""))
                while len(values) <= col:
                    values.append("")
                kind = cell.attrib.get("t", "")
                value_node = cell.find(f"{{{MAIN_NS}}}v")
                value: Any = value_node.text if value_node is not None and value_node.text is not None else ""
                if kind == "s" and value != "":
                    try:
                        value = shared[int(value)]
                    except (ValueError, IndexError):
                        value = ""
                elif kind == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iter(f"{{{MAIN_NS}}}t"))
                elif kind == "b":
                    value = value == "1"
                elif kind not in ("str", "e") and value != "":
                    try:
                        number = float(value)
                        value = int(number) if number.is_integer() else number
                    except (TypeError, ValueError):
                        pass
                values[col] = value
            matrix.append(values)
        if not matrix:
            sheets[name] = {"headers": [], "rows": []}
            continue
        headers = [str(v).strip() if v not in (None, "") else f"Колонка {i+1}" for i, v in enumerate(matrix[0])]
        rows = []
        for row_num, line in enumerate(matrix[1:], start=2):
            record = {header: line[i] if i < len(line) else "" for i, header in enumerate(headers)}
            record["_row"] = row_num
            if any(value not in ("", None) for key, value in record.items() if key != "_row"):
                rows.append(record)
        sheets[name] = {"headers": headers, "rows": rows}
    return {"fileName": filename, "sheets": sheets}


def parse_csv(payload: bytes, filename: str) -> dict:
    decoded = None
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            decoded = payload.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        raise ValueError("Не удалось определить кодировку CSV (ожидается UTF-8 или Windows-1251)")
    sample = decoded[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t,")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(decoded), dialect=dialect)
    rows = []
    for row_num, row in enumerate(reader, start=2):
        item = {str(k or "").strip(): (v or "").strip() for k, v in row.items()}
        item["_row"] = row_num
        rows.append(item)
    if not rows and not reader.fieldnames:
        raise ValueError("CSV-файл пустой или в нём нет заголовков")
    sheet_name = "Реестр"
    return {"fileName": filename, "sheets": {sheet_name: {"headers": reader.fieldnames or [], "rows": rows}}}


def _date_fields(sheets: dict) -> list[dict]:
    findings = []
    for sheet_name, sheet in sheets.items():
        date_headers = [field for field in sheet["headers"] if any(marker in key_text(field) for marker in DATE_MARKERS)]
        if not date_headers:
            continue
        for row in sheet["rows"]:
            row_num = row.get("_row", "?")
            for field in date_headers:
                value = row.get(field)
                parsed = normalize_date(value)
                if parsed["status"] in ("review", "invalid"):
                    findings.append({"sheet": sheet_name, "row": row_num, "field": field, "value": text(value), "normalized": parsed["value"], "status": parsed["status"]})
    return findings


def analyze_book(book: dict) -> dict:
    sheets = book.get("sheets", {})
    for expected in EXPECTED_SHEETS:
        sheets.setdefault(expected, {"headers": [], "rows": []})
    registry = sheets["Реестр"]["rows"]
    index_by_inv: dict[str, list[dict]] = defaultdict(list)
    index_by_inj: dict[str, list[dict]] = defaultdict(list)
    animal_rows = []
    index_by_name: dict[str, list[dict]] = defaultdict(list)
    inj_findings = []
    variant_counts: dict[str, Counter] = defaultdict(Counter)

    # First pass records. Unique identifiers are preferred; inventory collisions
    # get separate stable row identities and are never merged by inventory number.
    for row in registry:
        inv_original = _col(row, ["Инв. №", "Инв №", "Animal ID", "Inventory ID"])
        inv = text(inv_original).removesuffix(".0")
        inj_original = _col(row, ["ИНЖ", "Индивидуальный номер", "Tag", "Animal tag"])
        inj, inj_status = canonical_inj(inj_original)
        birth_raw = _col(row, ["Дата рождения", "Дата рожд.", "Birth date"])
        birth = normalize_date(birth_raw)
        arrival_raw = _col(row, ["Дата поступления", "Дата прихода", "Дата прибытия", "Arrival date", "Date received"])
        arrival = normalize_date(arrival_raw)
        name = text(_col(row, ["Кличка", "Имя", "Name"]))
        breed_raw = _col(row, ["Порода", "Breed"])
        group_raw = _col(row, ["Группа", "Group"])
        breed, breed_known = canonical_value("breed", breed_raw)
        group, group_known = canonical_value("group", group_raw)
        animal = {
            "uid": "", "id": inv, "inventoryOriginal": text(inv_original), "inj": inj, "injOriginal": text(inj_original), "injStatus": inj_status,
            "name": name, "sex": text(_col(row, ["Пол", "Sex"])), "breed": breed, "breedOriginal": text(breed_raw),
            "birth": birth["value"] or "", "birthOriginal": text(birth_raw), "birthStatus": birth["status"],
            "arrivalDate": arrival["value"] or "", "arrivalDateOriginal": text(arrival_raw), "arrivalDateStatus": arrival["status"],
            "mother": text(_col(row, ["Мать", "Mother"])), "father": text(_col(row, ["Отец", "Father"])),
            "origin": text(_col(row, ["Происхождение", "Origin"])), "group": group or "Без группы", "groupOriginal": text(group_raw),
            "status": text(_col(row, ["Статус", "Status"])) or "не указан", "note": text(_col(row, ["Примечание", "Note"])),
            "milk": 0, "fat": 0, "protein": 0, "scc": 0, "sourceSheet": row.get("_sourceSheet") or "Реестр", "sourceRow": row.get("_row"), "history": [],
        }
        animal_rows.append(animal)
        if name:
            index_by_name[key_text(name)].append(animal)
        if inv:
            index_by_inv[key_text(inv)].append(animal)
        if inj:
            index_by_inj[inj].append(animal)
        if inj_status == "requires_review":
            inj_findings.append({"sheet": "Реестр", "row": row.get("_row"), "inventory": inv, "name": name, "value": text(inj_original), "status": "requires_review"})
        if breed_raw and not breed_known:
            variant_counts["Порода"][text(breed_raw)] += 1
        if group_raw and not group_known:
            variant_counts["Группа"][text(group_raw)] += 1

    inv_collisions = []
    for candidates in index_by_inv.values():
        distinct = {(a["inj"], key_text(a["birthOriginal"]), key_text(a["name"])) for a in candidates}
        if len(candidates) > 1 and len(distinct) > 1:
            inv_collisions.append({"inventory": candidates[0]["id"], "animals": [{"inj": a["inj"] or a["injOriginal"], "name": a["name"], "birth": a["birth"], "row": a["sourceRow"]} for a in candidates]})
    collision_invs = {key_text(x["inventory"]) for x in inv_collisions}
    duplicate_inj = []
    duplicate_inj_keys = set()
    for inj, candidates in index_by_inj.items():
        if len(candidates) > 1:
            duplicate_inj_keys.add(inj)
            duplicate_inj.append({"inj": inj, "animals": [{"inventory": a["id"], "name": a["name"], "birth": a["birth"], "row": a["sourceRow"]} for a in candidates], "identicalSourceRows": len({(a["id"], key_text(a["birthOriginal"])) for a in candidates}) == 1})
    for animal in animal_rows:
        if animal["inj"] and animal["inj"] not in duplicate_inj_keys:
            animal["uid"] = "inj:" + animal["inj"]
        elif key_text(animal["id"]) in collision_invs or animal["inj"] in duplicate_inj_keys:
            animal["uid"] = f"row:{animal['sourceRow']}"
        else:
            animal["uid"] = "inv:" + key_text(animal["id"]) + ":" + key_text(animal["birthOriginal"] or animal["name"])

    def resolve_inventory(value: Any) -> list[dict]:
        raw = text(value)
        # References in logs often store numeric ids as 1027.0.
        raw = re.sub(r"\.0$", "", raw)
        return index_by_inv.get(key_text(raw), [])

    def resolve_event_animal(row: dict, inventory: Any) -> list[dict]:
        inj, _status = canonical_inj(_col(row, ["\u0418\u041d\u0416", "Tag"]))
        tagged = index_by_inj.get(inj, []) if inj else []
        return tagged if len(tagged) == 1 else resolve_inventory(inventory)

    def add_history(animal: dict, event: dict, sheet: str, raw_row: dict):
        event["sourceSheet"] = raw_row.get("_sourceSheet") or sheet
        event["sourceRow"] = event.get("row", raw_row.get("_row"))
        event["autoCorrected"] = _row_was_corrected(raw_row)
        animal["history"].append(event)

    unresolved_links = []

    # Milk by inventory only when the registry key identifies one animal.
    milk_rows = sheets["Контрольные дойки"]["rows"]
    milk_anomalies = []
    milk_by_animal: dict[str, list[dict]] = defaultdict(list)
    for row in milk_rows:
        inv = _col(row, ["Animal ID", "Инв. №", "Inventory ID"])
        candidates = resolve_event_animal(row, inv)
        milk_raw = _col(row, ["Milk (kg)", "Удой за сутки", "Удой", "Milk"])
        try:
            amount = float(str(milk_raw).replace(",", ".")) if text(milk_raw) else None
        except ValueError:
            amount = None
        date = normalize_date(_col(row, ["Test date", "Дата", "Дата контрольной дойки"]))
        problem = None
        if amount is None:
            problem = "missing_or_invalid"
        elif amount == 0:
            problem = "zero"
        elif amount >= 80 or amount == 99.9:
            problem = "implausible_high"
        if problem:
            milk_anomalies.append({"sheet": "Контрольные дойки", "row": row.get("_row"), "inventory": text(inv), "date": date["value"] or text(_col(row, ["Test date", "Дата"])), "value": amount, "type": problem})
        if len(candidates) == 1:
            item = {"date": date["value"] or text(_col(row, ["Test date", "Дата"])), "dateStatus": date["status"], "milk": amount, "fat": _number(_col(row, ["Fat (%)", "Жир"])), "protein": _number(_col(row, ["Protein (%)", "Белок"])), "scc": _number(_col(row, ["SCC (x1000/ml)", "Соматические клетки"])), "dim": _number(_col(row, ["DIM", "Days in Milk"])), "row": row.get("_row"), "anomaly": problem}
            milk_by_animal[candidates[0]["uid"]].append(item)
            add_history(candidates[0], {"type": "milk", **item}, "Контрольные дойки", row)
        elif inv and candidates:
            unresolved_links.append({"sheet": "Контрольные дойки", "row": row.get("_row"), "value": text(inv), "reason": "inventory_collision", "candidates": [a["uid"] for a in candidates]})
    for animal in animal_rows:
        values = sorted(milk_by_animal.get(animal["uid"], []), key=lambda x: x["date"] or "")
        valid = [x for x in values if x["milk"] is not None and x["milk"] > 0 and x["anomaly"] is None]
        if values:
            latest = values[-1]
            animal.update({"milk": latest["milk"] or 0, "fat": latest["fat"], "protein": latest["protein"], "scc": latest["scc"], "milkDate": latest["date"]})
        animal["milkRecords"] = values
        animal["avgMilk"] = round(sum(x["milk"] for x in valid) / len(valid), 1) if valid else 0

    # Build a canonical bull dictionary for consistent history display.
    bulls = {}
    for bull in sheets["Быки"]["rows"]:
        code = text(_col(bull, ["Код", "Code"]))
        name = text(_col(bull, ["Кличка", "Имя", "Name"]))
        for val in (code, name):
            if val:
                bulls[key_text(val)] = name or code

    semen = sheets["Осеменения"]["rows"]
    semen_gaps = []
    for row in semen:
        inv = _col(row, ["Инв. №", "Animal ID"])
        candidates = resolve_event_animal(row, inv)
        date = normalize_date(_col(row, ["Дата", "Дата осеменения"]))
        ultrasound_date = normalize_date(_col(row, ["Дата УЗИ", "УЗИ дата"]))
        result = text(_col(row, ["Результат УЗИ", "УЗИ результат"]))
        bull_raw = text(_col(row, ["Бык", "Bull"]))
        bull = bulls.get(key_text(bull_raw), bull_raw)
        event = {"type": "insemination", "date": date["value"] or text(_col(row, ["Дата"])), "dateStatus": date["status"], "bull": bull, "ultrasoundDate": ultrasound_date["value"], "ultrasoundResult": result, "row": row.get("_row")}
        if not ultrasound_date["value"] or not result:
            semen_gaps.append({"sheet": "Осеменения", "row": row.get("_row"), "inventory": text(inv), "date": event["date"], "bull": bull, "type": "missing_ultrasound"})
        if len(candidates) == 1:
            add_history(candidates[0], event, "Осеменения", row)
        elif inv and candidates:
            unresolved_links.append({"sheet": "Осеменения", "row": row.get("_row"), "value": text(inv), "reason": "inventory_collision", "candidates": [a["uid"] for a in candidates]})

    calving_gaps = []
    calvings = sheets["Отёлы"]["rows"]
    for row in calvings:
        cow_id = _col(row, ["Инв. № коровы", "Коровы", "Animal ID"])
        candidates = resolve_event_animal(row, cow_id)
        date = normalize_date(_col(row, ["Дата отёла", "Отёл", "Date"]))
        calf_id = text(_col(row, ["Инв. № телёнка", "Номер телёнка", "Calf ID"]))
        calf_sex_raw = text(_col(row, ["Пол телёнка", "Пол", "Sex"]))
        calf_sex, known = canonical_value("calf_sex", calf_sex_raw)
        if calf_sex_raw and not known:
            variant_counts["Пол телёнка"][calf_sex_raw] += 1
        calf_candidates = resolve_inventory(calf_id)
        if calf_id and not calf_candidates:
            calving_gaps.append({"sheet": "Отёлы", "row": row.get("_row"), "inventory": text(cow_id), "calfId": calf_id, "date": date["value"] or text(_col(row, ["Дата отёла"])), "type": "calf_missing_registry"})
        event = {"type": "calving", "date": date["value"] or text(_col(row, ["Дата отёла"])), "lactation": text(_col(row, ["№ лактации", "Лактация"])), "calfId": calf_id, "calfSex": calf_sex or calf_sex_raw, "calfWeight": _number(_col(row, ["Вес телёнка, кг", "Вес теленка"])), "calvingCourse": text(_col(row, ["Ход отёла"])), "row": row.get("_row")}
        if len(candidates) == 1:
            add_history(candidates[0], event, "Отёлы", row)
        elif cow_id and candidates:
            unresolved_links.append({"sheet": "Отёлы", "row": row.get("_row"), "value": text(cow_id), "reason": "inventory_collision", "candidates": [a["uid"] for a in candidates]})

    vet_ambiguous = []
    vet_unmatched = []
    for row in sheets["Ветжурнал"]["rows"]:
        raw_subject = text(_col(row, ["Животное", "Инв. №", "Animal"]))
        leading_id = re.match(r"^\s*(\d{3,})", raw_subject)
        candidates = resolve_event_animal(row, leading_id.group(1)) if leading_id else []
        if not candidates and not leading_id and raw_subject:
            candidates = index_by_name.get(key_text(raw_subject), [])
        date = normalize_date(_col(row, ["Дата", "Date"]))
        event = {"type": "vet", "date": date["value"] or text(_col(row, ["Дата"])), "diagnosis": text(_col(row, ["Диагноз", "Diagnosis"])), "medicine": text(_col(row, ["Препарат", "Medicine"])), "dose": text(_col(row, ["Доза"])), "courseDays": _number(_col(row, ["Курс, дн.", "Курс"])), "milkWaitDays": _number(_col(row, ["Ожидание по молоку, дн.", "Ожидание"])), "veterinarian": text(_col(row, ["Ветврач", "Ветеринар"])), "row": row.get("_row")}
        if len(candidates) == 1:
            add_history(candidates[0], event, "Ветжурнал", row)
        elif len(candidates) > 1:
            vet_ambiguous.append({"sheet": "Ветжурнал", "row": row.get("_row"), "value": raw_subject, "reason": "requires_inj_link", "candidates": [{"uid": a["uid"], "inventory": a["id"], "inj": a["inj"], "name": a["name"], "birth": a["birth"]} for a in candidates]})
        else:
            vet_unmatched.append({"sheet": "Ветжурнал", "row": row.get("_row"), "value": raw_subject, "reason": "no_candidate"})

    vet_actions = sheets["Ветмероприятия"]["rows"]
    for row in vet_actions:
        inj, _ = canonical_inj(_col(row, ["ИНЖ", "Tag"]))
        candidates = index_by_inj.get(inj, [])
        date = normalize_date(_col(row, ["Дата", "Date"]))
        event = {"type": "vaccine", "date": date["value"] or text(_col(row, ["Дата"])), "activity": text(_col(row, ["Мероприятие", "Мероприятия"])), "method": text(_col(row, ["Препарат / метод", "Препарат", "Метод"])), "batch": text(_col(row, ["Серия"])), "result": text(_col(row, ["Результат"])), "row": row.get("_row")}
        if len(candidates) == 1:
            add_history(candidates[0], event, "Ветмероприятия", row)
        elif inj and len(candidates) > 1:
            unresolved_links.append({"sheet": "Ветмероприятия", "row": row.get("_row"), "value": inj, "reason": "duplicate_inj", "candidates": [a["uid"] for a in candidates]})

    movement_gaps = []
    for row in sheets["Перемещения"]["rows"]:
        inv = _col(row, ["Инв. №", "Animal ID"])
        candidates = resolve_event_animal(row, inv)
        date = normalize_date(_col(row, ["Дата", "Date"]))
        event = {"type": "movement", "date": date["value"] or text(_col(row, ["Дата"])), "from": text(_col(row, ["Откуда", "Из группы"])), "to": text(_col(row, ["Куда", "В группу"])), "reason": text(_col(row, ["Основание", "Причина"])), "row": row.get("_row")}
        if len(candidates) == 1:
            add_history(candidates[0], event, "Перемещения", row)
        elif inv:
            movement_gaps.append({"sheet": "Перемещения", "row": row.get("_row"), "inventory": text(inv), "type": "unlinked_movement", "candidates": [a["uid"] for a in candidates]})

    exit_gaps = []
    for row in sheets["Выбытие"]["rows"]:
        inv = _col(row, ["Инв. №", "Animal ID"])
        inj, inj_status = canonical_inj(_col(row, ["ИНЖ", "Tag"]))
        candidates = index_by_inj.get(inj, []) if inj else []
        if not candidates:
            candidates = resolve_event_animal(row, inv)
        date = normalize_date(_col(row, ["Дата", "Дата выбытия", "Date"]))
        event = {"type": "exit", "date": date["value"] or text(_col(row, ["Дата"])), "exitType": text(_col(row, ["Вид выбытия", "Тип выбытия"])), "reason": text(_col(row, ["Причина"])), "weight": _number(_col(row, ["Живой вес, кг", "Вес"])), "act": text(_col(row, ["Акт №", "Номер акта"])), "row": row.get("_row")}
        if len(candidates) == 1:
            add_history(candidates[0], event, "Выбытие", row)
        else:
            exit_gaps.append({"sheet": "Выбытие", "row": row.get("_row"), "inventory": text(inv), "inj": inj or text(_col(row, ["ИНЖ"])), "type": "exit_unlinked", "candidates": [a["uid"] for a in candidates]})

    date_findings = _date_fields(sheets)
    # Date validity for registry birth dates is also reflected on each profile.
    invalid_inj = [x for x in inj_findings]
    unknown_bulls = []
    for row in semen:
        bull = text(_col(row, ["Бык", "Bull"]))
        if bull and key_text(bull) not in bulls:
            variant_counts["Бык"][bull] += 1
            unknown_bulls.append(bull)
    incomplete = []
    missing_registry_dates = []
    for animal in animal_rows:
        if not animal["inj"] or not animal["birth"] or not animal["breed"] or not animal["history"]:
            incomplete.append(animal["uid"])
        missing_fields = [field for field, value, status in (
            ("birth", animal.get("birth"), animal.get("birthStatus")),
            ("arrivalDate", animal.get("arrivalDate"), animal.get("arrivalDateStatus")))
            if not value or status in ("missing", "invalid")]
        if missing_fields:
            missing_registry_dates.append({"uid": animal["uid"], "sheet": "Реестр", "row": animal.get("sourceRow"),
                                           "inventory": animal.get("id"), "name": animal.get("name"), "fields": missing_fields,
                                           "type": "missing_registry_dates"})
        animal["history"].sort(key=lambda x: (x.get("date") or "", x.get("row") or 0))

    normalization = {"normalizedRows": sum(1 for name, sheet in sheets.items() for row in sheet["rows"] if _row_was_corrected(row)),
                     "reviewRows": sum(len(diagnostics_list) for diagnostics_list in (date_findings, invalid_inj, inv_collisions, vet_ambiguous, vet_unmatched, milk_anomalies, semen_gaps, calving_gaps, exit_gaps, movement_gaps)),
                     "bySheet": {name: len(sheet["rows"]) for name, sheet in sheets.items()},
                     "reviewCategories": {"dates": len(date_findings), "inj": len(invalid_inj), "inventoryCollisions": len(inv_collisions), "vetAmbiguous": len(vet_ambiguous), "vetUnmatched": len(vet_unmatched), "milk": len(milk_anomalies), "missingUltrasound": len(semen_gaps), "calvesMissingRegistry": len(calving_gaps), "unlinkedExits": len(exit_gaps), "unlinkedMovements": len(movement_gaps)}}
    diagnostics = {
        "summary": {
            "animals": len(animal_rows), "activeAnimals": sum(1 for a in animal_rows if key_text(a["status"]) in ("встаде", "активно", "active")),
            "dateReview": len(date_findings), "injReview": len(invalid_inj), "inventoryCollisions": len(inv_collisions),
            "ambiguousVetLinks": len(vet_ambiguous), "unmatchedVetLinks": len(vet_unmatched),
            "missingUltrasound": len(semen_gaps), "calvesMissingRegistry": len(calving_gaps), "unlinkedExits": len(exit_gaps),
            "milkAnomalies": len(milk_anomalies), "historyIncomplete": len(incomplete), "unlinkedMovements": len(movement_gaps),
            "missingRegistryDates": len(missing_registry_dates),
        },
        "dateReview": date_findings,
        "injReview": invalid_inj,
        "inventoryCollisions": inv_collisions,
        "duplicateInj": duplicate_inj,
        "vetAmbiguous": vet_ambiguous,
        "vetUnmatched": vet_unmatched,
        "milkAnomalies": milk_anomalies,
        "missingUltrasound": semen_gaps,
        "calvesMissingRegistry": calving_gaps,
        "unlinkedExits": exit_gaps,
        "unlinkedMovements": movement_gaps,
        "unresolvedLinks": unresolved_links,
        "unrecognizedVariants": {name: [{"value": val, "count": count} for val, count in values.most_common()] for name, values in variant_counts.items()},
        "incompleteAnimals": incomplete,
        "missingRegistryDates": missing_registry_dates,
        "sheets": {name: len(sheet["rows"]) for name, sheet in sheets.items()},
    }
    warnings = [f"Не найден лист «{name}»" for name in EXPECTED_SHEETS if not book.get("sheets", {}).get(name)]
    return {"fileName": book.get("fileName", ""), "sheets": sheets, "animals": animal_rows, "diagnostics": diagnostics, "normalizationReport": normalization, "warnings": warnings}


def _row_was_corrected(row: dict) -> bool:
    for header, value in row.items():
        key = str(header).casefold()
        if ("инж" in key or "tag" in key) and value not in (None, ""):
            _normalized, status = canonical_inj(value)
            if status == "normalized":
                return True
        if any(marker in key for marker in ("дата", "date", "рожд")) and value not in (None, ""):
            date = normalize_date(value)
            if date.get("value") and str(value) != date["value"]:
                return True
    return False


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        result = float(str(value).strip().replace(",", "."))
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None
