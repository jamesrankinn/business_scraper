"""Regression tests for bugs found in the December 2026 review."""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from beauty_leads import crm_close
from beauty_leads.db import Database
from beauty_leads.enrich.website import check_website
from beauty_leads.http import HttpClient, _decode
from beauty_leads.merge import clean_website, merge_records, normalize_province, stable_keys
from beauty_leads.models import Business, Record
from beauty_leads.scoring import Scorer
from beauty_leads.sources import csv_import


def rec(i, name, city, website=None, source="google", **kw):
    return Record(source=source, source_id=str(i), name=name, city=city, street=f"{i} Main St",
                  province=kw.pop("province", "BC"), website=website, types=["hair_salon"], **kw)


def test_booking_platform_pages_are_not_a_chain(cfg):
    recs = [rec(i, f"Shop {n}", c, website=f"https://www.vagaro.com/shop{n}")
            for i, (n, c) in enumerate([("Alpha", "Surrey"), ("Bravo", "Kelowna"), ("Charlie", "Victoria")], 1)]
    assert all(b.chain_locations == 1 for b in merge_records(cfg, recs))


def test_same_name_chains_are_not_transitive(cfg):
    recs = [rec(1, "Luxe Nails", "Kelowna", website="https://luxe-kelowna.ca"),
            rec(2, "Luxe Nails", "Prince George"),
            rec(3, "Luxe Nails", "Victoria", website="https://luxe-victoria.ca")]
    biz = {b.city: b for b in merge_records(cfg, recs)}
    assert biz["Kelowna"].chain_locations == 1 and biz["Victoria"].chain_locations == 1


def test_province_spellings(cfg):
    assert normalize_province("British Columbia") == normalize_province("B.C.") == "BC"
    recs = [rec(1, "Glow Hair", "Victoria", province="British Columbia"),
            rec(2, "Fade Hair", "Nanaimo", province="B.C."),
            rec(3, "Calgary Hair", "Calgary", province="Alberta")]
    assert sorted(b.name for b in merge_records(cfg, recs)) == ["Fade Hair", "Glow Hair"]


def test_clean_website_rejects_scripts():
    assert clean_website("javascript:alert(1)") is None
    assert clean_website("mailto:a@b.ca") is None
    assert clean_website("glowhair.ca") == "glowhair.ca"
    assert clean_website("https://glowhair.ca/") == "https://glowhair.ca/"


def test_decode_without_charset():
    assert _decode("café".encode("utf-8"), "ISO-8859-1", "text/html") == "café"
    assert _decode("café".encode("cp1252"), "ISO-8859-1", "text/html") == "café"
    assert _decode(b'<meta charset="iso-8859-1"><p>caf\xe9</p>', "ISO-8859-1", "text/html").endswith("café</p>")


class NoCharset(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/robots.txt":
            self.send_response(404)
            self.end_headers()
            return
        if self.path == "/fb":
            self.send_response(301)
            self.send_header("Location", "https://www.facebook.com/glowhair")
            self.end_headers()
            return
        body = "<html><body><h1>Café Glow</h1><a href='mailto:hi@glow.example'>hi</a></body></html>".encode("cp1252")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")  # no charset, like many old servers
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def old_server():
    srv = HTTPServer(("127.0.0.1", 0), NoCharset)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_old_site_without_charset_is_checked(cfg, tmp_path, old_server):
    cfg.raw["http"]["per_host_delay_seconds"] = 0
    http = HttpClient(cfg, cache_path=tmp_path / "c.sqlite")
    r = check_website(cfg, http, old_server + "/")
    assert r["status"] == "ok" and r["emails"] == ["hi@glow.example"] and r["audit"]["status"]


def test_domain_forwarding_to_facebook_is_social(cfg, fake_http):
    http = fake_http({"https://glowhair.ca": (200, "<html><body>Facebook</body></html>", "https://www.facebook.com/glowhair")})
    r = check_website(cfg, http, "https://glowhair.ca")
    assert r["software"] == "social_only" and r.get("audit") is None


def test_reported_zero_spend_counts(cfg):
    b = Business(key="k", name="Shop", category="barber", website="https://shop.ca", sources=["google", "csv:x"],
                 extra={"known_software": "Square", "known_monthly_spend_cad": 0.0})
    a = Scorer(cfg).assess(b)
    assert a.current_spend == 0 and a.current_spend_source == "reported"


def test_close_total_spend_not_double_counted(cfg):
    b = Business(key="k", name="Shop", category="barber", website="https://shop.ca", sources=["google"])
    checks = {"shop.ca": {"software": "vagaro", "tools": ["wix", "mailchimp"], "evidence": []}}
    crm = {"k": {"lead_id": "lead_1", "data": {"reported_total_spend": 260}}}
    a = Scorer(cfg, checks, crm=crm).assess(b)
    assert a.current_spend == 260 and a.tools_spend == 0 and a.replaceable_spend == 260
    assert a.current_spend_source == "reported (all tools)"


def test_keys_survive_new_sources():
    b = Business(key="google:ChIJ", name="Shop", category="barber", source_ids=["google:ChIJ", "osm:node/1"])
    assert stable_keys([b], {"osm:node/1"}) == 1 and b.key == "osm:node/1"
    c = Business(key="google:X", name="Other", category="barber", source_ids=["google:X"])
    assert stable_keys([c], {"osm:node/1"}) == 0 and c.key == "google:X"


def test_excel_windows_csv(cfg, tmp_path):
    f = tmp_path / "calls.csv"
    f.write_bytes("Business Name,City\nCafé Nails,Surrey\n".encode("cp1252"))
    assert [r.name for r in csv_import.collect(cfg, file=str(f))] == ["Café Nails"]


def test_snapshot_replace_drops_closed_shops(tmp_path):
    with Database(tmp_path / "s.db") as db:
        db.upsert_records([Record(source="vancouver", source_id="a", name="Old"),
                           Record(source="vancouver", source_id="b", name="Kept"),
                           Record(source="osm", source_id="c", name="Other source")])
        db.replace_source("vancouver", [Record(source="vancouver", source_id="b", name="Kept")])
        assert sorted(r.name for r in db.iter_records()) == ["Kept", "Other source"]


def test_deleted_close_lead_is_recreated(cfg, tmp_path):
    from test_browser_and_close import FakeClose, _assessments

    fake = FakeClose()
    fake.rate_limit_once = False
    client = crm_close.CloseClient("key", session=fake, sleep=lambda s: None)
    assessments = _assessments(cfg)
    with Database(tmp_path / "c.db") as db:
        crm_close.push(cfg, db, client, assessments, tiers=["A", "B", "C", "D"])
        fade_lead = db.crm_leads()["google:fade"]["lead_id"]
        del fake.leads[fade_lead]                      # you delete it in Close
        assert crm_close.pull(cfg, db, client)["missing"] == 1
        r = crm_close.push(cfg, db, client, assessments, tiers=["A", "B", "C", "D"])
        assert r.created == 1 and r.errors == 0
        assert db.crm_leads()["google:fade"]["lead_id"] != fade_lead
