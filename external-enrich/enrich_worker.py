#!/usr/bin/env python3
"""Priority-ordered external equine enrichment scraper for GitHub Actions (Wave 2: curl_cffi + fixed parsers)."""
import argparse
import gzip
import html as html_mod
import json
import os
import random
import re
import time
import urllib.parse
from pathlib import Path

try:
    from curl_cffi import requests as cffi_requests
    HAS_CFFI = True
except Exception:
    import urllib.request
    import urllib.error
    HAS_CFFI = False

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
SESSION = cffi_requests.Session(impersonate="chrome") if HAS_CFFI else None


def fetch(url: str, timeout: int = 20, retries: int = 2) -> tuple[int, str | None]:
    for attempt in range(retries + 1):
        try:
            if HAS_CFFI:
                r = SESSION.get(url, timeout=timeout, allow_redirects=True)
                if r.status_code == 200:
                    return 200, r.text
                if r.status_code in (404, 410):
                    return r.status_code, None
                if r.status_code in (403, 429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(1.5 * (attempt + 1) + random.uniform(0.2, 0.8))
                    continue
                return r.status_code, None
            else:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return resp.status, resp.read().decode("utf-8", errors="replace")
        except Exception:
            if attempt < retries:
                time.sleep(1.2 + random.uniform(0.2, 0.6))
                continue
            return 0, None
    return 0, None


def strip_tags(s: str) -> str:
    s = re.sub(r"<script[\s\S]*?</script>", " ", s, flags=re.I)
    s = re.sub(r"<style[\s\S]*?</style>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html_mod.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def clean_horse_name(name: str) -> str:
    s = (name or "").strip()
    s = re.sub(r"\s*\([A-Z]{2,4}\)\s*$", "", s).strip()
    s = re.sub(r"\s+", " ", s)
    return s


def slug_dash(name: str) -> str:
    s = clean_horse_name(name).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def slug_plus(name: str) -> str:
    s = clean_horse_name(name).lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s).strip()
    return urllib.parse.quote_plus(re.sub(r"\s+", " ", s))


def parse_sporthorse_data(page: str, url: str) -> dict | None:
    if not page:
        return None
    if "Horse Breeding and Performance Results" not in page and "Pedigree Chart by SporthorseData" not in page:
        return None
    if "Page not found" in page:
        return None

    def grab_field(label: str) -> str | None:
        m = re.search(rf"{re.escape(label)}:[\s\S]{{0,180}}?<div[^>]*class=\"field-item[^\"]*\"[^>]*>([\s\S]*?)</div>", page, re.I)
        if not m:
            m = re.search(rf"{re.escape(label)}:\s*</div>\s*<div[^>]*>([\s\S]*?)</div>", page, re.I)
        if not m:
            return None
        val = strip_tags(m.group(1))
        return val if val and val.lower() not in ("unknown", "---", "-") else None

    h1_m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", page, re.I)
    title = strip_tags(h1_m.group(1)) if h1_m else None

    ov_m = re.search(r"Overview:</strong>([\s\S]*?)</p>", page, re.I)
    ov = strip_tags(ov_m.group(1)) if ov_m else ""
    sire = None
    dam = None
    m_par = re.search(r"sired by\s+(.+?)\s*\(\d{4}\)\s+out of the mare\s+(.+?)\s*\(\d{4}\)", ov, re.I)
    if m_par:
        sire, dam = m_par.group(1).strip(), m_par.group(2).strip()
    if not sire or not dam:
        m_s = re.search(r"sired by\s+(.+?)(?:\s*\(\d{4}\))?\s+out of", ov, re.I)
        m_d = re.search(r"out of the mare\s+(.+?)(?:\s*\(\d{4}\)|\s+from|\.)", ov, re.I)
        if m_s: sire = m_s.group(1).strip()
        if m_d: dam = m_d.group(1).strip()

    def grab_td(label: str) -> str | None:
        m = re.search(rf"{re.escape(label)}:\s*</strong>\s*</td>\s*<td[^>]*>([^<]+)</td>", page, re.I)
        if not m:
            m = re.search(rf"{re.escape(label)}:[\s\S]{{0,60}}?</td>\s*<td[^>]*>([^<]+)</td>", page, re.I)
        if not m:
            return None
        v = strip_tags(m.group(1))
        return v if v and v.lower() != "unknown" else None

    ueln = grab_td("UELN Number")
    fei = grab_td("International FEI Registration Number")
    chip = grab_td("Microchip ID Number")
    sb_reg = grab_td("Studbook Registration Number")

    return {
        "source": "sporthorse-data",
        "url": url,
        "matched_name": title,
        "breed": grab_field("Breed"),
        "color": grab_field("Colour"),
        "sex": grab_field("Sex"),
        "dob": grab_field("Date of Birth"),
        "born_in": grab_field("Born In"),
        "comp_level": grab_field("Comp Level"),
        "ueln": ueln,
        "fei_no": fei,
        "microchip": chip,
        "studbook_reg": sb_reg,
        "sire": sire,
        "dam": dam,
        "breeder": grab_field("Breeder"),
        "owner": grab_field("Owner"),
    }


def parse_pedigree_online(page: str, url: str, source: str) -> dict | None:
    """Parser for allbreedpedigree.com & pedigreequery.com using data-g='1' & clickMenu."""
    if not page:
        return None
    if "is not in our database" in page or "No horses matched" in page:
        return None
    if "data-g='1'" not in page and 'data-g="1"' not in page and "rowspan=16" not in page.lower():
        return None

    # Primary: data-g='1' cells (exact Sire and Dam in order!)
    g1_cells = re.findall(r"<td[^>]*data-g=[\"']1[\"'][^>]*>([\s\S]*?)</td>", page, re.I)
    if len(g1_cells) < 2:
        g1_cells = re.findall(r"<td[^>]*rowspan=[\"']?16[\"']?[^>]*>([\s\S]*?)</td>", page, re.I)

    def cell_name(cell: str) -> str | None:
        m = re.search(r"<a[^>]+class=[\"']horseName[\"'][^>]*>([\s\S]*?)</a>", cell, re.I)
        if not m:
            m = re.search(r"<a[^>]+href=[\"'][^\"']+[\"'][^>]*>([\s\S]*?)</a>", cell, re.I)
        return strip_tags(m.group(1)) if m else None

    sire = cell_name(g1_cells[0]) if len(g1_cells) >= 1 else None
    dam = cell_name(g1_cells[1]) if len(g1_cells) >= 2 else None

    # Subject header block (between subjectinfo / font size=+2)
    text = strip_tags(page)
    by = None
    # Match line like "MARISHA APAL b. F, ARABIAN, 2006" or "BELONG TO ME (USA) b. H, 1989"
    m_sub = re.search(r"([A-Z0-9' .-]{2,60})\s*(?:\(([A-Z]{2,4})\))?\s+(?:[a-z/]+\.\s+)?([MFHGCS]),\s*(?:([A-Z ]+),\s*)?(\d{4})\b", text[:3500])
    subj_country = None
    subj_breed = None
    if m_sub:
        subj_country = m_sub.group(2)
        subj_breed = m_sub.group(4).strip() if m_sub.group(4) else None
        by = int(m_sub.group(5))

    reg_m = re.findall(r"\b((?:AHR|BAPS|QASB|PASB|GASB|AVS|ITSB|RASB|SBFAR|SBA|CAHR|AHSB|UAE|WAHO|UELN)\s*[#*]?\s*[A-Z0-9/-]+)", text[:4000])
    owner_m = re.search(r"Owner:\s*([^;\n]{2,80}?)(?:Breeder:|State Bred:|Foaled|$)", text[:4000])
    breeder_m = re.search(r"Breeder:\s*([^;\n]{2,80}?)(?:State Bred:|Foaled|Winnings|Show Record|$)", text[:4000])
    foaled_m = re.search(r"Foaled\s+([A-Za-z]+\s+\d{1,2},\s+\d{4}|\d{4})", text[:4000])

    if not sire and not dam and not reg_m:
        return None
    return {
        "source": source,
        "url": url,
        "birth_year": by,
        "country": subj_country,
        "breed": subj_breed,
        "foaled": foaled_m.group(1).strip() if foaled_m else None,
        "sire": sire,
        "dam": dam,
        "regs": reg_m[:8],
        "owner": owner_m.group(1).strip() if owner_m else None,
        "breeder": breeder_m.group(1).strip() if breeder_m else None,
    }


def search_arabianessence(name: str, target_by: int | None) -> dict | None:
    q = urllib.parse.quote_plus(clean_horse_name(name))
    code, page = fetch(f"https://www.arabianessence.tv/horses/?name={q}")
    if code != 200 or not page:
        return None
    # Find candidate links /horses/<slug>/<id>/
    cards = re.findall(r'<a[^>]+href="(https://www\.arabianessence\.tv/horses/[^"]+/\d+/)"[^>]*>([\s\S]*?)</a>', page, re.I)
    if not cards:
        return None
    cname = clean_horse_name(name).upper()
    best_url = None
    for href, inner in cards[:8]:
        t = strip_tags(inner).upper()
        if cname in t:
            best_url = href
            break
    if not best_url:
        return None
    code2, dpage = fetch(best_url)
    if code2 != 200 or not dpage:
        return None
    m = re.search(r'<h2 class="heading">([^<]+)</h2>[\s\S]{0,400}?\(\s*([^)]+?)\s+x\s+([^)]+?)\s*\)([\s\S]{0,300}?)<div', dpage, re.I)
    if not m:
        return None
    meta_txt = strip_tags(m.group(4))
    by_m = re.search(r"\b(19\d{2}|20[0-2]\d)\b", meta_txt)
    by = int(by_m.group(1)) if by_m else None
    if target_by and target_by > 1920 and by and abs(by - target_by) > 2:
        return None
    return {
        "source": "arabianessence",
        "url": best_url,
        "matched_name": strip_tags(m.group(1)),
        "sire": strip_tags(m.group(2)),
        "dam": strip_tags(m.group(3)),
        "birth_year": by,
        "meta": meta_txt,
    }


def run_sport_fei(targets: list[dict], out_f, limit: int, offset: int) -> dict:
    batch = targets[offset: offset + limit]
    stats = {"attempted": 0, "http_200": 0, "http_403": 0, "sporthorse_hits": 0, "fei_hits": 0, "ueln_found": 0, "sire_found": 0, "breed_found": 0}
    for row in batch:
        stats["attempted"] += 1
        slug = slug_dash(row["name"])
        if not slug:
            continue
        url = f"https://sporthorse-data.com/pedigree/{slug}"
        code, page = fetch(url)
        if code == 200:
            stats["http_200"] += 1
        elif code == 403:
            stats["http_403"] += 1
        parsed = parse_sporthorse_data(page, url) if page else None
        if parsed and (parsed.get("sire") or parsed.get("ueln") or parsed.get("breed") or parsed.get("fei_no")):
            stats["sporthorse_hits"] += 1
            if parsed.get("ueln"): stats["ueln_found"] += 1
            if parsed.get("sire"): stats["sire_found"] += 1
            if parsed.get("breed"): stats["breed_found"] += 1
            if parsed.get("fei_no"): stats["fei_hits"] += 1
            out_f.write(json.dumps({"horse_id": row["id"], "target_name": row["name"], "target_breed": row["breed"], **parsed}, ensure_ascii=False) + "\n")
        time.sleep(random.uniform(0.35, 0.65))
    return stats


def run_pedigree_online(targets: list[dict], out_f, limit: int, offset: int, primary: str) -> dict:
    batch = targets[offset: offset + limit]
    stats = {"attempted": 0, "http_200": 0, "http_403": 0, "hits": 0, "ae_hits": 0, "sire_found": 0, "dam_found": 0, "reg_found": 0, "by_found": 0}
    base = "https://www.allbreedpedigree.com" if primary == "allbreed" else "https://www.pedigreequery.com"
    for row in batch:
        stats["attempted"] += 1
        sp = slug_plus(row["name"])
        if not sp:
            continue
        url = f"{base}/{sp}"
        code, page = fetch(url)
        if code == 200:
            stats["http_200"] += 1
        elif code == 403:
            stats["http_403"] += 1
        parsed = parse_pedigree_online(page, url, primary) if page else None
        # Check birth_year sanity if both target and scraped have real birth_year
        if parsed and row.get("by") and row["by"] > 1920 and parsed.get("birth_year") and abs(row["by"] - parsed["birth_year"]) > 2:
            # Try suffix '2' for homonyms
            code2, page2 = fetch(f"{url}2")
            p2 = parse_pedigree_online(page2, f"{url}2", primary) if page2 else None
            if p2 and p2.get("birth_year") and abs(row["by"] - p2["birth_year"]) <= 2:
                parsed = p2
            else:
                parsed = None
        if parsed and (parsed.get("sire") or parsed.get("dam")):
            stats["hits"] += 1
            if parsed.get("sire"): stats["sire_found"] += 1
            if parsed.get("dam"): stats["dam_found"] += 1
            if parsed.get("regs"): stats["reg_found"] += 1
            if parsed.get("birth_year"): stats["by_found"] += 1
            out_f.write(json.dumps({"horse_id": row["id"], "target_name": row["name"], "target_by": row["by"], **parsed}, ensure_ascii=False) + "\n")
        elif primary == "allbreed":
            ae = search_arabianessence(row["name"], row.get("by"))
            if ae:
                stats["hits"] += 1
                stats["ae_hits"] += 1
                if ae.get("sire"): stats["sire_found"] += 1
                if ae.get("dam"): stats["dam_found"] += 1
                out_f.write(json.dumps({"horse_id": row["id"], "target_name": row["name"], "target_by": row["by"], **ae}, ensure_ascii=False) + "\n")
        time.sleep(random.uniform(0.35, 0.7))
    return stats


def run_vniik_catalog(turk_targets: list[dict], out_f, max_pages: int) -> dict:
    by_chip = {}
    by_name_by = {}
    by_name = {}
    for r in turk_targets:
        if r.get("chip") and r["chip"] not in ("0", ""):
            by_chip[str(r["chip"]).strip()] = r
        cn = clean_horse_name(r["name"]).upper()
        if cn:
            by_name.setdefault(cn, []).append(r)
            if r.get("by"):
                by_name_by.setdefault((cn, int(r["by"])), []).append(r)

    stats = {"pages_fetched": 0, "vniik_rows": 0, "chip_matches": 0, "exact_name_by_matches": 0, "name_only_matches": 0}
    for page_num in range(1, max_pages + 1):
        url = f"https://www.base.ruhorses.ru/horses/8/en?page={page_num}"
        code, page = fetch(url)
        if code != 200 or not page:
            break
        stats["pages_fetched"] += 1
        rows_html = re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", page, re.I)
        for tr in rows_html:
            tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr, re.I)
            if len(tds) < 8:
                continue
            name_cell = tds[0]
            href_m = re.search(r"href=[\"']([^\"']+)[\"']", name_cell)
            v_name = strip_tags(name_cell)
            v_color = strip_tags(tds[1])
            v_sex = strip_tags(tds[2])
            v_by_str = strip_tags(tds[3])
            v_by = int(v_by_str) if v_by_str.isdigit() else None
            v_chip = strip_tags(tds[4])
            v_sire = strip_tags(tds[5])
            v_dam = strip_tags(tds[6])
            v_breed = strip_tags(tds[7])
            v_breeder = strip_tags(tds[8]) if len(tds) > 8 else ""
            if not v_name or v_name.lower() == "name":
                continue
            stats["vniik_rows"] += 1
            norm_v = re.sub(r"^\d+\s+", "", v_name).strip().upper()
            norm_v = re.sub(r"\s+\d+$", "", norm_v).strip()
            matched_ids = []
            match_type = None
            if v_chip and v_chip in by_chip:
                matched_ids = [by_chip[v_chip]["id"]]
                match_type = "microchip"
                stats["chip_matches"] += 1
            elif v_by and (norm_v, v_by) in by_name_by:
                matched_ids = [x["id"] for x in by_name_by[(norm_v, v_by)]]
                match_type = "name_and_by"
                stats["exact_name_by_matches"] += 1
            elif norm_v in by_name and len(by_name[norm_v]) == 1 and not by_name[norm_v][0].get("by"):
                matched_ids = [by_name[norm_v][0]["id"]]
                match_type = "name_missing_by"
                stats["name_only_matches"] += 1

            if matched_ids:
                out_f.write(json.dumps({
                    "source": "vniik",
                    "matched_horse_ids": matched_ids,
                    "match_type": match_type,
                    "v_url": urllib.parse.urljoin("https://www.base.ruhorses.ru", href_m.group(1)) if href_m else None,
                    "v_name": v_name,
                    "color": v_color,
                    "sex": v_sex,
                    "birth_year": v_by,
                    "microchip": v_chip or None,
                    "sire": v_sire or None,
                    "dam": v_dam or None,
                    "breed": v_breed or None,
                    "breeder": v_breeder or None,
                }, ensure_ascii=False) + "\n")
        time.sleep(random.uniform(0.15, 0.3))
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True, choices=["sport_fei", "arabian_pedigree", "tb_pedigree", "vniik_catalog"])
    ap.add_argument("--targets", default="external-enrich/targets.json.gz")
    ap.add_argument("--outdir", default="external-enrich/out")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--limit", type=int, default=400)
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    with gzip.open(args.targets, "rt", encoding="utf-8") as f:
        bundle = json.load(f)

    out_path = Path(args.outdir) / f"{args.job}.jsonl"
    summary_path = Path(args.outdir) / f"{args.job}_summary.json"
    with open(out_path, "w", encoding="utf-8") as out_f:
        if args.job == "sport_fei":
            stats = run_sport_fei(bundle["sport_and_legally_imported"], out_f, args.limit, args.offset)
        elif args.job == "arabian_pedigree":
            combined = [x for x in bundle["sport_and_legally_imported"] if x["breed"] == "legally Imported"] + bundle["arabian_priority"]
            stats = run_pedigree_online(combined, out_f, args.limit, args.offset, "allbreed")
        elif args.job == "tb_pedigree":
            stats = run_pedigree_online(bundle["tb_priority"], out_f, args.limit, args.offset, "pedigreequery")
        elif args.job == "vniik_catalog":
            stats = run_vniik_catalog(bundle["turkoman_gap"], out_f, max_pages=min(args.limit, 1200))

    summary_path.write_text(json.dumps({"job": args.job, "has_cffi": HAS_CFFI, "offset": args.offset, "limit": args.limit, **stats}, indent=2))
    print(json.dumps({"job": args.job, "has_cffi": HAS_CFFI, **stats}))


if __name__ == "__main__":
    main()
