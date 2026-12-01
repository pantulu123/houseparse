import httpx

from flats.db import connect
from flats.enrich import geo


def test_bad_pin_replaced_by_postcode(tmp_path):
    conn = connect(tmp_path / "t.db")
    for lid, lat, lon, pc in [(1, 51.5072, -0.1276, "N17 9ZZ"), (2, 51.5000, -0.1500, "SW1X 9ZZ")]:
        conn.execute("INSERT INTO listings (id,lat,lon,postcode,outcode,first_seen,last_seen) VALUES (?,?,?,?,?,?,?)",
                     (lid, lat, lon, pc, pc.split()[0], "x", "x"))

    def handler(req):
        return httpx.Response(200, json={"result": [
            {"query": "N17 9ZZ", "result": {"latitude": 51.5977, "longitude": -0.0712, "admin_district": "Haringey",
                                            "admin_ward": "Example", "codes": {"lsoa21": "E01000001"}}},
            {"query": "SW1X 9ZZ", "result": {"latitude": 51.5005, "longitude": -0.1505, "admin_district": "Westminster",
                                             "admin_ward": "Example", "codes": {}}}]})

    res = geo.check_locations(conn, transport=httpx.MockTransport(handler), log=lambda m: None)
    assert res == {"checked": 2, "pins_corrected": 1}
    assert tuple(conn.execute("SELECT lat, borough FROM listings WHERE id=1").fetchone()) == (51.5977, "Haringey")
    assert conn.execute("SELECT lat FROM listings WHERE id=2").fetchone()[0] == 51.5
    # second pass (offline) keeps the original pin on record and stays corrected
    geo.check_locations(conn, online=False, log=lambda m: None)
    assert geo.location_values(conn, 1)["pin_lat"] == 51.5072 and geo.location_values(conn, 1)["corrected"] == 1
