"""Rightmove adapter.

Extraction points (verified against live pages on 2026-12-01):
  * search  /property-to-rent/find.html  -> <script id="__NEXT_DATA__"> JSON,
            props.pageProps.searchResults.{properties[], resultCount, pagination.options[]}
  * detail  /properties/<id>              -> window.__PAGE_MODEL = {"data": "<json>", "encoding": "on"}
            where data is a flattened array: element 0 is the root object and every value inside an
            object or array is an index into the same array.
Only robots.txt-allowed paths are used. A drawn polygon is passed as
locationIdentifier=USERDEFINEDAREA^{"polylines":"<Google encoded polyline>"}.
"""
from __future__ import annotations

import html as htmlmod
import json
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlencode

from .base import Card, PageShapeChanged, PortalAdapter

BASE = "https://www.rightmove.co.uk"
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.DOTALL)
PAGE_SIZE = 24


def encode_polyline(points_lonlat: list[list[float]]) -> str:
    """Google polyline encoding of a closed ring given as [lon, lat] pairs."""
    pts = list(points_lonlat)
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])

    def enc(v: int) -> str:
        v = ~(v << 1) if v < 0 else (v << 1)
        out = ""
        while v >= 0x20:
            out += chr((0x20 | (v & 0x1F)) + 63)
            v >>= 5
        return out + chr(v + 63)

    s, plat, plng = "", 0, 0
    for lon, lat in pts:
        a, b = round(lat * 1e5), round(lon * 1e5)
        s += enc(a - plat) + enc(b - plng)
        plat, plng = a, b
    return s


def decode_page_model(raw: dict[str, Any]) -> dict[str, Any]:
    if "propertyData" in raw:                      # older plain form
        return raw
    if "data" not in raw:
        raise ValueError("no data field")
    arr = json.loads(raw["data"]) if isinstance(raw["data"], str) else raw["data"]
    if raw.get("encoding") not in ("on", None) or not isinstance(arr, list):
        raise ValueError(f"unknown encoding {raw.get('encoding')!r}")

    def r(ix: int, depth: int = 0) -> Any:
        if depth > 200:
            raise ValueError("reference depth exceeded")
        v = arr[ix]
        if isinstance(v, dict):
            return {k: r(x, depth + 1) for k, x in v.items()}
        if isinstance(v, list):
            return [r(x, depth + 1) for x in v]
        return v

    return r(0)


def _rent_pcm(price: dict[str, Any] | None) -> int | None:
    if not price:
        return None
    for dp in price.get("displayPrices") or []:
        m = re.match(r"£([\d,]+)\s*pcm", dp.get("displayPrice") or "")
        if m:
            return int(m.group(1).replace(",", ""))
    amt, freq = price.get("amount"), price.get("frequency")
    if amt is None:
        return None
    return {"monthly": round(amt), "weekly": round(amt * 52 / 12), "yearly": round(amt / 12),
            "daily": round(amt * 365 / 12)}.get(freq)


POSTCODE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})?\b")


def _postcode(addr: str) -> tuple[str | None, str | None]:
    tail = addr.split(",")[-1].strip().upper() if addr else ""
    m = POSTCODE.fullmatch(tail) or POSTCODE.search(tail)
    if not m:
        return None, None
    return (f"{m.group(1)} {m.group(2)}" if m.group(2) else None), m.group(1)


class RightmoveAdapter(PortalAdapter):
    portal = "rightmove"

    # -- queries -------------------------------------------------------------
    def _params(self, location: str, index: int = 0) -> dict[str, Any]:
        c = self.cfg
        p: dict[str, Any] = {"locationIdentifier": location, "channel": "RES_LET", "sortType": 6, "index": index}
        if c.max_rent_pcm:
            p["maxPrice"] = c.max_rent_pcm
        if c.min_bedrooms is not None:
            p["minBedrooms"] = c.min_bedrooms
        if c.max_bedrooms is not None:
            p["maxBedrooms"] = c.max_bedrooms
        return p

    def locations(self) -> list[str]:
        area = self.cfg.search_area
        if area.polygon:
            return ["USERDEFINEDAREA^" + json.dumps({"polylines": encode_polyline(area.polygon)}, separators=(",", ":"))]
        if area.rightmove_regions:
            return [f"REGION^{rid}" for rid in area.rightmove_regions.values()]
        raise ValueError("config.search_area needs a polygon or rightmove_regions; refusing an unbounded crawl")

    def search_url(self, location: str, index: int = 0) -> str:
        return f"{BASE}/property-to-rent/find.html?" + urlencode(self._params(location, index))

    def search_urls(self) -> Iterator[str]:
        for loc in self.locations():
            yield self.search_url(loc, 0)

    # -- search page -------------------------------------------------------
    def parse_search(self, url: str, html: str) -> tuple[list[Card], list[str]]:
        m = NEXT_DATA.search(html)
        if not m:
            raise PageShapeChanged(url, "<script id=__NEXT_DATA__>")
        try:
            sr = json.loads(m.group(1))["props"]["pageProps"]["searchResults"]
            props = sr["properties"]
        except (KeyError, TypeError, json.JSONDecodeError) as e:
            raise PageShapeChanged(url, f"props.pageProps.searchResults.properties ({e})") from e
        cards = [self._card(p, url) for p in props]
        more: list[str] = []
        params = sr.get("searchParameters") or {}
        if str(params.get("index", "0")) == "0":
            opts = (sr.get("pagination") or {}).get("options") or []
            loc = params.get("locationIdentifier")
            cap = self.cfg.crawl.max_search_pages_per_query
            for o in opts[1:cap]:
                more.append(self.search_url(loc, int(o["value"])))
        return cards, more

    def _card(self, p: dict[str, Any], url: str) -> Card:
        for k in ("id", "location", "price", "bedrooms"):
            if k not in p:
                raise PageShapeChanged(url, f"property.{k}")
        pid = str(p["id"])
        rent = _rent_pcm(p.get("price"))
        upd = (p.get("listingUpdate") or {})
        addr = p.get("displayAddress") or ""
        postcode, outcode = _postcode(addr)
        cust = p.get("customer") or {}
        images = [f"https://media.rightmove.co.uk/{i['url']}" for i in (p.get("images") or []) if i.get("url")]
        fields = {
            "title": p.get("propertyTypeFullDescription") or "",
            "address": addr,
            "lat": (p.get("location") or {}).get("latitude"),
            "lon": (p.get("location") or {}).get("longitude"),
            "postcode": postcode,
            "outcode": outcode,
            "rent_pcm": rent,
            "bedrooms": p.get("bedrooms"),
            "bathrooms": p.get("bathrooms"),
            "property_type": p.get("propertySubType"),
            "agent": cust.get("branchDisplayName") or cust.get("brandTradingName"),
            "first_listed": p.get("firstVisibleDate"),
            "portal_updated_at": upd.get("listingUpdateDate"),
            "update_reason": upd.get("listingUpdateReason"),
            "summary": p.get("summary"),
            "key_features": [k.get("description") for k in (p.get("keyFeatures") or []) if k.get("description")],
            "image_urls": images,
            "number_of_floorplans": p.get("numberOfFloorplans"),
        }
        return Card(pid, f"{BASE}/properties/{pid}", f"{rent}|{upd.get('listingUpdateDate')}", fields, p)

    def detail_url(self, card: Card) -> str:
        return card.url

    def wants_detail(self, card: Card) -> bool:
        if self.cfg.crawl.detail_for_all:
            return True
        f, c = card.fields, self.cfg
        if c.min_bedrooms is not None and (f["bedrooms"] or 0) < c.min_bedrooms:
            return False
        if c.max_bedrooms is not None and (f["bedrooms"] or 0) > c.max_bedrooms:
            return False
        if c.min_bathrooms is not None and f["bathrooms"] is not None and f["bathrooms"] < c.min_bathrooms:
            return False
        if c.max_rent_pcm and f["rent_pcm"] and f["rent_pcm"] > c.max_rent_pcm:
            return False
        return True

    # -- detail page -------------------------------------------------------
    def parse_detail(self, url: str, html: str) -> dict[str, Any]:
        i = html.find("window.__PAGE_MODEL")
        if i < 0:
            i = html.find("window.PAGE_MODEL")
        if i < 0:
            raise PageShapeChanged(url, "window.__PAGE_MODEL")
        try:
            raw, _ = json.JSONDecoder().raw_decode(html, html.index("{", i))
            pd = decode_page_model(raw)["propertyData"]
        except (ValueError, KeyError, IndexError) as e:
            raise PageShapeChanged(url, f"__PAGE_MODEL.propertyData ({e})") from e
        for k in ("text", "prices", "address", "location", "lettings"):
            if k not in pd:
                raise PageShapeChanged(url, f"propertyData.{k}")
        let = pd.get("lettings") or {}
        addr = pd.get("address") or {}
        loc = pd.get("location") or {}
        rent = None
        m = re.match(r"£([\d,]+)\s*pcm", (pd.get("prices") or {}).get("primaryPrice") or "")
        if m:
            rent = int(m.group(1).replace(",", ""))
        status = pd.get("status") or {}
        return {
            "published": bool(status.get("published", True)) and not status.get("archived", False),
            "description": (pd.get("text") or {}).get("description") or "",
            "title": (pd.get("text") or {}).get("propertyPhrase"),
            "key_features": [k for k in (pd.get("keyFeatures") or []) if isinstance(k, str)],
            "image_urls": [i.get("url") for i in (pd.get("images") or []) if i.get("url")],
            "floorplan_urls": [f.get("url") for f in (pd.get("floorplans") or []) if f.get("url")],
            "epc_urls": [e.get("url") for e in (pd.get("epcGraphs") or []) if e.get("url")],
            "rent_pcm": rent,
            "deposit": let.get("deposit"),
            "min_tenancy_months": let.get("minimumTermInMonths"),
            "available_from": let.get("letAvailableDate"),
            "let_type": let.get("letType"),
            "furnished": let.get("furnishType"),
            "bedrooms": pd.get("bedrooms"),
            "bathrooms": pd.get("bathrooms"),
            "property_type": pd.get("propertySubType"),
            "address": addr.get("displayAddress"),
            "outcode": addr.get("outcode"),
            "postcode": f"{addr['outcode']} {addr['incode']}" if addr.get("outcode") and addr.get("incode") else None,
            "lat": loc.get("latitude"),
            "lon": loc.get("longitude"),
            "pin_type": loc.get("pinType"),
            "council_tax_band": (pd.get("livingCosts") or {}).get("councilTaxBand"),
            "council_tax_exempt": (pd.get("livingCosts") or {}).get("councilTaxExempt"),
            "council_tax_included": (pd.get("livingCosts") or {}).get("councilTaxIncluded"),
            "sizings": pd.get("sizings") or [],
            "nearest_stations": pd.get("nearestStations") or [],
            "listing_history": (pd.get("listingHistory") or {}).get("listingUpdateReason"),
            "features": pd.get("features") or {},
            "entrance_floor": pd.get("entranceFloor"),
            "agent": ((pd.get("customer") or {}).get("branchDisplayName")),
        }


def clean_text(s: str | None) -> str:
    """HTML description -> plain text with line breaks."""
    if not s:
        return ""
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n{3,}", "\n\n", htmlmod.unescape(s)).strip()
