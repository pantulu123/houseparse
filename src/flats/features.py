"""Feature registry: the single definition of every filterable / rankable field.

The API, the filter panel, the table columns and the score are all generated from this list.
Adding a filter = add a Feature here + write the value into `enrichments` (or a listings column).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

from .config import Config

Kind = Literal["num", "bool", "cat"]
Better = Literal["high", "low"] | None


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    group: str                      # Basics | Commute | Flat | Area | Amenities
    kind: Kind
    unit: str = ""
    better: Better = None           # direction for soft scoring (bool: True is better when 'high')
    decimals: int = 0
    column: bool = True             # show as a table column by default
    base: bool = False              # value comes from the listings table, not enrichments
    values: tuple[str, ...] = ()    # known categories (ordered, best first when ordinal)
    help: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["values"] = list(self.values)
        return d


BASICS = [
    Feature("rent_pcm", "Rent", "Basics", "num", "£ pcm", "low", base=True),
    Feature("bedrooms", "Bedrooms", "Basics", "num", "", "high", base=True),
    Feature("bathrooms", "Bathrooms", "Basics", "num", "", "high", base=True),
    Feature("deposit", "Deposit", "Basics", "num", "£", "low", base=True, column=False),
    Feature("property_type", "Property type", "Basics", "cat", base=True, column=False),
    Feature("furnished", "Furnishing", "Basics", "cat", base=True,
            values=("Furnished", "Part furnished", "Furnished or unfurnished, landlord is flexible", "Unfurnished"),
            column=False),
    Feature("available_in_days", "Available in", "Basics", "num", "days", None, column=False, help="Days from today until the stated available date; 0 = now"),
    Feature("min_tenancy_months", "Min tenancy", "Basics", "num", "months", "low", base=True, column=False),
    Feature("days_on_market", "Days on market", "Basics", "num", "days", None, base=True),
    Feature("price_dropped", "Price reduced", "Basics", "bool", "", "high", base=True, column=False),
    Feature("let_type", "Let type", "Basics", "cat", base=True, column=False),
    Feature("borough", "Borough", "Basics", "cat", base=True, column=False),
    Feature("pin_mismatch", "Map pin corrected", "Basics", "bool", "", None, column=False,
            help="Portal pin was over 1.5 km from the stated postcode, so the postcode location is used"),
]

FLAT = [
    Feature("floor_area_sqm", "Floor area", "Flat", "num", "m²", "high", 0),
    Feature("floor_area_sqft", "Floor area (sq ft)", "Flat", "num", "sq ft", "high", 0, column=False),
    Feature("rent_per_sqft_year", "Rent / sq ft / yr", "Flat", "num", "£", "low", 2),
    Feature("rent_per_sqm_month", "Rent / m² / month", "Flat", "num", "£", "low", 2, column=False),
    Feature("floor_level", "Floor level", "Flat", "num", "", None, help="0 = ground, -1 = lower ground/basement"),
    Feature("lift", "Lift", "Flat", "bool", "", "high"),
    Feature("building_floors", "Floors in building", "Flat", "num", "", None, column=False),
    Feature("outdoor_any", "Any outdoor space", "Flat", "bool", "", "high"),
    Feature("balcony", "Balcony", "Flat", "bool", "", "high", column=False),
    Feature("terrace", "Terrace", "Flat", "bool", "", "high", column=False),
    Feature("roof_terrace", "Roof terrace", "Flat", "bool", "", "high", column=False),
    Feature("private_garden", "Private garden", "Flat", "bool", "", "high", column=False),
    Feature("communal_garden", "Communal garden", "Flat", "bool", "", "high", column=False),
    Feature("epc_rating", "EPC rating", "Flat", "cat", values=("A", "B", "C", "D", "E", "F", "G")),
    Feature("heating", "Heating", "Flat", "cat", values=("gas_central", "communal", "electric", "underfloor", "heat_pump")),
    Feature("double_glazing", "Double glazing", "Flat", "bool", "", "high", column=False),
    Feature("council_tax_band", "Council tax band", "Flat", "cat", values=tuple("ABCDEFGH")),
    Feature("bills_included", "Bills included", "Flat", "bool", "", "high", column=False),
    Feature("pets_allowed", "Pets allowed", "Flat", "bool", "", "high", column=False),
    Feature("parking", "Parking", "Flat", "bool", "", "high", column=False),
    Feature("bike_storage", "Bike storage", "Flat", "bool", "", "high", column=False),
    Feature("concierge", "Concierge / porter", "Flat", "bool", "", "high"),
    Feature("gym_in_building", "Gym in building", "Flat", "bool", "", "high", column=False),
    Feature("washing_machine", "Washing machine", "Flat", "bool", "", "high", column=False),
    Feature("dishwasher", "Dishwasher", "Flat", "bool", "", "high", column=False),
    Feature("kitchen_layout", "Kitchen", "Flat", "cat", values=("separate", "open_plan")),
    Feature("building_type", "Building type", "Flat", "cat",
            values=("period_conversion", "mansion_block", "purpose_built", "new_build", "ex_local_authority", "warehouse_conversion")),
    Feature("ensuites", "En-suites", "Flat", "num", "", "high", column=False),
    Feature("dual_aspect", "Dual aspect", "Flat", "bool", "", "high", column=False),
    Feature("air_conditioning", "Air conditioning", "Flat", "bool", "", "high", column=False),
]

STATIONS = [
    Feature("nearest_station_min", "Nearest station walk", "Commute", "num", "min", "low", 1),
    Feature("nearest_tube_min", "Nearest tube walk", "Commute", "num", "min", "low", 1, column=False),
    Feature("nearest_elizabeth_min", "Nearest Elizabeth line walk", "Commute", "num", "min", "low", 1, column=False),
    Feature("nearest_overground_min", "Nearest Overground walk", "Commute", "num", "min", "low", 1, column=False),
    Feature("nearest_rail_min", "Nearest National Rail walk", "Commute", "num", "min", "low", 1, column=False),
    Feature("stations_within_10min", "Stations within 10 min walk", "Commute", "num", "", "high", column=False),
    Feature("lines_within_10min", "Lines within 10 min walk", "Commute", "num", "", "high"),
    Feature("fare_zone", "Fare zone", "Commute", "num", "", "low", help="Lowest zone of the nearest station"),
]


def commute_features(cfg: Config) -> list[Feature]:
    out: list[Feature] = []
    for d in cfg.commute_destinations:
        k, n = d.key, d.name
        out += [
            Feature(f"commute_{k}_pt_min", f"{n}: public transport", "Commute", "num", "min", "low"),
            Feature(f"commute_{k}_pt_changes", f"{n}: changes", "Commute", "num", "", "low", column=False),
            Feature(f"commute_{k}_pt_walk_min", f"{n}: walking in PT trip", "Commute", "num", "min", "low", column=False),
            Feature(f"commute_{k}_cycle_min", f"{n}: cycle", "Commute", "num", "min", "low"),
            Feature(f"commute_{k}_walk_min", f"{n}: walk", "Commute", "num", "min", "low", column=False),
        ]
    return out


@dataclass
class Registry:
    features: list[Feature] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.by_key = {f.key: f for f in self.features}

    def __getitem__(self, key: str) -> Feature:
        return self.by_key[key]

    def __contains__(self, key: str) -> bool:
        return key in self.by_key


def build_registry(cfg: Config) -> Registry:
    # Order matters for the table: default columns appear in this order (filter panel groups by `group`).
    return Registry(commute_features(cfg) + FLAT[:3] + STATIONS + FLAT[3:] + BASICS)
