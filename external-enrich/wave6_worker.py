#!/usr/bin/env python3
import argparse, gzip, html as html_mod, json, os, re, time, urllib.error, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def norm(s):
    s = re.sub(r"^\d+\s+", "", (s or "").strip())
    s = re.sub(r"\s*\([A-Z]{2,5}\)\s*$", "", s)
    s = re.sub(r"\s+\d+$", "", s)
    return re.sub(r"[^A-Z0-9]+", " ", s.upper()).strip()

def strip_tags(s):
    s = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

def fetch(url, timeout=15):
    for att in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return e.code, None
            time.sleep(1.5 * (att + 1))
        except Exception:
            time.sleep(0.8 * (att + 1))
    return 0, None

def run_vniik(bnum, out_f):
    with gzip.open("external-enrich/all_targets.json.gz", "rt", encoding="utf-8") as f:
        targets = json.load(f)
    by_chip, by_name = {}, {}
    for t in targets:
        ch = (t.get("chip") or "").strip()
        if len(ch) >= 6:
            by_chip.setdefault(ch, []).append(t)
        k = norm(t.get("name"))
        if k and len(k) >= 3:
            by_name.setdefault(k, []).append(t)

    code, p1 = fetch(f"https://www.base.ruhorses.ru/horses/{bnum}/en?page=1")
    if code != 200 or not p1 or "<table" not in p1:
        print(f"VNIIK {bnum}: empty/unavailable ({code})")
        return
    title_m = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", p1, re.I)
    btitle = strip_tags(title_m.group(1)) if title_m else f"breed_{bnum}"
    pages = [int(x) for x in re.findall(r"page=(\d+)", p1)]
    max_p = min(max(pages) if pages else 1, 1500)
    print(f"VNIIK {bnum} ({btitle}): max_p={max_p}")

    hits = 0
    for page_num in range(1, max_p + 1):
        if page_num == 1:
            page = p1
        else:
            c, page = fetch(f"https://www.base.ruhorses.ru/horses/{bnum}/en?page={page_num}")
            if c != 200 or not page:
                continue
        trs = re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", page, re.I)
        row_cnt = 0
        for tr in trs:
            tds = re.findall(r"<td[^>]*>([\s\S]*?)</td>", tr, re.I)
            if len(tds) < 8:
                continue
            row_cnt += 1
            href_m = re.search(r'href="([^"]+)"', tds[0])
            v_url = ("https://www.base.ruhorses.ru" + href_m.group(1)) if href_m and href_m.group(1).startswith("/") else (href_m.group(1) if href_m else "")
            v_name = strip_tags(tds[0])
            v_sex = strip_tags(tds[1])
            v_color = strip_tags(tds[2])
            v_by_s = strip_tags(tds[3])
            v_by = int(v_by_s) if v_by_s.isdigit() else None
            v_sire = strip_tags(tds[4])
            v_dam = strip_tags(tds[5])
            v_chip = strip_tags(tds[6])
            v_breed = strip_tags(tds[7])
            v_breeder = strip_tags(tds[8]) if len(tds) > 8 else ""
            matches = []
            mtype = None
            if len(v_chip) >= 6 and v_chip in by_chip:
                matches = by_chip[v_chip]
                mtype = "microchip"
            else:
                k = norm(v_name)
                if k in by_name:
                    for t in by_name[k]:
                        tby = t.get("by")
                        if tby and tby > 1920 and v_by and abs(tby - v_by) <= 2:
                            matches.append(t)
                            mtype = "name_by"
                        elif not tby or tby <= 1920:
                            matches.append(t)
                            mtype = "name_missing_by"
            if matches:
                hits += 1
                out_f.write(json.dumps({
                    "source": f"vniik_{bnum}", "match_type": mtype,
                    "matched_horse_ids": [m["id"] for m in matches],
                    "name": v_name, "sex": v_sex or None, "color": v_color or None,
                    "birth_year": v_by, "sire": v_sire or None, "dam": v_dam or None,
                    "microchip": v_chip or None, "breed": v_breed or btitle,
                    "breeder": v_breeder or None, "url": v_url,
                }, ensure_ascii=False) + "\n")
        if row_cnt == 0:
            break
    print(f"VNIIK {bnum} done: hits={hits}")

def run_pq(out_f):
    rows = json.load(open("external-enrich/wave6_pq_targets.json", encoding="utf-8"))
    hits = 0
    for idx, row in enumerate(rows, 1):
        cn = re.sub(r"\s*\([A-Z]{2,4}\)\s*$", "", row["name"] or "").strip()
        sp = urllib.parse.quote_plus(re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]+", " ", cn.lower()).strip()))
        if not sp:
            continue
        url = f"https://www.pedigreequery.com/{sp}"
        code, page = fetch(url, timeout=12)
        if code == 200 and page and "is not in our database" not in page and "No horses matched" not in page:
            g1 = re.findall(r"<td[^>]*data-g=[\"\']1[\"\'][^>]*>([\s\S]*?)</td>", page, re.I)
            if len(g1) < 2:
                g1 = re.findall(r"<td[^>]*rowspan=[\"\']?16[\"\']?[^>]*>([\s\S]*?)</td>", page, re.I)
            def cname(c):
                m = re.search(r"<a[^>]+class=[\"\']horseName[\"\'][^>]*>([\s\S]*?)</a>", c, re.I) or re.search(r"<a[^>]+href=[\"\'][^\"\']+[\"\'][^>]*>([\s\S]*?)</a>", c, re.I)
                return strip_tags(m.group(1)) if m else None
            sire = cname(g1[0]) if len(g1) >= 1 else None
            dam = cname(g1[1]) if len(g1) >= 2 else None
            txt = strip_tags(page)
            m_sub = re.search(r"([A-Z0-9\x27 .-]{2,60})\s*(?:\(([A-Z]{2,4})\))?\s+(?:[a-z/]+\.\s+)?([MFHGCS]),\s*(?:[A-Z ]+,\s*)?(\d{4})\b", txt[:3500])
            p_by = int(m_sub.group(4)) if m_sub else None
            m_col = re.search(r"\b(b\.|br\.|ch\.|gr\.|dkb/br\.|blk\.|ro\.|d\.b\.)\s+[MFHGCS],", txt[:3500])
            if sire or dam:
                hits += 1
                out_f.write(json.dumps({
                    "source": "pedigreequery", "horse_id": row["id"], "target_name": row["name"],
                    "target_by": row["by"], "target_breed": row["breed"], "url": url,
                    "birth_year": p_by, "country": m_sub.group(2) if m_sub else None,
                    "color": m_col.group(1) if m_col else None, "sire": sire, "dam": dam
                }, ensure_ascii=False) + "\n")
        time.sleep(0.35)
    print(f"PQ done: {hits}/{len(rows)}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job", required=True)
    args = ap.parse_args()
    os.makedirs("external-enrich/out", exist_ok=True)
    with open(f"external-enrich/out/{args.job}.jsonl", "w", encoding="utf-8") as out_f:
        if args.job == "pq_w6":
            run_pq(out_f)
        else:
            for b in args.job.replace("vniik_", "").split("_"):
                run_vniik(int(b), out_f)

if __name__ == "__main__":
    main()
