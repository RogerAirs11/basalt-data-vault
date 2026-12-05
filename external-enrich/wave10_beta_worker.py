#!/usr/bin/env python3
"""Wave 10 live pedigree harvester using beta.allbreedpedigree.com + beta.pedigreequery.com."""
import argparse
import gzip
import html as html_mod
import json
import os
import re
import subprocess
import time
import urllib.parse

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

WARMBLOOD_BREEDS = {
    "holsteiner", "kwpn", "dutch warmblood", "hanoverian", "hannoverian", "oldenburg",
    "westphalian", "bwp", "belgian warmblood", "selle francais", "sf", "trakehner",
    "swedish warmblood", "danish warmblood", "irish sport horse", "zangersheide",
    "mecklenburg", "bavarian warmblood", "rheinland", "hessian", "brandenburg",
    "sport horse", "sport horses", "warmblood", "anglo european studbook", "aes",
    "belgian sport horse", "french saddlebred", "american warmblood", "wurttemberger",
}


def curl_get(url: str, timeout: int = 15) -> str | None:
    for att in range(4):
        try:
            out = subprocess.check_output(
                ["curl", "-sL", "--max-time", str(timeout), "-A", UA, url],
                stderr=subprocess.DEVNULL,
            ).decode("utf-8", "replace")
            if "error code: 1015" in out or "Too Many Requests" in out:
                wait_s = 35 * (att + 1)
                print(f"[rate-limit 1015] sleeping {wait_s}s for {url}", flush=True)
                time.sleep(wait_s)
                continue
            if out and len(out) > 200 and "Just a moment..." not in out and "Attention Required!" not in out:
                return out
        except Exception:
            pass
        time.sleep(2.0 * (att + 1))
    return None


def norm(s: str | None) -> str:
    s = html_mod.unescape(s or "")
    s = re.sub(r"[*+]+$", "", s).strip()
    s = re.sub(r"\s*\([A-Za-z0-9 ._-]{1,8}\)\s*$", "", s).strip()
    return re.sub(r"[^A-Z0-9]+", " ", s.upper()).strip()


def norm_loose(s: str | None) -> str:
    k = norm(s)
    k = re.sub(r"\b(?:I|II|III|IV|V|VI|VII|VIII|IX|X)\b$", "", k).strip()
    k = re.sub(r"\b\d+\b$", "", k).strip()
    return k


def extract_year(s: str | None) -> int | None:
    m = re.search(r"\b(1[89]\d{2}|20[0-2]\d)\b", s or "")
    return int(m.group(1)) if m else None


def breed_compatible(db_breed: str | None, ext_breed: str | None) -> bool:
    db_b = (db_breed or "").strip().lower()
    ex_b = (ext_breed or "").strip().lower()
    if not ex_b:
        return True
    if not db_b or db_b in ("legally imported", "unknown", "empty", "---", "----"):
        return True
    if db_b == "thoroughbred":
        return ex_b in ("thoroughbred", "tb", "xx")
    if db_b == "arabian":
        return ex_b in ("arabian", "arab", "shagya arabian", "ox")
    if db_b == "friesian":
        return "friesian" in ex_b
    if db_b == "sport horses":
        return ex_b in WARMBLOOD_BREEDS or "warmblood" in ex_b or "sport" in ex_b or ex_b == "thoroughbred" or ex_b == "angloarabian"
    if db_b == "pony":
        return "pony" in ex_b or "welsh" in ex_b or "shetland" in ex_b
    return db_b in ex_b or ex_b in db_b


def sex_compatible(db_sex: str | None, ext_sex: str | None) -> bool:
    if not db_sex or db_sex not in ("1", "2") or not ext_sex:
        return True
    es = ext_sex.strip().lower()
    if db_sex == "1":
        return es in ("stallion", "colt", "horse", "gelding", "male", "h", "c", "g", "s")
    if db_sex == "2":
        return es in ("mare", "filly", "female", "m", "f")
    return True


def strip_tags(s: str) -> str:
    return html_mod.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))).strip()


def parse_search_rows(page_html: str) -> list[dict]:
    if not page_html:
        return []
    trs = re.findall(r"<tr[^>]*>[\s\S]*?</tr>", page_html)
    out = []
    for tr in trs[1:]:
        tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr)
        if len(tds) < 6:
            continue
        hrefs = re.findall(r'href="(https://beta\.[^"]+/pedigree)"', tds[0])
        if not hrefs:
            continue
        name = re.sub(r"\s*[*+]+\s*$", "", strip_tags(tds[0])).strip()
        dob = strip_tags(tds[1])
        breed = strip_tags(tds[2])
        sex = strip_tags(tds[3])
        sire = strip_tags(tds[4])
        dam = strip_tags(tds[5])
        if sire in ("-", ""):
            sire = ""
        if dam in ("-", ""):
            dam = ""
        out.append({
            "name": name,
            "url": hrefs[0],
            "dob": dob,
            "birth_year": extract_year(dob),
            "breed": breed,
            "sex": sex,
            "sire": sire,
            "dam": dam,
        })
    return out


def parse_pedigree_page(page_html: str) -> dict:
    info = {}
    m_sub = re.search(r'class="pedigree-print-subject-metadata">([^<]+)', page_html)
    if m_sub:
        parts = [p.strip() for p in html_mod.unescape(m_sub.group(1)).split("·")]
        for p in parts:
            if extract_year(p) and not info.get("dob"):
                info["dob"] = p
                info["birth_year"] = extract_year(p)
            elif p.lower() in ("stallion", "colt", "horse", "gelding", "mare", "filly"):
                info["sex"] = p
            elif not info.get("color") and len(p) <= 28 and p.lower() not in (
                "thoroughbred", "arabian", "holsteiner", "kwpn", "hanoverian", "oldenburg", "friesian"
            ):
                # In pedigree-print-subject-metadata format: Color · Sex · Breed · DOB
                if len(parts) >= 3 and p == parts[0]:
                    info["color"] = p
        if len(parts) >= 3:
            info["breed"] = parts[-2] if extract_year(parts[-1]) else parts[-1]

    ancestors = {}
    for pos in ("M", "F", "MM", "MF", "FM", "FF"):
        m = re.search(rf'<td[^>]*data-pedigree-position="{pos}"[^>]*>([\s\S]*?)</td>', page_html)
        if m:
            txt = strip_tags(m.group(1))
            if txt and txt != "-":
                # e.g. "ROUND TABLE 1954 · Thoroughbred Brown (USA)"
                c_m = re.search(r"\(([A-Z]{2,5})\)\s*$", txt)
                ancestors[pos] = {
                    "raw": txt,
                    "year": extract_year(txt),
                    "country": c_m.group(1) if c_m else None,
                }
    info["ancestors"] = ancestors
    return info


def process_target(t: dict) -> dict | None:
    raw_name = t["name_latin"] or ""
    qname = re.sub(r"\s*\([A-Za-z0-9 ._-]{1,8}\)\s*$", "", raw_name).strip()
    if len(qname) < 2 or not re.search(r"[A-Za-z]{2}", qname):
        return None

    t_norm = norm(raw_name)
    t_loose = norm_loose(raw_name)
    t_by = int(t["birth_year"]) if t.get("birth_year") and int(t["birth_year"]) > 1920 else None
    t_fn = norm(t.get("father_name"))
    t_mn = norm(t.get("mother_name"))

    domains = ["https://beta.allbreedpedigree.com"]
    if (t.get("breed_desc") or "").lower() == "thoroughbred":
        domains = ["https://beta.pedigreequery.com", "https://beta.allbreedpedigree.com"]

    all_rows = []
    used_url = None
    for dom in domains:
        su = f"{dom}/search?query={urllib.parse.quote_plus(qname)}"
        html = curl_get(su)
        time.sleep(2.2)
        rows = parse_search_rows(html)
        exact = [r for r in rows if norm(r["name"]) == t_norm or (t_loose and norm(r["name"]) == t_loose)]
        if exact:
            all_rows = exact
            used_url = su
            break

    if not all_rows:
        return None

    scored = []
    for r in all_rows:
        if not breed_compatible(t.get("breed_desc"), r["breed"]):
            continue
        if not sex_compatible(t.get("sex_code"), r["sex"]):
            continue
        if t_by and r["birth_year"] and abs(t_by - r["birth_year"]) > 2:
            continue
        if t_by and not r["birth_year"] and len(all_rows) > 1 and not (t_fn and r["sire"] and norm(r["sire"]) == t_fn) and not (t_mn and r["dam"] and norm(r["dam"]) == t_mn):
            continue
        score = 0
        reasons = []
        if norm(r["name"]) == t_norm:
            score += 2
            reasons.append("exact_name")
        if t_by and r["birth_year"] and abs(t_by - r["birth_year"]) <= 2:
            score += 3
            reasons.append("year_match")
        if r["breed"]:
            score += 1
        if t_fn and r["sire"] and norm(r["sire"]) == t_fn:
            score += 4
            reasons.append("sire_match")
        if t_mn and r["dam"] and norm(r["dam"]) == t_mn:
            score += 4
            reasons.append("dam_match")
        # Require corroboration (year/parent match) unless unique candidate with known breed & birth_year
        if ("year_match" in reasons or "sire_match" in reasons or "dam_match" in reasons) or (
            len(all_rows) == 1 and r["breed"] and r["birth_year"]
        ):
            scored.append((score, reasons, r))

    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    best_score, best_reasons, best = scored[0]
    if len(scored) > 1 and scored[1][0] == best_score and "sire_match" not in best_reasons and "dam_match" not in best_reasons:
        return None

    ped_html = curl_get(best["url"])
    time.sleep(2.2)
    ped = parse_pedigree_page(ped_html) if ped_html else {}
    return {
        "horse_id": t["id"],
        "target_name": raw_name,
        "target_by": t_by,
        "target_breed": t.get("breed_desc"),
        "source_url": best["url"],
        "search_url": used_url,
        "matched_reasons": best_reasons,
        "candidate_count": len(all_rows),
        "ext_name": best["name"],
        "ext_dob": ped.get("dob") or best["dob"],
        "birth_year": ped.get("birth_year") or best["birth_year"],
        "breed": ped.get("breed") or best["breed"],
        "sex": ped.get("sex") or best["sex"],
        "color": ped.get("color") or "",
        "sire": best["sire"],
        "dam": best["dam"],
        "ancestors": ped.get("ancestors", {}),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default="external-enrich/wave10_targets.json.gz")
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--total-shards", type=int, default=20)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out-dir", default="external-enrich/out10")
    args = ap.parse_args()

    with gzip.open(args.targets, "rt", encoding="utf-8") as f:
        targets = json.load(f)
    mine = [x for i, x in enumerate(targets) if (i % args.total_shards) == args.shard]
    if args.limit > 0:
        mine = mine[:args.limit]

    os.makedirs(args.out_dir, exist_ok=True)
    out_p = os.path.join(args.out_dir, f"beta10_shard_{args.shard}.jsonl")
    hits = 0
    t0 = time.time()
    with open(out_p, "w", encoding="utf-8") as out:
        for idx, t in enumerate(mine, 1):
            res = process_target(t)
            if res:
                hits += 1
                out.write(json.dumps(res, ensure_ascii=False) + "\n")
                out.flush()
            if idx % 50 == 0:
                print(f"[beta10 shard {args.shard}] {idx}/{len(mine)} hits={hits} elapsed={time.time()-t0:.1f}s", flush=True)
    print(f"[beta10 shard {args.shard}] DONE {len(mine)} hits={hits} elapsed={time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
