#!/usr/bin/env python3
"""Priority-ordered external equine enrichment scraper for GitHub Actions."""
import argparse
import gzip
import html as html_mod
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def fetch(url: str, timeout: int = 18, retries: int = 2) -> str | None:
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(1.5 * (attempt + 1) + random.uniform(0.2, 0.8))
                continue
            return None
        except Exception:
            if attempt < retries:
                time.sleep(1.0 + random.uniform(0.2, 0.6))
                continue
            return None
    return None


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
    if not page or ("Horse Breeding and Performance Results" not in page and "Pedigree Chart by SporthorseData" not in page):
        return None
    if "Page not found" in page or "Access denied" in page:
        return None

    def grab_field(label: str) -> str | None:
        m = re.search(rf"{re.escape(label)}:\s*</div>\s*<div[^>]*>([\s\S]*?)</div>", page, re.I)
        if not m:
            m = re.search(rf"{re.escape(label)}:[\s\S]{{0,120}}?<div[^>]*class=\"field-item[^\"]*\"[^>]*>([\s\S]*?)</div>", page, re.I)
        if not m:
            return None
        val = strip_tags(m.group(1))
        return val if val and val.lower() not in ("unknown", "---", "-") else None

    h1_m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", page, re.I)
    title = strip_tags(h1_m.group(1)) if h1_m else None

    # Parse overview sentence for sire/dam/dob/country
    ov_m = re.search(r"Overview:</strong>([\s\S]*?)</p>", page, re.I)
    ov = strip_tags(ov_m.group(1)) if ov_m else ""
    sire = None
    dam = None
    m_par = re.search(r"sired by\s+(.+?)\s*\(\d{4}\)\s+out of the mare\s+(.+?)\s*\(\d{4}\)", ov, re.I)
    if m_par:
        sire, dam = m_par.group(1).strip(), m_par.group(2).strip()

    ueln = None
    m_ueln = re.search(r"UELN Number:\s*</td>\s*<td[^>]*>([^<]+)</td>", page, re.I)
    if m_ueln:
        v = strip_tags(m_ueln.group(1))
        if v.lower() != "unknown":
            ueln = v
    fei = None
    m_fei = re.search(r"International FEI Registration Number:\s*</td>\s*<td[^>]*>([^<]+)</td>", page, re.I)
    if m_fei:
        v = strip_tags(m_fei.group(1))
        if v.lower() != "unknown":
            fei = v
    chip = None
    m_chip = re.search(r"Microchip ID Number:\s*</td>\s*<td[^>]*>([^<]+)</td>", page, re.I)
    if m_chip:
        v = strip_tags(m_chip.group(1))
        if v.lower() != "unknown":
            chip = v

    # Fallback from pedigree table first two links if overview didn't match
    ped_m = re.search(r"Pedigree Chart by SporthorseData([\s\S]*?)</table>", page, re.I)
    if ped_m and (not sire or not dam):
        links = re.findall(r"<a[^>]+href=\"/pedigree/[^\"]+\"[^>]*>([\s\S]*?)</a>", ped_m.group(1), re.I)
        cleaned = [strip_tags(x).split(" ")[0:4] for x in links]
        # Usually sire is first td link in row 1, dam in lower half; keep overview as primary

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
        "sire": sire,
        "dam": dam,
        "breeder": grab_field("Breeder"),
        "owner": grab_field("Owner"),
    }


def parse_pedigree_online(page: str, url: str, source: str) -> dict | None:
    """Parser for allbreedpedigree.com & pedigreequery.com HTML."""
    if not page:
        return None
    if "is not in our database" in page or "No horses matched" in page or "Search Results" in page and "Pedigree" not in page:
        return None
    # Main header line usually has bold horse name + breed + year
    text = strip_tags(page)
    if "Horse:" not in page and "PEDIGREE" not in text.upper():
        return None

    # Extract header block near top of pedigree
    m_hdr = re.search(r"<font[^>]*size=[\"']?\+?2[\"']?[^>]*><b>([^<]+)</b></font>([\s\S]{0,500}?)(?:<table|<br><br>)", page, re.I)
    if not m_hdr:
        # fallback plain regex in stripped text
        m_t = re.search(r"Horse:\s*[^\n]+?\s+([A-Z0-9' .-]{2,60})\s+(?:\([A-Z]{2,4}\)\s+)?([a-z/]+\.\s+[A-Z],\s+(?:[A-Z ]+,\s+)?\d{4})", text)
        if not m_t:
            return None

    # Extract direct links from pedigree table (first cell = subject, 2nd cell = sire, half-way = dam)
    # In allbreedpedigree/pedigreequery, each cell has <td rowspan=16 ...><a href=...>SIRE</a>
    sire = None
    dam = None
    r16 = re.findall(r"<td[^>]*rowspan=[\"']?16[\"']?[^>]*>([\s\S]*?)</td>", page, re.I)
    if len(r16) >= 2:
        def first_link_name(cell: str) -> str | None:
            lm = re.search(r"<a[^>]+href=[\"'][^\"']+[\"'][^>]*>([\s\S]*?)</a>", cell, re.I)
            return strip_tags(lm.group(1)) if lm else None
        sire = first_link_name(r16[0])
        dam = first_link_name(r16[1])

    # Extract year, breed, color, sex, reg numbers from text header
    by = None
    m_by = re.search(r"\b(18\d{2}|19\d{2}|20[0-2]\d)\b", text[:2500])
    if m_by:
        by = int(m_by.group(1))
    reg_m = re.findall(r"\b((?:AHR|BAPS|QASB|PASB|GASB|AVS|ITSB|RASB|SBFAR|SBA|CAHR|AHSB|UAE|WAHO|UELN)\s*[#*]?\s*[A-Z0-9/-]+)", text[:3000])
    owner_m = re.search(r"Owner:\s*([^;\n]{2,80}?)(?:Breeder:|State Bred:|Foaled|$)", text[:3000])
    breeder_m = re.search(r"Breeder:\s*([^;\n]{2,80}?)(?:State Bred:|Foaled|Winnings|Show Record|$)", text[:3000])
    foaled_m = re.search(r"Foaled\s+([A-Za-z]+\s+\d{1,2},\s+\d{4}|\d{4})", text[:3000])

    if not sire and not dam and not reg_m:
        return None
    return {
        "source": source,
        "url": url,
        "birth_year": by,
        "foaled": foaled_m.group(1).strip() if foaled_m else None,
        "sire": sire,
        "dam": dam,
        "regs": reg_m[:8],
        "owner": owner_m.group(1).strip() if owner_m else None,
        "breeder": breeder_m.group(1).strip() if breeder_m else None,
    }


def run_sport_fei(targets: list[dict], out_f, limit: int, offset: int) -> dict:
    batch = targets[offset: offset + limit]
    stats = {"attempted": 0, "sporthorse_hits": 0, "fei_hits": 0, "ueln_found": 0, "sire_found": 0, "breed_found": 0}
    for row in batch:
        stats["attempted"] += 1
        slug = slug_dash(row["name"])
        if not slug:
            continue
        url = f"https://sporthorse-data.com/pedigree/{slug}"
        page = fetch(url)
        parsed = parse_sporthorse_data(page, url) if page else None
        if parsed and (parsed.get("sire") or parsed.get("ueln") or parsed.get("breed") or parsed.get("fei_no")):
            stats["sporthorse_hits"] += 1
            if parsed.get("ueln"):
                stats["ueln_found"] += 1
            if parsed.get("sire"):
                stats["sire_found"] += 1
            if parsed.get("breed"):
                stats["breed_found"] += 1
            if parsed.get("fei_no"):
                stats["fei_hits"] += 1
            out_f.write(json.dumps({"horse_id": row["id"], "target_name": row["name"], "target_breed": row["breed"], **parsed}, ensure_ascii=False) + "\n")
        time.sleep(random.uniform(0.25, 0.45))
    return stats


def run_pedigree_online(targets: list[dict], out_f, limit: int, offset: int, primary: str) -> dict:
    batch = targets[offset: offset + limit]
    stats = {"attempted": 0, "hits": 0, "sire_found": 0, "dam_found": 0, "reg_found": 0, "by_found": 0}
    base = "https://www.allbreedpedigree.com" if primary == "allbreed" else "https://www.pedigreequery.com"
    for row in batch:
        stats["attempted"] += 1
        sp = slug_plus(row["name"])
        if not sp:
            continue
        url = f"{base}/{sp}"
        page = fetch(url)
        parsed = parse_pedigree_online(page, url, primary) if page else None
        if parsed and (parsed.get("sire") or parsed.get("dam")):
            stats["hits"] += 1
            if parsed.get("sire"):
                stats["sire_found"] += 1
            if parsed.get("dam"):
                stats["dam_found"] += 1
            if parsed.get("regs"):
                stats["reg_found"] += 1
            if parsed.get("birth_year"):
                stats["by_found"] += 1
            out_f.write(json.dumps({"horse_id": row["id"], "target_name": row["name"], "target_by": row["by"], **parsed}, ensure_ascii=False) + "\n")
        time.sleep(random.uniform(0.35, 0.65))
    return stats


def run_vniik_catalog(turk_targets: list[dict], out_f, max_pages: int) -> dict:
    # Build lookup maps from our Turkoman gap cohort
    by_chip = {}
    by_name = {}
    for r in turk_targets:
        if r.get("chip") and r["chip"] not in ("0", ""):
            by_chip[str(r["chip"]).strip()] = r
        cn = clean_horse_name(r["name"]).upper()
        if cn:
            by_name.setdefault(cn, []).append(r)

    stats = {"pages_fetched": 0, "vniik_rows": 0, "chip_matches": 0, "name_matches": 0}
    for page_num in range(1, max_pages + 1):
        url = f"https://www.base.ruhorses.ru/horses/8/en?page={page_num}"
        page = fetch(url)
        if not page:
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
            v_by = strip_tags(tds[3])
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
            elif norm_v in by_name:
                matched_ids = [x["id"] for x in by_name[norm_v]]
                match_type = "name"
                stats["name_matches"] += 1
            # Write all matched rows (and catalog sample)
            if matched_ids or page_num <= 20:
                out_f.write(json.dumps({
                    "source": "vniik",
                    "matched_horse_ids": matched_ids,
                    "match_type": match_type,
                    "v_url": urllib.parse.urljoin("https://www.base.ruhorses.ru", href_m.group(1)) if href_m else None,
                    "v_name": v_name,
                    "color": v_color,
                    "sex": v_sex,
                    "birth_year": int(v_by) if v_by.isdigit() else None,
                    "microchip": v_chip or None,
                    "sire": v_sire or None,
                    "dam": v_dam or None,
                    "breed": v_breed or None,
                    "breeder": v_breeder or None,
                }, ensure_ascii=False) + "\n")
        time.sleep(random.uniform(0.2, 0.4))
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
            # Include legally Imported (many are Polish/French Arabians!) + arabian_priority
            combined = [x for x in bundle["sport_and_legally_imported"] if x["breed"] == "legally Imported"] + bundle["arabian_priority"]
            stats = run_pedigree_online(combined, out_f, args.limit, args.offset, "allbreed")
        elif args.job == "tb_pedigree":
            stats = run_pedigree_online(bundle["tb_priority"], out_f, args.limit, args.offset, "pedigreequery")
        elif args.job == "vniik_catalog":
            stats = run_vniik_catalog(bundle["turkoman_gap"], out_f, max_pages=min(args.limit, 1200))

    summary_path.write_text(json.dumps({"job": args.job, "offset": args.offset, "limit": args.limit, **stats}, indent=2))
    print(json.dumps({"job": args.job, **stats}))


if __name__ == "__main__":
    main()
