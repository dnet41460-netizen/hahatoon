"""Build a publishable, anonymized ~300-animal sample from a case workbook.

Usage: python scripts/build_sample.py "path/to/source.xlsx"
The original workbook is read only and is never copied into this project.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from domain import EXPECTED_SHEETS, canonical_inj, key_text, parse_xlsx, text

ROOT = Path(__file__).resolve().parents[1]


def replace_digits(value: object, replacement: str) -> str:
    raw = text(value)
    iterator = iter(replacement)
    return "".join(next(iterator, "0") if char.isdigit() else char for char in raw)


def build(source: Path, output: Path, count: int = 300) -> dict:
    parsed = parse_xlsx(source.read_bytes(), source.name)
    original = parsed["sheets"]
    registry_rows = original.get("Реестр", {}).get("rows", [])
    if not registry_rows:
        raise ValueError("В книге не найден лист «Реестр» с животными")
    selected = registry_rows[:count]
    includes_full_registry = len(selected) == len(registry_rows)

    inventory_map: dict[str, str] = {}
    tag_map: dict[str, str] = {}
    name_map: dict[str, str] = {}
    external_inventory: dict[str, str] = {}
    external_tag: dict[str, str] = {}
    people: dict[str, str] = {}
    bulls: dict[str, str] = {}

    def inv_key(value: object) -> str:
        return key_text(re.sub(r"\.0$", "", text(value)))

    for index, row in enumerate(selected, 1):
        inventory = text(row.get("Инв. №"))
        if inventory:
            inventory_map.setdefault(inv_key(inventory), str(900000 + len(inventory_map) + 1))
        tag, _status = canonical_inj(row.get("ИНЖ"))
        if tag:
            tag_map.setdefault(tag, f"KZT{len(tag_map)+1:09d}")
        name = text(row.get("Кличка"))
        if name:
            name_map.setdefault(key_text(name), f"КРС-{index:04d}")
    for index, bull in enumerate(original.get("Быки", {}).get("rows", []), 1):
        code, name = text(bull.get("Код")), text(bull.get("Кличка") or bull.get("Имя") or bull.get("Name"))
        if code:
            bulls[key_text(code)] = f"B-{index:03d}"
        if name:
            bulls[key_text(name)] = f"Бык-{index:03d}"

    def anonymize_inventory(value: object) -> object:
        raw = text(value)
        if not raw:
            return value
        key = inv_key(raw)
        if key in inventory_map:
            mapped = inventory_map[key]
        else:
            mapped = external_inventory.setdefault(key, f"OUT-{len(external_inventory)+1:04d}")
        return mapped

    def anonymize_tag(value: object) -> object:
        raw = text(value)
        if not raw:
            return value
        normalized, status = canonical_inj(raw)
        if not normalized:
            return ""
        if normalized in tag_map:
            replacement = tag_map[normalized]
        else:
            # Keep out-of-registry tags visibly non-linkable; assigning another
            # KZT sequence could accidentally collide with a real anonymized cow.
            replacement = external_tag.setdefault(normalized, f"EXT{len(external_tag)+1:09d}")
            return replacement
        digits = "".join(char for char in replacement if char.isdigit())
        anonymized = replace_digits(raw, digits)
        if status == "requires_review":
            anonymized = "".join(("x" if char.islower() else "X") if char.isalpha() and char not in "KZTкзтКЗТ" else char for char in anonymized)
        return anonymized

    def anonymize_name(value: object) -> str:
        raw = text(value)
        if not raw:
            return raw
        # The full case keeps livestock nicknames (e.g. Thea) for useful
        # search and passport demos; people and registry identifiers remain
        # pseudonymized below. The small development sample stays anonymous.
        if includes_full_registry:
            return raw
        return name_map.get(key_text(raw), "Животное вне выборки")

    def is_related(sheet: str, row: dict) -> bool:
        if includes_full_registry:
            return True
        if sheet == "Быки":
            return True
        if sheet == "Реестр":
            return row in selected
        tag = canonical_inj(row.get("ИНЖ"))[0]
        if tag and tag in tag_map:
            return True
        for field in ("Инв. №", "Инв №", "Animal ID", "Inventory ID", "Инв. № коровы", "Коровы", "Инв. № телёнка", "Номер телёнка", "Calf ID"):
            if inv_key(row.get(field)) in inventory_map and row.get(field) not in (None, ""):
                return True
        subject = text(row.get("Животное"))
        if subject:
            leading = re.match(r"^\s*(\d{3,})", subject)
            if leading and inv_key(leading.group(1)) in inventory_map:
                return True
            return key_text(subject) in name_map
        return False

    field_roles = {"Инв. №", "Инв №", "Animal ID", "Inventory ID", "Инв. № коровы", "Коровы", "Инв. № телёнка", "Номер телёнка", "Calf ID"}
    result_sheets = {}
    for sheet_name in EXPECTED_SHEETS:
        sheet = original.get(sheet_name, {"headers": [], "rows": []})
        rows = []
        for source_row in sheet.get("rows", []):
            if not is_related(sheet_name, source_row):
                continue
            row = dict(source_row)
            for header, value in list(row.items()):
                if header in field_roles:
                    row[header] = anonymize_inventory(value)
                elif header in ("ИНЖ", "Индивидуальный номер", "Tag", "Animal tag"):
                    row[header] = anonymize_tag(value)
                elif sheet_name == "Быки" and header in ("Кличка", "Имя", "Name"):
                    bull_key = key_text(value)
                    if bull_key:
                        bulls.setdefault(bull_key, f"Бык-{len(bulls)+1:03d}")
                        row[header] = bulls[bull_key]
                elif sheet_name == "Ветжурнал" and header == "Животное":
                    leading = re.match(r"^(\s*\d{3,})(.*)$", text(value))
                    if leading:
                        suffix = anonymize_name(leading.group(2).strip()) if leading.group(2).strip() else ""
                        row[header] = anonymize_inventory(leading.group(1)) + (" " + suffix if suffix else "")
                    else:
                        row[header] = anonymize_name(value)
                elif header in ("Кличка", "Животное", "Мать", "Отец", "Имя", "Name"):
                    row[header] = anonymize_name(value)
                elif header in ("Бык", "Bull"):
                    bull_key = key_text(value)
                    if bull_key:
                        bulls.setdefault(bull_key, f"Бык-{len(bulls)+1:03d}")
                        row[header] = bulls[bull_key]
                elif any(marker in header.casefold() for marker in ("ветврач", "ветеринар", "техник", "поставщик")) and value not in (None, ""):
                    role_key = header + ":" + text(value)
                    people.setdefault(role_key, f"Специалист-{len(people)+1:02d}")
                    row[header] = people[role_key]
                elif header == "Происхождение" and value not in (None, ""):
                    origin_key = text(value)
                    people.setdefault("origin:" + origin_key, f"Происхождение-{1+sum(key.startswith('origin:') for key in people):02d}")
                    row[header] = people["origin:" + origin_key]
                elif header == "Примечание" and value not in (None, ""):
                    row[header] = "Обезличенное примечание"
                elif header == "Код" and value not in (None, "") and sheet_name == "Быки":
                    row[header] = bulls.get(key_text(value), f"B-{len(bulls)+1:03d}")
            rows.append(row)
        result_sheets[sheet_name] = {"headers": sheet.get("headers", []), "rows": rows}

    workbook = {"fileName": f"Обезличенная выборка · {len(result_sheets['Реестр']['rows'])} животных", "sheets": result_sheets,
                "metadata": {"anonymized": True, "animalCount": len(result_sheets["Реестр"]["rows"]), "sourceWorkbookIncluded": False}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(workbook, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return workbook


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "sample" / "workbook.json")
    parser.add_argument("--animals", type=int, default=300)
    args = parser.parse_args()
    result = build(args.input, args.output, args.animals)
    print(f"Anonymized {len(result['sheets']['Реестр']['rows'])} registry animals into {args.output}")
    print("Rows per sheet:", {name: len(sheet["rows"]) for name, sheet in result["sheets"].items()})


if __name__ == "__main__":
    main()
