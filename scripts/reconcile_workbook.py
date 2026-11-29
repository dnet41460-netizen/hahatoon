"""Compare workbook quality counts with an independent pandas calculation."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain import analyze_book, parse_xlsx


def clean(value: object) -> str:
    if pd.isna(value):
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def main() -> None:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else next(Path.home().joinpath("Downloads").glob("Кейс 1*.xlsx"))
    workbook = pd.ExcelFile(source)
    # Organizer workbook sheets start with two instruction/reference tabs, followed
    # by the nine case sheets in the published order.
    sheets = {name: pd.read_excel(workbook, sheet_name=index, dtype=object)
              for index, name in enumerate(workbook.sheet_names)}
    registry, inseminations = sheets[workbook.sheet_names[1]], sheets[workbook.sheet_names[2]]
    registry = registry.dropna(how="all")
    inseminations = inseminations.dropna(how="all")
    inj_values = registry.iloc[:, 1].map(clean)
    valid_inj = inj_values.str.fullmatch(r"KZT\d{9}|T\d{9}", na=False)
    inventory = registry.iloc[:, 0].map(clean)
    status = registry.iloc[:, 12].fillna("").astype(str).str.casefold().str.replace(r"[^а-яё]", "", regex=True)
    active = status.isin({"встаде", "активно", "active"})
    ultrasound_date = inseminations.iloc[:, 6].fillna("").astype(str).str.strip()
    ultrasound_result = inseminations.iloc[:, 7].fillna("").astype(str).str.strip()
    missing_ultrasound = int(((ultrasound_date == "") | (ultrasound_result == "")).sum())
    inv_frame = pd.DataFrame({"inventory": inventory, "inj": inj_values,
                              "birth": registry.iloc[:, 5].fillna("").astype(str).str.strip(),
                              "name": registry.iloc[:, 2].fillna("").astype(str).str.strip()})
    collision_groups = 0
    for _number, group in inv_frame[inv_frame.inventory != ""].groupby("inventory"):
        if len(group) > 1 and len(group.drop_duplicates(["inj", "birth", "name"])) > 1:
            collision_groups += 1

    app = analyze_book(parse_xlsx(source.read_bytes(), source.name))
    reference = {"animals": len(registry), "activeAnimals": int(active.sum()),
                 "injReview": int((~valid_inj).sum()), "inventoryCollisions": collision_groups,
                 "missingUltrasound": missing_ultrasound}
    actual = {key: app["diagnostics"]["summary"][key] for key in reference}
    print(json.dumps({"file": source.name, "pandas": reference, "application": actual,
                      "differences": {key: {"pandas": reference[key], "application": actual[key]}
                                      for key in reference if reference[key] != actual[key]}},
                     ensure_ascii=False, indent=2))
    if reference["animals"] != actual["animals"]:
        raise SystemExit("Animal count differs")


if __name__ == "__main__":
    main()
