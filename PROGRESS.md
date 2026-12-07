# Equine Registry Enrichment & Infrastructure Progress Log

_Last updated: 2026-12-05 ~22:25 UTC_

## 1. Live Production State
- **Live Worker:** `https://equine-registry-live.rogerfires10.workers.dev` (commit `b617b588788bb71d4040a10b6e6b21920671e156` in `RogerAirs11/stellar-basalt-7`).
- **Active read routing:** `d1_primary_with_read_failover` — currently serving via **Supabase `Horse-DB` (`dppqnhyumqelqavhmqaa`)** (`active: "supabase"`, `failoverUsed: true`) until Cloudflare D1 daily free-tier read quota (`code 7500`) resets at `00:00 UTC` (`2026-12-06`).
- **Supabase storage:** `490.56 MB` (`~467.8 MiB`, ~`32.2 MiB` headroom under `500 MiB` free cap after `VACUUM FULL`).

## 2. Database Parity Snapshot (Post-Wave 9D)
| Metric (`deleted_at IS NULL`) | Turso (`canonical`) | Supabase (`Horse-DB`) | Cloudflare D1 (`pending 00:00 UTC`) |
|---|---:|---:|---:|
| **Total rows** | `96,001` | `96,001` | `96,540` (pre-cleanup) |
| **Active horses (`is_active = 1`)** | `91,883` | `91,883` | `91,883` |
| **Active `father_id`** | `65,274` | `65,274` | `64,309` |
| **Active `mother_id`** | `60,479` | `60,479` | `59,749` |
| **Active `bothParents`** | **`59,325`** | **`59,325`** | `58,484` |
| **Active `birth_year > 1920`** | `81,651` | `81,651` | `80,817` |
| **Active `breed_desc` populated** | `90,514` | `90,514` | `85,693` |
| **Active `color_desc` populated** | `73,765` | `73,765` | `68,827` |
| **Active `microchip_no` populated** | `58,076` | `58,076` | `58,056` |
| **Active `sex_code` populated** | `91,210` | `91,210` | `85,564` |

## 3. Chronological Execution Log
- **Infra & Failover Release (`stellar-basalt-7` `b617b588`):** Deployed PR #1 + Supabase Hyperdrive (`4edcb0cca1584744ad004b38c740ef6b`) read failover; retired full project `gqzglbknkodyasqfrqfv` cleanly onto `dppqnhyumqelqavhmqaa`; verified 14/14 smoke tests.
- **Waves 2–5 (`enrichment_validated_all.json`, `1,347` horses):** Harvested international registries (`AllBreedPedigree`, `Sporthorse-Data`, `HorseTelex`, `PedigreeQuery`, `VNIIK`/`base.ruhorses.ru`, `BLUP.se`) and synced to Turso, Supabase, and D1.
- **Wave 6 (`wave6_validated.json`, `887` horses) + `sex_code` (`5,644`):** Applied to Turso, Supabase, and D1 before D1 hit daily read quota (`code 7500`).
- **Wave 7 (`wave7_blup_validated.json`, `211` horses):** Applied to Turso & Supabase (`blup.se` Sport Horses); queued for D1 in `sync_wave7_d1.py`.
- **False-Homonym Audit & Wave 8 (`wave8_internal_validated.json` `1,341` + `wave8_wb_validated.json` `179`):** Reverted 40 false-homonym parent links (`CONFIRMED_BAD_FIDS` / `CONFIRMED_BAD_MIDS`), fixed Jalali/ISO birth years + canonical purebred breed fills, and drained initial Wayback Machine snapshots (`47528812938`, `47531114340`).
- **Wave 9A Internal Mining (`wave9a_internal_validated.json`, `5,706` horses):** Mined `src_sheyhe_horse`, `src_sheyhe_pedigree`, `horse_detail_supplement`, `racing_results`, `breeding_records`, `src_icsb_horse`, and verified exact-name+year microchip twins (`+4,809` colors, `+710` sires, `+666` dams, `+292` breeds, `+5` birth years).
- **Wave 9B Iranian Delta (`47543223737` -> `wave9b_iran_validated.json`, `3,256` horses):** Scraped `asbdavani.app` (`3,506` delta), `sheyhe.com` (`1,500` delta), `CASPIANstudbook.pdf` (`121` pages / `2,138` entries), `asri.ir`, and `feiri_asbdavani` Telegram; filled `3,254` `breed_desc`s + `2` sires + `1` color.
- **Wave 9C Wayback + PedigreeQuery (`47543225607` + `47543227304` -> `wave9c_wb_validated.json`, `75` horses):** Strict anti-homonym validation over `1,134` parsed pages (`903` WB + `231` PQ) added `44` birth years, `40` colors, `25` sires, and `16` dams.
- **Wave 9D Internal + ICSB Micro-Polish (`wave9d_internal_icsb_validated.json`, `22` horses):** Diffed `CASPIANstudbook.pdf` (`2,120 / 2,138` already in `src_icsb_horse`; `18` `X`-appendix entries only matched `1` already-complete horse `10101559 Paula Trakai`), added `8` verified `src_icsb_horse` Caspian colors + `14` verified parent-breed inferences.
- **D1 Script Optimization & Cleanup (2026-12-05):** Rewrote `sync_wave7_d1.py` into single-pass mode (1 final state/facet/filter/FTS sync instead of 6) so D1 stays well under its `5M` daily row-read limit after `00:00 UTC`; archived stale Nov 25 reports and removed obsolete scratch files.
- **Wave 10 Live Pedigree Enrichment (`47576515861`, **IN PROGRESS** across 24 shards):** Queries `beta.allbreedpedigree.com/search` + `beta.pedigreequery.com/search` directly via `curl` HTTP/2 across `6,197` high-yield foreign-suffixed / Thoroughbred / Friesian targets with `2.2s` pacing & `1015` backoff.

## 4. Google Drive Archive Folder (`0AIGCTxKJtxWJUk9PVA`)
- `enrichment_validated_all.json`, `wave6_validated.json` (`1ASkUxqpcyjPiATQt61qyoa8X6liEYuc3`), `wave7_blup_validated.json` (`1unth0NZITEcjHeP8w03nUB2xehEZewaC`), `wave8_internal_validated.json` (`1j4s_bU5yaKN2xOBrJsjx3ulUt2WuuvAy`), `wave8_wb_validated.json` (`1pP2JRpVbMolYSeH5QVvw4Lmn1njP-Gow`), `wave9a_internal_validated.json` (`1m5E_sZb8Agc9SaOGCGs3ZtVXnn7ldj1A`), `wave9b_iran_validated.json` (`15xSmYDKEjAsWfOUxe5SFID7le96MZWft`), `wave9c_wb_validated.json` (`1McA4xHZRnzSkYuq_a6qVWTJQQeDonbNP`), `wave9d_internal_icsb_validated.json` (`1vqaLMscOP6bHX-5bStuQdOTYOAY5LZic`), `apply_enrichment_parity.py` (`1S_VYVKSb8zRgDc9zDGKRydf6lfSNx1kU`), `sync_wave7_d1.py` (`1Gf8g0L81-7FHjF4-C5bPBuvScx3PGb3W`), `TODO.md` (`16jEWcw5Pb6ve_4B_7sqxbzzv8RTkiPiY`).

## 2026-12-06 — Modern-frontend professional polish pass (commit 4abd5e9, LIVE via GitHub deploy 47656551886)

Deploy notes: CI 47655830555 green (Typecheck+Tests+Build ✓, PG parity ✓, Atlas ✓). `Deploy to Cloudflare` run 47656551886 **uploaded assets + worker successfully** (fingerprint `4abd5e9e…` confirmed serving) but the post-release assertion `verify-public-release.py` FAILED only on `health.database.active == 'd1'` — production still rides Supabase failover (D1 daily row-read budget exhausted again, partly by local visual testing through the live API; the deploy pipeline itself does **not** apply migrations by design). Verified live: fa/en laptop+phone screenshots clean; registry table, varied decorative horse portraits (deterministic per horse id, horse-only pool), em-dash unknown pedigree ancestors. D1 catch-up (0127 NOCASE indexes + ANALYZE + sync_wave7_d1.py incl. Wave 10) still pending quota reset; see TODO.

Frontend changes (all in donor app `src/donor-apps/modern-horse` + three `src/web` label sets):
- Persian terminology: non-word "سیلمی" → correct "نریان" for Stallion (live.ts sexFa, Breeding.tsx ×2, web/main.tsx, heritage StudbookPreview/RegistryStatsPage/HorseSubmissionPage, equidata-elite i18n/pages).
- Decorative photos: deterministic `decorPhoto(id)` from 16 horse-only stud portraits (never rider shots — 9396611/9396616/etc. excluded; previously every horse showed the same pasture photo 30892385).
- Pedigree: unknown ancestors render "—" instead of repeated "نامشخص" (NodeCard, Fan, MiniTree, StairPedigree); tooltips kept.
- hydrateRegistry: one retry with 1.5s backoff + 15s timeout (was single 12s try) — mobile-network resilience.
- index.html: default `lang="fa" dir="rtl"` (matches platform default; kills first paint LTR flash), favicon `/f/modern-horse/logo.webp` (fixes 404), meta description + Open Graph, apple-touch-icon.
- "Book correct terminology in FA/EN" pass retained donor strings otherwise (they were already correct: کهر/اشقر/خاکستری etc.).

Not done (deliberate): no D1 schema changes (0127) without the approved migration plan; no gate bypass — R95 approval var was set to the new SHA before dispatch.

## 2026-12-06 — D1 "unhealthy" root-caused: D1 free-tier daily row-read quota (error 7500), not a bug

- Live health since ~13:43 Tehran: `active: supabase`, `failoverUsed: true` (frontend `4abd5e9` IS live; post-release gate fails closed on `active == 'd1'` — correct).
- D1 probe via REST API passes ALL `assertCompleteDataset` invariants (91,883 · sha `36fea1dc…` · import complete · 412 filter counts · canonical_revision 0 · analytics_stale 0 · revisions `6127041eb…`).
- EXPLAIN on D1/Turso: importance browse = `SCAN + USE TEMP B-TREE FOR ORDER BY` → ~0.7–1.5M rows_read per 8-page hydration → daily quota exhausted (heavy screenshot testing + real traffic).
- Fixes applied now (NOT D1): `idx_horses_importance_browse` expression index on **Supabase** (CONCURRENTLY; browse now Index Scan, 1.36 ms) and **Turso** (now `USING INDEX`, LIMIT stops early); `migrations/0127` (10 NOCASE indexes) + `ANALYZE` applied on **Turso**.
- D1 remediation written: `/home/user/D1_0127_0128_MIGRATION_PLAN.md` (backup → apply 0127 → optional 0128 expression index → ANALYZE → verify gate). Needs owner approval; D1 untouched deliberately.
- Worker-tail logs unavailable (token 10405); exact probe error category unverifiable from sandbox.

## 2026-12-06 (late) — D1 quota proven: code 7500; remediation staged

- Hard error from D1 API: `code 7500 — "Your account has exceeded D1's free tier daily row read limit. Upgrade to a paid plan or wait until tomorrow (midnight UTC) to continue."` (observed ~11:10 UTC). No DDL possible until reset.
- Efficiency already in place elsewhere: importance expression index on Supabase (Index Scan @ 1.36 ms) + Turso (`SCAN ... USING INDEX`); 0127 indexes + ANALYZE on Turso.
- Staged for post-00:00 UTC: `/home/user/apply_d1_0127.py` — importance expression index FIRST (order: 0127 high-ROI first, stop-on-error, idempotent), then remaining 10 indexes + ANALYZE, then in-script verify (EXPLAIN "USING INDEX", probe) → then re-dispatch approved deploy to turn the gate green.
- Persian color_desc normalization (2026-12-06 17:21 UTC): 273 rows remapped on Turso + Supabase to canonical Latin catalog (`کهر→Bay` 130, `کرنگ→Chestnut` 88, `قره کهر→dk/ Bay` 16, `مشکی→Black` 14, `سمند→Dun` 10, `سفید→Grey` 7, `نیله→Grey` 5, `نیله ابرش→Grey` 2, `کرنگ سیر→dk/Ch` 1). Pre-image at `/home/user/color_normalize_preimage.json`; per-DB pre-counts were verified identical before the atomic CASE UPDATE; the 13 `registry_filter_counts` color facets were recomputed with `deleted_at IS NULL AND is_active=1` semantics at `2026-12-06T17:21:23Z`; post-update Turso≡Supabase on all 13 color facet rows (verified dict-equal; the earlier script "MISMATCH" print was an ordering artifact in my zip-compare, not data). `ابرش` (150) intentionally left unmapped — user decision 2026-12-06: keep raw (Grey-vs-Roan deferred to a color expert); D1 staged as `color_normalize_d1.sql` (run post-reset after sync_wave7_d1.py). New counts: Bay 29,533 · Grey 18,860 · Chestnut 16,787 · dk/ Bay 4,860 · Black 1,854 · Dun 980 · dk/Ch 476.

## 2026-12-06 (evening) — Smart-caching review + PR #2 (DRAFT, stellar-basalt-7 `perf/edge-cache-registry`)

- Measured: all `/api/*` `private, no-store` (HEAD→404, GET→200); editorial colo cache limited to `/api/content/posts`(300s)/comments(20s)/`/api/ai/status`(60s)/`/api/search/meta`(120s), anonymous-only, SWR+1800s stale, `Vary: Cookie`; zone Cache Rule bypasses `/api/*`; hashed donor assets (`/f/modern-horse/assets/*`) were `max-age=0, must-revalidate` (R131 only covers `/assets/*`); Hyperdrive `horse-registry-supabase` has `caching.disabled: true` (pool-only, limit 20).
- Proved invalidation primitive works: `public_meta_*` triggers bump `registry_public_meta_state.revision` on every horse/people mutation (273 color UPDATEs moved Turso `revision` 10587→10860; `payload_revision` lags by design → worker already treats stale payloads as live-read misses).
- Delivered on branch (DRAFT PR #2, CI pending, no merge/deploy): (1) `public/_headers` 1y immutable for `/f/modern-horse/assets/*`; (2) `src/db/registryRevisionCache.ts` — anonymous-GET edge cache for `/api/horses|/api/search|/api/registry/facets` keyed by revision+build (invalidation=key, never TTL; stores 200s without Set-Cookie; `private, max-age=60` to browser; colo hit releases request-scoped DB; Supabase fails open = zero behavior change today; engages on D1 post-catch-up); (3) 9 unit tests green; ADR `docs/decisions/registry-revision-edge-cache.md` with full out-of-scope list (Hyperdrive split binding needs owner sign-off; `/api/platform/meta` untouched; withdrawal contract preserved).
- Full-repo `tsc --noEmit` OOM-killed in sandbox; CI is the authority. First CI run failed (`src/worker.ts`: passed `Env` instead of `Env.DB` to `readRegistryRevision`) — fixed (`databaseEnv.DB`), amended, force-pushed (`b7b8d15`). Second run: **Typecheck+Tests+Build ✓, PG parity ✓, Atlas ✓** (runs 47699185107 / 47699178977). PR #2 is CI-green, still DRAFT, nothing merged/deployed.

## 2026-12-06 (late) — Horse-profile Overview UX rescue → PR #3 (DRAFT, `fix/horse-overview-layout`)

- User report + screenshot: sections (مسابقات Competitions / «در یک نگاه» At a glance — mistranslated as “matches”) squeezed/unusable on large desktop; nested scroll containers; dead void below the fold.
- Root cause: Overview tab used `Page fill` (fixed `lg:h-full`) + `xl:grid-cols-[250px_minmax(0,1fr)_262px] xl:grid-rows-[auto_minmax(0,1fr)] xl:overflow-hidden` + three inner `overflow-y-auto thin-scroll` columns.
- Fix: flowing page — grid 1-col → md 2-col → xl 12-col; identity rail (3, stretches rows 1–2); pedigree (6); trust+identifiers (3, self-start; 2-up below xl); competitions+at-a-glance (9, row 2; md:col-span-2). No fixed heights/nested scrolls; phone segmented switcher unchanged; Pedigree keeps `fill` app-screen.
- Verification: donor `vite build` ✓ (assets regenerated per repo convention); `validate-responsive-finish` ✓; `validate-mobile-ux-system` ✓; `validate-registry-mobile-view` ✓; local renders 1568×1003 / 1920×1080 / 390×844 (fa) ✓; live PIVOTAL (10120191) rendered via local static+API proxy ✓.
- PR #3 opened (DRAFT). CI GREEN (`47709543122` / `47709526439`). Nothing merged/deployed; production unchanged. Other fixed-height surfaces (Sport/Admin fill tabs, Registry rail) NOT changed; offered to user.

## 2026-12-06 (late-2) — Wipe-proofing the session

- Pushed vault `session-handoff/2026-12-06/` (RESUME.md + midnight D1 runbook artifacts verbatim + rollback pre-image + wave10 validated JSON) via contents API.
- BEFORE/AFTER horse-profile Overview screenshots uploaded to Drive folder `0AIGCTxKJtxWJUk9PVA`.
- Verified: PR #2 (`perf/edge-cache-registry`) and PR #3 (`fix/horse-overview-layout`) exist on origin with CI green; ADR in PR #2 branch; TODO/PROGRESS mirrored to vault + Drive.
- NOT durable: `/home/user/uploads/RogerAirs11-Creds.md` (secrets — user-side only), local node_modules/scratch clones (rebuildable).

## 2026-12-07 — D1 quota reset → full catch-up → production serving from D1; gate green

- Quota had reset (00:00 UTC). Indexes 1–10 built OK; index 11 blocked by **DB size cap** (`Exceeded maximum DB size`, Free tier 500 MB). 
- Remediation: dropped 8 redundant narrow-partial indexes I created earlier (old supersets cover the same shapes; worker hot paths use `deleted_at IS NULL [+ is_active=1]` + NOCASE equality). File 498.7→483.9 MB (~14.9 MB reclaimed; D1 shrinks on DROP INDEX).
- `sync_wave7_d1.py` first attempt failed on Wave 9A: `LIKE or GLOB pattern too complex` (D1 50-byte pattern cap from `apply_enrichment_parity.py` building parent-name `LIKE '%'||x||'%'`). Patched to `INSTR(...)>0` (semantics identical for substring, kills wildcard-injection edge case). Re-run: clean through Waves 7–10 (10,889 horse payloads; cum rows_read=137,631; rows_written=85,710) + false-homonym cleanup + ASB father + sex_code + 22 filter_counts (vis_sire=65284/vis_dam=60184).
- Parity vs Turso/Supabase: total=96540, active=91883, sire=65378, dam=60532, bothParents=59375, breed=90514, col=74002, chip=58076, sex=91210 — matches.
- 2b: `color_normalize_d1.sql` applied (0 Persian color rows remain; 13 color facets recomputed; file_size 489,107,456 B).
- `/api/health`: `database.active="d1"`, `failoverUsed:false` — D1 is PRIMARY serving again (Supabase remains the fallback).
- Approved deploy re-dispatched (`workflow_dispatch` SHA `4abd5e9e…` = current main): run **47803634521 → success**; `verify-public-release.py` passed (requires active=d1). Release gate green for v0.101.0.
- Notes: D1 headroom ~10.9 MB (466.4 MiB/500 MB) — growth-limited, not serving-limited; paid-plan decision deferred to before Wave 11. `ANALYZE` had consumed ~4.78M rows-read on 2026-12-07 (today) — D1 read budget effectively spent for the day.
- STILL PENDING user decisions: merge PRs #2 (caching) & #3 (horse-profile UX) — CI green, no merge/deploy without approval; D1 paid plan before Wave 11; placeholder birth_date go-ahead; Hyperdrive split-binding (needs sign-off); `ابرش` (150 rows) stays raw.
