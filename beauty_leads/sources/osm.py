"""OpenStreetMap via the Overpass API (free, no key).

Coverage is patchier than Google but it's free and often includes website,
phone and a `brand` tag (handy for spotting franchises). Please keep usage
light: one province-wide query per run is plenty.
"""

from __future__ import annotations

import logging
from typing import Iterator

from ..config import Config
from ..http import HttpClient
from ..models import Record

log = logging.getLogger(__name__)

# Tag filters for beauty businesses.
FILTERS = [
    '["shop"="hairdresser"]', '["shop"="beauty"]', '["shop"="tanning"]', '["leisure"="tanning_salon"]',
    '["beauty"]', '["shop"="massage"]', '["shop"="tattoo"]', '["healthcare:speciality"~"massage|cosmetic|aesthetic"]',
]
# Province-shaped area query: exact, but the area lookup makes it slow (minutes).
AREA_QUERY = '[out:json][timeout:300];area["ISO3166-2"="{iso}"]->.a;(' + "".join(
    f"nwr{f}(area.a);" for f in FILTERS) + ");out center tags;"
# Bounding-box query: fast; results outside BC are filtered by in_bc().
BBOX = (48.25, -139.06, 60.0, -114.03)
BBOX_QUERY = "[out:json][timeout:180];(" + "".join(
    f"nwr{f}({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});" for f in FILTERS) + ");out center tags;"


def in_bc(lat: float | None, lon: float | None) -> bool:
    """Rough BC border test for points inside the bounding box: drops Washington
    (south of 49 on the mainland and the San Juan Islands) and Alberta (east of
    the Rockies border, approximated as a line from 49N 114.05W to 53.9N 120W,
    then 120W north)."""
    if lat is None or lon is None:
        return True
    if lat < 49.0 and lon > -123.25:
        return False
    border = -114.05 - (lat - 49.0) * (5.95 / 4.9) if lat < 53.9 else -120.0
    return lon <= border

TYPE_TAGS = ("shop", "beauty", "hairdresser", "leisure", "amenity", "healthcare", "healthcare:speciality")


def _first(tags: dict, *keys: str) -> str | None:
    for key in keys:
        if tags.get(key):
            return tags[key].split(";")[0].strip()
    return None


def parse_element(el: dict, province: str = "BC") -> Record | None:
    tags = el.get("tags") or {}
    name = tags.get("name")
    if not name:
        return None
    lat = el.get("lat", (el.get("center") or {}).get("lat"))
    lon = el.get("lon", (el.get("center") or {}).get("lon"))
    house, street = tags.get("addr:housenumber"), tags.get("addr:street")
    unit = tags.get("addr:unit")
    street_line = " ".join(x for x in (house, street) if x) or None
    if unit and street_line:
        street_line = f"{unit}-{street_line}"
    city = tags.get("addr:city")
    postal = tags.get("addr:postcode")
    address = ", ".join(x for x in (street_line, city, tags.get("addr:province") or province, postal) if x) or None
    types = [f"{k}={v}" for k in TYPE_TAGS for v in (tags.get(k, "").split(";") if tags.get(k) else []) if v]

    return Record(
        source="osm",
        source_id=f"{el.get('type', 'node')}/{el.get('id')}",
        name=name,
        types=types,
        address=address,
        street=street_line,
        city=city,
        province=tags.get("addr:province") or province,
        postal_code=postal,
        lat=lat,
        lon=lon,
        phone=_first(tags, "phone", "contact:phone"),
        website=_first(tags, "website", "contact:website", "url"),
        email=_first(tags, "email", "contact:email"),
        brand=tags.get("brand"),
        extra={k: tags[k] for k in ("contact:instagram", "contact:facebook", "opening_hours", "brand:wikidata") if k in tags},
    )


# One query returns every mapped place in the province, replacing the previous run.
FULL_SNAPSHOT = True


def collect(cfg: Config, http: HttpClient, **_) -> Iterator[Record]:
    urls = cfg.get("sources.osm.overpass_urls") or [cfg.get("sources.osm.overpass_url",
                                                            "https://overpass-api.de/api/interpreter")]
    iso = cfg.get("sources.osm.area_iso", "CA-BC")
    province = cfg.get("region.province", "BC")
    use_bbox = cfg.get("sources.osm.query", "bbox") == "bbox" and iso == "CA-BC"
    query = BBOX_QUERY if use_bbox else AREA_QUERY.format(iso=iso)
    res = None
    for url in urls:
        res = http.get(url, params={"data": query},
                       timeout=float(cfg.get("sources.osm.timeout_seconds", 320)))
        if res.ok:
            break
        log.warning("Overpass server %s failed (%s); trying the next one", url, res.error or res.status)
    if res is None or not res.ok:
        raise RuntimeError(f"Every Overpass server failed: {res.status if res else ''} "
                           f"{(res.error or res.text[:300]) if res else ''}")
    elements = res.json().get("elements", [])
    count = 0
    for el in elements:
        rec = parse_element(el, province)
        if rec and use_bbox and not in_bc(rec.lat, rec.lon):
            continue
        if rec:
            count += 1
            yield rec
    log.info("OSM: %d named beauty places", count)
