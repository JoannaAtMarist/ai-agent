"""Starter plant and companion dataset.

Tool modules read this file and do not hard-code spacing or companion claims.
Replace or extend records here when newer research is added. Do not fill a
blank field from memory inside a tool.

Spacing for the vegetables is the single figure in Rutgers Cooperative
Extension FS129 (April 2020), not a range and not an intensive-bed spacing.
Basil spacing is from the University of Maryland Extension basil page, because
basil is not in that Rutgers table. Between-row figures include room to
cultivate a row garden, so they are wider than some raised-bed charts.

Sunlight hours are recorded only where a source states them. Root crops use
the Rutgers category sentence for root vegetables. Pepper, bean, pea, onion,
and kale do not get an hour number: the sources used here do not state one
for those crops.

USDA hardiness zones are not assigned. Every crop in this starter set is grown
as an annual, and a zone is about perennial winter survival.

Companion records are either the Uvah and Coaker field study or rows in the
ATTRA/NCAT chart that the publication itself labels as traditional literature.
A relationship is a layout constraint only when evidence is "supported" and
effect is "incompatible". This starter set has no such row. Traditional
"avoid" rows stay visible and are not constraints.
"""

from __future__ import annotations

CATALOG_VERSION = "starter-1"

SOURCES: dict[str, dict[str, str]] = {
    "rutgers_fs129": {
        "title": "Planning a Vegetable Garden (FS129)",
        "authors": "Peter Nitzsche and Steve Reiners",
        "publisher": "Rutgers Cooperative Extension",
        "year": "2020",
        "url": "https://extension.rutgers.edu/fs129",
        "used_for": "In-row spacing, between-row spacing, seed versus transplant, and sunlight hours",
    },
    "umd_basil": {
        "title": "Growing Basil in a Home Garden",
        "authors": "University of Maryland Extension",
        "publisher": "University of Maryland Extension",
        "year": "2026",
        "url": "https://www.extension.umd.edu/resource/growing-basil-home-garden",
        "used_for": "Basil spacing and the 6-hour full-sun statement",
    },
    "umn_planting": {
        "title": "Planting the vegetable garden",
        "authors": "University of Minnesota Extension",
        "publisher": "University of Minnesota Extension",
        "year": "",
        "url": "https://extension.umn.edu/garden-and-home/yard-and-garden/gardening-in-minnesota/planting-the-vegetable-garden",
        "used_for": "Cool-season versus warm-season planting notes for Minnesota",
    },
    "umn_beans": {
        "title": "Growing beans in home gardens",
        "authors": "University of Minnesota Extension",
        "publisher": "University of Minnesota Extension",
        "year": "",
        "url": "https://extension.umn.edu/garden-and-home/yard-and-garden/gardening-in-minnesota/growing-beans",
        "used_for": "Bush beans need warm soil; cold soil may rot the seed",
    },
    "csu_planting": {
        "title": "Vegetable Planting Guide",
        "authors": "David Whiting, Carol O'Meara, and Carl Wilson; reviewed by Chris Hilgert",
        "publisher": "Colorado State University Extension",
        "year": "2024",
        "url": "https://extension.colostate.edu/resource/vegetable-planting-guide/",
        "used_for": "Hardy and semi-hardy cold-tolerance classes",
    },
    "attra_companion": {
        "title": "Companion Planting and Botanical Pesticides: Concepts and Resources",
        "authors": "NCAT/ATTRA",
        "publisher": "National Center for Appropriate Technology",
        "year": "",
        "url": "https://www.ncat.org/publication/companion-planting-resources/",
        "used_for": "Traditional companion chart, and the note that legume nitrogen is for a following crop",
    },
    "uvah_coaker_1984": {
        "title": "Effect of mixed cropping on some insect pests of carrots and onions",
        "authors": "I. I. I. Uvah and T. H. Coaker",
        "publisher": "Entomologia Experimentalis et Applicata 36:159-167",
        "year": "1984",
        "url": "https://doi.org/10.1111/j.1570-7458.1984.tb03422.x",
        "used_for": "Carrot and onion mixed cropping reduced carrot fly and onion thrips in that study",
    },
    "varis_1991": {
        "title": "Effect of intercropping carrots and onions on damage caused by the carrot fly, Psila rosae (F.)",
        "authors": "Anna-Liisa Varis",
        "publisher": "Agricultural and Food Science",
        "year": "1991",
        "url": "https://doi.org/10.23986/afsci.72420",
        "used_for": "A later field study found only a slight carrot-fly reduction when pressure was low",
    },
}

DATASET_LIMITATIONS: tuple[str, ...] = (
    "Twelve crops only. Pole beans, head lettuce, Bibb lettuce, and other cultivars are not separate records.",
    "Spacing is one published row-garden figure per crop. It is not a yield estimate and not every extension's chart.",
    "Between-row spacing includes cultivation room, so a bed holds fewer plants than a square-foot or block spacing would.",
    "Sunlight hours are omitted where the cited pages do not state them. Missing hours are not treated as full sun.",
    "No USDA hardiness zone is assigned. Zones are about perennial winter survival, not annual planting dates.",
    "Cold-tolerance labels are only those a cited source gives. Cultivar cold tolerance still varies.",
    "Regional planting months are not stored, so a New Jersey or Minnesota calendar is not presented as local advice.",
    "Days to maturity, planting depth, soil pH, and fertilizer rates are not in this dataset.",
    "Traditional companion rows come from the ATTRA chart of traditional literature. They are not layout constraints.",
    "The only supported companion finding here is conditional pest reduction for carrots with onions. It is not a requirement to interplant them.",
    "No supported incompatible pairing is in this starter set, so companion validation does not forbid any current pair.",
)

_ZONE_NOTE = (
    "Grown as an annual in this dataset. USDA hardiness zones are primarily relevant "
    "to perennial survival and are not assigned here."
)
_HARDY = (
    "Colorado State University Extension lists this crop among hardy vegetables that "
    "may survive a light frost. Cold tolerance still varies by cultivar."
)
_SEMI = (
    "Colorado State University Extension lists carrots among semi-hardy vegetables. "
    "Cold tolerance still varies by cultivar."
)
_AFTER_FROST = (
    "University of Minnesota Extension groups this crop with warm-season plants to set "
    "out after the last frost. That is a regional planting note, not a hardiness zone."
)
_LEAF_SUN = (
    "Rutgers FS129 says leafy vegetables such as lettuce and spinach need only 4 to 5 "
    "hours of direct sun, and that no vegetable grows in total shade. Full sun also meets this minimum."
)
_ROOT_SUN = (
    "Rutgers FS129 says root vegetables need 5 to 6 hours of direct sun. "
    "The sentence does not name this crop; it is recorded here because it is a root vegetable."
)
_FRUIT_SUN = (
    "Rutgers FS129 says fruiting vegetables such as tomatoes, cucumbers, and zucchini "
    "need at least 8 hours of direct sun."
)
_NO_HOURS = "The sources used for this catalog do not state a minimum hour count for this crop."

PLANTS: dict[str, dict] = {
    "lettuce": {
        "id": "lettuce",
        "common_name": "Leaf lettuce",
        "scientific_name": "Lactuca sativa",
        "kind": "vegetable",
        "aliases": ["lettuce", "leaf lettuce", "romaine", "romaine lettuce"],
        "spacing_in": {"in_row": 8, "between_row": 15},
        "spacing_note": "Rutgers FS129 figure for leaf and romaine lettuce. Bibb lettuce is listed separately there at 6 inches in the row and is not this record.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": 4, "note": _LEAF_SUN, "source": "rutgers_fs129"},
        "planting": {
            "method": "seed or transplant",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "hardy",
            "cold_tolerance_note": _HARDY,
            "cold_tolerance_source": "csu_planting",
            "season_note": "University of Minnesota Extension lists lettuce with cool-season crops that can be direct-seeded in cool soil, about 40 to 50 F. The Minnesota timing is regional.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "radish": {
        "id": "radish",
        "common_name": "Radish",
        "scientific_name": "Raphanus sativus",
        "kind": "vegetable",
        "aliases": ["radish", "radishes"],
        "spacing_in": {"in_row": 1, "between_row": 12},
        "spacing_note": "Rutgers FS129 figure for radishes.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": 5, "note": _ROOT_SUN, "source": "rutgers_fs129"},
        "planting": {
            "method": "seed",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "hardy",
            "cold_tolerance_note": _HARDY,
            "cold_tolerance_source": "csu_planting",
            "season_note": "University of Minnesota Extension lists radish with crops that can be direct-seeded in cool soil, about 40 to 50 F. The Minnesota timing is regional.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "tomato": {
        "id": "tomato",
        "common_name": "Tomato",
        "scientific_name": "Solanum lycopersicum",
        "kind": "vegetable",
        "aliases": ["tomato", "tomatoes"],
        "spacing_in": {"in_row": 24, "between_row": 36},
        "spacing_note": "Rutgers FS129 figure for tomatoes: 24 inches in the row and 36 inches between rows.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": 8, "note": _FRUIT_SUN, "source": "rutgers_fs129"},
        "planting": {
            "method": "transplant",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "frost_sensitive",
            "cold_tolerance_note": _AFTER_FROST,
            "cold_tolerance_source": "umn_planting",
            "season_note": _AFTER_FROST,
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "carrot": {
        "id": "carrot",
        "common_name": "Carrot",
        "scientific_name": "Daucus carota",
        "kind": "vegetable",
        "aliases": ["carrot", "carrots"],
        "spacing_in": {"in_row": 3, "between_row": 15},
        "spacing_note": "Rutgers FS129 figure for carrots.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": 5, "note": _ROOT_SUN, "source": "rutgers_fs129"},
        "planting": {
            "method": "seed",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "semi-hardy",
            "cold_tolerance_note": _SEMI,
            "cold_tolerance_source": "csu_planting",
            "season_note": "A regional outdoor calendar is not stored for carrots beyond the semi-hardy class.",
            "season_source": "csu_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "cucumber": {
        "id": "cucumber",
        "common_name": "Cucumber",
        "scientific_name": "Cucumis sativus",
        "kind": "vegetable",
        "aliases": ["cucumber", "cucumbers"],
        "spacing_in": {"in_row": 36, "between_row": 30},
        "spacing_note": "Rutgers FS129 figure for cucumbers: 36 inches in the row and 30 inches between rows. The chart does not give a tighter trellis spacing, so none is used.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": 8, "note": _FRUIT_SUN, "source": "rutgers_fs129"},
        "planting": {
            "method": "seed or transplant",
            "method_source": "rutgers_fs129",
            "cold_tolerance": None,
            "cold_tolerance_note": "The sources used here do not give cucumbers a hardy, semi-hardy, or frost-sensitive class.",
            "cold_tolerance_source": None,
            "season_note": "University of Minnesota Extension lists cucumbers for outdoor planting from early May through early June in Minnesota. That schedule is regional.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "pepper": {
        "id": "pepper",
        "common_name": "Pepper",
        "scientific_name": "Capsicum annuum",
        "kind": "vegetable",
        "aliases": ["pepper", "peppers", "bell pepper", "bell peppers"],
        "spacing_in": {"in_row": 15, "between_row": 15},
        "spacing_note": "Rutgers FS129 figure for peppers. The chart does not separate hot and sweet types.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": None, "note": _NO_HOURS, "source": None},
        "planting": {
            "method": "transplant",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "frost_sensitive",
            "cold_tolerance_note": _AFTER_FROST,
            "cold_tolerance_source": "umn_planting",
            "season_note": _AFTER_FROST,
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "bean": {
        "id": "bean",
        "common_name": "Bush snap bean",
        "scientific_name": "Phaseolus vulgaris",
        "kind": "vegetable",
        "aliases": ["bean", "beans", "bush bean", "bush beans", "snap bean", "snap beans", "green bean", "green beans"],
        "spacing_in": {"in_row": 4, "between_row": 24},
        "spacing_note": "Rutgers FS129 figure for bush snap beans. Pole beans are a different row in that chart and are not this record.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": None, "note": _NO_HOURS, "source": None},
        "planting": {
            "method": "seed",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "needs_warm_soil",
            "cold_tolerance_note": "University of Minnesota Extension says to plant beans once the soil has warmed, and that seed planted in cold soil may rot. In much of Minnesota that is late May or early June.",
            "cold_tolerance_source": "umn_beans",
            "season_note": "University of Minnesota Extension says bush beans go in after the soil has warmed. In much of Minnesota that is late May or early June, which is regional.",
            "season_source": "umn_beans",
            "notes": (
                "Bush beans fix nitrogen in nodules. ATTRA says that legume nitrogen of this kind "
                "is for the following crop after residues break down, not a recorded same-season "
                "gift to the other crops in this dataset."
            ),
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "basil": {
        "id": "basil",
        "common_name": "Basil",
        "scientific_name": "Ocimum basilicum",
        "kind": "herb",
        "aliases": ["basil", "sweet basil"],
        "spacing_in": {"in_row": 12, "between_row": 18},
        "spacing_note": "University of Maryland Extension: thin row-planted basil to 12 inches between plants and 18 inches between rows. Basil is not in the Rutgers FS129 spacing table.",
        "spacing_source": "umd_basil",
        "sunlight": {
            "minimum_direct_hours": 6,
            "note": "University of Maryland Extension says basil needs a full-sun site with 6 or more hours of direct sun.",
            "source": "umd_basil",
        },
        "planting": {
            "method": "seed",
            "method_source": "umd_basil",
            "cold_tolerance": "frost_sensitive",
            "cold_tolerance_note": "University of Maryland Extension says basil is not tolerant of chilly temperatures and is sown after frost danger has passed. University of Minnesota Extension also groups basil with plants to transplant after the last frost.",
            "cold_tolerance_source": "umd_basil",
            "season_note": "Sow or set basil out after frost. The Minnesota and Maryland notes are not a hardiness zone.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "spinach": {
        "id": "spinach",
        "common_name": "Spinach",
        "scientific_name": "Spinacia oleracea",
        "kind": "vegetable",
        "aliases": ["spinach"],
        "spacing_in": {"in_row": 4, "between_row": 18},
        "spacing_note": "Rutgers FS129 figure for spinach.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": 4, "note": _LEAF_SUN, "source": "rutgers_fs129"},
        "planting": {
            "method": "seed",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "hardy",
            "cold_tolerance_note": _HARDY,
            "cold_tolerance_source": "csu_planting",
            "season_note": "University of Minnesota Extension lists spinach with crops that can be direct-seeded in cool soil, about 40 to 50 F. The Minnesota timing is regional.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "onion": {
        "id": "onion",
        "common_name": "Dry onion",
        "scientific_name": "Allium cepa",
        "kind": "vegetable",
        "aliases": ["onion", "onions", "dry onion", "dry onions"],
        "spacing_in": {"in_row": 4, "between_row": 15},
        "spacing_note": "Rutgers FS129 figure for dry onions. Green onions are not this record.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": None, "note": _NO_HOURS, "source": None},
        "planting": {
            "method": "seed, transplant, or sets",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "hardy",
            "cold_tolerance_note": _HARDY,
            "cold_tolerance_source": "csu_planting",
            "season_note": "University of Minnesota Extension lists onions with early cool-season crops. The Minnesota timing is regional.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "pea": {
        "id": "pea",
        "common_name": "Pea",
        "scientific_name": "Pisum sativum",
        "kind": "vegetable",
        "aliases": ["pea", "peas", "garden pea", "english pea"],
        "spacing_in": {"in_row": 2, "between_row": 18},
        "spacing_note": "Rutgers FS129 figure for peas.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": None, "note": _NO_HOURS, "source": None},
        "planting": {
            "method": "seed",
            "method_source": "rutgers_fs129",
            "cold_tolerance": "hardy",
            "cold_tolerance_note": _HARDY,
            "cold_tolerance_source": "csu_planting",
            "season_note": "University of Minnesota Extension lists peas with crops that can be direct-seeded in cool soil, about 40 to 50 F. Peas are legumes; same-season nitrogen transfer to neighbors is not recorded in this dataset.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
    "kale": {
        "id": "kale",
        "common_name": "Kale",
        "scientific_name": "Brassica oleracea",
        "kind": "vegetable",
        "aliases": ["kale"],
        "spacing_in": {"in_row": 15, "between_row": 18},
        "spacing_note": "Rutgers FS129 figure for kale.",
        "spacing_source": "rutgers_fs129",
        "sunlight": {"minimum_direct_hours": None, "note": _NO_HOURS, "source": None},
        "planting": {
            "method": "seed",
            "method_source": "rutgers_fs129",
            "cold_tolerance": None,
            "cold_tolerance_note": "The sources used here do not give kale a hardy, semi-hardy, or frost-sensitive class.",
            "cold_tolerance_source": None,
            "season_note": "University of Minnesota Extension lists kale for outdoor planting from mid-April through early July in Minnesota. That schedule is regional.",
            "season_source": "umn_planting",
        },
        "hardiness": {"zone_relevant": False, "zones": None, "note": _ZONE_NOTE},
    },
}

_TRADITIONAL = (
    "This row is from the ATTRA/NCAT companion chart, which that publication labels as "
    "compiled from traditional literature. It is not a layout constraint."
)

COMPANIONS: tuple[dict, ...] = (
    {
        "plants": ("carrot", "onion"),
        "effect": "beneficial",
        "evidence": "supported",
        "claim": (
            "Uvah and Coaker (1984) found that mixed cropping carrots with onions reduced carrot fly "
            "attacks on carrots and onion thrips on onions, compared with monocultures. The carrot-fly "
            "effect was strongest with young onions and a higher onion-to-carrot density, and it was "
            "nearly gone once the onions began to bulb."
        ),
        "limitation": (
            "Conditional pest reduction, not a requirement to plant carrots and onions together. "
            "Varis (1991) later measured only a slight reduction, and pest pressure in that study was "
            "generally low. The same 1984 study found French marigold intercropping ineffective against "
            "carrot fly. The ATTRA traditional chart also lists alliums with carrots."
        ),
        "sources": ("uvah_coaker_1984", "varis_1991", "attra_companion"),
    },
    {
        "plants": ("basil", "tomato"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists basil among companions for tomato.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("carrot", "tomato"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists carrot and tomato as companions of each other.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("carrot", "lettuce"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists carrot and lettuce as companions of each other.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("carrot", "pea"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists English pea with carrot, and carrot with English pea.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("lettuce", "radish"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists radish with lettuce, and lettuce with radish.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("cucumber", "radish"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists radish with cucumber, and cucumber with radish.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("bean", "cucumber"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists cucumber among companions for bush beans, and beans among companions for cucumber.",
        "limitation": _TRADITIONAL + " This record is bush snap bean, not pole bean.",
        "sources": ("attra_companion",),
    },
    {
        "plants": ("basil", "pepper"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists basil among companions for peppers.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("pepper", "tomato"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists tomato among companions for peppers.",
        "limitation": _TRADITIONAL + " Shared diseases of these crops are not a recorded constraint in this dataset.",
        "sources": ("attra_companion",),
    },
    {
        "plants": ("bean", "onion"),
        "effect": "detrimental",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists alliums among plants to keep away from beans and bush beans.",
        "limitation": _TRADITIONAL + " Field evidence is not established here, so validation does not forbid the pair.",
        "sources": ("attra_companion",),
    },
    {
        "plants": ("kale", "tomato"),
        "effect": "detrimental",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists tomato among plants to keep away from the cabbage family. Kale is in that family.",
        "limitation": _TRADITIONAL + " The tomato row of the same chart does not list kale. Validation does not forbid the pair.",
        "sources": ("attra_companion",),
    },
    {
        "plants": ("kale", "onion"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists alliums among companions for the cabbage family. Kale is in that family.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
    {
        "plants": ("kale", "spinach"),
        "effect": "beneficial",
        "evidence": "traditional",
        "claim": "The ATTRA traditional chart lists spinach among companions for the cabbage family. Kale is in that family.",
        "limitation": _TRADITIONAL,
        "sources": ("attra_companion",),
    },
)


def is_binding_constraint(record: dict) -> bool:
    """True only for a supported finding that the plants are incompatible.

    Beneficial findings and traditional or uncertain cautions stay in the
    results and do not make a layout invalid.
    """
    return record.get("evidence") == "supported" and record.get("effect") == "incompatible"


def _normalize(name: str) -> str:
    return " ".join(name.strip().lower().replace("-", " ").replace("_", " ").split())


def _build_aliases() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for plant in PLANTS.values():
        for name in (plant["id"], *plant["aliases"]):
            key = _normalize(name)
            previous = mapping.get(key)
            if previous is not None and previous != plant["id"]:
                raise RuntimeError(f"Plant alias {key!r} maps to both {previous!r} and {plant['id']!r}")
            mapping[key] = plant["id"]
    return mapping


ALIASES = _build_aliases()


def known_plant_ids() -> list[str]:
    return sorted(PLANTS)


def resolve_plant(name: object) -> tuple[dict | None, dict | None]:
    """Return (plant, error). An unknown name is an error and not a guessed crop."""
    if not isinstance(name, str) or not name.strip():
        return None, {
            "error": "invalid_input",
            "message": "Plant name must be a non-empty string.",
        }
    plant_id = ALIASES.get(_normalize(name))
    if plant_id is None:
        available = ", ".join(known_plant_ids())
        return None, {
            "error": "unknown_plant",
            "message": f"No plant named {name.strip()!r} is in this dataset. Available plants: {available}.",
            "plant": name.strip(),
        }
    return PLANTS[plant_id], None


def relationships_for(plant_id: str, other_id: str | None = None) -> list[dict]:
    """Recorded relationships only. A missing pair is not turned into a neutral claim."""
    found = []
    for record in COMPANIONS:
        pair = set(record["plants"])
        if plant_id not in pair:
            continue
        if other_id is not None and other_id not in pair:
            continue
        found.append(record)
    return sorted(found, key=lambda record: record["plants"])


def cite(source_id: str) -> dict[str, str]:
    source = SOURCES[source_id]
    citation = {
        "id": source_id,
        "title": source["title"],
        "publisher": source["publisher"],
        "url": source["url"],
    }
    if source.get("year"):
        citation["year"] = source["year"]
    if source.get("authors"):
        citation["authors"] = source["authors"]
    return citation
