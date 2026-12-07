# Equine Registry Data Enrichment & Operations TODO

_Last updated: 2026-12-06 17:25 UTC (post-Wave 10 + frontend polish + Persian color_desc normalization on Turso/Supabase; D1 quota remediation staged)_

## Current Baseline (Turso = Supabase `Horse-DB`, post-Wave 9A + 9B + 9C + 9D)
- **Total active horses:** `91,883` (`96,001` non-deleted, `4,118` inactive/archived)
- **Parents:** `father_id`: `65,274` | `mother_id`: `60,479` | `bothParents`: `59,325` (`+794` in Wave 9)
- **Metadata:** `birth_year > 1920`: `81,651` | `breed_desc`: `90,514` (`+3,560`) | `color_desc`: `73,765` (`+4,835`) | `microchip_no`: `58,076` | `sex_code`: `91,210`
- **Remaining active gaps:** `32,558` missing >=1 parent, `10,232` missing/`<=1920` `birth_year`, `18,118` missing/placeholder `color_desc`, `1,369` missing `breed_desc`.
- **Supabase storage:** `467.8 MiB` (`490.56M` bytes / `500 MiB` free-tier cap = ~`32.2 MiB` headroom after `VACUUM FULL`).

---

## P0 — Immediate Operations & 3-Way Parity
- [x] **D1 catch-up COMPLETED 2026-12-07 (quota reset 00:00 UTC):** importance index + 10 `0127` indexes built — but index 11 hit a NEW wall: `code 7500 “Exceeded maximum DB size”` (D1 Free cap = 500 MB/DB; DB was 498.7 MB). Fix: dropped my own 8 redundant narrow-partial indexes (old `*_sort`/`*_filter` supersets retained; `idx_horses_active_import_nocase` skipped — covered by `idx_horses_active_import_origin_filter`) → reclaimed ~14.9 MB. `sync_wave7_d1.py` ran; failed once on Wave 9A with `LIKE or GLOB pattern too complex` (50-byte D1 limit) — fixed generator (`apply_enrichment_parity.py`: `LIKE '%'||x||'%'` → `INSTR(x)>0`, also fixes latent wildcard-injection) → re-ran clean: waves 7–10 + ASB father + sex_code + 22 `registry_filter_counts` (vis_sire=65284, vis_dam=60184) + parity `total=96540, active=91883, bothParents=59375` ≡ Turso/Supabase. **2b applied** (`color_normalize_d1.sql`: 0 Persian rows remain; 13 color facets recomputed). **Health: `active:"d1"`, `failoverUsed:false`** ✓. **Approved deploy re-dispatched → run `47803634521` SUCCESS** — release gate green (fingerprint `4abd5e9e…`). D1 file_size now 466.4 MiB (headroom ~10.9 MB — see paid-plan note below).
- [x] **Wave 10 ingest (DONE 2026-12-06):** `47576515861` finished `24/24`; `1,024` rows → `367` validated horses (`462` fills) applied to Turso + Supabase with verified zero-diff 2-way parity (`bothParents=59,375`). D1 catch-up pending quota reset (above).
- [x] **ASB father applied (DONE 2026-12-06):** `10106249 (Van Mn Band) -> father_id=10120191 (PIVOTAL)` on Turso + Supabase; `registry_filter_counts` refreshed (`hasSire` now `65,284`; `hasDam` unchanged `60,184`).
- [x] **Importance-sort quota bomb defused (DONE 2026-12-06):** `idx_horses_importance_browse` expression index on **Supabase** (Index Scan @ 1.36 ms; serving DB) + **Turso** + staged for D1 (`apply_d1_0127.py` step 1). D1 `EXPLAIN` showed `SCAN + TEMP B-TREE FOR ORDER BY` = ~0.7–1.5M `rows_read` per 100-row page → burned the free-tier 5M/day budget.
- [x] **Caching & read-efficiency review + fixes staged (2026-12-06, PR #2 DRAFT — stellar-basalt-7, branch `perf/edge-cache-registry`):** measured: all `/api/*` = `private, no-store`; editorial edge cache only 4 paths; modern-horse hashed assets were `max-age=0`; Hyperdrive `caching.disabled:true`. Delivered: `_headers` immutable for `/f/modern-horse/assets/*` (1y); **revision-keyed edge cache** (`registry_public_meta_state.revision` + `PLATFORM_APPLICATION_VERSION` in the key — invalidation = key change on every mutation via `public_meta_*` triggers; fail-open: inert on Supabase today, engages on D1/Turso); unit tests 9/9; ADR `docs/decisions/registry-revision-edge-cache.md` (incl. Hyperdrive split-binding as the owner-sign-off follow-up). CI GREEN (47699185107, 47699178977; first run failed on a `.DB` arg fix, amended); nothing merged/deployed — PR review/merge is the owner's call.
- [x] **Modern horse-profile Overview UX rescue (2026-12-06, PR #3 DRAFT — `fix/horse-overview-layout`):** user-reported squeezed/unusable bottom sections on large desktops (سابقه screenshot fa-laptop). Root cause: fixed-height `lg:h-full` app-screen + `xl:overflow-hidden` grid with 250/262px rails + three inner `overflow-y-auto` columns. Fix: flowing page layout (1→2→12-col grid; identity rail rows 1–2; pedigree 6; trust/identifiers 3 self-start; competitions+at-a-glance 9 on row 2); zero nested scroll containers; built assets regenerated; donor vite build ✓ + responsive-finish/mobile-ux/registry-mobile validators ✓; fa laptop 1568×1003 + HD 1920 + phone 390 renders verified (incl. live PIVOTAL via local API proxy). CI GREEN (47709543122 / 47709526439). **Not merged/deployed — owner decision.**
- [ ] **D1 paid plan (user decision, revisited post-catch-up):** Free cap is now the binding constraint for GROWTH, not serving: DB = 466.4 MiB of 500 MB (~10.9 MB headroom), daily 5M rows-read can still be burned by a few heavy scans (my `ANALYZE` consumed ~4.78M). Options: (A) Workers Paid $5/mo → 10 GB/DB, 25B reads/mo (recommended); (B) reads→Turso migration (real engineering, $0); (C) leave as-is (works, but next wave may not fit). Not urgent this week; revisit before Wave 11.

---

## P1 — Wave 9A: Internal Turso Mining (Completed 2026-12-05 — `5,706` horses)
- [x] **Mine unlinked records in already-ingested internal tables & verified duplicate-chip twins:**
  Applied `wave9a_internal_validated.json` (`710` `father_id`, `666` `mother_id`, `4,809` `color_desc`, `292` `breed_desc`, `5` `birth_year`) across `src_sheyhe_horse`, `src_sheyhe_pedigree`, `horse_detail_supplement`, `racing_results`, `breeding_records`, `src_icsb_horse`, and verified exact-name+year microchip twins.
- [ ] **Remaining internal cleanup (optional):**
  - [x] **Normalize raw Persian `color_desc` (DONE 2026-12-06, Turso + Supabase):** `273` rows remapped to canonical Latin (`کهر→Bay` 130, `کرنگ→Chestnut` 88, `قره کهر→dk/ Bay` 16, `مشکی→Black` 14, `سمند→Dun` 10, `سفید`→`Grey` 7, `نیله`→`Grey` 5, `نیله ابرش`→`Grey` 2, `کرنگ سیر→dk/Ch` 1). Pre-image backed up (`color_normalize_preimage.json`), `registry_filter_counts` color facets recomputed (`deleted_at IS NULL AND is_active=1`), Turso≡Supabase parity verified. `ابرش` (`150`) **user decision 2026-12-06: keep raw** (dapple grey → Grey vs three-color intermixture → Roan left for a color expert). D1 catch-up staged: `color_normalize_d1.sql` (run after `sync_wave7_d1.py`).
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

- [x] **Session-wiped handoff bundle (2026-12-06):** vault `session-handoff/2026-12-06/` holds RESUME.md (start-here: system map, PR #2/#3, midnight D1 runbook verbatim, gotchas) + `D1_0127_0128_MIGRATION_PLAN.md`, `apply_d1_0127.py`, `sync_wave7_d1.py`, `color_normalize_d1.sql` + pre-image + `wave10_beta_validated.json`. BEFORE/AFTER horse-profile screenshots in Drive. Nothing on GitHub except PRs #2/#3 branches; nothing merged/deployed.
