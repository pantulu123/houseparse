from datetime import date

import httpx

from flats.config import Config
from flats.db import connect
from flats.enrich import commute as cm

CFG = Config.model_validate({"commute_destinations": [
    {"name": "Office", "lat": 51.51, "lon": -0.146, "modes": ["tube", "bus", "walking", "cycle"]}]})

JOURNEYS = {"$type": "Tfl.Api.Presentation.Entities.JourneyPlanner.ItineraryResult, x", "journeys": [
    {"duration": 32, "legs": [{"mode": {"id": "walking"}, "duration": 17}, {"mode": {"id": "tube"}, "duration": 2,
      "routeOptions": [{"name": "Victoria"}]}, {"mode": {"id": "bus"}, "duration": 3, "routeOptions": [{"name": "22"}]},
      {"mode": {"id": "walking"}, "duration": 3}], "fare": {"totalCost": 310}},
    {"duration": 31, "legs": [{"mode": {"id": "walking"}, "duration": 7}, {"mode": {"id": "bus"}, "duration": 12},
      {"mode": {"id": "walking"}, "duration": 12}]},
]}


def test_parse_picks_fastest():
    j = cm.parse_journeys(JOURNEYS)
    assert (j.total_min, j.changes, j.walk_start_min, j.walk_end_min, j.walk_total_min) == (31, 0, 7, 12, 19)
    assert j.modes_used == ["bus"]


def test_parse_disambiguation_and_empty():
    assert cm.parse_journeys({"$type": "Tfl...DisambiguationResult"}).status == "disambiguation"
    assert cm.parse_journeys({"$type": "x", "journeys": []}).status == "no_route"


def test_reference_date_skips_christmas():
    assert cm.reference_date(CFG, date(2026, 12, 1)) == date(2026, 12, 8)
    d = cm.reference_date(CFG, date(2026, 12, 20))
    assert d == date(2027, 1, 5) and d.weekday() == 1


def test_cells_are_100m():
    a = cm.cell_of(51.5, -0.15)
    lat, lon = cm.cell_centre(a)
    assert cm.cell_of(lat, lon) == a
    assert cm.haversine_m(51.5, -0.15, lat, lon) < 75


def test_commute_cache_reuses_calls(tmp_path):
    conn = connect(tmp_path / "t.db")
    calls = []

    def handler(req):
        calls.append(str(req.url))
        return httpx.Response(200, json=JOURNEYS)

    client = cm.TflClient(CFG, None, transport=httpx.MockTransport(handler), sleep=lambda s: None)
    dest = CFG.commute_destinations[0]
    modes, extra = cm.mode_sets(dest)["pt"]
    cell = cm.cell_of(51.495, -0.131)
    r1 = cm.commute_for_cell(conn, CFG, client, cell, dest, "pt", modes, extra, date(2026, 12, 8))
    r2 = cm.commute_for_cell(conn, CFG, client, cell, dest, "pt", modes, extra, date(2026, 12, 8))
    assert r1["total_min"] == r2["total_min"] == 31 and len(calls) == 1
    assert "timeIs=Arriving" in calls[0] and "mode=tube%2Cbus%2Cwalking" in calls[0]


def test_station_features():
    stations = [
        {"id": "a", "name": "Near Tube", "lat": 51.5005, "lon": -0.15, "kinds": ["tube"], "lines": ["Victoria"], "zone": "1"},
        {"id": "b", "name": "Rail", "lat": 51.505, "lon": -0.15, "kinds": ["national_rail", "elizabeth"],
         "lines": ["Elizabeth line", "Southern"], "zone": "1+2"},
    ]
    f, near = cm.station_features(CFG, 51.5, -0.15, stations)
    assert near[0]["name"] == "Near Tube" and f["fare_zone"] == 1.0
    assert f["nearest_tube_min"] < f["nearest_elizabeth_min"] == f["nearest_rail_min"]
    assert f["lines_within_10min"] == 3.0
    assert cm.zone_number("2+3") == 2.0


def test_walk_only_option_detected():
    j = dict(JOURNEYS)
    j["journeys"] = JOURNEYS["journeys"] + [{"duration": 37, "legs": [{"mode": {"id": "walking"}, "duration": 37}]}]
    assert cm.parse_journeys(j).walk_only_min == 37
    assert cm.parse_journeys(JOURNEYS).walk_only_min is None


def test_prefetch_fills_caches_concurrently(tmp_path):
    conn = connect(tmp_path / "t.db")
    stop = {"stopPoints": [{"naptanId": "940GZZTEST", "commonName": "Test Station", "lat": 51.5, "lon": -0.15,
                            "modes": ["tube"], "lines": [{"name": "Victoria"}],
                            "additionalProperties": [{"key": "Zone", "value": "1"}]}]}

    def handler(req):
        return httpx.Response(200, json=stop if "StopPoint" in str(req.url) else JOURNEYS)

    client = cm.TflClient(CFG, None, transport=httpx.MockTransport(handler), sleep=lambda s: None)
    cells = {cm.cell_of(51.5, -0.15), cm.cell_of(51.51, -0.16)}
    n = cm.prefetch(conn, CFG, client, cells, date(2026, 12, 8), log=lambda m: None)
    assert n == 6                                  # 2 cells x (pt + cycle + stations)
    assert cm.prefetch(conn, CFG, client, cells, date(2026, 12, 8), log=lambda m: None) == 0
    assert cm.stations_for_cell(conn, CFG, None, next(iter(cells)))[0]["zone"] == "1"
