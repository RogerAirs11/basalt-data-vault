#!/usr/bin/env python3
"""Wave 4: chunked VNIIK (Breeds 1/9/11) + sequential 429-safe PedigreeQuery retry."""
import argparse
import concurrent.futures
import gzip
import html as html_mod
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def fetch(url: str, timeout: int = 8, retry_429: bool = False) -> tuple[int, str | None]:
    max_tries = 4 if retry_429 else 2
    for attempt in range(max_tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return e.code, None
            if e.code == 429 and retry_429 and attempt < max_tries - 1:
                time.sleep(1.5 * (2 ** attempt) + random.uniform(0.1, 0.5))
                continue
            if e.code in (429, 500, 502, 503, 504) and attempt == 0:
                time.sleep(0.8)
                continue
            return e.code, None
        except Exception:
            if attempt == 0:
                time.sleep(0.4)
                continue
            return 0, None
    return 0, None


def strip_tags(s: str) -> str:
    s = re.sub(r"<script[\s\S]*?</script>", " ", s, flags=re.I)
    s = re.sub(r"<style[\s\S]*?</style>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html_mod.unescape(s)).strip()


def clean_horse_name(name: str) -> str:
    s = (name or "").strip()
    s = re.sub(r"\s*\([A-Z]{2,4}\)\s*$", "", s).strip()
    return re.sub(r"\s+", " ", s)


def slug_plus(name: str) -> str:
    s = clean_horse_name(name).lower()
    s = re.sub(r"[^a-z0-9\s]+", " ", s).strip()
    return urllib.parse.quote_plus(re.sub(r"\s+", " ", s))


def parse_pedigree_query(page: str, url: str) -> dict | None:
    if not page or "is not in our database" in page or "No horses matched" in page:
        return None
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

    text = strip_tags(page)
    by = None
    subj_country = None
    m_sub = re.search(r"([A-Z0-9' .-]{2,60})\s*(?:\(([A-Z]{2,4})\))?\s+(?:[a-z/]+\.\s+)?([MFHGCS]),\s*(?:[A-Z ]+,\s*)?(\d{4})\b", text[:3500])
    if m_sub:
        subj_country = m_sub.group(2)
        by = int(m_sub.group(4))

    reg_m = re.findall(r"\b((?:AHR|BAPS|QASB|PASB|GASB|AVS|ITSB|RASB|SBFAR|SBA|CAHR|AHSB|UAE|WAHO|UELN|TJC)\s*[#*]?\s*[A-Z0-9/-]+)", text[:4000])
    owner_m = re.search(r"Owner:\s*([^;\n]{2,80}?)(?:Breeder:|State Bred:|Foaled|$)", text[:4000])
    breeder_m = re.search(r"Breeder:\s*([^;\n]{2,80}?)(?:State Bred:|Foaled|Winnings|Show Record|$)", text[:4000])
    foaled_m = re.search(r"Foaled\s+([A-Za-z]+\s+\d{1,2},\s+\d{4}|\d{4})", text[:4000])

    if not sire and not dam and not reg_m:
        return None
    return {
        "source": "pedigreequery",
        "url": url,
        "birth_year": by,
        "country": subj_country,
        "foaled": foaled_m.group(1).strip() if foaled_m else None,
        "sire": sire,
        "dam": dam,
        "regs": reg_m[:8],
        "owner": owner_m.group(1).strip() if owner_m else None,
        "breeder": breeder_m.group(1).strip() if breeder_m else None,
    }


def run_pq_seq(targets: list[dict], out_f, offset: int, limit: int) -> dict:
    batch = targets[offset: offset + limit]
    stats = {"attempted": 0, "http_200": 0, "http_403": 0, "http_404": 0, "http_429": 0, "hits": 0, "sire_found": 0, "dam_found": 0, "by_found": 0}
    consec_403 = 0
    for row in batch:
        sp = slug_plus(row["name"])
        if not sp:
            continue
        url = f"https://www.pedigreequery.com/{sp}"
        code, page = fetch(url, timeout=8, retry_429=True)
        stats["attempted"] += 1
        if code == 200:
            stats["http_200"] += 1
            consec_403 = 0
        elif code == 403:
            stats["http_403"] += 1
            consec_403 += 1
            if consec_403 >= 25:
                break
        elif code == 404:
            stats["http_404"] += 1
            consec_403 = 0
        elif code == 429:
            stats["http_429"] += 1
        parsed = parse_pedigree_query(page, url) if (code == 200 and page) else None
        if parsed and row.get("by") and row["by"] > 1920 and parsed.get("birth_year") and abs(row["by"] - parsed["birth_year"]) > 2:
            c2, p2 = fetch(f"{url}2", timeout=8, retry_429=True)
            q2 = parse_pedigree_query(p2, f"{url}2") if c2 == 200 and p2 else None
            if q2 and q2.get("birth_year") and abs(row["by"] - q2["birth_year"]) <= 2:
                parsed = q2
            else:
                parsed = None
        if parsed and (parsed.get("sire") or parsed.get("dam")):
            stats["hits"] += 1
            if parsed.get("sire"): stats["sire_found"] += 1
            if parsed.get("dam"): stats["dam_found"] += 1
            if parsed.get("birth_year"): stats["by_found"] += 1
            out_f.write(json.dumps({"horse_id": row["id"], "target_name": row["name"], "target_by": row.get("by"), **parsed}, ensure_ascii=False) + "\n")
            out_f.flush()
        time.sleep(random.uniform(0.22, 0.38))
    return stats


def run_vniik_breed(all_targets: list[dict], out_f, breed_num: int, p_start: int, p_end: int) -> dict:
    by_chip, by_name_by, by_name = {}, {}, {}
    for r in all_targets:
        hid = r.get("id") or r.get("i")
        name = r.get("name_latin") or r.get("name") or r.get("n") or ""
        by = r.get("birth_year") if r.get("birth_year") is not None else r.get("by")
        chip = r.get("microchip_no") or r.get("chip") or r.get("c")
        item = {"id": hid, "name": name, "by": by, "chip": chip}
        if chip and str(chip) not in ("0", ""):
            by_chip[str(chip).strip()] = item
        cn = clean_horse_name(name).upper()
        if cn:
            by_name.setdefault(cn, []).append(item)
            if by:
                by_name_by.setdefault((cn, int(by)), []).append(item)

    stats = {"breed_num": breed_num, "p_start": p_start, "p_end": p_end, "pages_fetched": 0, "vniik_rows": 0, "chip_matches": 0, "exact_name_by_matches": 0, "name_only_matches": 0}
    lock = threading.Lock()

    def fetch_page(page_num):
        url = f"https://www.base.ruhorses.ru/horses/{breed_num}/en?page={page_num}"
        code, page = fetch(url, timeout=10)
        if code != 200 or not page:
            return
        rows_html = re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", page, re.I)
        local_rows = 0
        local_matches = []
        for tr in rows_html:
            tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr, re.I)
            if len(tds) < 8:
                continue
            name_cell = tds[0]
            href_m = re.search(r"href=[\"']([^\"']+)[\"']", name_cell)
            v_name = strip_tags(name_cell)
            if not v_name or v_name.lower() == "name":
                continue
            local_rows += 1
            v_color = strip_tags(tds[1])
            v_sex = strip_tags(tds[2])
            v_by_str = strip_tags(tds[3])
            v_by = int(v_by_str) if v_by_str.isdigit() else None
            v_chip = strip_tags(tds[4])
            v_sire = strip_tags(tds[5])
            v_dam = strip_tags(tds[6])
            v_breed = strip_tags(tds[7])
            v_breeder = strip_tags(tds[8]) if len(tds) > 8 else ""

            norm_v = re.sub(r"^\d+\s+", "", v_name).strip().upper()
            norm_v = re.sub(r"\s+\d+$", "", norm_v).strip()
            norm_v = re.sub(r"\s*\([A-Z]{2,5}\)\s*$", "", norm_v).strip()
            matched_ids, match_type = [], None
            if v_chip and v_chip in by_chip:
                matched_ids, match_type = [by_chip[v_chip]["id"]], "microchip"
            elif v_by and (norm_v, v_by) in by_name_by:
                matched_ids, match_type = [x["id"] for x in by_name_by[(norm_v, v_by)]], "name_and_by"
            elif norm_v in by_name and len(by_name[norm_v]) == 1 and not by_name[norm_v][0].get("by"):
                matched_ids, match_type = [by_name[norm_v][0]["id"]], "name_missing_by"

            if matched_ids:
                local_matches.append({
                    "source": f"vniik_{breed_num}",
                    "matched_horse_ids": matched_ids,
                    "match_type": match_type,
                    "v_url": urllib.parse.urljoin("https://www.base.ruhorses.ru", href_m.group(1)) if href_m else None,
                    "v_name": v_name,
                    "color": v_color or None,
                    "sex": v_sex or None,
                    "birth_year": v_by,
                    "microchip": v_chip or None,
                    "sire": v_sire or None,
                    "dam": v_dam or None,
                    "breed": v_breed or None,
                    "breeder": v_breeder or None,
                })
        with lock:
            stats["pages_fetched"] += 1
            stats["vniik_rows"] += local_rows
            for m in local_matches:
                if m["match_type"] == "microchip": stats["chip_matches"] += 1
                elif m["match_type"] == "name_and_by": stats["exact_name_by_matches"] += 1
                else: stats["name_only_matches"] += 1
                out_f.write(json.dumps(m, ensure_ascii=False) + "\n")
            if local_matches:
                out_f.flush()

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(fetch_page, range(p_start, p_end + 1)))
    return stats


VNIIK_RANGES = {
    "vniik_1a_1": (1, 1, 840),
    "vniik_1a_2": (1, 841, 1680),
    "vniik_1a_3": (1, 1681, 2510),
    "vniik_9_1": (9, 1, 1150),
    "vniik_9_2": (9, 1151, 2300),
    "vniik_9_3": (9, 2301, 3454),
    "vniik_11": (11, 1, 472),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    ap.add_argument("--pq-retry", default="external-enrich/tb_retry.json.gz")
    ap.add_argument("--all-targets", default="external-enrich/all_targets.json.gz")
    ap.add_argument("--outdir", default="external-enrich/out")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    out_path = Path(args.outdir) / f"{args.job}.jsonl"
    summary_path = Path(args.outdir) / f"{args.job}_summary.json"

    with open(out_path, "w", encoding="utf-8") as out_f:
        if args.job.startswith("pq_retry_"):
            idx = int(args.job.split("_")[-1])
            with gzip.open(args.pq_retry, "rt", encoding="utf-8") as f:
                rem = json.load(f)
            chunk = (len(rem) + 5) // 6
            stats = run_pq_seq(rem, out_f, idx * chunk, chunk)
        elif args.job in VNIIK_RANGES:
            bnum, ps, pe = VNIIK_RANGES[args.job]
            with gzip.open(args.all_targets, "rt", encoding="utf-8") as f:
                all_t = json.load(f)
            stats = run_vniik_breed(all_t, out_f, bnum, ps, pe)
        else:
            raise ValueError(f"Unknown job: {args.job}")

    summary_path.write_text(json.dumps({"job": args.job, **stats}, indent=2))
    print(json.dumps({"job": args.job, **stats}))


if __name__ == "__main__":
    main()
