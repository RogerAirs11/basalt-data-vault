# Equine Registry Data Enrichment & Operations TODO

_Last updated: 2026-12-05 (post-Wave 8 + false-homonym pedigree audit)_

## Current Baseline (Turso = Supabase `Horse-DB`)
- **Total horses:** `96,540` (`91,883` active, `4,118` inactive/archived)
- **Parents:** `father_id`: `64,543` | `mother_id`: `59,800` | `bothParents`: `58,531`
- **Metadata:** `birth_year > 1920`: `81,602` | `breed_desc`: `86,954` | `color_desc`: `68,930` | `microchip_no`: `58,076` | `sex_code`: `91,210`
- **Remaining active gaps:** `33,352` missing >=1 parent (`3,459` with explicit foreign country suffixes like `(US)`, `(GB)`, `(DE)`, `(FR)`, `(PL)`, `(RU)`), `10,357` missing/`<=1920` `birth_year`, `22,953` missing/placeholder `color_desc`, `4,931` missing `breed_desc`.
- **Supabase storage watch:** `479 MB` (`502.1M` bytes / `500 MiB` free-tier cap = ~`22 MiB` headroom).

---

## P0 — Immediate Operations & 3-Way Parity
- [ ] **Sync Cloudflare D1 after `00:00 UTC` quota reset (`code 7500`):**
  Run `python3 external-enrich/sync_wave7_d1.py` (or `/home/user/sync_wave7_d1.py`) to apply:
  1. Waves 2–6 false-homonym parent link cleanup (`CONFIRMED_BAD_FIDS` / `CONFIRMED_BAD_MIDS`),
  2. Wave 7 (`blup.se`, `211` horses),
  3. Wave 8 internal canonical normalizations (`1,341` horses),
  4. Wave 8 Wayback Machine (`179` horses),
  5. `sex_code` normalization & dam-role inference.
  Verify `/api/health` returns `database.active = "d1"` and `failoverUsed = false`, and `/api/platform/meta` matches `horsesWithBothParents = 58531`.
- [ ] **Supabase storage headroom management:**
  Keep `horse_public_source_details` inserts lean (`< 524 MB` cap), and run `VACUUM` on `horses` / `horse_search_source` after bulk updates (or evaluate archiving redundant provenance/staging bloat if approaching `495 MiB`).

---

## P1 — Wave 9A: Internal Turso Mining (High ROI, Zero Scraping Risk)
- [ ] **Mine unlinked records in already-ingested internal tables:**
  Cross-validate gaps against:
  - `src_sheyhe_horse` (`35,483` rows) & `src_sheyhe_pedigree` (`47,901` edges)
  - `src_icsb_horse` (`2,120` Caspian rows)
  - `horse_detail_supplement` (`4,669` rows)
  - `horse_reference_intelligence` (`71,545` rows)
  - `breeding_records` (`48,603` rows)
  - `lineage_edges.csv.gz` / `lineage_names.csv.gz` in this repo
- [ ] **Duplicate microchip sibling reconciliation (`1,932` raw pairs):**
  Extract only pairs sharing `microchip_no` (len >= 8) **AND** matching normalized `name_latin` + `birth_year` (e.g. `50838` / `500519 CHITA MARANDI`, `50966` / `500521 GALIN 2 YAZDANI`, `51081` / `500496 DORNA TAK MARANI`), copying verified missing `father_id` / `mother_id` / `birth_year`. *(Never match on `microchip_no` alone—some placeholder/reused chips span unrelated horses.)*
- [ ] **Normalize remaining Persian/raw fields & audit `1900`/`1863` years:**
  - Map `430+` Persian `color_desc` values (`ابرش`, `کهر`, `کرنگ`, `قره کهر`, `مشکی`, `سمند`, `سفید`, `نیله`) or ensure UI/search facets treat them consistently.
  - Evaluate `EMPTY`-breed (`4,931` horses) crossbred rules (e.g. `Arabian × Thoroughbred` -> `Part Bred`, `Sport Horses × Sport Horses`).
  - Parse high-confidence Persian curator notes in `horses.description` (`21,913` non-empty rows on gap horses).
  - Audit `19000101` (`556` rows) / `18630729` (`78` rows) `birth_date` clusters to separate legacy import placeholders from authentic historical foundation horses.

---

## P1/P2 — Wave 9B: Remaining Online & Wayback Machine Scraping
- [ ] **Drain the remaining ~8,600 already-matched Wayback Machine URLs (`external-enrich/wb_queue_v2.json.gz`):**
  Only `2,095` of `10,697` queued URLs (`AllBreedPedigree`, `Sporthorse-Data`, `HorseTelex`) completed before Wayback throttled concurrent Azure GHA runners. Re-run remaining un-fetched URLs in smaller, gentler batches (`1` worker per shard, `~1 req/s`) so all `~8,600` complete cleanly.
- [ ] **Paginate capped Wayback CDX prefixes:**
  - `allbreedpedigree.com` `a*` and `m*` hit the `25,000` single-CDX limit (`aa*`, `ab*`, ..., `ma*`, `mb*`, ...).
  - `sporthorse-data.com/pedigree/*` hit the `100,000` single-CDX limit (`a*`..`z*`).
- [ ] **Per-slug Wayback CDX for `pedigreequery.com` (`1,436` imported Thoroughbred gaps):**
  Live `pedigreequery.com` returns `429`, and wildcard CDX times out (`503`/`504`), but per-horse CDX lookups (`web.archive.org/cdx/search/cdx?url=www.pedigreequery.com/<slug>`) succeed cleanly back to 2003.
- [ ] **Untapped live international registries (targeting the `3,459` foreign-suffixed gaps):**
  - **Thoroughbred / Racing:** `galopp-sieger.de`, `france-galop.com`, `bloodhorse.com` / `equibase.com`, `racingpost.com`, `breednet.com.au` / Australian Stud Book.
  - **Arabian / Gulf:** `emiratesracing.com`, `qrec.gov.qa`, `jcsa.sa` (Saudi Jockey Club), plus historical/deceased horses on `tjk.org` (the `113,706`-horse `TJK Orijin` dump only includes living horses with `Yas`).

---

## P2 — Iranian Domestic Sources (Reachable via GitHub Actions / `fetch_page` / Common Crawl)
- **Already deeply ingested:** `asbdavani.app` (`13,070` races through `2026-12-03`, `123,600` results, `13,401` profiles, `4,283` ratings, `159` doping sanctions), `sheyhe.com` (`35,483` horses, `47,901` pedigree edges, `48,603` breeding records), `icsb` (`2,120` Caspian horses), `feiri.ir` rankings (`1,106` rows).
- **Access workaround (verified 2026-12-05):** E2B sandbox `bash` egress drops TLS handshakes to `.ir`/Iran-hosted sites, **but** they ARE reachable via:
  1. **GitHub Actions (`ubuntu-latest` in `RogerAirs11/basalt-data-vault`):** Direct access works (`delta-fetch-2026-12-03.yml` queries `https://asbdavani.app/api/graphql` directly; `scrape.yml` scrapes `sheyhe.com` directly without a proxy).
  2. **`fetch_page` tool:** Reaches `asbdavani.app`, `www.sheyhe.com`, `asri.ir`, `caspianhorse.org`, and `madioon.ir` live.
  3. **Common Crawl (`data.commoncrawl.org`):** Byte-range WARC extraction works from any environment (`cc_racecards2.py`).
  *(Remaining truly offline/gated: `feiri.ir` hosting suspended; `forum.horse.ir` DNS dead; `abc.org.ir` login-gated.)*
- [ ] **Run GHA incremental delta sync (`basalt-data-vault`):**
  - Backfill newly-raced `asbdavani.app` horses missing parents in Turso (e.g. `10140040 وارنینگ` -> `سیتی لیدر` × `ساقه`) + monitor `https://t.me/s/feiri_asbdavani`.
  - Check `sheyhe.com` for new horse slugs added since `2026-11-22` (`35,483` baseline) and compare `https://caspianhorse.org/wp-content/uploads/2018/05/CASPIANstudbook.pdf` against `src_icsb_horse` (`2,120`).

---

## Mandatory Matching & Data Quality Guardrails (All Future Waves)
1. Never link a parent with `is_active != 1`, incompatible `sex_code` (`father` with `sex_code='2'`, `mother` with `sex_code='1'`), or `parent_birth_year >= child_birth_year - 2`.
2. Never link cross-purebred homonyms (`Arabian` ↔ `Thoroughbred` / `Sport Horses` / `Turkoman`, etc.) without explicit studbook/crossbred corroboration.
3. Require corroboration (`abs(db_by - ext_by) <= 2`, existing parent name match, both parents resolved compatibly, or country-suffix + exact breed + 1 verified parent).
4. Never overwrite existing non-empty `breed_desc='legally Imported'`, duplicate existing `microchip_no`s, or alter `/api/analytics/registry` `409` / `is_active <> 1` invariants asserted by `tools/verify-public-release.py`.
