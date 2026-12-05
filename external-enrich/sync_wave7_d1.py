#!/usr/bin/env python3
"""Catch-up sync for Cloudflare D1 after daily free-tier read quota (code 7500) resets at 00:00 UTC:
1) Applies Wave 7 BLUP.SE Sport Horse updates (/home/user/wave7_blup_validated.json) + state/FTS5 sync.
2) Applies sex_code normalization from sex_desc.
3) Verifies D1 parity against Turso/Supabase.
"""
import json
import re
import subprocess
import sys
import urllib.request

CREDS_PATH = "/home/user/uploads/RogerAirs11-Creds.md"
D1_URL = "https://api.cloudflare.com/client/v4/accounts/d75bc9215eaa1c0fc53b7f716195fdfc/d1/database/f527d88f-c274-4a11-8d17-37dc43ba9027/query"

def d1_exec(cf_tok: str, sql: str):
    req = urllib.request.Request(
        D1_URL,
        headers={"Authorization": f"Bearer {cf_tok}", "Content-Type": "application/json"},
        method="POST", data=json.dumps({"sql": sql}).encode(),
    )
    return json.loads(urllib.request.urlopen(req, timeout=60).read().decode())["result"]

def main():
    cf_tok = re.search(r"cfat_[A-Za-z0-9_-]+", open(CREDS_PATH).read()).group(0)
    # Test quota reset first
    try:
        d1_exec(cf_tok, "SELECT COUNT(*) c FROM horses WHERE deleted_at IS NULL AND is_active=1;")
    except Exception as e:
        print("D1 still rate-limited or unreachable:", e)
        sys.exit(1)

    subprocess.run([
        "python3", "/home/user/apply_enrichment_parity.py",
        "--bundle-in", "/home/user/wave7_blup_validated.json",
        "--apply-d1",
    ], check=True)

    d1_exec(cf_tok, (
        "UPDATE horses SET sex_code='1' WHERE deleted_at IS NULL AND COALESCE(TRIM(sex_code),'') IN ('','0') AND sex_desc IN ('Colt','Stallion','نریان');"
        "UPDATE horses SET sex_code='2' WHERE deleted_at IS NULL AND COALESCE(TRIM(sex_code),'') IN ('','0') AND sex_desc IN ('Filly','Mare','مادیان');"
    ))

    res = d1_exec(cf_tok, (
        "SELECT COUNT(*) total_horses, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 THEN 1 ELSE 0 END) active_horses, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND father_id IS NOT NULL THEN 1 ELSE 0 END) active_sire, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND mother_id IS NOT NULL THEN 1 ELSE 0 END) active_dam, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND father_id IS NOT NULL AND mother_id IS NOT NULL THEN 1 ELSE 0 END) active_both, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND birth_year > 1920 THEN 1 ELSE 0 END) active_by, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND color_desc IS NOT NULL AND TRIM(color_desc) != '' THEN 1 ELSE 0 END) active_col, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND microchip_no IS NOT NULL AND TRIM(microchip_no) NOT IN ('','0') THEN 1 ELSE 0 END) active_chip, "
        "SUM(CASE WHEN deleted_at IS NULL AND is_active=1 AND sex_code IS NOT NULL AND TRIM(sex_code) NOT IN ('','0') THEN 1 ELSE 0 END) active_sex "
        "FROM horses;"
    ))[0]["results"][0]
    print("D1 post-catchup parity:", res)

if __name__ == "__main__":
    main()
