#!/usr/bin/env python3
"""Normalize raw Persian color_desc values to canonical Latin catalog values.

Applies to Turso + Supabase only (D1 is quota-blocked until 2026-12-07 00:00 UTC;
see /home/user/color_normalize_d1.sql for the D1 catch-up statement).

Safety:
  1. Writes a full pre-image backup (id, color_desc) of every affected row to
     /home/user/color_normalize_preimage.json BEFORE any mutation.
  2. Aborts unless Turso and Supabase hold identical counts per source value.
  3. Single atomic CASE UPDATE per DB.
  4. Recomputes the 13 `color` rows in registry_filter_counts with the same
     semantics used elsewhere: deleted_at IS NULL AND is_active = 1.
"""
import json, re, sys, urllib.request
from datetime import datetime, timezone

CREDS = open('/home/user/uploads/RogerAirs11-Creds.md').read()
SB_TOK = re.search(r"sbp_[A-Za-z0-9_]+", CREDS).group(0)
_m = re.search(r"[Tt]urso[^\n]{0,200}(eyJ[A-Za-z0-9_.-]{40,})", CREDS) or re.search(r"eyJ[A-Za-z0-9_.-]{40,}", CREDS)
TURSO_MGMT = _m.group(1) if _m.lastindex else _m.group(0)
SB_REF = "dppqnhyumqelqavhmqaa"
TURSO_URL = "https://horse-registry-canonical-20261122-rogerairs11.aws-us-east-1.turso.io/v2/pipeline"

MAPPING = {  # exact source value -> exact canonical catalog value
    'کهر': 'Bay',
    'قره کهر': 'dk/ Bay',   # catalog spelling includes the space
    'کرنگ': 'Chestnut',
    'کرنگ سیر': 'dk/Ch',    # "sir" = dark/saturated -> dark chestnut
    'مشکی': 'Black',
    'سفید': 'Grey',         # no White in catalog; white Arabs are Grey genotypically
    'نیله': 'Grey',         # grey gene; foals born dark, lighten with age
    'نیله ابرش': 'Grey',
    'سمند': 'Dun',          # golden/yellow body with black mane/tail/lower legs
}
# Deliberately NOT mapped (ambiguous): 'ابرش' (150) - "dapple/dapple grey" per Platts &
# ویکی‌واژه vs "black+white+red intermixture (~roan)" per friesianhorse.ir. User decision pending.
SRC = list(MAPPING)
EXPECTED_TOTAL = 273

def sb(sql, timeout=120):
    req = urllib.request.Request(f"https://api.supabase.com/v1/projects/{SB_REF}/database/query",
        headers={"Authorization": f"Bearer {SB_TOK}", "Content-Type": "application/json"},
        method="POST", data=json.dumps({"query": sql}).encode())
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())

def mint_turso_jwt():
    req = urllib.request.Request(
        "https://api.turso.tech/v1/organizations/rogerairs11/databases/horse-registry-canonical-20261122/auth/tokens?expiration=2h&authorization=full-access",
        headers={"Authorization": f"Bearer {TURSO_MGMT}"}, method="POST", data=b"")
    return json.loads(urllib.request.urlopen(req, timeout=20).read().decode())["jwt"]

def t_exec(jwt, stmts, timeout=120):
    reqs = [{"type": "execute", "stmt": {"sql": s}} for s in stmts] + [{"type": "close"}]
    req = urllib.request.Request(TURSO_URL, headers={"Authorization": f"Bearer {jwt}", "Content-Type": "application/json"},
        data=json.dumps({"requests": reqs}).encode())
    res = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())["results"]
    out = []
    for r in res[:-1]:
        if r["type"] != "ok":
            raise RuntimeError(r)
        cols = [c["name"] for c in r["response"]["result"]["cols"]]
        out.append([{cols[i]: (c.get("value") if c.get("type") != "null" else None) for i, c in enumerate(row)} for row in r["response"]["result"]["rows"]])
    return out

in_list = ", ".join("'" + v.replace("'", "''") + "'" for v in SRC)
case = " ".join("WHEN '%s' THEN '%s'" % (k.replace("'", "''"), v.replace("'", "''")) for k, v in MAPPING.items())

jwt = mint_turso_jwt()

# --- 1) per-value counts + cross-DB equality gate
rows_sb = sb(f"SELECT color_desc, COUNT(*)::int n FROM horses WHERE color_desc IN ({in_list}) GROUP BY 1 ORDER BY 1")
rows_t = t_exec(jwt, [f"SELECT color_desc, COUNT(*) AS n FROM horses WHERE color_desc IN ({in_list}) GROUP BY 1 ORDER BY 1"])[0]
csb = {r["color_desc"]: int(r["n"]) for r in rows_sb}
cts = {r["color_desc"]: int(r["n"]) for r in rows_t}
print("Supabase counts:", json.dumps(csb, ensure_ascii=False))
print("Turso    counts:", json.dumps(cts, ensure_ascii=False))
if csb != cts:
    sys.exit(f"ABORT: Turso/Supabase source-value counts differ: {csb} vs {cts}")
total = sum(csb.values())
print("Total rows to update:", total)
if total != EXPECTED_TOTAL:
    sys.exit(f"ABORT: expected {EXPECTED_TOTAL} rows, found {total} (data changed since analysis)")

# --- 2) pre-image backup
backup = {}
backup["supabase"] = sb(f"SELECT id, color_desc FROM horses WHERE color_desc IN ({in_list}) ORDER BY id")
backup["turso"] = t_exec(jwt, [f"SELECT id, color_desc FROM horses WHERE color_desc IN ({in_list}) ORDER BY id"])[0]
assert len(backup["supabase"]) == len(backup["turso"]) == total
with open('/home/user/color_normalize_preimage.json', 'w', encoding='utf-8') as f:
    json.dump({"created": datetime.now(timezone.utc).isoformat(),
               "mapping": MAPPING, "rows": backup}, f, ensure_ascii=False, indent=1)
print("Pre-image backup written: /home/user/color_normalize_preimage.json")

# --- 3) atomic update, both DBs
upd = f"UPDATE horses SET color_desc = CASE color_desc {case} END WHERE color_desc IN ({in_list})"
sb(upd)
t_exec(jwt, [upd])
print("UPDATE applied to Supabase + Turso")

# --- 4) recompute the 13 color facets (deleted_at IS NULL AND is_active = 1)
facet_sql = "SELECT color_desc, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active = 1 GROUP BY color_desc"
fsb = {r["color_desc"]: int(r["c"]) for r in sb(facet_sql)}
fts = {r["color_desc"]: int(r["c"]) for r in t_exec(jwt, [facet_sql])[0]}
if fsb != fts:
    # non-fatal for the mutation itself, but report loudly
    print("WARNING: facet counts diverge between DBs:", {k: (fsb.get(k), fts.get(k)) for k in set(fsb) | set(fts) if fsb.get(k) != fts.get(k)})
now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
facet_keys = [r["filter_value"] for r in sb("SELECT filter_value FROM registry_filter_counts WHERE filter_key='color'")]
stmts = []
for k in facet_keys:
    v = fsb.get(k, 0)
    esc = k.replace("'", "''")
    stmts.append(f"UPDATE registry_filter_counts SET count_value={v}, generated_at='{now}' WHERE filter_key='color' AND filter_value='{esc}'")
for s in stmts:
    sb(s)  # one statement per call — management API rejects multi-statements
t_exec(jwt, stmts)
print(f"registry_filter_counts: {len(stmts)} color rows refreshed at {now}")

# --- 5) verification
rem = sb("SELECT color_desc, COUNT(*)::int n FROM horses WHERE color_desc ~ '[\u0600-\u06FF]' GROUP BY 1 ORDER BY 2 DESC")
print("Remaining Persian color_desc (Supabase):", json.dumps(rem, ensure_ascii=False))
chk_t = t_exec(jwt, ["SELECT filter_value, count_value FROM registry_filter_counts WHERE filter_key='color' ORDER BY filter_value"])[0]
chk_s = sb("SELECT filter_value, count_value::int AS count_value FROM registry_filter_counts WHERE filter_key='color' ORDER BY filter_value")
same = [r["filter_value"] for r in chk_t] == [r["filter_value"] for r in chk_s] and all(int(a["count_value"]) == int(b["count_value"]) for a, b in zip(chk_t, chk_s))
print("Color facet parity Turso vs Supabase:", "OK" if same else "MISMATCH")
for r in chk_s:
    print(f"  {r['filter_value']:12s} {r['count_value']}")
