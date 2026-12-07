# SESSION RESUME — post-D1-catch-up state (updated 2026-12-07 11:00 UTC)

**If the sandbox/session is wiped, read this first.** Secrets live only in the user's local `RogerAirs11-Creds.md`
(GitHub, Cloudflare `cfat_…`, Supabase, Turso). Everything below is reproducible from GitHub + this vault bundle.

## Current production state (verified 2026-12-07)
- Live: https://equine-registry-live.rogerfires10.workers.dev — v0.101.0, fingerprint `4abd5e9e252fdf3cf4957369e60882f9cbddfc5a`
- `/api/health`: `ok:true`, **`database: { primary:'d1', active:'d1', failoverUsed:false }`** — D1 serving, Supabase standby.
- Release gate: **GREEN** (deploy run `47803634521`, 2026-12-07 10:47 UTC, success).
- D1 `horse-registry` (`f527d88f-c274-4a11-8d17-37dc43ba9027`): fully caught up (Waves 7–10, ASB father, sex_code, color remap, 22 filter_counts, parity ≡ Turso/Supabase: active=91883, bothParents=59375). **466.4 MiB / 500 MB Free cap — headroom ~10.9 MB.**
- `androidx` indexes: `idx_horses_importance_browse` present (the quota-bomb fix). The 8 redundant narrow-partial indexes I created were dropped 2026-12-07 (old `*_sort`/`*_filter` cover the same shapes). Do NOT create `idx_horses_active_import_nocase` (covered).

## Open work (needs owner decision)
1. **PRs #2 (caching) and #3 (horse-profile UX rescue)** — both DRAFT, CI green, unmerged. Merge = owner call; deploy after merge via approved pipeline. PR #3 ships without deploy = no user benefit until released.
2. **D1 paid plan before Wave 11** (Growth will not fit in ~11 MB): recommend Workers Paid $5/mo (10 GB/DB, 25B reads/mo). Alternative: reads→Turso (engineering). Owner decision.
3. Placeholder `birth_date` clusters — awaiting user go-ahead, nothing applied.
4. `ابرش` (150 rows) stays raw (user decision 2026-12-06).
5. Hyperdrive caching split binding + donor-SPA client staleTime — deferred, need owner sign-off (see PR #2 ADR §4).
6. `Cloudflare-MotherSoraka.md` in the Drive vault folder (2026-12-05) — possibly secrets next to data; owner should review.
7. Drive has stale duplicate TODO/PROGRESS/sync_wave7 copies from 2026-12-04/05; owner may want trashed.

## Midnight/quota operational notes (learned the hard way)
- D1 Free: 5M rows-read/day (resets 00:00 UTC), 500 MB/DB. `CREATE INDEX` counts as reads; `ANALYZE` on 96k horses ≈ **4.78M rows-read** — effectively spends the daily budget. Avoid ANALYZE on Free tier.
- SQL errors `code 7500` are overloaded: "daily row read limit" AND "Exceeded maximum DB size" AND "LIKE/GLOB pattern too complex" (50-byte pattern cap). Diagnose, don't blindly retry.
- `DROP INDEX` actually shrinks the D1 file (freelist reclaimed).
- D1 REST (`query` endpoint) supports most SQL except `PRAGMA` (SQLITE_AUTH) and `dbstat` (no such table).
- `LIKE '%' || x || '%'` with x > ~48 bytes fails; use `INSTR(col, x) > 0` (already patched in `apply_enrichment_parity.py` — keep it patched).
- `sync_wave7_d1.py` + `apply_d1_0127.py` are idempotent (CASE-guarded); safe to re-run.

## Wave 11 backlog / not started
- New waves, D1 capacity planning (paid plan or size pruning), Turso-vs-D1 long-term serving decision, and the deferred caching follow-ups.

