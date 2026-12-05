#!/usr/bin/env python3
"""
Cross-validate external enrichment JSONL files (Waves 2..5) against Turso canonical DB,
apply safe, conflict-free field fills + pedigree links + source provenance to Turso,
and sync the exact same validated batch + read-model states to Cloudflare D1 and Supabase.
"""
import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request

TURSO_MGMT = os.environ.get("TURSO_MGMT_TOKEN", "")
TURSO_URL = "https://horse-registry-canonical-20261122-rogerairs11.aws-us-east-1.turso.io/v2/pipeline"
CF_ACCT = "d75bc9215eaa1c0fc53b7f716195fdfc"
D1_ID = "f527d88f-c274-4a11-8d17-37dc43ba9027"
SB_REF = "dppqnhyumqelqavhmqaa"
SB_TOK = os.environ.get("SUPABASE_MGMT_TOKEN", "")


def mint_turso_jwt(auth="full-access"):
    req = urllib.request.Request(
        f"https://api.turso.tech/v1/organizations/rogerairs11/databases/horse-registry-canonical-20261122/auth/tokens?expiration=2h&authorization={auth}",
        headers={"Authorization": f"Bearer {TURSO_MGMT}"}, method="POST", data=b"")
    return json.loads(urllib.request.urlopen(req, timeout=20).read().decode())["jwt"]


def t_exec(jwt, stmts, timeout=60):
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


def d1_exec(cf_tok: str, sql: str, timeout: int = 45):
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCT}/d1/database/{D1_ID}/query",
        headers={"Authorization": f"Bearer {cf_tok}", "Content-Type": "application/json"},
        method="POST", data=json.dumps({"sql": sql}).encode())
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())["result"]


def sb_exec(sql: str, timeout: int = 45):
    req = urllib.request.Request(
        f"https://api.supabase.com/v1/projects/{SB_REF}/database/query",
        headers={"Authorization": f"Bearer {SB_TOK}", "Content-Type": "application/json"},
        method="POST", data=json.dumps({"query": sql}).encode())
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())


def esc(v):
    if v is None:
        return "NULL"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def norm(s):
    s = re.sub(r"^\d+\s+", "", (s or "").strip())
    s = re.sub(r"\s*\([A-Z]{2,5}\)\s*$", "", s)
    s = re.sub(r"\s+\d+$", "", s)
    return re.sub(r"[^A-Z0-9]+", " ", s.upper()).strip()


def norm_loose(s):
    k = norm(s)
    k = re.sub(r"\b(?:I|II|III|IV|V|VI|VII|VIII|IX|X)\b$", "", k).strip()
    k = re.sub(r"\b\d+\b$", "", k).strip()
    return k


def extract_year(row: dict) -> int | None:
    if row.get("birth_year"):
        try:
            y = int(row["birth_year"])
            if 1850 <= y <= 2026:
                return y
        except Exception:
            pass
    foaled = row.get("foaled") or ""
    m = re.search(r"\b(1[89]\d{2}|20[0-2]\d)\b", str(foaled))
    if m:
        return int(m.group(1))
    return None


def validate_from_dir(enrich_dir: str, jwt: str) -> dict:
    print("Loading canonical horses from Turso...")
    horses_json = t_exec(jwt, [
        "SELECT json_group_array(json_array(id, name_latin, birth_year, sex_code, breed_desc, father_id, mother_id, color_desc, microchip_no, is_active)) AS j FROM horses WHERE deleted_at IS NULL"
    ])[0][0]["j"]
    rows = json.loads(horses_json)
    print(f"Loaded {len(rows)} non-deleted horses.")

    by_id = {}
    name_idx = {}
    loose_idx = {}
    for r in rows:
        h = {
            "id": int(r[0]), "name_latin": r[1], "birth_year": r[2], "sex_code": r[3],
            "breed_desc": r[4], "father_id": r[5], "mother_id": r[6],
            "color_desc": r[7], "microchip_no": r[8], "is_active": r[9]
        }
        by_id[h["id"]] = h
        k = norm(h["name_latin"])
        if k:
            name_idx.setdefault(k, []).append(h)
        kl = norm_loose(h["name_latin"])
        if kl:
            loose_idx.setdefault(kl, []).append(h)

    COLOR_MAP = {
        "bay": "Bay", "light bay": "Bay", "l.-bay": "Bay",
        "d.-bay": "dk/ Bay", "dark bay": "dk/ Bay",
        "grey": "Grey", "gray": "Grey", "d.-grey": "Grey", "light grey": "Grey",
        "chestnut": "Chestnut", "light chestnut": "Chestnut", "l.-chest.": "Chestnut",
        "d.-chest.": "dk/Ch", "dark chestnut": "dk/Ch",
        "black": "Black", "br.": "Brown", "brown": "Brown",
        "roan": "Roan", "dun": "Dun",
    }

    def map_breed(raw_b):
        rl = (raw_b or "").strip().lower()
        if "arab" in rl: return "Arabian"
        if "thorough" in rl: return "Thoroughbred"
        if any(x in rl for x in ("akhal", "turk", "teke")): return "Turkoman"
        if any(x in rl for x in ("trakeh", "hannov", "holstein", "oldenburg", "warmblood", "kwpn", "westf", "bwp", "buden", "tersk", "sport")):
            return "Sport Horses"
        return None

    def resolve_parent(raw_name: str, child_id: int, child_by: int | None, allowed_sexes: tuple[str, ...]):
        def filter_cands(cands):
            out = [c for c in cands if c["id"] != child_id and (not c["sex_code"] or str(c["sex_code"]) in allowed_sexes)]
            if child_by:
                out = [c for c in out if not c["birth_year"] or int(c["birth_year"]) <= 1920 or (child_by - int(c["birth_year"])) >= 3]
            return out

        c1 = filter_cands(name_idx.get(norm(raw_name), []))
        if len(c1) == 1:
            return c1[0]
        if not c1:
            kl = norm_loose(raw_name)
            if len(kl) >= 4:
                c2 = filter_cands(loose_idx.get(kl, []))
                if len(c2) == 1:
                    return c2[0]
        return None

    updates = {}
    stats = {"files_read": 0, "raw_rows": 0, "rejected_conflict": 0, "matched_horses": 0}

    for fn in sorted(os.listdir(enrich_dir)):
        if not fn.endswith(".jsonl"):
            continue
        stats["files_read"] += 1
        with open(os.path.join(enrich_dir, fn), encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                stats["raw_rows"] += 1
                row = json.loads(line)
                src = row.get("source", fn.replace(".jsonl", ""))
                hids = row.get("matched_horse_ids") or ([row["horse_id"]] if row.get("horse_id") else [])
                for hid in hids:
                    hid = int(hid)
                    h = by_id.get(hid)
                    if not h:
                        continue
                    h_by = int(h["birth_year"]) if h["birth_year"] else None
                    r_by = extract_year(row)
                    if h_by and h_by > 1920 and r_by and abs(h_by - r_by) > 2:
                        stats["rejected_conflict"] += 1
                        continue
                    hb = (h["breed_desc"] or "").lower()
                    rb = (row.get("breed") or "").lower()
                    if src == "vniik_6" and hb and "arab" not in hb and hb not in ("----", "unknown", "legally imported"):
                        stats["rejected_conflict"] += 1
                        continue
                    if (src in ("vniik_1", "pedigreequery") or "thorough" in rb) and hb and "thorough" not in hb and hb not in ("----", "unknown", "legally imported"):
                        stats["rejected_conflict"] += 1
                        continue
                    if src in ("vniik_8", "vniik") and hb and not any(x in hb for x in ("turk", "akhal", "yamud", "yomud", "teke", "----", "unknown")):
                        stats["rejected_conflict"] += 1
                        continue
                    if row.get("match_type") == "name_missing_by" and hb and hb not in ("----", "unknown", "legally imported"):
                        if src == "vniik_9" and "budenny" in rb and "buden" not in hb:
                            stats["rejected_conflict"] += 1
                            continue
                        if src == "vniik_11" and "tersk" not in hb:
                            stats["rejected_conflict"] += 1
                            continue
                        if src == "vniik_10" and hb in ("arabian", "thoroughbred", "turkoman", "kurdish", "dareshori", "qashqai"):
                            stats["rejected_conflict"] += 1
                            continue

                    entry = updates.setdefault(hid, {"fields": {}, "sources": set(), "details": []})
                    entry["sources"].add(src)
                    url = row.get("url") or row.get("v_url") or ""

                    if (not h_by or h_by <= 1920) and r_by and "birth_year" not in entry["fields"]:
                        entry["fields"]["birth_year"] = r_by
                        entry["details"].append(("birth_year", str(r_by), src, url))
                    if not (h["color_desc"] or "").strip() and row.get("color") and "color_desc" not in entry["fields"]:
                        c_norm = COLOR_MAP.get(row["color"].strip().lower(), row["color"].strip().title())
                        entry["fields"]["color_desc"] = c_norm
                        entry["details"].append(("color_desc", c_norm, src, url))
                    if not (h["microchip_no"] or "").strip() and row.get("microchip") and len(str(row["microchip"]).strip()) >= 6 and "microchip_no" not in entry["fields"]:
                        chip = str(row["microchip"]).strip()
                        entry["fields"]["microchip_no"] = chip
                        entry["details"].append(("microchip_no", chip, src, url))
                    if (not (h["breed_desc"] or "").strip() or h["breed_desc"] in ("----", "Unknown")) and row.get("breed") and "breed_desc" not in entry["fields"]:
                        mb = map_breed(row["breed"])
                        if mb:
                            entry["fields"]["breed_desc"] = mb
                            entry["details"].append(("breed_desc", mb, src, url))

                    eff_by = r_by or (h_by if h_by and h_by > 1920 else None)
                    if not h["father_id"] and row.get("sire") and "father_id" not in entry["fields"]:
                        cand = resolve_parent(row["sire"], hid, eff_by, ("1", "3", "0"))
                        if cand:
                            entry["fields"]["father_id"] = cand["id"]
                            entry["details"].append(("father_id", f"{cand['id']} ({cand['name_latin']})", src, url))
                    if not h["mother_id"] and row.get("dam") and "mother_id" not in entry["fields"]:
                        cand = resolve_parent(row["dam"], hid, eff_by, ("2", "0"))
                        if cand:
                            entry["fields"]["mother_id"] = cand["id"]
                            entry["details"].append(("mother_id", f"{cand['id']} ({cand['name_latin']})", src, url))

    final_updates = []
    field_counts = {}
    for hid, info in sorted(updates.items()):
        if not info["fields"]:
            continue
        for k in info["fields"]:
            field_counts[k] = field_counts.get(k, 0) + 1
        final_updates.append({
            "horse_id": hid,
            "fields": info["fields"],
            "sources": sorted(info["sources"]),
            "details": info["details"],
        })
    stats["matched_horses"] = len(final_updates)
    stats["field_counts"] = field_counts
    return {"stats": stats, "updates": final_updates}


def build_sql_batches(updates: list[dict], dialect: str = "sqlite") -> list[str]:
    stmts = []
    for u in updates:
        hid = u["horse_id"]
        f = u["fields"]
        sets = []
        if "birth_year" in f:
            sets.append(f"birth_year = CASE WHEN birth_year IS NULL OR birth_year <= 1920 THEN {int(f['birth_year'])} ELSE birth_year END")
        if "color_desc" in f:
            sets.append(f"color_desc = CASE WHEN color_desc IS NULL OR TRIM(color_desc) IN ('', '---', '----', '0') THEN {esc(f['color_desc'])} ELSE color_desc END")
        if "microchip_no" in f:
            sets.append(f"microchip_no = CASE WHEN microchip_no IS NULL OR TRIM(microchip_no) = '' THEN {esc(f['microchip_no'])} ELSE microchip_no END")
        if "breed_desc" in f:
            sets.append(f"breed_desc = CASE WHEN breed_desc IS NULL OR TRIM(breed_desc) IN ('', '---', '----', 'EMPTY', 'Unknown') THEN {esc(f['breed_desc'])} ELSE breed_desc END")
        if "father_id" in f:
            sets.append(f"father_id = CASE WHEN father_id IS NULL THEN {int(f['father_id'])} ELSE father_id END")
        if "mother_id" in f:
            sets.append(f"mother_id = CASE WHEN mother_id IS NULL THEN {int(f['mother_id'])} ELSE mother_id END")
        if sets:
            stmts.append(f"UPDATE horses SET {', '.join(sets)} WHERE id = {hid} AND deleted_at IS NULL")

        hss_sets = []
        if "breed_desc" in f:
            hss_sets.append(f"breed = CASE WHEN breed IS NULL OR TRIM(breed) IN ('', '---', '----', 'EMPTY', 'Unknown') THEN {esc(f['breed_desc'])} ELSE breed END")
        if "microchip_no" in f:
            chip_esc = esc(f["microchip_no"])
            hss_sets.append(f"identifiers = CASE WHEN COALESCE(identifiers,'') LIKE '%' || {chip_esc} || '%' THEN identifiers ELSE TRIM(COALESCE(identifiers,'') || ' ' || {chip_esc}) END")
        extra_text_parts = []
        if "father_id" in f:
            sire_d = next((d[1].split(" (", 1)[1][:-1] for d in u["details"] if d[0] == "father_id" and " (" in d[1] and d[1].endswith(")")), None)
            if sire_d:
                hss_sets.append(f"father_name = CASE WHEN father_name IS NULL OR TRIM(father_name) = '' THEN {esc(sire_d)} ELSE father_name END")
                extra_text_parts.append(sire_d)
        if "mother_id" in f:
            dam_d = next((d[1].split(" (", 1)[1][:-1] for d in u["details"] if d[0] == "mother_id" and " (" in d[1] and d[1].endswith(")")), None)
            if dam_d:
                hss_sets.append(f"mother_name = CASE WHEN mother_name IS NULL OR TRIM(mother_name) = '' THEN {esc(dam_d)} ELSE mother_name END")
                extra_text_parts.append(dam_d)
        if extra_text_parts:
            joined = " ".join(extra_text_parts)
            hss_sets.append(f"all_text = CASE WHEN COALESCE(all_text,'') LIKE '%' || {esc(joined)} || '%' THEN all_text ELSE TRIM(COALESCE(all_text,'') || ' ' || {esc(joined)}) END")
        if hss_sets:
            stmts.append(f"UPDATE horse_search_source SET {', '.join(hss_sets)} WHERE horse_id = {hid}")

        for src in u["sources"]:
            slug = "vniik_ruhorses" if src.startswith("vniik") else src
            if dialect == "postgres":
                stmts.append(f"INSERT INTO horse_public_source_basis (horse_id, source_slug, basis) VALUES ({hid}, {esc(slug)}, 'external_registry_2026_12_05') ON CONFLICT DO NOTHING")
            else:
                stmts.append(f"INSERT OR IGNORE INTO horse_public_source_basis (horse_id, source_slug, basis) VALUES ({hid}, {esc(slug)}, 'external_registry_2026_12_05')")
        for field, val, src, _url in u["details"]:
            slug = "vniik_ruhorses" if src.startswith("vniik") else src
            if dialect == "postgres":
                stmts.append(
                    f"INSERT INTO horse_public_source_details (horse_id, field, reported_value, source_slug, archive_date, checked_date) "
                    f"VALUES ({hid}, {esc(field)}, {esc(val)}, {esc(slug)}, '2026-12-05', '2026-12-05') ON CONFLICT DO NOTHING"
                )
            else:
                stmts.append(
                    f"INSERT OR IGNORE INTO horse_public_source_details (horse_id, field, reported_value, source_slug, archive_date, checked_date) "
                    f"VALUES ({hid}, {esc(field)}, {esc(val)}, {esc(slug)}, '2026-12-05', '2026-12-05')"
                )
    return stmts


def build_sqlite_state_sync(both_cnt: int, sire_cnt: int, dam_cnt: int, breeds: list, colors: list, decades: list, meta_rev: int, meta_pj: dict, facet_rev: int, facet_pj: dict, full_rebuild: bool = True) -> list[str]:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    meta_pj["revision"] = meta_rev
    meta_pj["generatedAt"] = now
    meta_pj["stats"]["horsesWithBothParents"] = both_cnt

    facet_pj["revision"] = facet_rev
    facet_pj["generatedAt"] = now
    facet_pj["facets"]["breeds"] = breeds
    facet_pj["facets"]["colors"] = colors
    facet_pj["facets"]["decades"] = decades

    stmts = [
        f"UPDATE registry_public_meta_state SET payload_revision={meta_rev}, payload_json={esc(json.dumps(meta_pj, separators=(',', ':'), ensure_ascii=False))} WHERE id=1",
        f"UPDATE registry_public_facet_state SET payload_revision={facet_rev}, payload_json={esc(json.dumps(facet_pj, separators=(',', ':'), ensure_ascii=False))} WHERE id=1",
        f"UPDATE registry_filter_counts SET count_value={sire_cnt} WHERE filter_key='hasSire' AND filter_value IN ('1','true')",
        f"UPDATE registry_filter_counts SET count_value={96001 - sire_cnt} WHERE filter_key='hasSire' AND filter_value IN ('0','false')",
        f"UPDATE registry_filter_counts SET count_value={dam_cnt} WHERE filter_key='hasDam' AND filter_value IN ('1','true')",
        f"UPDATE registry_filter_counts SET count_value={96001 - dam_cnt} WHERE filter_key='hasDam' AND filter_value IN ('0','false')",
    ]
    for b in breeds:
        stmts.append(f"UPDATE registry_filter_counts SET count_value={b['count']} WHERE filter_key='breed' AND filter_value={esc(b['value'])}")
    for c in colors:
        stmts.append(f"UPDATE registry_filter_counts SET count_value={c['count']} WHERE filter_key='color' AND filter_value={esc(c['value'])}")
    if full_rebuild:
        stmts.extend([
            "INSERT INTO horse_search_fts(horse_search_fts) VALUES('rebuild')",
            "INSERT INTO horse_search_trigram(horse_search_trigram) VALUES('rebuild')",
            "ANALYZE",
        ])
    return stmts


def apply_turso(jwt: str, updates: list[dict]):
    stmts = build_sql_batches(updates, "sqlite")
    print(f"Applying {len(stmts)} statements to Turso in chunks of 100...")
    for i in range(0, len(stmts), 100):
        t_exec(jwt, stmts[i:i + 100], timeout=60)

    res = t_exec(jwt, [
        "SELECT COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND father_id IS NOT NULL AND mother_id IS NOT NULL",
        "SELECT COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND father_id IS NOT NULL",
        "SELECT COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND mother_id IS NOT NULL",
        "SELECT breed_desc AS v, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND breed_desc IS NOT NULL AND TRIM(breed_desc) NOT IN ('','----') GROUP BY breed_desc ORDER BY c DESC",
        "SELECT color_desc AS v, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND color_desc IS NOT NULL AND TRIM(color_desc) NOT IN ('','----') GROUP BY color_desc ORDER BY c DESC",
        "SELECT (birth_year/10)*10 AS v, COUNT(*) AS c FROM horses WHERE deleted_at IS NULL AND is_active=1 AND birth_year BETWEEN 1850 AND 2029 GROUP BY (birth_year/10)*10 ORDER BY v DESC",
        "SELECT revision, payload_json FROM registry_public_meta_state WHERE id=1",
        "SELECT revision, payload_json FROM registry_public_facet_state WHERE id=1",
    ], timeout=60)
    both_cnt, sire_cnt, dam_cnt = int(res[0][0]["c"]), int(res[1][0]["c"]), int(res[2][0]["c"])
    breeds = [{"count": int(r["c"]), "value": r["v"]} for r in res[3]]
    colors = [{"count": int(r["c"]), "value": r["v"]} for r in res[4]]
    decades = [{"count": int(r["c"]), "value": int(r["v"])} for r in res[5]]
    fc_stmts = build_sqlite_state_sync(
        both_cnt, sire_cnt, dam_cnt, breeds, colors, decades,
        int(res[6][0]["revision"]), json.loads(res[6][0]["payload_json"]),
        int(res[7][0]["revision"]), json.loads(res[7][0]["payload_json"]),
    )
    t_exec(jwt, fc_stmts, timeout=120)
    print(f"Turso enrichment + states + FTS5/trigram rebuild complete! bothParents={both_cnt}, hasSire={sire_cnt}, hasDam={dam_cnt}")


def try_apply_d1(cf_tok: str, updates: list[dict]) -> bool:
    stmts = build_sql_batches(updates, "sqlite")
    try:
        for i in range(0, len(stmts), 40):
            d1_exec(cf_tok, ";\n".join(stmts[i:i + 40]) + ";")

        # State + facet + FTS sync on D1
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
        res = d1_exec(cf_tok, q, timeout=60)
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
        changed_ids = [str(u["horse_id"]) for u in updates if any(k in u["fields"] for k in ("breed_desc", "microchip_no", "father_id", "mother_id"))]
        for k in range(0, len(changed_ids), 200):
            id_csv = ",".join(changed_ids[k:k + 200])
            fc_stmts.append(f"DELETE FROM horse_search_fts WHERE rowid IN ({id_csv})")
            fc_stmts.append(f"INSERT INTO horse_search_fts(rowid, name_latin, name_native, identifiers, owners, breeders, father_name, mother_name, places, breed, all_text) SELECT horse_id, name_latin, name_native, identifiers, owners, breeders, father_name, mother_name, places, breed, all_text FROM horse_search_source WHERE horse_id IN ({id_csv})")
            fc_stmts.append(f"DELETE FROM horse_search_trigram WHERE rowid IN ({id_csv})")
            fc_stmts.append(f"INSERT INTO horse_search_trigram(rowid, all_text) SELECT horse_id, all_text FROM horse_search_source WHERE horse_id IN ({id_csv})")
        for j in range(0, len(fc_stmts), 25):
            d1_exec(cf_tok, ";\n".join(fc_stmts[j:j + 25]) + ";", timeout=90)
        print(f"D1 enrichment + states + targeted FTS5/trigram sync complete! bothParents={both_cnt}")
        return True
    except urllib.error.HTTPError as e:
        print("D1 apply skipped/deferred:", e.code, e.read().decode()[:260])
        return False


def try_apply_sb(updates: list[dict]) -> bool:
    stmts = build_sql_batches(updates, "postgres")
    try:
        for i in range(0, len(stmts), 60):
            sb_exec(";\n".join(stmts[i:i + 60]) + ";")

        both_cnt = int(sb_exec("SELECT COUNT(*) AS c FROM public.horses WHERE deleted_at IS NULL AND is_active=1 AND father_id IS NOT NULL AND mother_id IS NOT NULL")[0]["c"])
        sire_cnt = int(sb_exec("SELECT COUNT(*) AS c FROM public.horses WHERE deleted_at IS NULL AND father_id IS NOT NULL")[0]["c"])
        dam_cnt = int(sb_exec("SELECT COUNT(*) AS c FROM public.horses WHERE deleted_at IS NULL AND mother_id IS NOT NULL")[0]["c"])
        breeds = [{"count": int(r["c"]), "value": r["v"]} for r in sb_exec("SELECT breed_desc AS v, COUNT(*) AS c FROM public.horses WHERE deleted_at IS NULL AND is_active=1 AND breed_desc IS NOT NULL AND TRIM(breed_desc) NOT IN ('','----') GROUP BY breed_desc ORDER BY c DESC")]
        colors = [{"count": int(r["c"]), "value": r["v"]} for r in sb_exec("SELECT color_desc AS v, COUNT(*) AS c FROM public.horses WHERE deleted_at IS NULL AND is_active=1 AND color_desc IS NOT NULL AND TRIM(color_desc) NOT IN ('','----') GROUP BY color_desc ORDER BY c DESC")]
        decades = [{"count": int(r["c"]), "value": int(r["v"])} for r in sb_exec("SELECT (birth_year/10)*10 AS v, COUNT(*) AS c FROM public.horses WHERE deleted_at IS NULL AND is_active=1 AND birth_year BETWEEN 1850 AND 2029 GROUP BY (birth_year/10)*10 ORDER BY v DESC")]

        m_row = sb_exec("SELECT revision, payload_json FROM public.registry_public_meta_state WHERE id=1")[0]
        f_row = sb_exec("SELECT revision, payload_json FROM public.registry_public_facet_state WHERE id=1")[0]
        m_rev = int(m_row["revision"])
        m_pj = json.loads(m_row["payload_json"]) if isinstance(m_row["payload_json"], str) else m_row["payload_json"]
        m_pj["revision"] = m_rev
        m_pj["generatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        m_pj["stats"]["horsesWithBothParents"] = both_cnt

        f_rev = int(f_row["revision"])
        f_pj = json.loads(f_row["payload_json"]) if isinstance(f_row["payload_json"], str) else f_row["payload_json"]
        f_pj["revision"] = f_rev
        f_pj["generatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        f_pj["facets"]["breeds"] = breeds
        f_pj["facets"]["colors"] = colors
        f_pj["facets"]["decades"] = decades

        pg_stmts = [
            f"UPDATE public.registry_public_meta_state SET payload_revision={m_rev}, payload_json={esc(json.dumps(m_pj, separators=(',', ':'), ensure_ascii=False))} WHERE id=1",
            f"UPDATE public.registry_public_facet_state SET payload_revision={f_rev}, payload_json={esc(json.dumps(f_pj, separators=(',', ':'), ensure_ascii=False))} WHERE id=1",
            f"UPDATE public.registry_filter_counts SET count_value={sire_cnt} WHERE filter_key='hasSire' AND filter_value IN ('1','true')",
            f"UPDATE public.registry_filter_counts SET count_value={96001 - sire_cnt} WHERE filter_key='hasSire' AND filter_value IN ('0','false')",
            f"UPDATE public.registry_filter_counts SET count_value={dam_cnt} WHERE filter_key='hasDam' AND filter_value IN ('1','true')",
            f"UPDATE public.registry_filter_counts SET count_value={96001 - dam_cnt} WHERE filter_key='hasDam' AND filter_value IN ('0','false')",
        ]
        for b in breeds:
            pg_stmts.append(f"UPDATE public.registry_filter_counts SET count_value={b['count']} WHERE filter_key='breed' AND filter_value={esc(b['value'])}")
        for c in colors:
            pg_stmts.append(f"UPDATE public.registry_filter_counts SET count_value={c['count']} WHERE filter_key='color' AND filter_value={esc(c['value'])}")
        sb_exec(";\n".join(pg_stmts) + ";")
        print(f"Supabase enrichment + states complete! bothParents={both_cnt}")
        return True
    except urllib.error.HTTPError as e:
        print("Supabase apply skipped/deferred:", e.code, e.read().decode()[:260])
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--enrich-dir", default="/tmp/enrich_all")
    ap.add_argument("--bundle-in", help="Pre-validated JSON file (skip re-validating from enrich-dir)")
    ap.add_argument("--bundle-out", default="/home/user/enrichment_validated_all.json")
    ap.add_argument("--apply-turso", action="store_true")
    ap.add_argument("--apply-d1", action="store_true")
    ap.add_argument("--apply-sb", action="store_true")
    ap.add_argument("--creds", default="/home/user/uploads/RogerAirs11-Creds.md")
    args = ap.parse_args()

    global TURSO_MGMT, SB_TOK
    if os.path.exists(args.creds):
        _creds = open(args.creds).read()
        if not TURSO_MGMT:
            _m = re.search(r"turso[^\n]{0,120}(eyJ[A-Za-z0-9_.-]{40,})", _creds, re.I) or re.search(r"eyJ[A-Za-z0-9_.-]{40,}", _creds)
            if _m:
                TURSO_MGMT = _m.group(1) if _m.lastindex else _m.group(0)
        if not SB_TOK:
            _s = re.search(r"sbp_[A-Za-z0-9_]+", _creds)
            if _s:
                SB_TOK = _s.group(0)

    jwt = mint_turso_jwt("full-access" if args.apply_turso else "read-only")
    if args.bundle_in:
        bundle = json.load(open(args.bundle_in, encoding="utf-8"))
    else:
        bundle = validate_from_dir(args.enrich_dir, jwt)
        with open(args.bundle_out, "w", encoding="utf-8") as f:
            json.dump(bundle, f, ensure_ascii=False, indent=2)
        print(f"Saved validated bundle to {args.bundle_out}: {json.dumps(bundle['stats'])}")

    if args.apply_turso:
        apply_turso(jwt, bundle["updates"])
    if args.apply_d1:
        creds = open(args.creds).read()
        cf_tok = re.search(r"cfat_[A-Za-z0-9_-]+", creds).group(0)
        try_apply_d1(cf_tok, bundle["updates"])
    if args.apply_sb:
        try_apply_sb(bundle["updates"])


if __name__ == "__main__":
    main()
