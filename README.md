# beauty-leads

Finds barbershops, hair salons, nail salons, tanning studios, lash/brow, esthetics, massage, tattoo
and med spa businesses across British Columbia, works out which booking software each one uses
(Vagaro, Fresha, Booksy, Square, Squire, Jane, GlossGenius…), estimates what they pay for it and what
they can afford, and ranks every business by **expected monthly value**: what the lead is worth to
you per month if you pitch it. It also audits each shop's website (mobile-friendly, HTTPS, stale copyright year, Google
basics, old code), flags which of your services they need (new site, redesign, online booking,
forms, memberships, SEO…), and ranks leads by **first-year value**: booking subscription plus
website work. It then drafts a tailored email or Instagram DM for each lead.

```
 collect                 merge               enrich                        score              export
 ───────                 ─────               ──────                        ─────              ──────
 Google Places ─┐                         ┌─ website → booking software ─┐
 OpenStreetMap ─┤                         │                              │   decision     leads.xlsx
 Vancouver lic.─┼─► dedupe + chains ──────┤                              ├─► matrix ────► leads.csv
 BC Registries ─┤   + franchises          └─ BC Registries → years,      │   (EMV)        report.html
 your CSVs ─────┘                            sole prop vs corp ──────────┘
```

## Quick start

```bash
pip install -e ".[browser]"
```

```bash
python -m playwright install chromium
```

The second command downloads the headless browser used to recheck websites (see below). Skip both
`[browser]` and this step if you don't want that recheck.

See the output first, using fictional businesses (no keys needed):

```bash
beauty-leads demo
```

Then open `reports/demo/report.html`, or `reports/demo/leads.xlsx` in Excel.

Run it for real:

```bash
export GOOGLE_MAPS_API_KEY=your-key
```

```bash
beauty-leads run
```

`run` collects every free source, plus Google if the key is set. It then merges, checks websites
(with the browser recheck when it's installed) and writes `reports/`. You can also run the steps one at a time:

```bash
beauty-leads collect google --city Kelowna --city Vernon
```

```bash
beauty-leads collect osm
```

```bash
beauty-leads collect vancouver
```

```bash
beauty-leads collect orgbook
```

```bash
beauty-leads merge
```

```bash
beauty-leads enrich websites
```

```bash
beauty-leads enrich render
```

```bash
beauty-leads enrich registry
```

```bash
beauty-leads score --top 30
```

```bash
beauty-leads export
```

Everything is cached in `data/`, so re-running a step doesn't re-download pages or re-bill Google.

## Data sources

| Source | Cost | Gives you | Notes |
|---|---|---|---|
| **Google Places API** | Paid, with a monthly free allowance | Name, address, phone, website, rating, review count, price level, open/closed | The most complete source. Requesting phone/website bills at Google's "Enterprise" Text Search rate; check [current pricing](https://developers.google.com/maps/billing-and-pricing/pricing). A full BC sweep (60 cities × 10 terms) is up to ~1,800 requests. `max_requests_per_run` (default 300) stops runaway bills. |
| **OpenStreetMap** (Overpass) | Free | Name, address, phone, website, brand tag | Patchier coverage, but free. The brand tag helps flag franchises. The main Overpass server sometimes refuses connections, so public mirrors are tried in turn (`sources.osm.overpass_urls`). |
| **Vancouver business licences** | Free | **Number of employees**, legal name, licence type | The best staff-size signal available. Vancouver only. Licences carry no phone or website, so licence-only shops need a Google match before you can contact them. Each shop's latest licence is kept, and shops that didn't renew are dropped. |
| **BC Registries** (OrgBook BC) | Free | Every registered name, registration date, sole prop / partnership / corporation, CRA business number | No addresses. Gives "years in business" for scoring. Names with no listing elsewhere go on a separate *registry-only* sheet. |
| **Your CSVs** | — | Anything: other cities' licence data, bought lists, call notes | Columns are auto-detected. `software`, `monthly spend` and `chairs` columns override the estimates. |

**Yellow Pages:** yellowpages.ca blocks automated access (it returns HTTP 403), so this tool doesn't
scrape it. Google Places covers the same businesses with more data. If you get a Yellow Pages export
some other way, import it as a CSV.

### Why it doesn't scrape the Vagaro, Fresha or Booksy directories

Listing every Vagaro/Fresha/Booksy shop in BC straight from their "find a salon" pages would be the
fastest way to find competitor customers. All three forbid it (checked November 2026):

| Platform | robots.txt | Terms |
|---|---|---|
| Vagaro | Blocks every crawler not on its named allowlist (`User-agent: * / Disallow: /`); even search engines are kept out of `/salons/` | [User Agreement](https://www.vagaro.com/user-agreement-2015): no robots, spiders or other automated means to retrieve, scrape or index the site |
| Fresha | Allows crawling and publishes a salon sitemap | [Terms of Use](https://terms.fresha.com/terms-use) (updated 12 Aug 2026): no scraping, crawlers or robots; non-commercial use only; no use "to design or build a competitive product" |
| Booksy | Allows category/city listings and profiles | [Terms of Service](https://booksy.com/en-ca/p/terms): no "robot, spider, scraper"; personal use only; no use "for competitive analysis or benchmarking" |

Paid third-party "Booksy/Fresha/Vagaro scrapers" exist, but using them still breaks these terms.
This tool gets the same answer from sources the businesses publish themselves: their **own
website** (a "Book now" button to vagaro.com) and their **Google listing** (many list
`booksy.com/...` or `vagaro.com/...` as their website). Booking-platform pages are never fetched;
recognising the link is enough.

To get a Google key: [Google Cloud Console](https://console.cloud.google.com/) → create a project →
enable **Places API (New)** → Credentials → API key. Restrict the key to the Places API.

## What you get

`reports/leads.xlsx` has these sheets:

* **Summary**: totals, a breakdown by software (locations, what they pay now, our potential and
  expected MRR) and tier counts
* **Email outreach** / **Instagram outreach**: each lead once, on its best channel, with a drafted
  email or DM (see below)
* **Leads**: one row per location, sorted by expected monthly value, with contact details, detected
  software and evidence, estimated spend, our price, savings, staff, revenue, every matrix factor, a
  pitch line and a plain-English "why"
* **Accounts**: chains rolled up, so one call can cover several locations
* **Registry-only**: registered beauty businesses with no listing found anywhere (names only)
* **Assumptions**: every price and weight used

`report.html` has the same data as a filterable page. Filter by "Reach via", tap a lead to see its
factors, and copy its drafted DM or email.

`outreach.csv` (plus `outreach_email.csv` and `outreach_instagram.csv`) is ready for a mail-merge or
a DM session.

## Outreach: email and Instagram

Each lead gets one channel, in this order:

1. **Email**, if its website publishes an address and doesn't say "no solicitation"
2. **Instagram**, from its website, Google listing, OpenStreetMap or your CSV
3. **Phone**, when that's all there is

Drafts are tailored to the lead's situation. A Vagaro shop we'd save money hears "shops your size on
Vagaro usually pay ~$250/mo; ours is $200". A Square shop hears about deposits and no-shows. A shop
with no online booking hears about a booking link for their bio. Edit the wording in
`config/outreach.yaml`, and **fill in `sender:` first**: the drafts say CHANGE-ME until you do.

**The tool never sends anything.** You send each message yourself:

* **Instagram** forbids automated or bulk DMs and restricts accounts that send them. Send by hand,
  personalise the first line, and keep it to a modest number a day.
* **Email (CASL).** Canada's anti-spam law lets you email an address a business has *published*,
  about something relevant to the business, unless it says it doesn't want unsolicited messages.
  The tool checks each site for that kind of notice ("no solicitation") and moves those leads off
  email. Every email must identify you, include a mailing address, and offer an unsubscribe that you
  honour within 10 business days. The template footer covers this once `sender:` is filled in. CASL
  can also apply to DMs, so treat them the same way: relevant, identify yourself, stop when asked.
* Spend figures in the drafts are estimates, so the wording says "usually" and "around". Keep it that
  way.

## The decision matrix

See **[docs/DECISION_MATRIX.md](docs/DECISION_MATRIX.md)** for the full method and a worked example.
Leads are ranked by **Year 1** = 12 × expected monthly value + expected value of website work.
**Set your real service prices in `our_product.services` (the defaults are placeholders).** The
monthly part, in short:

```
expected monthly value = our price × close %
our price  = 20% under what they pay now (bounded by our list price)
close %    = 1–35% × switchability × decision_maker × fit^1.5
```

**Switchability** says how winnable users of each platform are (Vagaro high, Boulevard low).
**Decision maker** separates an independent owner from a franchise. **Fit** weighs savings,
affordability, team size, review volume, years in business, reachability and category.

## Make it yours

Copy only the keys you want to change into your own file, then run with `--config`:

```yaml
# my.yaml
our_product:
  pricing: {base_per_location: 99, per_extra_staff: 15}
region:
  cities: [Kelowna, West Kelowna, Vernon, Penticton]
```

```bash
beauty-leads --config my.yaml run
```

The settings with the most effect:

* `our_product.pricing`: your real price
* `config/software_catalog.yaml`: competitor prices and switchability. **These are estimates from
  public comparison sites and vary a lot between sources.** Replace them with what owners tell you.
* `scoring.close_probability.max`: calibrate it against your real win rate

### Feed your calls back in

The fastest way to sharpen the model is a spreadsheet of what owners tell you:

```csv
Business Name,Phone,City,Current Software,Monthly Spend,Chairs,Notes
Fadehouse Barber Co.,604-555-0101,Surrey,Vagaro,200,6,hates add-on fees
```

```bash
beauty-leads collect csv --file calls.csv
```

```bash
beauty-leads merge
```

```bash
beauty-leads export
```

Reported software, spend and chair counts override every estimate for that business. If you use
Close, log them there instead (next section).

## Close CRM

Push your best leads into Close, work them there, and let what you learn flow back into the scores.

1. In Close: **Settings → Developer → API Keys**, create a key. Store it as the `CLOSE_API_KEY`
   environment variable. Use a key from an admin, because the first push creates custom fields.
2. Check what would be sent, without sending anything:

   ```bash
   beauty-leads close push --dry-run
   ```

3. Push tiers A and B (change the tiers with `--tier A B C`):

   ```bash
   beauty-leads close push
   ```

Each business becomes a Close lead with its phone, email, Instagram link and address, plus a note
holding the pitch, the "why", and the drafted DM and email.

**Your own fields are used where they exist** (`close.existing_fields`). New leads get:

| Your field | Filled with |
|---|---|
| Current Paid Tools | Booking software plus the website builder and marketing tools found on the site (Vagaro, Wix, Mailchimp…). Platforms without a choice of their own become "Other". |
| Est. Monthly Software Spend | Estimated monthly cost of all of those, in CAD |
| Industry | Beauty & Wellness |
| Lead Source | Google Maps, or Other |
| Website Status | From the website audit: No Website / Outdated / Decent / Good |
| Budget Range | Estimated website budget, 1.5% of estimated revenue |
| Priority | Tier A → Hot, B → Warm, C/D → Cold |
| Import Batch | `<date> beauty-leads` |

These are written once, when the lead is created. After that they're yours to edit.

The tool also creates its own fields for what Close doesn't have: **Beauty Leads ID, BL Tier, BL
Expected MRR, BL Our Price, BL Close %, BL Software, BL Category, BL Channel, Instagram, BL Website
Score, BL Opportunities, BL Project Value, BL Year-1 Value** and **Reported Staff**. Build Smart Views on them, for example "BL Tier is A and BL Channel is instagram"
for today's DM list.

* **No duplicates.** Before creating a lead, the push looks for one with the same Beauty Leads ID,
  then the same name. A shop you already have in Close gets the score fields and a note added
  instead of a second lead.
* **Your edits are safe.** Re-pushing only refreshes the BL score fields. It never changes
  contacts, status, notes or anything you typed.

**During calls**, correct **Current Paid Tools** and **Est. Monthly Software Spend** with what the
owner tells you, and fill in **Reported Staff**. The pull treats any change you make to those fields
as the real answer. Then pull them back:

```bash
beauty-leads close pull
```

```bash
beauty-leads export
```

The reported values replace the tool's estimates. Each lead's Close status also shows up in the
leads and outreach files.

**No API key?** There are two other routes:

* `beauty-leads export` writes `reports/close_import.csv` for Close's CSV importer (Leads → Import),
  with columns named after your fields.
* With the Close connector enabled in Claude, ask Claude to push the leads from a run for you.

## How accurate is the software detection?

Checked in December 2026 against 22 real BC salon websites found by web search. Two blocked
automated visits in robots.txt, and that was respected. Of the 20 that loaded:

* 14 had their booking setup identified: Fresha ×3, Acuity ×2, Zenoti, Square, Phorest, Resurva,
  Salon Monster, Cojilio, Barber OS, a WordPress booking plugin, and one shop's own booking form.
* 5 genuinely had no online booking (phone only, or a contact form), confirmed by opening each
  site in a browser.
* 1 had a booking button to a platform not in the catalog. It's now reported as "Other booking
  platform" with its address, so you can add it to `config/software_catalog.yaml`.

Canadian platforms (Resurva, Salon Monster, Cojilio) were missing before this check, so expect to
find more. When a lead shows "Other booking platform", add that host to the catalog.

## Run it every week

Each business gets a first-seen date. On later runs, shops that weren't there before (new openings,
new Google listings) are flagged **New**. Filter the report with "Show: New since last run", or use
the `is_new` column. Businesses registered with BC Registries less than a year ago get a boost for
website work (`scoring.new_business_web_boost`), because a new shop is the moment to sell a website
and booking setup. Collections from complete sources (Vancouver licences, OpenStreetMap) replace the
previous run's data, so shops that closed drop out.

## Being a good citizen

* Website checks identify themselves (set a real contact in `http.user_agent`), obey `robots.txt`,
  wait 1.5 s between requests to the same site, and look at no more than 4 pages per business
  (homepage, up to two "Book" pages, one contact page).
* The browser recheck only opens sites where the plain check found nothing. It checks
  `robots.txt` first, skips images, video and fonts, pauses between sites, and **blocks every request
  to a booking platform**. It notes that the page tried to load vagaro.com, booksy.com or another
  platform, and never contacts those servers.
* Adult "body rub" businesses, dental clinics, pet groomers and supply wholesalers are dropped
  (`exclude_keywords`).
* Only public business information is collected.
* **Contacting leads:** see "Outreach" above. This is a practical summary, not legal advice; check
  the rules for your situation before you run a campaign.

## Development

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

OrgBook, Vancouver licences and Overpass (via a mirror) have been run against their live APIs.
Google Places hasn't run yet (it needs your key). Its parser is tested against Google's documented
response format, but run it once on a small scope before a full sweep, for example:

```bash
beauty-leads collect google --city Squamish --term "barber shop"
```
