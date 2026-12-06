# D1 unhealthy — root cause, evidence, and the approved-migration plan

Date: 2026-12-06 · author: agent · status: **D1 serves reads via Turso/SB parity; Worker on Supabase failover since ~13:43 Tehran**

## TL;DR

The worker is **not** failing on a code bug, data mismatch, or bad migration. The D1
completeness probe **passes completely via the management API** (all 10 invariant values match).
From the **Worker**, D1 reads are being rejected — consistent with the **free-tier D1 daily
row-read quota (error 7500)** being exhausted. The `sort=importance` browse does
`SCAN horses + USE TEMP B-TREE FOR ORDER BY` over ~91,883 non-deleted rows **per 100-row page**
(~0.7–1.5M `rows_read` per full 8-page hydration). A day of screenshot testing + deploy probes
+ real traffic ate the daily budget. The post-release gate fails closed, which is correct.

## Evidence

- Live `/api/health` (since ~13:43 Tehran): `database.active = "supabase"`, `failoverUsed: true`,
  primary `d1`, fallback `supabase`. `sourceFingerprint: 4abd5e9e…` (frontend deploy IS live).
- D1 via REST API (token cfat_…, account `d75bc9215eaa1c0fc53b7f716195fdfc`):
  - `probe()` result equals every `assertCompleteDataset` invariant:
    horse_count 91,883 · source_sha256 `36fea1dc…` · `import_status=complete` ·
    `filter_counts=412` · `canonical_revision=0` · `analytics_stale=0` ·
    `analytics_source_revision=sha256:6127041eb…` · `registry-overview` snapshot revision matches ·
    `filter_revision_min == filter_revision_max == sha256:6127041eb…`.
  - `SELECT 1` → `[{"ok":1}]`; `SELECT COUNT(*)` → 96,540, `sql_duration_ms` 11.5.
- `EXPLAIN QUERY PLAN` (D1 API, ~0 row reads) on the importance browse shows
  `SCAN h` + `USE TEMP B-TREE FOR ORDER BY` — unindexable computed CASE sort → full scan per page.
- Worker logs would show `Database primary health probe failed; errorType: <quota/7500>` —
  the `wrangler tail` API is not available for this token (`10405 Method not allowed`), so the
  exact error category cannot be captured from here. Next approved deploy's gate will confirm.
- Supabase and Turso now both index the importance expression:
  - **Supabase** `idx_horses_importance_browse ON (CASE…END) DESC, id ASC WHERE deleted_at IS NULL`
    (CREATE INDEX CONCURRENTLY, validated): browse = **Index Scan**, 1.36 ms, zero sort.
  - **Turso** `idx_horses_importance_browse` (expression index): `SCAN … USING INDEX idx_horses_importance_browse`
    — LIMIT/OFFSET now stops early instead of sorting 91,883 rows per page.
  These eliminate the dominant D1 quota burner once applied there.

## What I already did (no D1 writes)

- Applied `migrations/0127_search_and_browse_indexes.sql` (10 indexes) + `ANALYZE horses` **on Turso**.
- Created `idx_horses_importance_browse` **on Supabase and Turso** (evidence above).
- Stopped live-API hammering from tooling; no worker deploys since the diagnosis.
- Frontend deploy `47656551886` uploaded successfully (version `23fa9e20…`); only the
  post-release assertion failed (`active == 'd1'`), nothing was rolled back.

## Proposed D1 migration plan (requires OWNER approval + backup — do NOT run ad hoc)

1. **Backup** (via wrangler with CLOUDFLARE_API_TOKEN or CF dashboard):
   `npx wrangler d1 export horse-registry --remote --output backups/d1-pre-0127-<ts>.sql`
2. **Apply pending 0127**: `npm run db:migrate:remote` (applies `0127_search_and_browse_indexes.sql`
   — 10 NOCASE/birth_year indexes). Requires the same owner approval as deploys.
3. **Optional 0128** (new file, only after CI parity gate is verified to translate it —
   the SQLite→Postgres translator must handle parenthesized expression indexes):
   ```sql
   CREATE INDEX IF NOT EXISTS idx_horses_importance_browse
     ON horses((CASE WHEN profile_image_url IS NOT NULL THEN 64 ELSE 0 END
       + CASE WHEN description IS NOT NULL AND description <> '' THEN 32 ELSE 0 END
       + CASE WHEN is_stallion = 1 THEN 16 ELSE 0 END
       + CASE WHEN has_sport_card = 1 THEN 8 ELSE 0 END
       + CASE WHEN is_sport = 1 THEN 4 ELSE 0 END
       + CASE WHEN is_imported = 1 THEN 2 ELSE 0 END
       + CASE WHEN register_no IS NOT NULL AND register_no <> '' THEN 1 ELSE 0 END) DESC,
       id ASC)
     WHERE deleted_at IS NULL;
   ```
   (Verified working on Turso & Supabase; D1 is SQLite ≥ 3.9 and supports expression indexes.)
4. `ANALYZE horses;` on D1.
5. **Verify**: probe query (see above, REST API) returns all invariants; then
   `curl /api/health` → expect `active: "d1"`, `failoverUsed: false`; re-dispatch deploy
   `workflow_dispatch` of the already-approved SHA to make the gate green end-to-end.
6. Rollback if anything misbehaves: `DROP INDEX IF EXISTS <name>` per index; indexes only — no
   data touched. Backup restore not needed for index-only changes.

## Expected effect

- D1 daily rows_read for browse/search drops from ~0.7–1.5M per hydration to a few thousand.
- Failover clears automatically on the first successful probe after D1 is no longer quota-bound.
- No code changes required; frontend hydration unchanged.

## Notes / non-actions (deliberate)

- Did **not** touch `dvwcbdguxutydwljebsc`, Hyperdrive config, or `assertCompleteDataset` thresholds.
- Did **not** apply any schema to D1 — migration plan only.
- Frontend deploy gate NOT bypassed; a new deploy will re-verify and pass once D1 probe succeeds.
- Local preview tooling removed; no further automated hits to the live API from this workspace.
