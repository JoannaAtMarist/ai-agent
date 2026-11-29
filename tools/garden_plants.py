"""Read plant facts and companion records from the local catalog.

These tools do not calculate layout and do not invent a fact the catalog omits.
"""
from typing import Any

from data.plant_catalog import (
    CATALOG_VERSION,
    DATASET_LIMITATIONS,
    cite,
    is_binding_constraint,
    relationships_for,
    resolve_plant,
)


def get_plant_info(plant: str) -> dict[str, Any]:
    """Return spacing, sunlight, planting notes, and hardiness notes for one plant."""
    record, problem = resolve_plant(plant)
    if problem:
        return problem
    source_ids = _source_ids(record)
    sunlight = record["sunlight"]
    planting = record["planting"]
    result = {
        "catalog_version": CATALOG_VERSION,
        "plant": record["id"],
        "common_name": record["common_name"],
        "scientific_name": record["scientific_name"],
        "kind": record["kind"],
        "matched_name": plant.strip() if isinstance(plant, str) else plant,
        "spacing": {
            "in_row_in": record["spacing_in"]["in_row"],
            "between_row_in": record["spacing_in"]["between_row"],
            "unit": "in",
            "note": record["spacing_note"],
        },
        "sunlight": {
            "minimum_direct_hours": sunlight["minimum_direct_hours"],
            "note": sunlight["note"],
        },
        "planting": {
            "method": planting["method"],
            "cold_tolerance": planting["cold_tolerance"],
            "cold_tolerance_note": planting["cold_tolerance_note"],
            "season_note": planting["season_note"],
        },
        "hardiness": {
            "zone_relevant": record["hardiness"]["zone_relevant"],
            "zones": record["hardiness"]["zones"],
            "note": record["hardiness"]["note"],
        },
        "sources": [cite(source_id) for source_id in source_ids],
        "limitations": list(DATASET_LIMITATIONS),
    }
    if planting.get("notes"):
        result["planting"]["notes"] = planting["notes"]
    if sunlight["minimum_direct_hours"] is None:
        result["missing_fields"] = ["sunlight.minimum_direct_hours"]
    if planting["cold_tolerance"] is None:
        result.setdefault("missing_fields", []).append("planting.cold_tolerance")
    return result


def get_companion_planting(plant: str, other: str | None = None) -> dict[str, Any]:
    """Return recorded companion relationships for one plant, or for one pair.

    Traditional and uncertain rows are included and marked as non-binding.
    A pair with no record is an empty list, not a guessed neutral relationship.
    """
    first, problem = resolve_plant(plant)
    if problem:
        return problem
    second = None
    if other is not None:
        second, problem = resolve_plant(other)
        if problem:
            return problem
        if second["id"] == first["id"]:
            return {
                "catalog_version": CATALOG_VERSION,
                "plant": first["id"],
                "other": second["id"],
                "relationships": [],
                "documented": False,
                "message": (
                    f"No companion relationship is recorded for {first['common_name']} with itself. "
                    "Nothing was inferred."
                ),
                "limitations": list(DATASET_LIMITATIONS),
            }
    records = relationships_for(first["id"], None if second is None else second["id"])
    relationships = [_public_relationship(record) for record in records]
    result: dict[str, Any] = {
        "catalog_version": CATALOG_VERSION,
        "plant": first["id"],
        "relationships": relationships,
        "evidence_scale": {
            "supported": "A cited study. Binding only when effect is also incompatible.",
            "traditional": "Traditional companion chart. Not a layout constraint.",
            "uncertain": "Incomplete or conflicting evidence. Not a layout constraint.",
        },
        "limitations": list(DATASET_LIMITATIONS),
    }
    if second is None:
        result["documented"] = bool(relationships)
        if not relationships:
            result["message"] = (
                f"No companion relationship for {first['common_name']} is recorded in this dataset. "
                "Nothing was inferred."
            )
        return result
    result["other"] = second["id"]
    result["documented"] = bool(relationships)
    if not relationships:
        result["message"] = (
            f"No companion relationship between {first['common_name']} and {second['common_name']} "
            "is recorded in this dataset. Nothing was inferred."
        )
    return result


def _public_relationship(record: dict) -> dict[str, Any]:
    return {
        "plants": list(record["plants"]),
        "effect": record["effect"],
        "evidence": record["evidence"],
        "enforced_constraint": is_binding_constraint(record),
        "claim": record["claim"],
        "limitation": record["limitation"],
        "sources": [cite(source_id) for source_id in record["sources"]],
    }


def _source_ids(record: dict) -> list[str]:
    found: list[str] = []
    for source_id in (
        record["spacing_source"],
        record["sunlight"].get("source"),
        record["planting"].get("method_source"),
        record["planting"].get("cold_tolerance_source"),
        record["planting"].get("season_source"),
    ):
        if source_id and source_id not in found:
            found.append(source_id)
    return found
