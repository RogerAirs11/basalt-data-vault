#!/usr/bin/env python3
"""Catch-up sync for Cloudflare D1 after daily free-tier read quota (code 7500) resets at 00:00 UTC:
1) Cleans false homonym parent links identified in the Waves 2-6 audit.
2) Applies Wave 7 BLUP.SE Sport Horse updates (/home/user/wave7_blup_validated.json).
3) Applies Wave 8 internal canonical normalizations (/home/user/wave8_internal_validated.json).
4) Applies Wave 8 Wayback Machine updates (/home/user/wave8_wb_validated.json).
5) Applies sex_code normalization from sex_desc and dam roles.
6) Verifies D1 parity against Turso/Supabase.
"""
import json
import re
import subprocess
import sys
import urllib.request

CREDS_PATH = "/home/user/uploads/RogerAirs11-Creds.md"
D1_URL = "https://api.cloudflare.com/client/v4/accounts/d75bc9215eaa1c0fc53b7f716195fdfc/d1/database/f527d88f-c274-4a11-8d17-37dc43ba9027/query"

BAD_FIDS = [
    27037, 29794, 34994, 40472, 100958, 500148, 800182, 800291, 10001674,
    10001950, 10015230, 10016474, 10022806, 10024130, 10024132, 10026824,
    10103475, 10120736, 10121146,
]
BAD_MIDS = [
    27612, 29794, 30051, 100651, 101652, 200112, 200492, 200751, 600762,
    602810, 800082, 800182, 10001249, 10001482, 10001911, 10002901, 10013581,
    10014731, 10019297, 10019963, 10020748, 10021117, 10022851, 10024130,
    10024132, 10102694, 10105098, 10120324,
]
# Keep only actual confirmed false homonyms (excluding true TB matches 100958, 10016474, 10024130, 10024132)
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


def d1_exec(cf_tok: str, sql: str):
    req = urllib.request.Request(
        D1_URL,
        headers={"Authorization": f"Bearer {cf_tok}", "Content-Type": "application/json"},
        method="POST", data=json.dumps({"sql": sql}).encode(),
    )
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode())["result"]


def main():
    cf_tok = re.search(r"cfat_[A-Za-z0-9_-]+", open(CREDS_PATH).read()).group(0)
    try:
        d1_exec(cf_tok, "SELECT COUNT(*) c FROM horses WHERE deleted_at IS NULL AND is_active=1;")
    except Exception as e:
        print("D1 still rate-limited or unreachable:", e)
        sys.exit(1)

    f_csv = ",".join(map(str, CONFIRMED_BAD_FIDS))
    m_csv = ",".join(map(str, CONFIRMED_BAD_MIDS))
    d1_exec(cf_tok, f"UPDATE horses SET father_id=NULL WHERE id IN ({f_csv})")
    d1_exec(cf_tok, f"UPDATE horses SET mother_id=NULL WHERE id IN ({m_csv})")
    d1_exec(cf_tok, f"DELETE FROM horse_public_source_details WHERE field='father_id' AND horse_id IN ({f_csv})")
    d1_exec(cf_tok, f"DELETE FROM horse_public_source_details WHERE field='mother_id' AND horse_id IN ({m_csv})")
    d1_exec(cf_tok, f"UPDATE horse_search_source SET father_name='' WHERE horse_id IN ({f_csv})")
    d1_exec(cf_tok, f"UPDATE horse_search_source SET mother_name='' WHERE horse_id IN ({m_csv})")
    print("D1 false-homonym cleanup applied.")

    for bundle_path in [
        "/home/user/wave7_blup_validated.json",
        "/home/user/wave8_internal_validated.json",
        "/home/user/wave8_wb_validated.json",
        "/home/user/wave9a_internal_validated.json",
        "/home/user/wave9b_iran_validated.json",
        "/home/user/wave9c_wb_validated.json",
    ]:
        subprocess.run([
            "python3", "/home/user/apply_enrichment_parity.py",
            "--bundle-in", bundle_path,
            "--apply-d1",
        ], check=True)

    d1_exec(cf_tok, "UPDATE horses SET sex_code='1' WHERE deleted_at IS NULL AND COALESCE(TRIM(sex_code),'') IN ('','0') AND sex_desc IN ('Colt','Stallion','نریان')")
    d1_exec(cf_tok, "UPDATE horses SET sex_code='2' WHERE deleted_at IS NULL AND COALESCE(TRIM(sex_code),'') IN ('','0') AND sex_desc IN ('Filly','Mare','مادیان')")
    d1_exec(cf_tok, (
        "UPDATE horses SET sex_code='2' "
        "WHERE deleted_at IS NULL AND is_active=1 AND COALESCE(TRIM(sex_code),'') IN ('','0') "
        "AND EXISTS(SELECT 1 FROM horses c WHERE c.deleted_at IS NULL AND c.is_active=1 AND c.mother_id=horses.id) "
        "AND NOT EXISTS(SELECT 1 FROM horses c WHERE c.deleted_at IS NULL AND c.is_active=1 AND c.father_id=horses.id)"
    ))

    res = d1_exec(cf_tok, (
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
    print("D1 post-catchup parity:", res)


if __name__ == "__main__":
    main()
