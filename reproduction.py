"""Data-derived breeding KPIs and Wood lactation curve fitting."""
from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import date, timedelta
from itertools import pairwise


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _is_pregnant(result: object) -> bool:
    value = str(result or "").strip().casefold()
    negative = ("\u043d\u0435 ", "\u044f\u043b\u043e\u0432", "\u043e\u0442\u0440\u0438\u0446\u0430\u0442", "not pregnant", "negative", "false")
    positive = ("\u0441\u0442\u0435\u043b\u044c\u043d", "\u0431\u0435\u0440\u0435\u043c\u0435\u043d", "\u043f\u043e\u043b\u043e\u0436\u0438\u0442\u0435\u043b\u044c", "pregnan", "positive")
    if any(token in value for token in negative):
        return False
    return any(token in value for token in positive)


def reproduction_analytics(animals: list[dict], today: date, days: int | None, service_limit: int,
                           service_groups: set[str] | None = None) -> dict:
    start = today - timedelta(days=days) if days else None
    intervals, service_periods, first_services, indexes = [], [], [], []
    latest_by_animal = {}
    alerts = []
    excluded = {"notInHerd": 0, "noGroup": 0, "groupNotApplicable": 0, "confirmedPregnancy": 0}
    considered = 0
    normalize_group = lambda value: " ".join(str(value or "").casefold().replace("ё", "е").split())
    allowed_groups = {normalize_group(item) for item in service_groups} if service_groups is not None else None
    for animal in animals:
        history = animal.get("history") or []
        calvings = sorted({_date(item.get("date")) for item in history if item.get("type") == "calving" and _date(item.get("date"))})
        services = sorted((item for item in history if item.get("type") == "insemination" and _date(item.get("date"))), key=lambda item: _date(item.get("date")))
        for previous, following in pairwise(calvings):
            interval = (following - previous).days
            if interval > 0 and (not start or following >= start) and following <= today:
                intervals.append(interval)
        for calving in calvings:
            next_calving = next((d for d in calvings if d > calving), date.max)
            later = [item for item in services if calving < _date(item.get("date")) < next_calving]
            if later:
                first = _date(later[0].get("date"))
                if not start or first >= start:
                    first_services.append((first - calving).days)
                pregnant = next((item for item in later if _is_pregnant(item.get("ultrasoundResult"))), None)
                if pregnant:
                    conception = _date(pregnant.get("date"))
                    if not start or conception >= start:
                        service_periods.append((conception - calving).days)
                        indexes.append(later.index(pregnant) + 1)
        tested = [item for item in services if item.get("ultrasoundDate") and item.get("ultrasoundResult")
                  and (not start or (_date(item.get("ultrasoundDate")) or date.min) >= start)
                  and (_date(item.get("ultrasoundDate")) or date.max) <= today]
        if tested:
            latest = max(tested, key=lambda item: _date(item.get("ultrasoundDate")) or date.min)
            latest_by_animal[animal.get("uid")] = _is_pregnant(latest.get("ultrasoundResult"))
        latest_calving = max(calvings, default=None)
        if latest_calving and (today - latest_calving).days >= service_limit:
            considered += 1
            status = str(animal.get("status") or "").casefold()
            group = normalize_group(animal.get("group"))
            if "стад" not in status and status not in {"active", "in herd"}:
                excluded["notInHerd"] += 1
            elif not group or group.startswith("без групп"):
                excluded["noGroup"] += 1
            elif allowed_groups is not None and group not in allowed_groups:
                excluded["groupNotApplicable"] += 1
            else:
                pregnancy_after = any(
                    _is_pregnant(item.get("ultrasoundResult"))
                    and max(_date(item.get("date")) or date.min,
                            _date(item.get("ultrasoundDate")) or date.min) > latest_calving
                    for item in services
                )
                if pregnancy_after:
                    excluded["confirmedPregnancy"] += 1
                else:
                    alerts.append({"uid": animal.get("uid"), "name": animal.get("name") or animal.get("id") or "", "inventory": animal.get("id") or "",
                                   "daysSinceCalving": (today - latest_calving).days, "calvingDate": latest_calving.isoformat(), "thresholdDays": service_limit})
    def avg(items):
        return round(sum(items) / len(items), 1) if items else None
    tested_count = len(latest_by_animal)
    pregnant_count = sum(latest_by_animal.values())
    return {"periodDays": days, "servicePeriodDays": avg(service_periods), "intercalvingDays": avg(intervals),
            "inseminationIndex": avg(indexes), "pregnancyRate": round(pregnant_count / tested_count * 100, 1) if tested_count else None,
            "pregnancyAnimals": pregnant_count, "testedAnimals": tested_count, "daysToFirstService": avg(first_services),
            "alerts": sorted(alerts, key=lambda row: row["daysSinceCalving"], reverse=True),
            "alertReviewAudit": {"considered": considered, "included": len(alerts), "excluded": excluded}}


def fit_wood_curve(records: Iterable[dict], minimum_points: int = 4, max_kg: float = 80) -> dict | None:
    points = []
    for row in records:
        try:
            dim, milk = float(row.get("dim")), float(row.get("milk"))
        except (TypeError, ValueError):
            continue
        if dim > 0 and 0 < milk <= max_kg and not row.get("anomaly"):
            points.append((dim, milk))
    if len(points) < minimum_points or len({dim for dim, _ in points}) < minimum_points:
        return None
    all_points = list(points)
    xs = [math.log(dim) for dim, _ in points]
    ys = [math.log(milk) for _, milk in points]
    mean_x = sum(xs) / len(xs)
    best = None
    for step in range(1, 401):
        c = step * 0.000025
        adjusted = [y + c * point[0] for y, point in zip(ys, points)]
        mean_y = sum(adjusted) / len(adjusted)
        variance = sum((x - mean_x) ** 2 for x in xs)
        if not variance:
            continue
        b = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, adjusted)) / variance
        a_log = mean_y - b * mean_x
        error = sum((y - (a_log + b * x - c * point[0])) ** 2 for x, y, point in zip(xs, ys, points))
        if b <= 0 or not math.isfinite(error):
            continue
        if best is None or error < best[0]:
            best = error, math.exp(a_log), b, c
    if best is None:
        if len(points) <= minimum_points:
            return None
        # Preserve extreme recent declines as observations while allowing the
        # baseline curve to fit the remaining lactation history.
        reduced = fit_wood_curve([{"dim": dim, "milk": milk} for dim, milk in sorted(points, key=lambda point: point[1])[1:]], minimum_points, max_kg)
        if reduced:
            reduced["points"] = [{"dim": dim, "milk": milk} for dim, milk in all_points]
        return reduced
    error, a, b, c = best
    mean_y = sum(ys) / len(ys)
    total = sum((value - mean_y) ** 2 for value in ys)
    r_squared = max(0.0, min(1.0, 1 - error / total)) if total else 1.0
    if r_squared < 0.7 and len(points) > minimum_points:
        reduced = fit_wood_curve([{"dim": dim, "milk": milk} for dim, milk in sorted(points, key=lambda point: point[1])[1:]], minimum_points, max_kg)
        if reduced and reduced["rSquared"] > r_squared + 0.1:
            reduced["points"] = [{"dim": dim, "milk": milk} for dim, milk in all_points]
            reduced["fitPointCount"] = reduced.get("fitPointCount", len(points) - 1)
            return reduced
    return {"a": a, "b": b, "c": c, "rSquared": r_squared, "fitPointCount": len(points),
            "points": [{"dim": dim, "milk": milk} for dim, milk in points],
            "curve": [{"dim": day, "milk": round(a * day ** b * math.exp(-c * day), 2)} for day in list(range(1, 306, 10)) + [305]],
            "forecastDays": 305, "forecastAt305": round(a * 305 ** b * math.exp(-c * 305), 2)}


def lactation_deviation(records: Iterable[dict], fit: dict, last_count: int, threshold_percent: float) -> dict | None:
    points = sorted(fit["points"], key=lambda point: point["dim"])[-max(1, last_count):]
    if len(points) < max(1, last_count):
        return None
    deviations = []
    for point in points:
        dim = point["dim"]
        expected = fit["a"] * dim ** fit["b"] * math.exp(-fit["c"] * dim)
        if expected > 0:
            deviations.append((expected - point["milk"]) / expected * 100)
    if deviations and all(value >= threshold_percent for value in deviations):
        return {"belowPercent": round(sum(deviations) / len(deviations), 1), "lastRecords": len(deviations)}
    return None


def split_lactations(records: Iterable[dict]) -> list[list[dict]]:
    valid = [row for row in records if _number(row.get("dim")) and _number(row.get("milk"))]
    valid.sort(key=lambda row: (_date(row.get("date")) or date.min, float(row.get("dim"))))
    groups, current, previous_dim = [], [], None
    for row in valid:
        dim = float(row["dim"])
        if previous_dim is not None and dim < previous_dim:
            groups.append(current)
            current = []
        current.append(row)
        previous_dim = dim
    if current:
        groups.append(current)
    return groups


def _number(value: object) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError):
        return None
