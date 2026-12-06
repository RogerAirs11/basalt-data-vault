#!/usr/bin/env python3
"""Catch-up sync for Cloudflare D1 after daily free-tier read quota (code 7500) resets at 00:00 UTC.
Run /home/user/apply_d1_0127.py FIRST (importance expression index + 0127 search indexes + ANALYZE).
1) Cleans confirmed false homonym parent links from Waves 2-6; applies the pending ASB father (10106249 -> 10120191).
2) Applies Waves 7, 8 (internal + Wayback), 9A, 9B, 9C, 9D and 10 SQL batches in idempotent 40-stmt chunks
   WITHOUT repeating full-table state/facet scans after every wave (keeps total D1 row reads well
   inside the 5,000,000/day free-tier cap).
3) Applies sex_code normalization from sex_desc and dam roles.
4) Refreshes the 22 registry_filter_counts rows (is_active=1 semantics) so counts match Turso/Supabase exactly.
5) Runs ONE final state/facet/filter-count + deduplicated incremental FTS5/trigram sync and verifies D1 parity.
"""
import json
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/home/user")
from apply_enrichment_parity import build_sqlite_state_sync, build_sql_batches

CREDS_PATH = "/home/user/uploads/RogerAirs11-Creds.md"
D1_URL = "https://api.cloudflare.com/client/v4/accounts/d75bc9215eaa1c0fc53b7f716195fdfc/d1/database/f527d88f-c274-4a11-8d17-37dc43ba9027/query"

BUNDLES = [
    "/home/user/wave7_blup_validated.json",
    "/home/user/wave8_internal_validated.json",
    "/home/user/wave8_wb_validated.json",
    "/home/user/wave9a_internal_validated.json",
    "/home/user/wave9b_iran_validated.json",
    "/home/user/wave9c_wb_validated.json",
    "/home/user/wave9d_internal_icsb_validated.json",
    "/home/user/wave10_beta_validated.json",
]

CONFIRMED_BAD_FIDS = [
    27037, 29794, 34994, 40472, 500148, 800182, 800291, 10001674,
    10001950, 10015230, 10022806, 10026824, 10103475, 10120736, 10121146,
]
CONFIRMED_BAD_MIDS = [
    27612, 29794, 30051, 100651, 101652, 200112, 200492, 200751, 600762,
    602810, 800082, 800182, 10001249, 10001482, 10001911, 10002901, 10013581,
    10014731, 10019297, 10019963, 10020748, 10021117, 10022851, 10102694,
    10105098, 10120324,
]

TOTAL_ROWS_READ = 0
TOTAL_ROWS_WRITTEN = 0


def d1_exec(cf_tok: str, sql: str, timeout: int = 60):
    global TOTAL_ROWS_READ, TOTAL_ROWS_WRITTEN
    req = urllib.request.Request(
        D1_URL,
        headers={"Authorization": f"Bearer {cf_tok}", "Content-Type": "application/json"},
        method="POST",
        data=json.dumps({"sql": sql}).encode(),
    )
    try:
        resp = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"D1 HTTP {e.code}: {body[:300]}") from e
    for r in resp.get("result", []):
        m = r.get("meta") or {}
        TOTAL_ROWS_READ += int(m.get("rows_read", 0))
        TOTAL_ROWS_WRITTEN += int(m.get("rows_written", 0))
    return resp["result"]


def main():
    cf_tok = re.search(r"cfat_[A-Za-z0-9_-]+", open(CREDS_PATH).read()).group(0)
    try:
        d1_exec(cf_tok, "SELECT COUNT(*) c FROM horses WHERE deleted_at IS NULL AND is_active=1;")
    except Exception as e:
        print("D1 still rate-limited or unreachable:", e)
        sys.exit(1)

    f_csv = ",".join(map(str, CONFIRMED_BAD_FIDS))
    m_csv = ",".join(map(str, CONFIRMED_BAD_MIDS))
    cleanup_stmts = [
        f"UPDATE horses SET father_id=NULL WHERE id IN ({f_csv})",
        f"UPDATE horses SET mother_id=NULL WHERE id IN ({m_csv})",
        "UPDATE horses SET father_id=10120191 WHERE id=10106249 AND father_id IS NULL AND deleted_at IS NULL",
        f"DELETE FROM horse_public_source_details WHERE field='father_id' AND horse_id IN ({f_csv})",
        f"DELETE FROM horse_public_source_details WHERE field='mother_id' AND horse_id IN ({m_csv})",
        f"UPDATE horse_search_source SET father_name='' WHERE horse_id IN ({f_csv})",
        f"UPDATE horse_search_source SET mother_name='' WHERE horse_id IN ({m_csv})",
    ]
    d1_exec(cf_tok, ";\n".join(cleanup_stmts) + ";")
    print("D1 false-homonym cleanup applied.")

    all_changed_ids = set(CONFIRMED_BAD_FIDS) | set(CONFIRMED_BAD_MIDS)
    for bundle_path in BUNDLES:
        bundle = json.load(open(bundle_path, encoding="utf-8"))
        updates = bundle["updates"]
        stmts = build_sql_batches(updates, "sqlite")
        for u in updates:
            if any(k in u["fields"] for k in ("breed_desc", "microchip_no", "father_id", "mother_id")):
                all_changed_ids.add(int(u["horse_id"]))
        for i in range(0, len(stmts), 40):
            d1_exec(cf_tok, ";\n".join(stmts[i:i + 40]) + ";")
        print(f"Applied {bundle_path} ({len(updates)} horses, {len(stmts)} stmts) | cum rows_read={TOTAL_ROWS_READ:,}, rows_written={TOTAL_ROWS_WRITTEN:,}")

    sex_stmts = [
        "UPDATE horses SET sex_code='1' WHERE deleted_at IS NULL AND COALESCE(TRIM(sex_code),'') IN ('','0') AND sex_desc IN ('Colt','Stallion','نریان')",
        "UPDATE horses SET sex_code='2' WHERE deleted_at IS NULL AND COALESCE(TRIM(sex_code),'') IN ('','0') AND sex_desc IN ('Filly','Mare','مادیان')",
        (
            "UPDATE horses SET sex_code='2' "
            "WHERE deleted_at IS NULL AND is_active=1 AND COALESCE(TRIM(sex_code),'') IN ('','0') "
            "AND EXISTS(SELECT 1 FROM horses c WHERE c.deleted_at IS NULL AND c.is_active=1 AND c.mother_id=horses.id) "
            "AND NOT EXISTS(SELECT 1 FROM horses c WHERE c.deleted_at IS NULL AND c.is_active=1 AND c.father_id=horses.id)"
        ),
    ]
    d1_exec(cf_tok, ";\n".join(sex_stmts) + ";", timeout=90)
    print("D1 sex_code normalization applied.")

    # Refresh the 22 registry_filter_counts rows that encode is_active=1 semantics
    # (same semantics as the Turso/Supabase refresh of 2026-12-06).
    agg = d1_exec(cf_tok, """SELECT
      SUM(CASE WHEN is_active=1 THEN 1 ELSE 0 END) AS active_tot,
      SUM(CASE WHEN is_active=1 AND is_dead=0 THEN 1 ELSE 0 END) AS lc_active,
      SUM(CASE WHEN is_active=1 AND is_dead=1 THEN 1 ELSE 0 END) AS lc_dead,
      SUM(CASE WHEN is_active=0 AND is_dead=0 THEN 1 ELSE 0 END) AS lc_inactive,
      SUM(CASE WHEN is_active=1 AND is_imported=1 THEN 1 ELSE 0 END) AS imp1,
      SUM(CASE WHEN is_active=1 AND is_sport=1 THEN 1 ELSE 0 END) AS sport1,
      SUM(CASE WHEN is_active=1 AND is_stallion=1 THEN 1 ELSE 0 END) AS stal1,
      SUM(CASE WHEN is_active=1 AND has_sport_card=1 THEN 1 ELSE 0 END) AS sc1,
      SUM(CASE WHEN is_active=1 AND father_id IS NOT NULL AND EXISTS(SELECT 1 FROM horses s WHERE s.id=horses.father_id AND s.deleted_at IS NULL AND s.is_active=1) THEN 1 ELSE 0 END) AS vis_sire,
      SUM(CASE WHEN is_active=1 AND mother_id IS NOT NULL AND EXISTS(SELECT 1 FROM horses m WHERE m.id=horses.mother_id AND m.deleted_at IS NULL AND m.is_active=1) THEN 1 ELSE 0 END) AS vis_dam
    FROM horses WHERE deleted_at IS NULL""", timeout=120)[0]["results"][0]
    sex_rows = d1_exec(cf_tok, "SELECT sex_desc, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND sex_desc IS NOT NULL AND TRIM(sex_desc)<>'' GROUP BY sex_desc")[0]["results"]
    tot = int(agg["active_tot"])
    pairs = [
        ("lifecycle","active",int(agg["lc_active"])),("lifecycle","deceased",int(agg["lc_dead"])),("lifecycle","inactive",int(agg["lc_inactive"])),
        ("isImported","1",int(agg["imp1"])),("isImported","0",tot-int(agg["imp1"])),
        ("isSport","1",int(agg["sport1"])),("isSport","0",tot-int(agg["sport1"])),
        ("isStallion","1",int(agg["stal1"])),("isStallion","0",tot-int(agg["stal1"])),
        ("hasSportCard","1",int(agg["sc1"])),("hasSportCard","0",tot-int(agg["sc1"])),
        ("hasSire","1",int(agg["vis_sire"])),("hasSire","0",tot-int(agg["vis_sire"])),
        ("hasDam","1",int(agg["vis_dam"])),("hasDam","0",tot-int(agg["vis_dam"])),
    ]
    for r in sex_rows:
        pairs.append(("sex", r["sex_desc"], int(r["c"])))
    fc_refresh = ";\n".join(
        f"UPDATE registry_filter_counts SET count_value={cnt} WHERE filter_key='{k}' AND filter_value='{v}'" for k, v, cnt in pairs
    )
    d1_exec(cf_tok, fc_refresh + ";", timeout=120)
    print(f"D1 registry_filter_counts refreshed: {len(pairs)} rows (vis_sire={agg['vis_sire']}, vis_dam={agg['vis_dam']})")

    # Single final state + facet + filter_counts + targeted FTS5/trigram sync
    q = ";\n".join([
        "SELECT COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND father_id IS NOT NULL AND mother_id IS NOT NULL",
        "SELECT COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND father_id IS NOT NULL",
        "SELECT COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND mother_id IS NOT NULL",
        "SELECT breed_desc AS v, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND breed_desc IS NOT NULL AND TRIM(breed_desc) NOT IN ('','----') GROUP BY breed_desc ORDER BY c DESC",
        "SELECT color_desc AS v, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND color_desc IS NOT NULL AND TRIM(color_desc) NOT IN ('','----') GROUP BY color_desc ORDER BY c DESC",
        "SELECT (birth_year/10)*10 AS v, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND birth_year BETWEEN 1850 AND 2029 GROUP BY (birth_year/10)*10 ORDER BY v DESC",
        "SELECT revision, payload_json FROM registry_public_meta_state WHERE id=1",
        "SELECT revision, payload_json FROM registry_public_facet_state WHERE id=1",
    ])
    res = d1_exec(cf_tok, q, timeout=90)
    both_cnt = int(res[0]["results"][0]["c"])
    sire_cnt = int(res[1]["results"][0]["c"])
    dam_cnt = int(res[2]["results"][0]["c"])
    breeds = [{"count": int(r["c"]), "value": r["v"]} for r in res[3]["results"]]
    colors = [{"count": int(r["c"]), "value": r["v"]} for r in res[4]["results"]]
    decades = [{"count": int(r["c"]), "value": int(r["v"])} for r in res[5]["results"]]
    m_row = res[6]["results"][0]
    f_row = res[7]["results"][0]

    fc_stmts = build_sqlite_state_sync(
        both_cnt, sire_cnt, dam_cnt, breeds, colors, decades,
        int(m_row["revision"]), json.loads(m_row["payload_json"]),
        int(f_row["revision"]), json.loads(f_row["payload_json"]),
        full_rebuild=False,
    )
    changed_ids = sorted(map(str, all_changed_ids))
    for k in range(0, len(changed_ids), 200):
        id_csv = ",".join(changed_ids[k:k + 200])
        fc_stmts.append(f"DELETE FROM horse_search_fts WHERE rowid IN ({id_csv})")
        fc_stmts.append(
            "INSERT INTO horse_search_fts(rowid, name_latin, name_native, identifiers, owners, breeders, father_name, mother_name, places, breed, all_text) "
            f"SELECT horse_id, name_latin, name_native, identifiers, owners, breeders, father_name, mother_name, places, breed, all_text FROM horse_search_source WHERE horse_id IN ({id_csv})"
        )
        fc_stmts.append(f"DELETE FROM horse_search_trigram WHERE rowid IN ({id_csv})")
        fc_stmts.append(
            f"INSERT INTO horse_search_trigram(rowid, all_text) SELECT horse_id, all_text FROM horse_search_source WHERE horse_id IN ({id_csv})"
        )
    for j in range(0, len(fc_stmts), 25):
        d1_exec(cf_tok, ";\n".join(fc_stmts[j:j + 25]) + ";", timeout=90)

    parity = d1_exec(cf_tok, (
        "SELECT COUNT(*) total_horses, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 THEN 1 ELSE 0 END) active_horses, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND father_id IS NOT NULL THEN 1 ELSE 0 END) active_sire, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND mother_id IS NOT NULL THEN 1 ELSE 0 END) active_dam, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND father_id IS NOT NULL AND mother_id IS NOT NULL THEN 1 ELSE 0 END) active_both, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND birth_year > 1920 THEN 1 ELSE 0 END) active_by, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND COALESCE(TRIM(breed_desc),'') NOT IN ('','---','----','EMPTY') THEN 1 ELSE 0 END) active_breed, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND COALESCE(TRIM(color_desc),'') NOT IN ('','---','----','0') THEN 1 ELSE 0 END) active_col, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND microchip_no IS NOT NULL AND TRIM(microchip_no) NOT IN ('','0') THEN 1 ELSE 0 END) active_chip, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND COALESCE(TRIM(sex_code),'') NOT IN ('','0') THEN 1 ELSE 0 END) active_sex "
        "FROM horses"
    ))[0]["results"][0]
    print(f"D1 post-catchup parity (cum rows_read={TOTAL_ROWS_READ:,}, rows_written={TOTAL_ROWS_WRITTEN:,}):", parity)


if __name__ == "__main__":
    main()
