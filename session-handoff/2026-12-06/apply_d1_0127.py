#!/usr/bin/env python3
"""
Apply the D1 index remediation AFTER 00:00 UTC when the free-tier daily
row-read budget has reset (confirmed blocked with code 7500 on 2026-12-06
~11:10 UTC: "Your account has exceeded D1's free tier daily row read limit").

Usage:
    python3 /home/user/apply_d1_0127.py

Safety properties:
  - Every index is CREATE INDEX IF NOT EXISTS (idempotent, safe to re-run).
  - Each statement is atomic; a failure mid-way leaves earlier indexes intact.
  - No data is touched; rollback = DROP INDEX IF EXISTS <name>.
  - Does NOT touch any other database or table; indexes only + ANALYZE.
"""
import re, json, sys, urllib.request

CREDS = "/home/user/uploads/RogerAirs11-Creds.md"
DB = "f527d88f-c274-4a11-8d17-37dc43ba9027"

creds = open(CREDS).read()
token_m = re.search(r"cfat_[A-Za-z0-9_-]+", creds)
if not token_m:
    sys.exit("Cloudflare API token (cfat_...) not found in RogerAirs11-Creds.md")
TOKEN = token_m.group(0)

def api(path, method="GET", payload=None):
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4{path}",
        data=json.dumps(payload).encode() if payload is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json", "User-Agent": "agent"},
    )
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode())

accounts = api("/accounts")
acct = accounts["result"][0]["id"]
print(f"account: {acct}")

def q(sql):
    r = api(f"/accounts/{acct}/d1/database/{DB}/query", "POST", {"sql": sql})
    if r.get("errors"):
        return None, r["errors"]
    return r["result"][0].get("results", []), None

# 0) Sanity probe — abort early if the quota is STILL dry.
rows, err = q("SELECT 1 AS ok")
if err:
    print("FATAL: D1 still quota-limited or unreachable:", err)
    sys.exit(2)

# 1) Importance expression index FIRST (kills the full-scan browse; highest ROI).
STMTS = [
"""CREATE INDEX IF NOT EXISTS idx_horses_importance_browse ON horses (
  (CASE WHEN profile_image_url IS NOT NULL THEN 64 ELSE 0 END
  + CASE WHEN description IS NOT NULL AND description <> '' THEN 32 ELSE 0 END
  + CASE WHEN is_stallion = 1 THEN 16 ELSE 0 END
  + CASE WHEN has_sport_card = 1 THEN 8 ELSE 0 END
  + CASE WHEN is_sport = 1 THEN 4 ELSE 0 END
  + CASE WHEN is_imported = 1 THEN 2 ELSE 0 END
  + CASE WHEN register_no IS NOT NULL AND register_no <> '' THEN 1 ELSE 0 END) DESC,
  id ASC)
  WHERE deleted_at IS NULL""",
"CREATE INDEX IF NOT EXISTS idx_horses_birth_year_active ON horses(birth_year, id) WHERE deleted_at IS NULL",
"CREATE INDEX IF NOT EXISTS idx_horses_name_nocase ON horses(name_latin COLLATE NOCASE, id) WHERE deleted_at IS NULL",
"CREATE INDEX IF NOT EXISTS idx_horses_reg_nocase ON horses(register_no COLLATE NOCASE, id) WHERE deleted_at IS NULL",
"CREATE INDEX IF NOT EXISTS idx_horses_active_year_filter ON horses(birth_year, id) WHERE deleted_at IS NULL AND is_active=1",
"CREATE INDEX IF NOT EXISTS idx_horses_active_breed_nocase ON horses(breed_desc COLLATE NOCASE, id) WHERE deleted_at IS NULL AND is_active=1",
"CREATE INDEX IF NOT EXISTS idx_horses_active_color_nocase ON horses(color_desc COLLATE NOCASE, id) WHERE deleted_at IS NULL AND is_active=1",
"CREATE INDEX IF NOT EXISTS idx_horses_active_sex_nocase ON horses(sex_desc COLLATE NOCASE, id) WHERE deleted_at IS NULL AND is_active=1",
"CREATE INDEX IF NOT EXISTS idx_horses_active_place_nocase ON horses(birth_place_desc COLLATE NOCASE, id) WHERE deleted_at IS NULL AND is_active=1",
"CREATE INDEX IF NOT EXISTS idx_horses_active_strain_nocase ON horses(main_strain_desc COLLATE NOCASE, id) WHERE deleted_at IS NULL AND is_active=1",
"CREATE INDEX IF NOT EXISTS idx_horses_active_import_nocase ON horses(imported_from_desc COLLATE NOCASE, id) WHERE deleted_at IS NULL AND is_active=1",
]

for i, s in enumerate(STMTS, 1):
    name = re.search(r"INDEX IF NOT EXISTS (\w+)", s).group(1)
    rows, err = q(s)
    print(f"[{i}/{len(STMTS)}] {name}: {'FAILED -> ' + json.dumps(err) if err else 'ok'}")
    if err:
        print("Stopping here — safe to re-run this script tomorrow.")
        sys.exit(3)

rows, err = q("ANALYZE horses")
print("ANALYZE horses:", err if err else "ok")

rows, err = q("""EXPLAIN QUERY PLAN
SELECT id FROM horses WHERE deleted_at IS NULL
ORDER BY (CASE WHEN profile_image_url IS NOT NULL THEN 64 ELSE 0 END
  + CASE WHEN description IS NOT NULL AND description <> '' THEN 32 ELSE 0 END
  + CASE WHEN is_stallion = 1 THEN 16 ELSE 0 END
  + CASE WHEN has_sport_card = 1 THEN 8 ELSE 0 END
  + CASE WHEN is_sport = 1 THEN 4 ELSE 0 END
  + CASE WHEN is_imported = 1 THEN 2 ELSE 0 END
  + CASE WHEN register_no IS NOT NULL AND register_no <> '' THEN 1 ELSE 0 END) DESC, id ASC
LIMIT 100 OFFSET 0""")
print("browse plan:", rows)

# 2) Completeness probe (mirror of the worker's assertCompleteDataset)
rows, err = q("""SELECT r.active_horse_count AS horse_count, rs.analytics_stale, rs.canonical_revision,
  (SELECT COUNT(*) FROM registry_filter_counts) AS filter_counts
  FROM registry_runtime_counters r JOIN registry_state rs ON rs.id=1 WHERE r.id=1""")
print("probe:", rows)
print("\nNow check: curl -s -H 'User-Agent: Mozilla/5.0' https://equine-registry-live.rogerfires10.workers.dev/api/health | python3 -m json.tool")
print("Expect active=d1, failoverUsed=false. Then re-dispatch the approved deploy to make the release gate green.")
