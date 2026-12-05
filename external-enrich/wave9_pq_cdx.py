#!/usr/bin/env python3
import argparse, gzip, html as html_mod, json, os, re, time, urllib.error, urllib.parse, urllib.request

UA = "Mozilla/5.0 (compatible; EquineRegistryResearch/1.0)"

def strip_tags(s):
    s = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

def http_get(url, timeout=12):
    for att in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None
            time.sleep(1.2 * (att + 1))
        except Exception:
            time.sleep(1.0 * (att + 1))
    return None

def slugify_pq(name):
    # Strip trailing country tag like " (GB)" or " (USA)" for PedigreeQuery URL slug
    clean = re.sub(r"\s*\([A-Z]{2,4}\)\s*$", "", name).strip()
    clean = re.sub(r"[^a-zA-Z0-9\s'-]", "", clean)
    slug = re.sub(r"\s+", "+", clean).lower()
    return slug, clean

def parse_pq_html(html, target, wb_url):
    # PedigreeQuery displays name + info + 5-gen pedigree table with data-g or rowspan=16
    title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    title = strip_tags(title_m.group(1)) if title_m else ""
    if "not found" in title.lower() or "no horse" in html.lower()[:2000]:
        return None

    # Metadata line often: "CHESTNUT MARE, 2012" or "BAY STALLION, 2005" or inside <span class="pedigreeInfo">
    by = None
    color = None
    sex = None
    m_meta = re.search(r"\b(19\d\d|20[0-2]\d)\b", strip_tags(html[:12000]))
    if m_meta:
        by = int(m_meta.group(1))
    m_col = re.search(r"\b(BAY|CHESTNUT|GREY|GRAY|BLACK|BROWN|DARK BAY|ROAN|PALOMINO|BUCKSKIN|DUN|WHITE)\b", strip_tags(html[:10000]), re.I)
    if m_col:
        color = m_col.group(1).title()
    m_sex = re.search(r"\b(STALLION|COLT|HORSE|GELDING|MARE|FILLY)\b", strip_tags(html[:10000]), re.I)
    if m_sex:
        sx = m_sex.group(1).upper()
        sex = "1" if sx in ("STALLION", "COLT", "HORSE", "GELDING") else "2"

    # Extract Gen 1 (sire & dam): PedigreeQuery uses <td ... rowspan=16 ...><a href="/...">Name</a>
    sire = dam = None
    g1 = re.findall(r"<td[^>]*rowspan=[\"']?16[\"']?[^>]*>([\s\S]*?)</td>", html, re.I)
    if len(g1) >= 2:
        def pick_name(cell):
            for m in re.finditer(r"<a\s+[^>]*href=[\"']([^\"']+)[\"'][^>]*>([\s\S]*?)</a>", cell, re.I):
                href, txt = m.group(1), strip_tags(m.group(2))
                if txt and not txt.startswith("[") and "pedigreequery" not in txt.lower():
                    return txt
            t = strip_tags(cell)
            return t.split("(")[0].strip() if t else None
        sire = pick_name(g1[0])
        dam = pick_name(g1[1])

    if not (sire or dam or by or color):
        return None
    return {
        "source": "wayback_pedigreequery",
        "wb_url": wb_url,
        "target_id": target["id"],
        "target_name": target["name_latin"],
        "target_by": target.get("birth_year"),
        "title": title,
        "birth_year": by,
        "color": color,
        "sex": sex,
        "sire": sire,
        "dam": dam,
    }

def lookup_one(target):
    slug, clean = slugify_pq(target["name_latin"] or "")
    if not slug or len(slug) < 2:
        return None
    cdx_u = (
        f"https://web.archive.org/cdx/search/cdx?url=www.pedigreequery.com/{urllib.parse.quote(slug)}"
        "&output=json&limit=2&fl=timestamp,original,statuscode&filter=statuscode:200&fastLatest=true"
    )
    raw = http_get(cdx_u, timeout=10)
    if not raw:
        return None
    try:
        rows = json.loads(raw)
    except Exception:
        return None
    if len(rows) < 2:
        return None
    ts, orig, _ = rows[1]
    wb_u = f"https://web.archive.org/web/{ts}id_/{orig}"
    html = http_get(wb_u, timeout=12)
    if not html:
        return None
    return parse_pq_html(html, target, wb_u)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--total-shards", type=int, default=4)
    args = ap.parse_args()

    with gzip.open("external-enrich/wave9_pq_targets.json.gz", "rt", encoding="utf-8") as f:
        targets = json.load(f)
    mine = [x for i, x in enumerate(targets) if (i % args.total_shards) == args.shard]
    os.makedirs("external-enrich/out_pq", exist_ok=True)
    out_p = f"external-enrich/out_pq/pq9_shard_{args.shard}.jsonl"
    hits = 0
    t0 = time.time()
    with open(out_p, "w", encoding="utf-8") as out:
        for idx, t in enumerate(mine, 1):
            res = lookup_one(t)
            if res:
                hits += 1
                out.write(json.dumps(res, ensure_ascii=False) + "\n")
                out.flush()
            if idx % 100 == 0:
                print(f"[pq9 shard {args.shard}] {idx}/{len(mine)} | hits={hits} | {time.time()-t0:.1f}s", flush=True)
            time.sleep(0.4)
    print(f"[pq9 shard {args.shard}] DONE: {hits}/{len(mine)} in {time.time()-t0:.1f}s", flush=True)

if __name__ == "__main__":
    main()
