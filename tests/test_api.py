import json

import pytest
from fastapi.testclient import TestClient

from flats.api.app import create_app
from flats.config import Config
from flats.db import connect

CFG = Config.model_validate({
    "max_rent_pcm": 4000, "min_bedrooms": 2, "min_bathrooms": 2, "exclude_unfurnished": True,
    "search_area": {"polygon": [[-0.2, 51.48], [-0.1, 51.48], [-0.1, 51.53], [-0.2, 51.53]]},
    "commute_destinations": [{"name": "Office", "lat": 51.51, "lon": -0.146}],
})


def seed(conn):
    rows = [  # id, rent, beds, baths, furnished, lat, lon, area, commute
        (1, 3000, 2, 2, "Furnished", 51.50, -0.15, 80.0, 20),
        (2, 3900, 2, 2, "Unfurnished", 51.50, -0.15, 95.0, 15),
        (3, 2500, 2, 1, "Furnished", 51.51, -0.14, None, 35),
        (4, 3500, 3, 2, "Part furnished", 51.52, -0.19, 60.0, None),
    ]
    for lid, rent, beds, baths, furn, lat, lon, area, com in rows:
        conn.execute("INSERT INTO listings (id,title,rent_pcm,bedrooms,bathrooms,furnished,lat,lon,first_seen,last_seen,"
                     "image_urls_json,key_features_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                     (lid, f"Flat {lid}", rent, beds, baths, furn, lat, lon, f"2026-11-0{lid}T00:00:00+00:00",
                      "2026-12-01T00:00:00+00:00", json.dumps([f"https://img.example/{lid}.jpg"]), "[]"))
        conn.execute("INSERT INTO source_listings (listing_id,portal,portal_listing_id,url,first_seen,last_seen) "
                     "VALUES (?,?,?,?,?,?)", (lid, "rightmove", str(lid), f"https://www.rightmove.co.uk/properties/{lid}",
                                             "x", "x"))
        if area:
            conn.execute("INSERT INTO enrichments (listing_id,feature_key,value_num,source,confidence,as_of) VALUES (?,?,?,?,?,?)",
                         (lid, "floor_area_sqm", area, "regex:text", "exact", "x"))
            conn.execute("INSERT INTO enrichments (listing_id,feature_key,value_num,source,confidence,as_of) VALUES (?,?,?,?,?,?)",
                         (lid, "rent_per_sqft_year", round(rent * 12 / (area * 10.7639), 2), "derived", "exact", "x"))
        if com:
            conn.execute("INSERT INTO enrichments (listing_id,feature_key,value_num,source,confidence,as_of) VALUES (?,?,?,?,?,?)",
                         (lid, "commute_office_pt_min", com, "tfl:journey", "estimated", "x"))
    conn.commit()


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "t.db"
    seed(connect(db))
    return TestClient(create_app(CFG, db))


def ids(resp):
    return [r["id"] for r in resp.json()["items"]]


def test_default_filters_reflect_criteria(client):
    d = client.get("/api/default-filters").json()
    assert d["rent_pcm"]["max"] == 4000 and d["bathrooms"]["min"] == 2
    assert "Unfurnished" not in d["furnished"]["values"]
    assert d["commute_office_pt_min"]["mode"] == "soft"
    r = client.post("/api/search", json={"filters": d})
    assert set(ids(r)) == {1, 4}


def test_acceptance_query(client):
    """Rent under ceiling, commute within limit, stated floor area above threshold, sorted by rent per sq ft."""
    spec = {"filters": {
        "rent_pcm": {"mode": "hard", "max": 4000, "missing": "exclude"},
        "commute_office_pt_min": {"mode": "hard", "max": 25, "missing": "exclude"},
        "floor_area_sqm": {"mode": "hard", "min": 70, "missing": "exclude"},
    }, "sort": {"key": "rent_per_sqft_year", "dir": "asc"}}
    assert ids(client.post("/api/search", json=spec)) == [1, 2]


def test_missing_modes(client):
    f = lambda m: {"filters": {"floor_area_sqm": {"mode": "hard", "min": 0, "missing": m}}}
    assert set(ids(client.post("/api/search", json=f("include")))) == {1, 2, 3, 4}
    assert set(ids(client.post("/api/search", json=f("exclude")))) == {1, 2, 4}
    assert ids(client.post("/api/search", json=f("only"))) == [3]


def test_soft_score_and_breakdown(client):
    r = client.post("/api/search", json={"filters": {"rent_pcm": {"mode": "soft", "weight": 5, "missing": "include"}}}).json()
    ids_from = [x["id"] for x in r["items"]]
    assert ids_from[0] == 3 and r["items"][0]["score"] == 100.0       # cheapest
    assert r["items"][0]["score_breakdown"][0]["key"] == "rent_pcm"


def test_polygon_and_points(client):
    poly = [[-0.16, 51.495], [-0.13, 51.495], [-0.13, 51.515], [-0.16, 51.515]]
    r = client.post("/api/search", json={"filters": {}, "polygon": poly}).json()
    assert {p["id"] for p in r["points"]} == {1, 2, 3}


def test_state_hide_shortlist(client):
    client.post("/api/listings/2/state", json={"hidden": True})
    client.post("/api/listings/1/state", json={"shortlisted": True, "note": "call agent", "status": "contacted"})
    assert 2 not in ids(client.post("/api/search", json={"filters": {}}))
    assert ids(client.post("/api/search", json={"filters": {}, "only_shortlisted": True})) == [1]
    d = client.get("/api/listings/1").json()
    assert d["state"]["note"] == "call agent" and d["sources"][0]["url"].endswith("/1")


def test_saved_filters_visit_export(client):
    client.post("/api/saved-filters", json={"name": "a", "spec": {"filters": {}}})
    assert client.get("/api/saved-filters").json()[0]["name"] == "a"
    v1 = client.post("/api/visit").json()
    assert v1["previous_visit"] is None and client.post("/api/visit").json()["previous_visit"] == v1["now"]
    csv = client.post("/api/export.csv", json={"filters": {}}).text
    assert csv.splitlines()[0].startswith("id,url,title") and len(csv.splitlines()) == 5


def test_new_since(client):
    r = client.post("/api/search", json={"filters": {}, "new_since": "2026-11-02T12:00:00+00:00"}).json()
    assert {x["id"] for x in r["items"]} == {3, 4} and all(x["is_new"] for x in r["items"])


def test_features_have_stats(client):
    f = {x["key"]: x for x in client.get("/api/features").json()}
    assert f["rent_pcm"]["stats"]["max"] == 3900 and f["floor_area_sqm"]["stats"]["known"] == 3
    assert f["furnished"]["stats"]["categories"]["Furnished"] == 2


def test_size_parsing_and_plausibility():
    from flats.enrich.pipeline import _size_sqm, plausible_area
    sizings = [{"unit": "sqm", "minimumSize": 42, "maximumSize": 42}, {"unit": "ac", "minimumSize": 0.01, "maximumSize": 0.01},
               {"unit": "sqft", "minimumSize": 452, "maximumSize": 452}]
    assert _size_sqm(sizings) == (42.0, "452 sq ft")
    assert _size_sqm([{"unit": "sqft", "minimumSize": 500, "maximumSize": 900}]) is None   # range
    assert not plausible_area(10, 2) and plausible_area(42, 2) and not plausible_area(600, 3)
