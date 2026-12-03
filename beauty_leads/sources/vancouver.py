"""City of Vancouver business licences (Opendatasoft open data portal).

Free, no key, and includes `numberofemployees` — the best staff-size signal
we have. The City consolidated licence categories in May 2024, so instead of
hard-coding category names we read the live list of business types/subtypes
(facets) and keep the ones matching `sources.vancouver_licences.type_keywords`.

Portal: https://opendata.vancouver.ca/explore/dataset/business-licences/
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date, timedelta
from typing import Iterator

from ..config import Config
from ..http import HttpClient
from ..models import Record

log = logging.getLogger(__name__)


def _odsql_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def matching_facets(facets_json: dict, keywords: list[str]) -> dict[str, list[str]]:
    """{'businesstype': [...], 'businesssubtype': [...]} values matching keywords."""
    kws = [k.lower() for k in keywords]
    out: dict[str, list[str]] = {}
    for facet in facets_json.get("facets", []) or []:
        values = []
        for item in facet.get("facets", []) or []:
            value = item.get("value") or item.get("name") or ""
            if any(k in value.lower() for k in kws):
                values.append(value)
        if values:
            out[facet.get("name")] = values
    return out


def _int(value) -> int | None:
    try:
        n = int(float(value))
        return n if n >= 0 else None
    except (TypeError, ValueError):
        return None


def parse_licence(row: dict, province: str = "BC") -> Record | None:
    name = (row.get("businesstradename") or "").strip() or (row.get("businessname") or "").strip()
    if not name:
        return None
    unit, house, street = row.get("unit"), row.get("house"), row.get("street")
    street_line = " ".join(str(x) for x in (house, street) if x) or None
    if unit and street_line:
        street_line = f"{unit}-{street_line}"
    city = row.get("city") or "Vancouver"
    postal = row.get("postalcode")
    geo = row.get("geo_point_2d") or {}
    # Licence numbers change every year ("25-112057" -> "26-..."), so the ID is
    # built from the business itself to stay the same across years.
    ident = "|".join(str(x or "").strip().lower() for x in
                     (row.get("businessname") or name, row.get("house"), row.get("street"), row.get("unit")))
    source_id = "biz-" + hashlib.sha1(ident.encode()).hexdigest()[:12]
    types = [t for t in (row.get("businesstype"), row.get("businesssubtype")) if t]
    return Record(
        source="vancouver",
        source_id=source_id,
        name=name,
        types=types,
        address=", ".join(x for x in (street_line, city, row.get("province") or province, postal) if x) or None,
        street=street_line,
        city=city,
        province=row.get("province") or province,
        postal_code=postal,
        lat=geo.get("lat"),
        lon=geo.get("lon"),
        num_employees=_int(row.get("numberofemployees")),
        business_status="OPERATIONAL" if (row.get("status") or "").lower() == "issued" else row.get("status"),
        extra={
            "legal_name": row.get("businessname"),
            "licence_expires": (row.get("expireddate") or "")[:10] or None,
            "licence_number": row.get("licencenumber"),
            "licence_status": row.get("status"),
            "licence_year": row.get("folderyear"),
            "licence_type": row.get("businesstype"),
            "licence_subtype": row.get("businesssubtype"),
            "local_area": row.get("localarea"),
        },
    )


# Each run returns every current licence, so it replaces the previous run.
FULL_SNAPSHOT = True


def collect(cfg: Config, http: HttpClient, **_) -> Iterator[Record]:
    base = cfg.get("sources.vancouver_licences.base_url").rstrip("/")
    dataset = cfg.get("sources.vancouver_licences.dataset", "business-licences")
    keywords = cfg.get("sources.vancouver_licences.type_keywords", [])
    only_status = cfg.get("sources.vancouver_licences.only_status")
    province = cfg.get("region.province", "BC")

    res = http.get(f"{base}/{dataset}/facets", params=[("facet", "businesstype"), ("facet", "businesssubtype")])
    if not res.ok:
        raise RuntimeError(f"Vancouver facets request failed: {res.status} {res.error or res.text[:300]}")
    facets = res.json()
    matches = matching_facets(facets, keywords)
    if not matches:
        available = [i.get("value") for f in facets.get("facets", []) for i in f.get("facets", [])][:60]
        raise RuntimeError(
            "No Vancouver licence types matched sources.vancouver_licences.type_keywords. "
            f"Types the City publishes include: {available}. Add the beauty-related ones to the keywords."
        )
    log.info("Vancouver licence types matched: %s", matches)

    hints = cfg.get("sources.vancouver_licences.subtype_categories", {}) or {}
    grace = int(cfg.get("sources.vancouver_licences.expired_grace_days", 60))
    cutoff = (date.today() - timedelta(days=grace)).isoformat()
    # Licence numbers change every year ("25-112057"), so key on the business
    # itself and keep its latest licence.
    best: dict[str, tuple[str, Record]] = {}
    expired = 0
    for field_name, values in matches.items():
        for value in values:
            where = f"{field_name}={_odsql_str(value)}"
            if only_status:
                where += f" AND status={_odsql_str(only_status)}"
            res = http.get(f"{base}/{dataset}/exports/json", params={"where": where}, timeout=120)
            if not res.ok:
                log.error("Vancouver export failed for %s=%s: %s", field_name, value, res.status)
                continue
            for row in res.json():
                rec = parse_licence(row, province)
                if not rec:
                    continue
                hint = hints.get(row.get("businesssubtype") or "") or hints.get(row.get("businesstype") or "")
                if hint:
                    rec.extra["category_hint"] = hint
                key = "|".join(str(x or "").strip().lower() for x in
                               (row.get("businessname") or rec.name, row.get("house"), row.get("street"), row.get("unit")))
                year = str(row.get("folderyear") or "")
                prev = best.get(key)
                if prev is None or year > prev[0]:
                    best[key] = (year, rec)
    for _, rec in best.values():
        if (rec.extra.get("licence_expires") or "9999") < cutoff:
            expired += 1  # didn't renew: probably closed or moved
            continue
        yield rec
    log.info("Vancouver: %d businesses with a current licence (%d with expired licences skipped)",
             len(best) - expired, expired)
