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


def reference_counts(registry: pd.DataFrame, inseminations: pd.DataFrame) -> dict[str, int]:
    """Compute reference totals from worksheet columns without using BoviID parsing."""
    registry = registry.dropna(how="all")
    inseminations = inseminations.dropna(how="all")
    inj_values = registry.iloc[:, 1].map(clean)
    valid_inj = inj_values.str.fullmatch(r"KZT\d{9}|T\d{9}", na=False)
    status = (registry.iloc[:, 12].fillna("").astype(str).str.casefold()
              .str.replace(r"[^a-zа-яё]", "", regex=True))
    active = status.isin({"встаде", "активно", "active"})
    ultrasound_date = inseminations.iloc[:, 6].fillna("").astype(str).str.strip()
    ultrasound_result = inseminations.iloc[:, 7].fillna("").astype(str).str.strip()
    missing_ultrasound = int(((ultrasound_date == "") | (ultrasound_result == "")).sum())

    inventory = registry.iloc[:, 0].map(clean)
    inv_frame = pd.DataFrame({"inventory": inventory, "inj": inj_values,
                              "birth": registry.iloc[:, 5].fillna("").astype(str).str.strip(),
                              "name": registry.iloc[:, 2].fillna("").astype(str).str.strip()})
    collision_groups = sum(
        len(group.drop_duplicates(["inj", "birth", "name"])) > 1
        for _, group in inv_frame[inv_frame.inventory != ""].groupby("inventory")
    )
    return {"animals": len(registry), "activeAnimals": int(active.sum()),
            "injReview": int((~valid_inj).sum()), "inventoryCollisions": int(collision_groups),
            "missingUltrasound": missing_ultrasound}


def compare_counts(reference: dict[str, int], application: dict[str, int]) -> dict[str, dict[str, int]]:
    """Return each field where independent and application counts disagree."""
    return {key: {"pandas": reference[key], "application": application[key]}
            for key in reference if reference[key] != application.get(key)}


def main() -> None:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else next(Path.home().joinpath("Downloads").glob("Кейс 1*.xlsx"))
    workbook = pd.ExcelFile(source)
    # Organizer workbook sheets start with two instruction/reference tabs, followed
    # by the nine case sheets in the published order.
    sheets = {name: pd.read_excel(workbook, sheet_name=index, dtype=object)
              for index, name in enumerate(workbook.sheet_names)}
    app = analyze_book(parse_xlsx(source.read_bytes(), source.name))
    reference = reference_counts(sheets[workbook.sheet_names[1]], sheets[workbook.sheet_names[2]])
    actual = {key: app["diagnostics"]["summary"][key] for key in reference}
    print(json.dumps({"file": source.name, "pandas": reference, "application": actual,
                      "differences": compare_counts(reference, actual)},
                     ensure_ascii=False, indent=2))
    if compare_counts(reference, actual):
        raise SystemExit("Reference and application totals differ")


if __name__ == "__main__":
    main()
