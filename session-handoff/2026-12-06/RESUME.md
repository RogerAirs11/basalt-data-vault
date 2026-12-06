# SESSION RESUME — modern frontend + D1 catch-up (written 2026-12-06, Europe/… user in Amsterdam; prod region UTC)

**If the sandbox/session is wiped: read this file first.** Secrets are NOT here — they live in the user's local
`RogerAirs11-Creds.md` (GitHub, Cloudflare `cfat_…`, Supabase, Turso). Everything below except secrets is reproducible
from the GitHub repos + this handoff bundle.

## 0. System map (what exists, where)
- **Donor app (Modern):** repo `RogerAirs11/stellar-basalt-7` ("stellar-basalt-7") — the deployed site.
  - Live: https://equine-registry-live.rogerfires10.workers.dev (Cloudflare Workers, no custom domain for this app)
  - `ara8.ir` zone on the same account routes to worker `royesh` — DIFFERENT app, do not touch.
  - Serving: Supabase (`active:"supabase"`), v0.101.0 (fingerprint `4abd5e9e252fdf3cf4957369e60882f9cbddfc5a`). D1 is primary-by-config but quota-blocked since 2026-12-05 (HTTP 7500, free tier).
- **Vault (data ops + docs):** repo `RogerAirs11/basalt-data-vault` — TODO.md, PROGRESS.md, CSVs, wave pipelines.
- **Drive folder** `basalt-data-vault/` (id `0AIGCTxKJtxWJUk9PVA`) — TODO.md/PROGRESS.md mirrors + backup JSONs + handoff screenshots.
- **This handoff bundle in the vault** `session-handoff/2026-12-06/`: this file + the midnight D1 runbook artifacts.

## 1. Open PRs (both DRAFT, CI green, NOTHING merged/deployed)
- **PR #2** `perf/edge-cache-registry` — revision-keyed edge cache for anonymous registry reads (`/api/horses`, `/api/search`, `/api/registry/facets`) + 1y immutable cache for `/f/modern-horse/assets/*`. Key = URL + `registry_public_meta_state.revision` + `PLATFORM_APPLICATION_VERSION`; invalidation = key change (mutation triggers bump revision), never TTL. Fail-open: inert on Supabase; engages on D1/Turso. ADR: `docs/decisions/registry-revision-edge-cache.md`. CI green (`47699185107`, `47699178977`) after fixing `Env.DB` vs `Env` arg. Byte-identical behavior today by construction.
- **PR #3** `fix/horse-overview-layout` — horse-profile Overview tab: removed fixed-height `lg:h-full` app-screen + `xl:overflow-hidden` 12-col grid with hard 250px/262px rails + 3 nested `overflow-y-auto thin-scroll` columns (the "squeezed sections" complaint: مسابقات Competitions + «در یک نگاه» At a glance unusable on large desktops). Now: flowing page (1→2→12-col; identity rail 3 stretch rows 1–2; pedigree 6; trust/identifiers 3 self-start 2-up below xl; competitions+glance 9 on row 2). Built assets regenerated (repo convention). Phone segmented switcher unchanged; Pedigree keeps `fill`. CI green (`47709543122`, `47709526439`).
- Deploy path: approved pipeline only (`workflow_dispatch` SHA `4abd5e9e…`, approval var already set); release gate fail-closed on `active:'d1'` until midnight runbook passes. Merge both PRs only with user approval; deploy AFTER the D1 catch-up.

## 2. Midnight D1 runbook (00:00 UTC = 03:30 Asia/Tehran, quota resets)
Run IN ORDER from a machine with the creds file:
1. `python3 apply_d1_0127.py` — importance expression index FIRST, then the ten `0127` NOCASE/birth_year indexes + `ANALYZE`. Idempotent; stops cleanly on quota errors.
2. `python3 sync_wave7_d1.py` — now includes Wave 10 + ASB father `10106249→10120191` + 22 `registry_filter_counts` refresh + Waves 7–10 in one pass.
2b. Apply `color_normalize_d1.sql` to D1 (Persian→Latin `color_desc` remap + color-facet recompute; Turso+Supabase already done 2026-12-06; `color_normalize_preimage.json` = rollback pre-image, Turso `revision` 10587→10860).
3. `curl -s -H 'User-Agent: Mozilla/5.0' https://equine-registry-live.rogerfires10.workers.dev/api/health` → expect `active=d1`, `failoverUsed:false`.
4. Re-dispatch approved deploy `4abd5e9e…` (workflow_dispatch) to turn the release gate green.
5. D1 paid-plan decision — user will decide AFTER catch-up (free tier inadequate; options: paid plan vs reads→Turso).
Also still pending: user go-ahead on two placeholder `birth_date` clusters (nothing applied); Hyperdrive caching-split binding + donor-SPA client staleTime (deferred, see ADR §4); Wave 11 backlog.

## 3. Verification results to not re-derive
- Donor `vite build` ✓; `tools/validate-responsive-finish.mjs` ✓; `tools/validate-mobile-ux-system.mjs` ✓ (needs root `typescript` installed); `tools/validate-registry-mobile-view.mjs` ✓.
- Full-repo `tsc --noEmit` OOM-killed locally — CI is the authority.
- PR screenshots (before/after) are in the Drive folder; new fixed layout also rendered at 1920×1080 and phone 390×844 (fa).
- Live health (2026-12-06 22:10 UTC): `applicationVersion:0.101.0`, `horseRows:91883`, `database.active:"supabase"`, `failoverUsed:true`.

## 4. Gotchas / environment facts
- Sandbox `/tmp` does NOT persist across turns; `/home/user` does (workspace snapshot, best effort).
- GitHub Actions runners have direct access to `.ir` hosts; E2B sandbox egress does not (TLS drop) — use vault GHA or `fetch_page`.
- Hyperdrive `horse-registry-supabase` has caching DISABLED (pool-only, limit 20) by design (read-your-writes); do not enable without owner sign-off (see ADR).
- R132: anonymous `/api/*` must not gain `Set-Cookie`; browsers get `private, max-age=60`; only 200 responses without Set-Cookie are edge-stored.
- `verify-public-release.py` invariants must hold; never overwrite `breed_desc='legally Imported'`; no destructive change without backup (pre-image pattern).
- Credentials file also contains Cloudflare R2 S3 keys (unused by the app; leave alone).

## 5. File inventory of this bundle (vault `session-handoff/2026-12-06/`)
RESUME.md (this) · D1_0127_0128_MIGRATION_PLAN.md · apply_d1_0127.py · sync_wave7_d1.py · color_normalize_d1.sql · normalize_persian_colors.py · color_normalize_preimage.json (rollback) · wave10_beta_validated.json
