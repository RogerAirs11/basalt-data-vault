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
