"""Deterministic bed arithmetic.

Lengths are converted to inches and kept in inches. Placement is a row packing,
not a search over arrangements. Validation reports each failed check; it does
not move plants.
"""
import math
import re
from typing import Any

from data import plant_catalog
from data.plant_catalog import (
    CATALOG_VERSION,
    DATASET_LIMITATIONS,
    cite,
    is_binding_constraint,
    resolve_plant,
)

_TOLERANCE = 1e-6
_SUNLIGHT_HOURS = {
    "full_sun": 8,
    "partial_sun": 6,
    "partial_shade": 4,
    "shade": 0,
}
_FEET = r"(?:feet|foot|ft|')"
_INCHES = r"(?:inches|inch|in|\")"
_NUMBER = r"(\d+(?:\.\d+)?)"
_MEASURE = re.compile(
    rf"""
    ^\s*(?:
        {_NUMBER}\s*{_FEET}(?:\s*{_NUMBER}\s*{_INCHES})?
        | {_NUMBER}\s*{_INCHES}
    )\s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)
_HOURS = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(?:hours|hour|hrs|hr|h)?\s*$", re.IGNORECASE)

_METHOD = (
    "Rows run parallel to the bed length. A crop occupies a band as wide as its "
    "between-row spacing times its number of rows. Centers are half a spacing in "
    "from the start of the band and from each end of the length. An unfilled row "
    "still keeps its full band. This is a count and a placement, not a yield."
)


def calculate_garden_layout(bed: dict, plants: list) -> dict[str, Any]:
    """Place the requested crops, or return an error when they cannot fit."""
    parsed_bed, problem = _parse_bed(bed)
    if problem:
        return problem
    specs, problem = _parse_requests(plants)
    if problem:
        return problem
    return _place(parsed_bed, specs)


def validate_garden_layout(bed: dict, placements: list) -> dict[str, Any]:
    """Check a proposed layout. Positions are plant centers, in feet or inches."""
    parsed_bed, problem = _parse_bed(bed)
    if problem:
        return problem
    parsed, problem = _parse_placements(placements)
    if problem:
        return problem
    return _validate(parsed_bed, parsed)


def _place(bed: dict, specs: list[dict]) -> dict[str, Any]:
    cursor = 0.0
    crops = []
    placements = []
    only_crop = len(specs) == 1
    for spec in specs:
        record = spec["record"]
        spacing = record["spacing_in"]
        in_row = spacing["in_row"]
        between_row = spacing["between_row"]
        if in_row is None or between_row is None:
            return _missing_spacing(record)
        per_row = _count_along(bed["length_in"], in_row)
        rows_that_fit = _count_along(bed["width_in"] - cursor, between_row)
        feasible = per_row * rows_that_fit
        fill, rows, problem = _rows_to_place(spec, per_row, rows_that_fit, feasible, only_crop, bed, cursor)
        if problem:
            return problem
        crop_placements = []
        quantity = per_row * rows if fill == "bed" else (per_row if fill == "one_row" else spec["quantity"])
        if fill == "one_row":
            quantity = per_row
        remaining = quantity
        for row_index in range(rows):
            in_this_row = min(per_row, remaining)
            y_in = cursor + (between_row / 2) + (row_index * between_row)
            for column in range(in_this_row):
                crop_placements.append({
                    "plant": record["id"],
                    "common_name": record["common_name"],
                    "x_in": (in_row / 2) + (column * in_row),
                    "y_in": y_in,
                    "row": row_index + 1,
                    "place_in_row": column + 1,
                })
            remaining -= in_this_row
        cursor += rows * between_row
        placements.extend(crop_placements)
        crops.append({
            "plant": record["id"],
            "common_name": record["common_name"],
            "requested_quantity": spec["quantity"],
            "feasible_quantity": len(crop_placements),
            "fill": fill,
            "in_row_in": in_row,
            "between_row_in": between_row,
            "per_row": per_row,
            "rows": rows,
        })
    return {
        "ok": True,
        "catalog_version": CATALOG_VERSION,
        "bed": _public_bed(bed),
        "crops": crops,
        "placements": placements,
        "used_width_in": cursor,
        "remaining_width_in": bed["width_in"] - cursor,
        "method": _METHOD,
        "sources": _sources_for([spec["record"] for spec in specs]),
        "limitations": list(DATASET_LIMITATIONS),
    }


def _rows_to_place(spec, per_row, rows_that_fit, feasible, only_crop, bed, cursor):
    record = spec["record"]
    if spec["quantity"] is None:
        rows = rows_that_fit if only_crop else (1 if rows_that_fit >= 1 else 0)
        fill = "bed" if only_crop else "one_row"
        if rows < 1 or per_row < 1:
            return fill, 0, _impossible(
                record,
                requested=None,
                feasible=feasible,
                per_row=per_row,
                rows_that_fit=rows_that_fit,
                bed=bed,
                width_remaining=bed["width_in"] - cursor,
                reason="bed_too_small",
            )
        return fill, rows, None
    if per_row < 1 or feasible < spec["quantity"]:
        reason = "length_too_short" if per_row < 1 else "quantity_exceeds_capacity"
        if per_row >= 1 and rows_that_fit < 1:
            reason = "width_too_narrow"
        return "quantity", 0, _impossible(
            record,
            requested=spec["quantity"],
            feasible=feasible,
            per_row=per_row,
            rows_that_fit=rows_that_fit,
            bed=bed,
            width_remaining=bed["width_in"] - cursor,
            reason=reason,
        )
    return "quantity", math.ceil(spec["quantity"] / per_row), None


def _validate(bed: dict, placements: list[dict]) -> dict[str, Any]:
    violations = []
    missing = []
    counts: dict[str, int] = {}
    for placement in placements:
        record = placement["record"]
        counts[record["id"]] = counts.get(record["id"], 0) + 1
        spacing = record["spacing_in"]
        if spacing["in_row"] is None or spacing["between_row"] is None:
            return _missing_spacing(record)
        edges = _outside(placement, bed)
        if edges:
            violations.append({
                "type": "boundary",
                "plant": record["id"],
                "index": placement["index"],
                "edges": edges,
                "message": (
                    f"{record['common_name']} at ({_num(placement['x_in'])} in, {_num(placement['y_in'])} in) "
                    f"extends outside the bed. With {spacing['in_row']} in in-row spacing and "
                    f"{spacing['between_row']} in between-row spacing, the center must sit at least "
                    f"{_num(spacing['in_row'] / 2)} in from each end and {_num(spacing['between_row'] / 2)} in "
                    f"from each side. Edges: {', '.join(edges)}."
                ),
            })
    for left_index, left in enumerate(placements):
        for right in placements[left_index + 1:]:
            overlap = _overlap(left, right)
            if overlap is None:
                continue
            violations.append({
                "type": "spacing",
                "plants": [left["record"]["id"], right["record"]["id"]],
                "indices": [left["index"], right["index"]],
                "dx_in": overlap["dx_in"],
                "dy_in": overlap["dy_in"],
                "required_dx_in": overlap["required_dx_in"],
                "required_dy_in": overlap["required_dy_in"],
                "message": (
                    f"{left['record']['common_name']} ({left['index']}) and "
                    f"{right['record']['common_name']} ({right['index']}) are {_num(overlap['dx_in'])} in apart "
                    f"along the length and {_num(overlap['dy_in'])} in apart across the width. "
                    f"Their spacing rectangles need at least {_num(overlap['required_dx_in'])} in along the length "
                    f"or {_num(overlap['required_dy_in'])} in across the width."
                ),
            })
    for plant_id, count in sorted(counts.items()):
        record = next(item["record"] for item in placements if item["record"]["id"] == plant_id)
        maximum = _count_along(bed["length_in"], record["spacing_in"]["in_row"]) * _count_along(
            bed["width_in"], record["spacing_in"]["between_row"]
        )
        if count > maximum:
            violations.append({
                "type": "capacity",
                "plant": plant_id,
                "count": count,
                "maximum": maximum,
                "message": (
                    f"{count} {record['common_name']} placed, and this bed fits at most {maximum} "
                    f"at {record['spacing_in']['in_row']} in by {record['spacing_in']['between_row']} in."
                ),
            })
    sunlight_checked = bed["sunlight_hours"] is not None
    if sunlight_checked:
        for plant_id in sorted(counts):
            record = next(item["record"] for item in placements if item["record"]["id"] == plant_id)
            minimum = record["sunlight"]["minimum_direct_hours"]
            if minimum is None:
                missing.append({
                    "plant": plant_id,
                    "field": "sunlight.minimum_direct_hours",
                    "message": f"No minimum sunlight hours are recorded for {record['common_name']}, so sunlight was not judged.",
                })
                continue
            if bed["sunlight_hours"] + _TOLERANCE < minimum:
                violations.append({
                    "type": "sunlight",
                    "plant": plant_id,
                    "bed_hours": bed["sunlight_hours"],
                    "minimum_direct_hours": minimum,
                    "message": (
                        f"{record['common_name']} needs at least {minimum} hours of direct sun, "
                        f"and this bed is recorded as {_num(bed['sunlight_hours'])} hours."
                    ),
                })
    present = set(counts)
    findings = []
    for record in plant_catalog.COMPANIONS:
        pair = set(record["plants"])
        if not pair <= present:
            continue
        public = {
            "plants": list(record["plants"]),
            "effect": record["effect"],
            "evidence": record["evidence"],
            "enforced_constraint": is_binding_constraint(record),
            "claim": record["claim"],
            "limitation": record["limitation"],
            "sources": [cite(source_id) for source_id in record["sources"]],
        }
        if public["enforced_constraint"]:
            violations.append({
                "type": "companion",
                "plants": public["plants"],
                "evidence": record["evidence"],
                "message": (
                    f"Supported incompatible constraint for {' and '.join(record['plants'])}: {record['claim']}"
                ),
            })
        else:
            findings.append(public)
    not_checked = []
    if not sunlight_checked:
        not_checked.append("sunlight")
    violations.sort(key=lambda item: (item["type"], item.get("index", -1), item["message"]))
    return {
        "valid": not violations,
        "catalog_version": CATALOG_VERSION,
        "bed": _public_bed(bed),
        "violations": violations,
        "companion_findings": findings,
        "missing_information": missing,
        "not_checked": not_checked,
        "sources": _sources_for([item["record"] for item in placements]),
        "limitations": list(DATASET_LIMITATIONS),
    }


def _outside(placement: dict, bed: dict) -> list[str]:
    spacing = placement["record"]["spacing_in"]
    half_x = spacing["in_row"] / 2
    half_y = spacing["between_row"] / 2
    x_in = placement["x_in"]
    y_in = placement["y_in"]
    edges = []
    if x_in - half_x < -_TOLERANCE:
        edges.append("length_start")
    if x_in + half_x > bed["length_in"] + _TOLERANCE:
        edges.append("length_end")
    if y_in - half_y < -_TOLERANCE:
        edges.append("width_start")
    if y_in + half_y > bed["width_in"] + _TOLERANCE:
        edges.append("width_end")
    return edges


def _overlap(left: dict, right: dict) -> dict[str, float] | None:
    required_dx = (left["record"]["spacing_in"]["in_row"] + right["record"]["spacing_in"]["in_row"]) / 2
    required_dy = (left["record"]["spacing_in"]["between_row"] + right["record"]["spacing_in"]["between_row"]) / 2
    dx_in = abs(left["x_in"] - right["x_in"])
    dy_in = abs(left["y_in"] - right["y_in"])
    if dx_in + _TOLERANCE >= required_dx or dy_in + _TOLERANCE >= required_dy:
        return None
    return {
        "dx_in": dx_in,
        "dy_in": dy_in,
        "required_dx_in": required_dx,
        "required_dy_in": required_dy,
    }


def _parse_requests(plants: object) -> tuple[list[dict] | None, dict | None]:
    if not isinstance(plants, list) or not plants:
        return None, _error("invalid_input", "plants must be a non-empty list of crops.")
    specs = []
    unknown = []
    for index, item in enumerate(plants):
        if not isinstance(item, dict):
            return None, _error("invalid_input", f"plants[{index}] must be an object with a plant name.")
        record, problem = resolve_plant(item.get("plant"))
        if problem:
            if problem["error"] == "unknown_plant":
                unknown.append(problem["plant"])
                continue
            return None, problem
        if "quantity" not in item or item["quantity"] is None:
            quantity = None
        elif isinstance(item["quantity"], bool) or not isinstance(item["quantity"], int) or item["quantity"] < 1:
            return None, _error(
                "invalid_input",
                f"Quantity for {record['common_name']} must be a whole number of at least 1.",
            )
        else:
            quantity = item["quantity"]
        specs.append({"record": record, "quantity": quantity})
    if unknown:
        names = ", ".join(repr(name) for name in unknown)
        return None, {
            "error": "unknown_plant",
            "message": f"No layout was calculated because these plants are not in the dataset: {names}.",
            "plants": unknown,
        }
    return specs, None


def _parse_placements(placements: object) -> tuple[list[dict] | None, dict | None]:
    if not isinstance(placements, list) or not placements:
        return None, _error("invalid_input", "placements must be a non-empty list of plant centers.")
    parsed = []
    unknown = []
    for index, item in enumerate(placements):
        if not isinstance(item, dict):
            return None, _error("invalid_input", f"placements[{index}] must be an object.")
        record, problem = resolve_plant(item.get("plant"))
        if problem:
            if problem["error"] == "unknown_plant":
                unknown.append(problem["plant"])
                continue
            return None, problem
        x_in, x_error = _parse_length(item.get("x"), f"placements[{index}].x")
        if x_error:
            return None, x_error
        y_in, y_error = _parse_length(item.get("y"), f"placements[{index}].y")
        if y_error:
            return None, y_error
        parsed.append({"index": index, "record": record, "x_in": x_in, "y_in": y_in})
    if unknown:
        names = ", ".join(repr(name) for name in unknown)
        return None, {
            "error": "unknown_plant",
            "message": f"The layout was not checked because these plants are not in the dataset: {names}.",
            "plants": unknown,
        }
    return parsed, None


def _parse_bed(bed: object) -> tuple[dict | None, dict | None]:
    if not isinstance(bed, dict):
        return None, _error("invalid_dimensions", "bed must be an object with length and width.")
    length_in, length_error = _parse_length(bed.get("length"), "bed.length")
    if length_error:
        return None, length_error
    width_in, width_error = _parse_length(bed.get("width"), "bed.width")
    if width_error:
        return None, width_error
    if "sunlight" not in bed or bed["sunlight"] is None:
        sunlight_hours = None
        sunlight_label = None
    else:
        sunlight_hours, sunlight_label, sunlight_error = _parse_sunlight(bed["sunlight"])
        if sunlight_error:
            return None, sunlight_error
    return {
        "length_in": length_in,
        "width_in": width_in,
        "sunlight_hours": sunlight_hours,
        "sunlight_label": sunlight_label,
    }, None


def _parse_length(value: object, label: str) -> tuple[float | None, dict | None]:
    if isinstance(value, str):
        match = _MEASURE.match(value)
        if not match:
            return None, _dimension_error(label, value)
        feet = match.group(1)
        extra_inches = match.group(2)
        only_inches = match.group(3)
        inches = float(only_inches) if only_inches is not None else (float(feet) * 12)
        if extra_inches is not None:
            inches += float(extra_inches)
    elif isinstance(value, dict):
        if "value" in value:
            unit = value.get("unit")
            number = value.get("value")
            if isinstance(number, bool) or not isinstance(number, (int, float)):
                return None, _dimension_error(label, value)
            normalized = str(unit).strip().lower() if isinstance(unit, str) else ""
            if normalized in {"ft", "foot", "feet"}:
                inches = float(number) * 12
            elif normalized in {"in", "inch", "inches"}:
                inches = float(number)
            else:
                return None, _dimension_error(label, value)
        else:
            feet = value.get("feet", 0)
            extra = value.get("inches", 0)
            if "feet" not in value and "inches" not in value:
                return None, _dimension_error(label, value)
            if isinstance(feet, bool) or isinstance(extra, bool):
                return None, _dimension_error(label, value)
            if not isinstance(feet, (int, float)) or not isinstance(extra, (int, float)):
                return None, _dimension_error(label, value)
            inches = (float(feet) * 12) + float(extra)
    else:
        return None, _dimension_error(label, value)
    if not math.isfinite(inches) or inches <= 0:
        return None, _error("invalid_dimensions", f"{label} must be a positive length in feet or inches.")
    return inches, None


def _parse_sunlight(value: object) -> tuple[float | None, str | None, dict | None]:
    if isinstance(value, str):
        label = "_".join(value.strip().lower().replace("-", " ").split())
        if label in _SUNLIGHT_HOURS:
            return float(_SUNLIGHT_HOURS[label]), label, None
        match = _HOURS.match(value)
        if match:
            hours = float(match.group(1))
            if 0 <= hours <= 24:
                return hours, None, None
        return None, None, _error(
            "invalid_input",
            "sunlight must be full_sun (8 hours), partial_sun (6), partial_shade (4), shade (0), or an hour count from 0 to 24.",
        )
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        return None, None, _error("invalid_input", "sunlight hours must be a number from 0 to 24.")
    hours = float(value)
    if hours < 0 or hours > 24:
        return None, None, _error("invalid_input", "sunlight hours must be from 0 to 24.")
    return hours, None, None


def _count_along(length: float, spacing: float) -> int:
    if length + _TOLERANCE < spacing:
        return 0
    return math.floor((length - spacing) / spacing + _TOLERANCE) + 1


def _public_bed(bed: dict) -> dict[str, Any]:
    public = {
        "length_in": bed["length_in"],
        "width_in": bed["width_in"],
        "area_sq_in": bed["length_in"] * bed["width_in"],
        "unit": "in",
        "sunlight_hours": bed["sunlight_hours"],
    }
    if bed["sunlight_label"] is not None:
        public["sunlight"] = bed["sunlight_label"]
    return public


def _sources_for(records: list[dict]) -> list[dict[str, str]]:
    source_ids = []
    for record in records:
        for source_id in (record["spacing_source"], record["sunlight"].get("source")):
            if source_id and source_id not in source_ids:
                source_ids.append(source_id)
    return [cite(source_id) for source_id in source_ids]


def _missing_spacing(record: dict) -> dict[str, Any]:
    return {
        "error": "missing_information",
        "message": (
            f"No in-row and between-row spacing is recorded for {record['common_name']}. "
            "A spacing was not invented."
        ),
        "plant": record["id"],
        "missing_fields": ["spacing_in.in_row", "spacing_in.between_row"],
    }


def _impossible(record, requested, feasible, per_row, rows_that_fit, bed, width_remaining, reason) -> dict[str, Any]:
    if reason == "length_too_short":
        detail = (
            f"The bed length is {_num(bed['length_in'])} in and {record['common_name']} needs "
            f"{record['spacing_in']['in_row']} in in the row."
        )
    elif reason == "width_too_narrow":
        detail = (
            f"The remaining bed width is {_num(width_remaining)} in and {record['common_name']} needs "
            f"{record['spacing_in']['between_row']} in between rows."
        )
    elif reason == "bed_too_small":
        detail = f"The bed is smaller than one {record['common_name']} at the recorded spacing."
    else:
        detail = (
            f"Requested {requested} {record['common_name']}, and the remaining bed fits {feasible} "
            f"({per_row} per row and {rows_that_fit} row{'s' if rows_that_fit != 1 else ''})."
        )
    return {
        "error": "impossible_layout",
        "message": f"{record['common_name']} does not fit. {detail}",
        "reason": reason,
        "plant": record["id"],
        "requested_quantity": requested,
        "feasible_quantity": feasible,
        "per_row": per_row,
        "rows_that_fit": rows_that_fit,
        "width_remaining_in": width_remaining,
        "bed_in": {"length": bed["length_in"], "width": bed["width_in"]},
        "spacing_in": {
            "in_row": record["spacing_in"]["in_row"],
            "between_row": record["spacing_in"]["between_row"],
        },
        "spacing_source": record["spacing_source"],
    }


def _dimension_error(label: str, value: object) -> dict[str, Any]:
    return _error(
        "invalid_dimensions",
        f"{label} must be a positive length in feet or inches, such as '8 ft', '4 ft 6 in', or '96 in'. Received {value!r}.",
    )


def _error(code: str, message: str) -> dict[str, Any]:
    return {"error": code, "message": message}


def _num(value: float) -> str:
    if abs(value - round(value)) < _TOLERANCE:
        return str(int(round(value)))
    return f"{value:.1f}"
