"""Tests for the rule-based text extractor.  All sentences are synthetic."""

import pytest

from flats.extract.rules import Extracted, extract_text_features


def run(desc="", feats=None):
    return extract_text_features(desc, feats or [])


def val(key, desc="", feats=None):
    r = run(desc, feats).get(key)
    return r.value if r else None


# ---------------------------------------------------------------- structure

def test_extracted_shape():
    r = run("Total area approx. 65 sq m.")["floor_area_sqm"]
    assert isinstance(r, Extracted)
    assert r.source == "regex:text" and r.confidence == "exact"
    assert "65" in r.evidence and len(r.evidence) <= 120


def test_empty_returns_empty():
    assert run("", []) == {}
    assert run("A flat in London.", ["Two bedrooms"]) == {}


def test_unknown_keys_omitted():
    r = run("Lovely flat with a lift.")
    assert set(r) == {"lift"}


def test_evidence_length_capped():
    r = run("x " * 300 + "double glazed windows " + "y " * 300)
    assert len(r["double_glazing"].evidence) <= 120


@pytest.mark.parametrize("desc", [
    "Bright flat<br />with a <b>lift</b>&nbsp;and&amp;more",
    "<p>Bright flat</p><p>with lift</p>",
])
def test_html_stripped(desc):
    assert val("lift", desc) is True


def test_html_entities_in_epc():
    assert val("epc_rating", "<p>EPC&nbsp;rating:&nbsp;C</p>") == "C"


# --------------------------------------------------------------- floor area

@pytest.mark.parametrize("text,expected", [
    ("1,050 sq ft", 97.6),
    ("1050 sqft", 97.5),
    ("approx. 97.5 sq m", 97.5),
    ("65m²", 65.0),
    ("65 m2", 65.0),
    ("65 sq. m.", 65.0),
    ("97.5 square metres", 97.5),
    ("1,050 square feet (97.5 sq m)", 97.5),
    ("Approx 700 sq ft", 65.0),
    ("Size: 65 sqm", 65.0),
    ("a 65 sq.m flat", 65.0),
])
def test_floor_area_parsing(text, expected):
    assert val("floor_area_sqm", text) == pytest.approx(expected, abs=0.11)


@pytest.mark.parametrize("text", [
    "A garden of 500 sq ft.",
    "Terrace measuring 20 sq m.",
    "Flat with a 40 sq m balcony.",
    "From 500 to 900 sq ft",
    "500-900 sq ft",
    "500 - 900 sq ft available",
    "Apartments from 500 sq ft",
    "Plot of 3,000 sq ft",
    "8 sq m",
    "3,000 sq m",
    "Located 5 sq miles away",
])
def test_floor_area_skipped(text):
    assert "floor_area_sqm" not in run(text)


def test_floor_area_prefers_sqm_when_both():
    assert val("floor_area_sqm", "1,000 sq ft / 90 sq m") == 90.0


def test_floor_area_labelled_wins_over_largest():
    t = "Reception 60 sq m. Total internal area 55 sq m."
    assert val("floor_area_sqm", t) == 55.0


def test_floor_area_largest_when_unlabelled():
    assert val("floor_area_sqm", "Lounge 25 sq m and bedroom 18 sq m") == 25.0


def test_floor_area_garden_ignored_but_flat_kept():
    t = "Garden of 500 sq ft. Flat is 800 sq ft."
    assert val("floor_area_sqm", t) == pytest.approx(74.3, abs=0.1)


def test_floor_area_from_key_features():
    assert val("floor_area_sqm", "", ["Approx. 70 sq m"]) == 70.0


# -------------------------------------------------------------- floor level

@pytest.mark.parametrize("text,expected", [
    ("A fourth floor flat", 4),
    ("A 4th floor flat", 4),
    ("A 4th-floor apartment", 4),
    ("The flat is on the 12th floor", 12),
    ("Ground floor flat with garden", 0),
    ("A raised ground floor apartment", 0),
    ("Lower ground floor flat", -1),
    ("A lower-ground floor apartment", -1),
    ("This basement flat is quiet", -1),
    ("Situated on the second floor of a period house", 2),
    ("The property is located on the third floor", 3),
    ("Set on the first floor, the flat is bright", 1),
    ("A first-floor maisonette", 1),
    ("This 2 bedroom third floor flat", 3),
])
def test_floor_level_description(text, expected):
    assert val("floor_level", text) == expected


@pytest.mark.parametrize("bullet,expected", [
    ("4th Floor (With Lift)", 4),
    ("Second Floor", 2),
    ("Ground Floor", 0),
    ("Lower Ground Floor", -1),
    ("Basement", -1),
    ("Third floor flat", 3),
])
def test_floor_level_bullets(bullet, expected):
    assert val("floor_level", "", [bullet]) == expected


@pytest.mark.parametrize("text", [
    "Ground floor reception and kitchen",
    "The ground floor of the building is a cafe",
    "Communal roof terrace on the 8th floor",
    "The gym is located on the lower ground floor",
    "The building has 6 floors",
    "Top floor flat with views",
    "Penthouse apartment",
    "Mezzanine level bedroom",
    "Ground and first floor maisonette? no",
])
def test_floor_level_ignored(text):
    r = run(text)
    assert "floor_level" not in r


# --------------------------------------------------------------------- lift

@pytest.mark.parametrize("text", [
    "Lift access", "Flat with lift", "Passenger lift to all floors", "Served by two lifts",
    "Has an elevator",
])
def test_lift_true(text):
    assert val("lift", text) is True


@pytest.mark.parametrize("text", [
    "No lift", "Without a lift", "Not served by a lift", "No elevator", "walk-up with no passenger lift",
])
def test_lift_false(text):
    assert val("lift", text) is False


@pytest.mark.parametrize("text", [
    "An uplift in value", "Shift work friendly", "Lifted ceilings", "Stairlift fitted",
])
def test_lift_not_confused(text):
    assert "lift" not in run(text)


# ------------------------------------------------------------ building floors

@pytest.mark.parametrize("text,expected", [
    ("A five-storey building", 5),
    ("In a 5 storey block", 5),
    ("A building of 6 floors", 6),
    ("Top floor of a four-storey Victorian house", 4),
    ("The block has 12 storeys", None),
    ("A 7 story tower", 7),
])
def test_building_floors(text, expected):
    got = val("building_floors", text)
    if expected is None:
        assert got in (None, 12)
    else:
        assert got == expected


def test_two_storey_maisonette_not_building():
    assert "building_floors" not in run("A two-storey maisonette")


# ------------------------------------------------------------------ outdoors

@pytest.mark.parametrize("text", ["Private balcony", "Two balconies", "Balcony overlooking park"])
def test_balcony_true(text):
    assert val("balcony", text) is True
    assert val("outdoor_any", text) is True


@pytest.mark.parametrize("text", ["Juliet balcony", "Juliette balcony to lounge", "Juliet-style balcony", "No balcony"])
def test_balcony_not_set(text):
    r = run(text)
    assert "balcony" not in r and "outdoor_any" not in r


def test_juliet_plus_real_balcony():
    assert val("balcony", "Juliet balcony in bedroom and a large balcony off the lounge") is True


def test_roof_terrace_private():
    r = run("Private roof terrace")
    assert r["roof_terrace"].confidence == "exact"
    assert "terrace" not in r


def test_roof_terrace_and_terrace_separate():
    r = run("Roof terrace and a separate terrace off the bedroom")
    assert "roof_terrace" in r and "terrace" in r


def test_communal_roof_terrace_estimated():
    r = run("Access to the communal roof terrace")
    assert r["roof_terrace"].confidence == "estimated"
    assert r["outdoor_any"].confidence == "estimated"
    assert "private_garden" not in r and "terrace" not in r


def test_terrace_exact_and_patio_estimated():
    assert run("South-facing terrace")["terrace"].confidence == "exact"
    assert run("Patio doors lead to a patio")["terrace"].confidence == "estimated"
    assert run("Courtyard views")["terrace"].confidence == "estimated"


@pytest.mark.parametrize("text", [
    "A Victorian terraced house", "Gloucester Terrace, W2", "End of terrace house", "No terrace",
])
def test_terrace_false_positives(text):
    assert "terrace" not in run(text)


@pytest.mark.parametrize("text", [
    "Communal gardens", "Shared garden", "Residents' garden", "Residents gardens", "Garden square access",
    "Communal landscaped gardens",
])
def test_communal_garden(text):
    r = run(text)
    assert r["communal_garden"].value is True
    assert "private_garden" not in r


@pytest.mark.parametrize("text", [
    "Private garden", "Own garden", "Rear garden", "South-facing garden", "Large west facing garden",
])
def test_private_garden(text):
    r = run(text)
    assert r["private_garden"].confidence == "exact"


def test_shared_rear_garden_not_private():
    r = run("Shared rear garden")
    assert "private_garden" not in r and "communal_garden" in r


def test_garden_flat_estimated():
    r = run("A garden flat in Hackney")
    assert r["private_garden"].confidence == "estimated"


def test_outdoor_any_best_confidence():
    r = run("Garden flat with a balcony")
    assert r["outdoor_any"].confidence == "exact"


def test_outdoor_never_false():
    r = run("A flat near a park")
    assert "outdoor_any" not in r and "balcony" not in r


# ------------------------------------------------------------- epc / council

@pytest.mark.parametrize("text", [
    "EPC rating C", "EPC: C", "EPC Rating - C", "EPC band C", "Energy rating C", "EPC C", "EPC rating: Band C",
])
def test_epc(text):
    assert val("epc_rating", text) == "C"


@pytest.mark.parametrize("text", [
    "EPC is a bargain", "EPC awaited", "EPC rating TBC", "EPC exempt", "Energy efficient flat",
])
def test_epc_negative(text):
    assert "epc_rating" not in run(text)


@pytest.mark.parametrize("text,exp", [
    ("Council tax band E", "E"), ("Council Tax: F", "F"), ("CT band: F", "F"),
    ("Band G council tax", "G"), ("Council tax band: H", "H"), ("Council Tax - Band D", "D"),
])
def test_council_tax(text, exp):
    assert val("council_tax_band", text) == exp


@pytest.mark.parametrize("text", ["Council tax included", "Council tax is a bit high", "Council tax: Exempt"])
def test_council_tax_negative(text):
    assert "council_tax_band" not in run(text)


# ------------------------------------------------------------------ heating

@pytest.mark.parametrize("text,exp", [
    ("Gas central heating", "gas_central"),
    ("Gas fired central heating", "gas_central"),
    ("Modern combi boiler", "gas_central"),
    ("Communal heating", "communal"),
    ("Heating included in the service charge", "communal"),
    ("District heating", "communal"),
    ("Electric heating", "electric"),
    ("Storage heaters", "electric"),
    ("Electric radiators", "electric"),
    ("Underfloor heating", "underfloor"),
    ("Air source heat pump", "heat_pump"),
])
def test_heating(text, exp):
    assert val("heating", text) == exp


def test_underfloor_lowest_priority():
    assert val("heating", "Underfloor heating in the bathroom, gas central heating elsewhere") == "gas_central"


def test_combi_estimated():
    assert run("Combi boiler")["heating"].confidence == "estimated"


def test_no_heating_unknown():
    assert "heating" not in run("Warm and cosy")


# ----------------------------------------------------------------- glazing

@pytest.mark.parametrize("text", ["Double glazed windows", "Double glazing", "Triple glazing", "double-glazed"])
def test_double_glazing(text):
    assert val("double_glazing", text) is True


def test_no_double_glazing_not_set():
    assert "double_glazing" not in run("No double glazing")


# -------------------------------------------------------------------- bills

@pytest.mark.parametrize("text", [
    "Bills included", "All bills included", "Inclusive of bills", "Rent includes all bills",
])
def test_bills_true(text):
    assert val("bills_included", text) is True


@pytest.mark.parametrize("text", [
    "Bills not included", "Excluding bills", "Bills excluded", "Rent is exclusive of all bills",
    "Not all bills included",
])
def test_bills_false(text):
    assert val("bills_included", text) is False


@pytest.mark.parametrize("text", [
    "Rent includes heating and hot water", "Council tax band D", "Rent is 2,000 pcm",
])
def test_bills_not_set(text):
    assert "bills_included" not in run(text)


# --------------------------------------------------------------------- pets

@pytest.mark.parametrize("text", [
    "Pets allowed", "Pet friendly", "Pets considered", "Pets welcome", "Landlord will consider pets",
])
def test_pets_true(text):
    assert val("pets_allowed", text) is True


@pytest.mark.parametrize("text", [
    "No pets", "Pets not allowed", "Sorry no pets", "Not suitable for pets", "No pets allowed",
])
def test_pets_false(text):
    assert val("pets_allowed", text) is False


def test_pets_unknown():
    assert "pets_allowed" not in run("Close to the pet shop")


# ------------------------------------------------------------------ parking

@pytest.mark.parametrize("text", [
    "Parking space", "Off-street parking", "Allocated parking", "Underground parking", "Private garage",
    "Allocated underground parking space",
])
def test_parking_true(text):
    r = run(text)["parking"]
    assert r.value is True and r.confidence == "exact"


def test_parking_permit_estimated():
    r = run("Residents' parking permit available")["parking"]
    assert r.value is True and r.confidence == "estimated"


@pytest.mark.parametrize("text", ["No parking", "No off-street parking", "Without parking"])
def test_parking_false(text):
    assert val("parking", text) is False


def test_parking_absent():
    assert "parking" not in run("Close to the station")


# ------------------------------------------------------- building amenities

@pytest.mark.parametrize("text", ["Bike store", "Bicycle storage", "Cycle storage", "Secure bike storage"])
def test_bike_storage(text):
    assert val("bike_storage", text) is True


@pytest.mark.parametrize("text", [
    "24-hour concierge", "Day porter", "Porterage", "24hr porter", "Concierge service", "Full-time porter",
])
def test_concierge(text):
    assert val("concierge", text) is True


@pytest.mark.parametrize("text", ["Porter Street SE1", "No concierge", "Close to Porter Road"])
def test_concierge_negative(text):
    assert "concierge" not in run(text)


@pytest.mark.parametrize("text", [
    "Residents' gym", "On-site gym", "Gym in the building", "Communal gym", "Private gym and pool",
    "Residents gym and spa",
])
def test_gym_true(text):
    assert val("gym_in_building", text) is True


@pytest.mark.parametrize("text", [
    "Near the gym", "Gyms nearby", "Close to a gym and shops", "No gym", "Private gym nearby",
])
def test_gym_negative(text):
    assert "gym_in_building" not in run(text)


@pytest.mark.parametrize("text", [
    "Washing machine", "Washer/dryer", "Washer dryer", "Washer-dryer", "Laundry room in the flat",
    "Integrated washing machine",
])
def test_washing_machine(text):
    assert val("washing_machine", text) is True


@pytest.mark.parametrize("text", [
    "Communal laundry", "Space for a washing machine", "No washing machine", "Plumbing for washing machine",
])
def test_washing_machine_negative(text):
    assert "washing_machine" not in run(text)


@pytest.mark.parametrize("text", ["Dishwasher", "Dish washer", "Integrated dishwasher"])
def test_dishwasher(text):
    assert val("dishwasher", text) is True


def test_dishwasher_negative():
    assert "dishwasher" not in run("No dishwasher")


# ------------------------------------------------------------------- layout

@pytest.mark.parametrize("text", [
    "Open-plan kitchen", "Open plan living", "Kitchen/reception", "Open-plan reception and kitchen",
    "Open plan kitchen diner",
])
def test_kitchen_open(text):
    assert val("kitchen_layout", text) == "open_plan"


@pytest.mark.parametrize("text", [
    "Separate kitchen", "Separate fully fitted kitchen", "Eat-in kitchen",
])
def test_kitchen_separate(text):
    assert val("kitchen_layout", text) == "separate"


def test_kitchen_separate_beats_weak_open():
    assert val("kitchen_layout", "Open plan living room and a separate kitchen") == "separate"


def test_kitchen_contradiction_omitted():
    assert "kitchen_layout" not in run("Open-plan kitchen with a separate kitchen")


def test_eat_in_estimated():
    assert run("Eat-in kitchen")["kitchen_layout"].confidence == "estimated"


@pytest.mark.parametrize("text,exp", [
    ("Period conversion", "period_conversion"),
    ("Victorian conversion", "period_conversion"),
    ("Converted Georgian house", "period_conversion"),
    ("Period property", "period_conversion"),
    ("Mansion block", "mansion_block"),
    ("Red brick mansion building", "mansion_block"),
    ("Purpose built", "purpose_built"),
    ("Purpose-built block", "purpose_built"),
    ("New build", "new_build"),
    ("Newly built", "new_build"),
    ("Brand new development", "new_build"),
    ("Newly completed development", "new_build"),
    ("Ex-local authority", "ex_local_authority"),
    ("Ex local authority", "ex_local_authority"),
    ("Ex-council", "ex_local_authority"),
    ("Warehouse conversion", "warehouse_conversion"),
    ("Converted warehouse", "warehouse_conversion"),
])
def test_building_type(text, exp):
    assert val("building_type", text) == exp


def test_building_type_priority():
    assert val("building_type", "Purpose built block, a former warehouse conversion") == "warehouse_conversion"
    assert val("building_type", "A purpose built mansion block") == "mansion_block"
    assert val("building_type", "Period conversion in an ex-council block") == "ex_local_authority"


def test_newly_refurbished_not_new_build():
    assert "building_type" not in run("Newly refurbished throughout, brand new kitchen")


@pytest.mark.parametrize("text,exp", [
    ("Master bedroom with en-suite", 1),
    ("En suite bathroom", 1),
    ("Ensuite shower room", 1),
    ("Two en-suite bathrooms", 2),
    ("2 en-suites", 2),
    ("Both bedrooms en-suite", 2),
    ("2 Bathrooms (1 En-Suite)", 1),
    ("Three en-suite bedrooms", 3),
    ("Bedrooms with en-suites", 2),
])
def test_ensuites(text, exp):
    assert val("ensuites", text) == exp


def test_ensuites_absent_and_negated():
    assert "ensuites" not in run("Family bathroom only")
    assert "ensuites" not in run("No en-suite")


@pytest.mark.parametrize("text", ["Dual aspect", "Dual-aspect lounge", "Triple aspect", "Double aspect"])
def test_dual_aspect(text):
    assert val("dual_aspect", text) is True


def test_single_aspect_not_dual():
    assert "dual_aspect" not in run("Single aspect")


@pytest.mark.parametrize("text", ["Air conditioning", "Air-conditioning", "Comfort cooling", "A/C", "Air conditioned"])
def test_air_conditioning(text):
    assert run(text)["air_conditioning"].confidence == "exact"


def test_ac_throughout_estimated():
    r = run("AC throughout")["air_conditioning"]
    assert r.value is True and r.confidence == "estimated"


def test_no_air_con():
    assert "air_conditioning" not in run("No air conditioning")


# ------------------------------------------------------------- integration

def test_combined_listing():
    desc = (
        "<p>A bright <b>fourth floor</b> flat in a five-storey purpose built block.<br />"
        "Open-plan living, double glazing, gas central heating &amp; a lift. "
        "Approx. 65 sq m. Pets considered. Sorry no parking.</p>"
    )
    r = run(desc, ["Council tax band D", "EPC rating C", "Balcony"])
    assert r["floor_level"].value == 4
    assert r["building_floors"].value == 5
    assert r["building_type"].value == "purpose_built"
    assert r["kitchen_layout"].value == "open_plan"
    assert r["double_glazing"].value is True
    assert r["heating"].value == "gas_central"
    assert r["lift"].value is True
    assert r["floor_area_sqm"].value == 65.0
    assert r["pets_allowed"].value is True
    assert r["parking"].value is False
    assert r["council_tax_band"].value == "D"
    assert r["epc_rating"].value == "C"
    assert r["balcony"].value is True and r["outdoor_any"].value is True
    assert "terrace" not in r and "concierge" not in r
