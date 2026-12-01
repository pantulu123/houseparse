"""Synthetic Rightmove-shaped pages. All data is invented; no real listing content."""
from __future__ import annotations

import json
from typing import Any


def card(pid: int, rent: int = 3000, beds: int = 2, baths: int = 2, upd: str = "2026-11-20T10:00:00Z",
         lat: float = 51.50, lon: float = -0.15, freq: str = "monthly") -> dict[str, Any]:
    amount = rent if freq == "monthly" else round(rent * 12 / 52)
    return {
        "id": pid, "bedrooms": beds, "bathrooms": baths, "summary": "Invented summary.",
        "displayAddress": "Example Street, London, SW1X 9ZZ",
        "location": {"latitude": lat, "longitude": lon},
        "images": [{"url": f"property-photo/aaa/{pid}/img1.jpeg", "srcUrl": "x"}],
        "propertySubType": "Flat",
        "listingUpdate": {"listingUpdateReason": "new", "listingUpdateDate": upd},
        "price": {"amount": amount, "frequency": freq, "displayPrices": [{"displayPrice": f"£{rent:,} pcm"}]},
        "customer": {"branchDisplayName": "Example Lettings, Mayfair", "brandTradingName": "Example Lettings"},
        "firstVisibleDate": "2026-11-01T09:00:00Z",
        "keyFeatures": [{"description": "Invented feature"}],
        "propertyTypeFullDescription": f"{beds} bedroom flat",
        "numberOfFloorplans": 1,
    }


def search_page(cards: list[dict], index: int = 0, total_pages: int = 1, loc: str = "USERDEFINEDAREA^{}") -> str:
    data = {"props": {"pageProps": {"searchResults": {
        "properties": cards, "resultCount": str(len(cards)),
        "pagination": {"total": total_pages, "options": [{"value": str(i * 24), "description": str(i + 1)}
                                                       for i in range(total_pages)]},
        "searchParameters": {"index": str(index), "locationIdentifier": loc},
    }}}}
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></body></html>'


def flatten(obj: Any) -> list:
    """Inverse of rightmove.decode_page_model: every value inside objects/arrays becomes an index."""
    arr: list = []

    def add(v: Any) -> int:
        i = len(arr)
        arr.append(None)
        if isinstance(v, dict):
            arr[i] = {k: add(x) for k, x in v.items()}
        elif isinstance(v, list):
            arr[i] = [add(x) for x in v]
        else:
            arr[i] = v
        return i

    add(obj)
    return arr


def detail_page(pid: int, rent: int = 3000, published: bool = True, description: str = "Invented flat.<br />Second line.",
                sizings: list | None = None, band: str | None = "E", furnish: str = "Furnished",
                available: str = "01/01/2027") -> str:
    pd = {
        "id": str(pid), "status": {"published": published, "archived": not published},
        "text": {"description": description, "propertyPhrase": "2 bedroom flat"},
        "prices": {"primaryPrice": f"£{rent:,} pcm"},
        "address": {"displayAddress": "Example Street, London, SW1X 9ZZ", "outcode": "SW1X", "incode": "9ZZ"},
        "keyFeatures": ["Invented feature", "Lift", "Balcony"],
        "images": [{"url": f"https://media.example/{pid}/1.jpeg"}],
        "floorplans": [{"url": f"https://media.example/{pid}/fp.png"}],
        "epcGraphs": [{"url": "https://find-energy-certificate.service.gov.uk/energy-certificate/0000-0000-0000-0000-0000"}],
        "location": {"latitude": 51.5, "longitude": -0.15, "pinType": "ACCURATE_POINT"},
        "lettings": {"letAvailableDate": available, "deposit": 3500, "minimumTermInMonths": 12,
                     "letType": "Long term", "furnishType": furnish},
        "livingCosts": {"councilTaxBand": band, "councilTaxExempt": False, "councilTaxIncluded": False},
        "sizings": sizings or [],
        "nearestStations": [{"name": "Example Station", "types": ["LONDON_UNDERGROUND"], "distance": 0.3, "unit": "miles"}],
        "bedrooms": 2, "bathrooms": 2, "propertySubType": "Flat",
        "listingHistory": {"listingUpdateReason": "Added on 01/11/2026"},
        "customer": {"branchDisplayName": "Example Lettings, Mayfair"},
    }
    data = json.dumps(flatten({"propertyData": pd, "metadata": {}}))
    model = json.dumps({"data": data, "encoding": "on"})
    return f"<html><script>\n    window.__PAGE_MODEL = {model}\n</script></html>"
