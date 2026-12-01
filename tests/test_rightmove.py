import json

import httpx
import pytest
from fakes import card, detail_page, search_page

from flats.config import Config
from flats.crawl.base import PageShapeChanged, PoliteClient, PortalBlocked, RunLimitReached, start_run
from flats.crawl.rightmove import RightmoveAdapter, _postcode, decode_page_model, encode_polyline
from flats.crawl.runner import crawl
from flats.db import connect

POLY = [[-0.16, 51.51], [-0.14, 51.51], [-0.14, 51.50], [-0.16, 51.50]]


@pytest.fixture
def cfg(tmp_path):
    return Config.model_validate({
        "max_rent_pcm": 4000, "min_bedrooms": 2, "min_bathrooms": 2,
        "search_area": {"polygon": POLY},
        "crawl": {"min_delay_seconds": 0, "max_delay_seconds": 0, "cache_dir": str(tmp_path / "raw"),
                  "max_runs_per_24h": 50, "backoff_base_seconds": 0},
    })


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "t.db")


def test_polyline_matches_google_reference():
    # Reference example from Google's polyline algorithm documentation.
    pts = [[-120.2, 38.5], [-120.95, 40.7], [-126.453, 43.252]]
    assert encode_polyline(pts + [pts[0]])[:len("_p~iF~ps|U_ulLnnqC_mqNvxq`@")] == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def test_search_url_is_bounded(cfg):
    a = RightmoveAdapter(cfg)
    url = next(a.search_urls())
    assert "USERDEFINEDAREA" in url and "maxPrice=4000" in url and "minBedrooms=2" in url
    assert url.startswith("https://www.rightmove.co.uk/property-to-rent/find.html?")


def test_refuses_unbounded_search():
    with pytest.raises(ValueError):
        RightmoveAdapter(Config()).locations()


def test_parse_search_cards_and_pages(cfg):
    a = RightmoveAdapter(cfg)
    html = search_page([card(1), card(2, rent=1000, freq="weekly", baths=1)], total_pages=3)
    cards, more = a.parse_search("u", html)
    assert [c.portal_listing_id for c in cards] == ["1", "2"]
    assert cards[1].fields["rent_pcm"] == 1000 and cards[0].fields["postcode"] == "SW1X 9ZZ"
    assert len(more) == 2 and "index=24" in more[0] and "index=48" in more[1]
    assert a.wants_detail(cards[0]) and not a.wants_detail(cards[1])  # 1 bathroom < min 2


def test_parse_search_shape_change(cfg):
    with pytest.raises(PageShapeChanged):
        RightmoveAdapter(cfg).parse_search("u", "<html>nothing here</html>")
    bad = search_page([{"id": 1}])
    with pytest.raises(PageShapeChanged):
        RightmoveAdapter(cfg).parse_search("u", bad)


def test_parse_detail_flattened(cfg):
    d = RightmoveAdapter(cfg).parse_detail("u", detail_page(7, rent=3100, band="F"))
    assert d["rent_pcm"] == 3100 and d["council_tax_band"] == "F" and d["furnished"] == "Furnished"
    assert d["postcode"] == "SW1X 9ZZ" and d["floorplan_urls"] and d["deposit"] == 3500
    with pytest.raises(PageShapeChanged):
        RightmoveAdapter(cfg).parse_detail("u", "<html></html>")


def test_decode_plain_model():
    assert decode_page_model({"propertyData": {"a": 1}}) == {"propertyData": {"a": 1}}


def test_postcode_parse():
    assert _postcode("Flat 2, Some Road, London, W2 4AB") == ("W2 4AB", "W2")
    assert _postcode("Some Road, London W8") == (None, "W8")


def _client(cfg, conn, handler, sleeps):
    return PoliteClient("rightmove", cfg, conn, None, sleep=sleeps.append, transport=httpx.MockTransport(handler))


def test_403_blocks_adapter(cfg, conn):
    sleeps = []
    c = _client(cfg, conn, lambda req: httpx.Response(403, text="Forbidden"), sleeps)
    with pytest.raises(PortalBlocked):
        c.get("https://www.rightmove.co.uk/property-to-rent/find.html?x=1")
    assert conn.execute("SELECT blocked FROM adapter_state WHERE portal='rightmove'").fetchone()[0] == 1
    with pytest.raises(PortalBlocked):
        start_run(conn, cfg, "rightmove", live=True)


def test_challenge_page_blocks(cfg, conn):
    c = _client(cfg, conn, lambda req: httpx.Response(200, text="<title>Just a moment...</title> cf-chl"), [])
    with pytest.raises(PortalBlocked):
        c.get("https://www.rightmove.co.uk/x", expect="__NEXT_DATA__")


def test_backoff_then_success(cfg, conn):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(429 if calls["n"] < 3 else 200, text="ok")

    sleeps = []
    c = _client(cfg, conn, handler, sleeps)
    assert c.get("https://www.rightmove.co.uk/y").status == 200
    assert calls["n"] == 3
    assert conn.execute("SELECT count(*) FROM raw_responses").fetchone()[0] == 3


def test_run_limit(cfg, conn):
    cfg.crawl.max_runs_per_24h = 1
    start_run(conn, cfg, "rightmove", live=True)
    with pytest.raises(RunLimitReached):
        start_run(conn, cfg, "rightmove", live=True)


def test_crawl_history_lifecycle(cfg, conn):
    state = {"cards": [card(1, rent=3000), card(2, rent=2500)], "rent1": 3000}

    def handler(req):
        if "find.html" in str(req.url):
            return httpx.Response(200, text=search_page(state["cards"]))
        pid = int(str(req.url).rsplit("/", 1)[1])
        return httpx.Response(200, text=detail_page(pid, rent=state["rent1"] if pid == 1 else 2500))

    def run():
        client = PoliteClient("rightmove", cfg, conn, None, sleep=lambda s: None, transport=httpx.MockTransport(handler))
        return crawl(cfg, conn, client=client, log=lambda m: None)

    r1 = run()
    assert r1["new_listings"] == 2 and r1["detail_pages"] == 2
    row = conn.execute("SELECT * FROM listings WHERE id=1").fetchone()
    assert row["furnished"] == "Furnished" and row["available_from"] == "2027-01-01" and row["detail_fetched_at"]
    assert json.loads(row["floorplan_urls_json"])

    # unchanged second run: no detail fetches
    assert run()["detail_pages"] == 0

    # price reduction -> history + flag + detail refetch
    state["cards"] = [card(1, rent=2800, upd="2026-11-25T10:00:00Z"), card(2, rent=2500)]
    state["rent1"] = 2800
    r3 = run()
    assert r3["changed_listings"] == 1 and r3["detail_pages"] == 1
    hist = [r[0] for r in conn.execute("SELECT rent_pcm FROM rent_history WHERE listing_id=1 ORDER BY id")]
    assert hist == [3000, 2800]
    assert conn.execute("SELECT price_dropped FROM listings WHERE id=1").fetchone()[0] == 1

    # listing 2 disappears -> delisted; comes back -> relisted
    state["cards"] = [card(1, rent=2800, upd="2026-11-25T10:00:00Z")]
    assert run()["delisted"] == 1
    assert conn.execute("SELECT delisted_at FROM listings WHERE id=2").fetchone()[0]
    state["cards"] = [card(1, rent=2800, upd="2026-11-25T10:00:00Z"), card(2, rent=2500)]
    run()
    assert conn.execute("SELECT delisted_at FROM listings WHERE id=2").fetchone()[0] is None
    assert conn.execute("SELECT days_on_market FROM listings WHERE id=1").fetchone()[0] >= 0
