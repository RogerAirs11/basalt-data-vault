# Equine Registry Data Enrichment & Operations TODO

_Last updated: 2026-12-05 (post-Wave 8 + false-homonym pedigree audit)_

## Current Baseline (Turso = Supabase `Horse-DB`, post-Wave 9A + 9B + 9C + 9D)
- **Total active horses:** `91,883` (`96,001` non-deleted, `4,118` inactive/archived)
- **Parents:** `father_id`: `65,274` | `mother_id`: `60,479` | `bothParents`: `59,325` (`+794` in Wave 9)
- **Metadata:** `birth_year > 1920`: `81,651` | `breed_desc`: `90,514` (`+3,560`) | `color_desc`: `73,765` (`+4,835`) | `microchip_no`: `58,076` | `sex_code`: `91,210`
- **Remaining active gaps:** `32,558` missing >=1 parent, `10,232` missing/`<=1920` `birth_year`, `18,118` missing/placeholder `color_desc`, `1,369` missing `breed_desc`.
- **Supabase storage:** `467.8 MiB` (`490.56M` bytes / `500 MiB` free-tier cap = ~`32.2 MiB` headroom after `VACUUM FULL`).

---

## P0 — Immediate Operations & 3-Way Parity
- [ ] **Sync Cloudflare D1 after `00:00 UTC` quota reset (`code 7500`):**
  Run `python3 /home/user/sync_wave7_d1.py` (single-pass optimized for Waves 7, 8, 9A, 9B, 9C, 9D, plus any validated Wave 10 bundle) to restore 3-way parity (`Turso = Supabase = D1`) and bring live Worker `failoverUsed` back to `false`.
- [ ] **Ingest Wave 10 Live Pedigree Enrichment (`47576515861`, running across 24 shards):**
  Collect `beta10-shard-0..23` artifacts once `47576515861` finishes (`6,197` foreign-suffixed / Thoroughbred / Friesian targets via `beta.allbreedpedigree.com` + `beta.pedigreequery.com`), cross-validate against Turso with strict anti-homonym corroboration, apply to Turso + Supabase (+ D1), and archive.

---

## P1 — Wave 9A: Internal Turso Mining (Completed 2026-12-05 — `5,706` horses)
- [x] **Mine unlinked records in already-ingested internal tables & verified duplicate-chip twins:**
  Applied `wave9a_internal_validated.json` (`710` `father_id`, `666` `mother_id`, `4,809` `color_desc`, `292` `breed_desc`, `5` `birth_year`) across `src_sheyhe_horse`, `src_sheyhe_pedigree`, `horse_detail_supplement`, `racing_results`, `breeding_records`, `src_icsb_horse`, and verified exact-name+year microchip twins.
- [ ] **Remaining internal cleanup (optional):**
  - Normalize `~430` raw Persian `color_desc` values (`ابرش`, `کهر`, `کرنگ`, `قره کهر`, `مشکی`, `سمند`, `سفید`, `نیله`) already stored in `horses.color_desc`.
  - Evaluate remaining `1,383` `EMPTY`-breed crossbred rules (`Arabian × Thoroughbred` -> `Part Bred`).
  - Audit `19000101` (`556` rows) / `18630729` (`78` rows) `birth_date` clusters.

---

## P1/P2 — Wave 9B: Remaining Online & Wayback Machine Scraping
- [x] **Iranian Live Delta Scrape (`47543223737` completed 2026-12-05):**
  Pulled `3,506` `asbdavani.app` GraphQL horse records, `1,500` `sheyhe.com` gap records, `CASPIANstudbook.pdf` (`121` pages / `2,088` parsed entries), `asri.ir` WordPress dumps, and `feiri_asbdavani` Telegram feed; applied `wave9b_iran_validated.json` (`3,256` horses: `3,254` `breed_desc`, `2` `father_id`, `1` `color_desc`).
- [x] **Wave 9C Wayback Machine Drain (`47543225607`) & PedigreeQuery CDX (`47543227304`) completed 2026-12-05:**
  Downloaded all 16 shard artifacts (`903` WB + `231` PQ = `1,134` parsed pages); cross-validated with strict anti-homonym corroboration into `wave9c_wb_validated.json` (`75` horses: `44` `birth_year`, `40` `color_desc`, `25` `father_id`, `16` `mother_id`) and applied to Turso + Supabase.
  *(Note: Wayback shards hit their 45–50 min timeout before finishing the tail of `wb_queue_v2.json.gz` / `wave9_pq_targets.json.gz`; remaining un-checked items can be resumed in a follow-up wave if desired.)*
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
  - Check `sheyhe.com` for new horse slugs added since `2026-11-22` (`35,483` baseline).
  - *(Verified 2026-12-05)* Diffed `https://caspianhorse.org/wp-content/uploads/2018/05/CASPIANstudbook.pdf` (`icsb_2017_pages.json`, `2,138` entries) against `src_icsb_horse` (`2,120` rows): only `18` `X`-appendix entries (`X1556..X2135`) are absent from `src_icsb_horse`, matching just `1` active horse (`10101559 Paula Trakai`), which already has full parents, `birth_year=2012`, and `color_desc='Chestnut'`.

---

## Mandatory Matching & Data Quality Guardrails (All Future Waves)
1. Never link a parent with `is_active != 1`, incompatible `sex_code` (`father` with `sex_code='2'`, `mother` with `sex_code='1'`), or `parent_birth_year >= child_birth_year - 2`.
2. Never link cross-purebred homonyms (`Arabian` ↔ `Thoroughbred` / `Sport Horses` / `Turkoman`, etc.) without explicit studbook/crossbred corroboration.
3. Require corroboration (`abs(db_by - ext_by) <= 2`, existing parent name match, both parents resolved compatibly, or country-suffix + exact breed + 1 verified parent).
4. Never overwrite existing non-empty `breed_desc='legally Imported'`, duplicate existing `microchip_no`s, or alter `/api/analytics/registry` `409` / `is_active <> 1` invariants asserted by `tools/verify-public-release.py`.
