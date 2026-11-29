"""Deterministic plant-catalog and garden-layout tests. No network."""
import copy
import json
import tempfile
import unittest
from unittest import mock

from agent import run_agent
from data import plant_catalog
from data.plant_catalog import COMPANIONS, PLANTS, is_binding_constraint
from llm_client import SYSTEM_PROMPT
from permissions.policy import check_tool
from tools.garden_layout import calculate_garden_layout, validate_garden_layout
from tools.garden_plants import get_companion_planting, get_plant_info
from tools.registry import TOOL_SCHEMAS, execute_tool

REQUIRED_PLANTS = (
    "lettuce",
    "radish",
    "tomato",
    "carrot",
    "cucumber",
    "pepper",
    "bean",
    "basil",
    "spinach",
    "onion",
    "pea",
    "kale",
)


def _centers(layout):
    return [
        {
            "plant": item["plant"],
            "x": {"value": item["x_in"], "unit": "in"},
            "y": {"value": item["y_in"], "unit": "in"},
        }
        for item in layout["placements"]
    ]


class GardenPlantToolTests(unittest.TestCase):
    def test_tools_are_registered_as_read_only_and_the_prompt_states_the_limits(self):
        names = [item["function"]["name"] for item in TOOL_SCHEMAS]
        for name in (
            "get_plant_info",
            "get_companion_planting",
            "calculate_garden_layout",
            "validate_garden_layout",
        ):
            self.assertIn(name, names)
            decision = check_tool(name)
            self.assertEqual(decision.status, "allowed", name)
            self.assertIn("Read-only", decision.reason)
        info = next(item for item in TOOL_SCHEMAS if item["function"]["name"] == "get_plant_info")
        companions = next(item for item in TOOL_SCHEMAS if item["function"]["name"] == "get_companion_planting")
        self.assertEqual(info["function"]["parameters"]["required"], ["plant"])
        self.assertEqual(companions["function"]["parameters"]["required"], ["plant"])
        self.assertIn("traditional", companions["function"]["description"].lower())
        text = SYSTEM_PROMPT.lower()
        self.assertIn("historical frost dates are estimates", text)
        self.assertIn("crop cold tolerance varies", text)
        self.assertIn("primarily relevant to perennial survival", text)

    def test_catalog_covers_the_starter_crops_without_invented_zones_or_constraints(self):
        self.assertEqual(set(PLANTS), set(REQUIRED_PLANTS))
        for plant in PLANTS.values():
            self.assertGreater(plant["spacing_in"]["in_row"], 0)
            self.assertGreater(plant["spacing_in"]["between_row"], 0)
            self.assertFalse(plant["hardiness"]["zone_relevant"])
            self.assertIsNone(plant["hardiness"]["zones"])
        self.assertEqual([record for record in COMPANIONS if is_binding_constraint(record)], [])
        self.assertIn("rutgers_fs129", plant_catalog.SOURCES)
        self.assertIn("uvah_coaker_1984", plant_catalog.SOURCES)

    def test_plant_info_returns_sourced_spacing_and_leaves_unknowns_blank(self):
        lettuce = get_plant_info("  Romaine lettuce ")
        self.assertEqual(lettuce["plant"], "lettuce")
        self.assertEqual(lettuce["spacing"], {
            "in_row_in": 8,
            "between_row_in": 15,
            "unit": "in",
            "note": PLANTS["lettuce"]["spacing_note"],
        })
        self.assertEqual(lettuce["sunlight"]["minimum_direct_hours"], 4)
        self.assertIsNone(lettuce["hardiness"]["zones"])
        self.assertNotIn("days_to_maturity", json.dumps(lettuce))
        self.assertIn("extension.rutgers.edu/fs129", json.dumps(lettuce["sources"]))

        basil = execute_tool("get_plant_info", {"plant": "basil"})
        self.assertEqual(basil["spacing"]["in_row_in"], 12)
        self.assertEqual(basil["spacing"]["between_row_in"], 18)
        self.assertEqual(basil["sunlight"]["minimum_direct_hours"], 6)

        pepper = get_plant_info("bell peppers")
        self.assertEqual(pepper["plant"], "pepper")
        self.assertIsNone(pepper["sunlight"]["minimum_direct_hours"])
        self.assertIn("sunlight.minimum_direct_hours", pepper["missing_fields"])

        bean = get_plant_info("green beans")
        self.assertEqual(bean["plant"], "bean")
        self.assertEqual(bean["spacing"]["in_row_in"], 4)

    def test_unknown_plant_and_blank_name_do_not_invent_a_record(self):
        for name in ("mango", "pole beans", "   "):
            result = get_plant_info(name)
            self.assertIn(result["error"], {"unknown_plant", "invalid_input"})
            self.assertNotIn("spacing", result)
            self.assertNotIn("in_row_in", json.dumps(result))

    def test_companion_lookup_separates_supported_findings_from_traditional_claims(self):
        carrot_onion = get_companion_planting("carrots", other="onion")
        self.assertTrue(carrot_onion["documented"])
        relationship = carrot_onion["relationships"][0]
        self.assertEqual(relationship["evidence"], "supported")
        self.assertEqual(relationship["effect"], "beneficial")
        self.assertFalse(relationship["enforced_constraint"])
        self.assertIn("10.1111/j.1570-7458.1984.tb03422.x", json.dumps(relationship["sources"]))

        bean_onion = execute_tool("get_companion_planting", {"plant": "bean", "other": "onion"})
        self.assertEqual(bean_onion["relationships"][0]["evidence"], "traditional")
        self.assertEqual(bean_onion["relationships"][0]["effect"], "detrimental")
        self.assertFalse(bean_onion["relationships"][0]["enforced_constraint"])

        missing = get_companion_planting("lettuce", "pepper")
        self.assertFalse(missing["documented"])
        self.assertEqual(missing["relationships"], [])
        self.assertNotIn("effect", json.dumps(missing["relationships"]))

        tomato = get_companion_planting("tomatoes")
        pairs = {tuple(item["plants"]) for item in tomato["relationships"]}
        self.assertIn(("basil", "tomato"), pairs)
        self.assertIn(("carrot", "tomato"), pairs)

    def test_mixed_layout_uses_feet_and_inches_and_then_validates(self):
        layout = calculate_garden_layout(
            {"length": "8 ft", "width": "6 ft", "sunlight": "full_sun"},
            [{"plant": "tomato", "quantity": 4}, {"plant": "leaf lettuce", "quantity": 6}],
        )
        self.assertTrue(layout["ok"])
        self.assertEqual(layout["crops"][0]["feasible_quantity"], 4)
        self.assertEqual(layout["crops"][1]["feasible_quantity"], 6)
        self.assertEqual(
            [(item["x_in"], item["y_in"]) for item in layout["placements"] if item["plant"] == "tomato"],
            [(12, 18), (36, 18), (60, 18), (84, 18)],
        )
        self.assertEqual(
            [(item["x_in"], item["y_in"]) for item in layout["placements"] if item["plant"] == "lettuce"],
            [(4, 43.5), (12, 43.5), (20, 43.5), (28, 43.5), (36, 43.5), (44, 43.5)],
        )
        self.assertEqual(layout["used_width_in"], 51)
        self.assertEqual(layout["remaining_width_in"], 21)
        again = calculate_garden_layout(
            {"length": {"feet": 8}, "width": {"value": 6, "unit": "feet"}, "sunlight": "full sun"},
            [{"plant": "tomato", "quantity": 4}, {"plant": "lettuce", "quantity": 6}],
        )
        self.assertEqual(again["placements"], layout["placements"])

        checked = validate_garden_layout(
            {"length": "8 ft", "width": "6 ft", "sunlight": "full_sun"},
            _centers(layout),
        )
        self.assertTrue(checked["valid"], checked["violations"])
        self.assertEqual(checked["violations"], [])
        self.assertEqual(checked["companion_findings"], [])

    def test_one_crop_fills_the_bed_and_a_mixed_bed_without_quantities_uses_one_row_each(self):
        filled = calculate_garden_layout(
            {"length": "96 in", "width": "4 ft"},
            [{"plant": "tomato"}],
        )
        self.assertEqual(filled["crops"][0]["fill"], "bed")
        self.assertEqual(filled["crops"][0]["feasible_quantity"], 4)

        mixed = calculate_garden_layout(
            {"length": "4' 6\"", "width": "4 feet 6 inches"},
            [{"plant": "tomato"}, {"plant": "basil"}],
        )
        same = calculate_garden_layout(
            {"length": "54 in", "width": "54 in"},
            [{"plant": "tomato"}, {"plant": "basil"}],
        )
        self.assertEqual(mixed["crops"][0]["fill"], "one_row")
        self.assertEqual(mixed["crops"][0]["feasible_quantity"], 2)
        self.assertEqual(mixed["placements"], same["placements"])
        self.assertEqual(mixed["crops"][1]["plant"], "basil")
        self.assertEqual(mixed["crops"][1]["feasible_quantity"], 4)

    def test_impossible_unknown_invalid_and_missing_spacing_return_errors(self):
        too_many = calculate_garden_layout(
            {"length": "8 ft", "width": "4 ft"},
            [{"plant": "tomato", "quantity": 10}],
        )
        self.assertEqual(too_many["error"], "impossible_layout")
        self.assertEqual(too_many["feasible_quantity"], 4)
        self.assertEqual(too_many["reason"], "quantity_exceeds_capacity")
        self.assertNotIn("placements", too_many)

        squeezed = calculate_garden_layout(
            {"length": "8 ft", "width": "4 ft"},
            [{"plant": "tomato", "quantity": 4}, {"plant": "lettuce", "quantity": 1}],
        )
        self.assertEqual(squeezed["error"], "impossible_layout")
        self.assertEqual(squeezed["plant"], "lettuce")
        self.assertEqual(squeezed["reason"], "width_too_narrow")
        self.assertEqual(squeezed["feasible_quantity"], 0)

        tiny = execute_tool("calculate_garden_layout", {
            "bed": {"length": "2 ft", "width": "2 ft"},
            "plants": [{"plant": "cucumber", "quantity": 1}],
        })
        self.assertEqual(tiny["error"], "impossible_layout")
        self.assertEqual(tiny["feasible_quantity"], 0)

        unknown = calculate_garden_layout(
            {"length": "8 ft", "width": "4 ft"},
            [{"plant": "tomato", "quantity": 1}, {"plant": "quinoa"}],
        )
        self.assertEqual(unknown["error"], "unknown_plant")
        self.assertNotIn("placements", unknown)

        for bed in (
            {"length": "0 ft", "width": "4 ft"},
            {"length": "-3 in", "width": "4 ft"},
            {"length": "4 m", "width": "4 ft"},
            {"length": "8", "width": "4 ft"},
            {"length": "", "width": "4 ft"},
        ):
            result = calculate_garden_layout(bed, [{"plant": "lettuce", "quantity": 1}])
            self.assertEqual(result["error"], "invalid_dimensions", bed)
            self.assertNotIn("placements", result)

        rejected = calculate_garden_layout(
            {"length": "4 ft", "width": "4 ft"},
            [{"plant": "lettuce", "quantity": 0}],
        )
        self.assertEqual(rejected["error"], "invalid_input")
        self.assertEqual(
            calculate_garden_layout(
                {"length": "4 ft", "width": "4 ft", "sunlight": "dappled"},
                [{"plant": "lettuce"}],
            )["error"],
            "invalid_input",
        )

        broken = copy.deepcopy(PLANTS)
        broken["tomato"]["spacing_in"] = {"in_row": None, "between_row": None}
        with mock.patch("data.plant_catalog.PLANTS", broken):
            missing = calculate_garden_layout(
                {"length": "8 ft", "width": "4 ft"},
                [{"plant": "tomato", "quantity": 1}],
            )
        self.assertEqual(missing["error"], "missing_information")
        self.assertNotIn("in_row", json.dumps(missing.get("spacing_in", {})))
        self.assertNotIn("placements", missing)

    def test_validation_reports_overcrowding_boundaries_and_sunlight_incompatibility(self):
        crowded = validate_garden_layout(
            {"length": "8 ft", "width": "4 ft", "sunlight": "full_sun"},
            [
                {"plant": "tomato", "x": "12 in", "y": "18 in"},
                {"plant": "tomato", "x": "20 in", "y": "18 in"},
            ],
        )
        self.assertFalse(crowded["valid"])
        self.assertEqual([item["type"] for item in crowded["violations"]], ["spacing"])
        self.assertEqual(crowded["violations"][0]["indices"], [0, 1])

        packed = validate_garden_layout(
            {"length": "8 ft", "width": "4 ft"},
            [
                {"plant": "tomato", "x": f"{x} in", "y": "18 in"}
                for x in (12, 36, 60, 84, 84)
            ],
        )
        self.assertIn("capacity", [item["type"] for item in packed["violations"]])
        capacity = next(item for item in packed["violations"] if item["type"] == "capacity")
        self.assertEqual(capacity["count"], 5)
        self.assertEqual(capacity["maximum"], 4)

        outside = validate_garden_layout(
            {"length": "8 ft", "width": "4 ft"},
            [{"plant": "tomato", "x": "1 in", "y": "18 in"}],
        )
        self.assertEqual(outside["violations"][0]["type"], "boundary")
        self.assertIn("length_start", outside["violations"][0]["edges"])
        self.assertIn("sunlight", outside["not_checked"])

        shade = validate_garden_layout(
            {"length": "4 ft", "width": "4 ft", "sunlight": "partial_shade"},
            [{"plant": "lettuce", "x": "4 in", "y": "7.5 in"}],
        )
        self.assertTrue(shade["valid"], shade["violations"])
        carrot_shade = validate_garden_layout(
            {"length": "4 ft", "width": "4 ft", "sunlight": "partial_shade"},
            [{"plant": "carrot", "x": "2 in", "y": "8 in"}],
        )
        self.assertEqual(carrot_shade["violations"][0]["type"], "sunlight")
        self.assertEqual(carrot_shade["violations"][0]["minimum_direct_hours"], 5)
        carrot_sun = validate_garden_layout(
            {"length": "4 ft", "width": "4 ft", "sunlight": "partial_sun"},
            [{"plant": "carrot", "x": "2 in", "y": "8 in"}],
        )
        self.assertTrue(carrot_sun["valid"], carrot_sun["violations"])
        tomato_sun = validate_garden_layout(
            {"length": "8 ft", "width": "4 ft", "sunlight": 6},
            [{"plant": "tomato", "x": "12 in", "y": "18 in"}],
        )
        self.assertEqual(tomato_sun["violations"][0]["plant"], "tomato")
        self.assertEqual(tomato_sun["violations"][0]["bed_hours"], 6)

        kale = validate_garden_layout(
            {"length": "4 ft", "width": "4 ft", "sunlight": "shade"},
            [{"plant": "kale", "x": "8 in", "y": "9 in"}],
        )
        self.assertTrue(kale["valid"], kale["violations"])
        self.assertEqual(kale["missing_information"][0]["field"], "sunlight.minimum_direct_hours")

        unknown = validate_garden_layout(
            {"length": "4 ft", "width": "4 ft"},
            [{"plant": "mango", "x": "6 in", "y": "6 in"}],
        )
        self.assertEqual(unknown["error"], "unknown_plant")
        self.assertNotIn("violations", unknown)

    def test_traditional_companion_caution_is_not_a_violation_and_a_supported_one_is(self):
        layout = validate_garden_layout(
            {"length": "4 ft", "width": "4 ft", "sunlight": "full_sun"},
            [
                {"plant": "bean", "x": "2 in", "y": "12 in"},
                {"plant": "onion", "x": "2 in", "y": "31.5 in"},
            ],
        )
        self.assertTrue(layout["valid"], layout["violations"])
        self.assertEqual(layout["companion_findings"][0]["plants"], ["bean", "onion"])
        self.assertEqual(layout["companion_findings"][0]["evidence"], "traditional")
        self.assertFalse(layout["companion_findings"][0]["enforced_constraint"])
        self.assertEqual(
            {item["plant"] for item in layout["missing_information"]},
            {"bean", "onion"},
        )

        fixture = ({
            "plants": ("basil", "tomato"),
            "effect": "incompatible",
            "evidence": "supported",
            "claim": "Test-only constraint and not a catalog record.",
            "limitation": "Fixture.",
            "sources": ("attra_companion",),
        },)
        with mock.patch("data.plant_catalog.COMPANIONS", fixture):
            forbidden = validate_garden_layout(
                {"length": "8 ft", "width": "6 ft", "sunlight": "full_sun"},
                [
                    {"plant": "tomato", "x": "12 in", "y": "18 in"},
                    {"plant": "basil", "x": "30 in", "y": "18 in"},
                ],
            )
        self.assertFalse(forbidden["valid"])
        self.assertEqual([item["type"] for item in forbidden["violations"]], ["companion"])
        self.assertEqual(forbidden["companion_findings"], [])

    def test_agent_loop_runs_the_layout_tool_without_changing_the_trace_shape(self):
        class Scripted:
            def complete(self, messages, tools):
                names = [item["function"]["name"] for item in tools]
                if "calculate_garden_layout" not in names:
                    raise AssertionError("layout tool was not offered to the model")
                if any(message["role"] == "tool" for message in messages):
                    return {"content": "Used the layout tool.", "tool_calls": []}
                return {
                    "content": None,
                    "tool_calls": [{
                        "id": "call_layout",
                        "type": "function",
                        "function": {
                            "name": "calculate_garden_layout",
                            "arguments": json.dumps({
                                "bed": {"length": "8 ft", "width": "4 ft"},
                                "plants": [{"plant": "tomato", "quantity": 4}],
                            }),
                        },
                    }],
                }

        with tempfile.TemporaryDirectory() as tmp:
            result = run_agent("Lay out four tomatoes", model=Scripted(), trace_dir=tmp)
        self.assertEqual(result["stopped_reason"], "completed")
        self.assertEqual(result["trace"][0]["tool"], "calculate_garden_layout")
        self.assertEqual(result["trace"][0]["permission"], "allowed")
        self.assertEqual(result["trace"][0]["result"]["crops"][0]["feasible_quantity"], 4)
        self.assertEqual(result["events"][0]["event"], "user_request")
        self.assertEqual(result["events"][-1]["event"], "final_response")


if __name__ == "__main__":
    unittest.main()
