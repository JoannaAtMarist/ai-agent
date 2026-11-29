---
name: garden_planning
description: Plan a bed layout from stated constraints, catalog plant facts, companion records, a calculated placement, and validation.
---

# Garden Planning

## When to use
Use this skill for a garden layout, plant placement, or companion-planting plan. A single plant lookup does not need the full procedure.

## Procedure
1. Gather constraints that the user, the saved notes, or the delegating agent actually stated: bed length, bed width, crops, quantities, sunlight, and location. Record anything missing as unresolved. Do not invent a bed size, a crop, a quantity, a sunlight hour count, or a location.
2. Call get_plant_info once for each requested crop. Use the spacing and sunlight in the result. If the tool returns an error or a missing field, keep that gap.
3. Call get_companion_planting for the requested crops. Keep supported findings separate from traditional or uncertain claims. Traditional and uncertain claims are not enforced layout constraints. A missing pair is not a relationship. Do not invent a pairing.
4. Call calculate_garden_layout with the stated bed and crops. Use the tool for counts and coordinates. Do not compute them yourself.
5. Call validate_garden_layout with the same bed and the placements the calculator returned. For each placement, pass plant, x, and y. Set x to the calculator x_in value in inches, such as "12 in", and set y to the calculator y_in value in inches. Do not substitute a hand-made layout.
6. Read the validation result. If it reports violations, or the calculator returns an error, revise the crop list or quantities using the tool's feasible counts and messages, then calculate again and validate the new calculator placements. Revise only when a tool result shows what to change. Stop when the layout is valid, when the tools say the request cannot fit, or when the step limit is near. Do not claim that a layout passed unless validate_garden_layout returned valid true for those calculator placements.
7. Report the calculator layout, the validation findings, the limitations returned by the tools, and every constraint that is still unresolved. Traditional companion advice stays advice. It is not an enforced constraint and it is not a reason to drop a crop by itself.

## Delegation
The garden planning subagent follows this procedure. Its tools are get_plant_info, get_companion_planting, calculate_garden_layout, and validate_garden_layout. It must not delegate to another agent. The main agent may still call those tools directly for a single lookup.
