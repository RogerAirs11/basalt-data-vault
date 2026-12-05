#!/usr/bin/env python3
import argparse, concurrent.futures, gzip, html as html_mod, json, os, re, time, urllib.error, urllib.request

UA = "Mozilla/5.0 (compatible; EquineRegistryResearch/1.0)"

def strip_tags(s):
    s = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

def fetch_wb(ts, orig):
    u = f"https://web.archive.org/web/{ts}id_/{orig}"
    for att in range(3):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", "replace"), u
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None, u
            time.sleep(2.0 * (att + 1))
        except Exception:
            time.sleep(1.5 * (att + 1))
    return None, u

def parse_ab(html, item, wb_url):
    g1 = re.findall(r"<td[^>]*data-g=[\"\']?1[\"\']?[^>]*>([\s\S]*?)</td>", html, re.I)
    if len(g1) < 2:
        g1 = re.findall(r"<td[^>]*rowspan=[\"\']?16[\"\']?[^>]*>([\s\S]*?)</td>", html, re.I)
    def cname(c):
        m = re.search(r"<a[^>]+class=[\"\']horseName[\"\'][^>]*>([\s\S]*?)</a>", c, re.I) or re.search(r"<a[^>]+href=[\"\'][^\"\']+[\"\'][^>]*>([\s\S]*?)</a>", c, re.I)
        return strip_tags(m.group(1)) if m else None
    sire = cname(g1[0]) if len(g1) >= 1 else None
    dam = cname(g1[1]) if len(g1) >= 2 else None
    txt = strip_tags(html)
    m_hdr = re.search(r"\b([MFHGCS]),\s*([A-Z0-9 ._-]{2,35}),\s*(\d{4})\b", txt[:4000])
    by = int(m_hdr.group(3)) if m_hdr else None
    breed = m_hdr.group(2).strip() if m_hdr else None
    m_col = re.search(r"Color\s*:\s*([a-z/.-]+)", txt[:4000], re.I)
    col = m_col.group(1).strip() if m_col else None
    if not (sire or dam or by or col):
        return None
    return {
        "source": "wayback_allbreed", "url": item["orig"], "wb_url": wb_url,
        "targets": item["targets"], "birth_year": by, "breed": breed,
        "color": col, "sire": sire, "dam": dam,
    }

def parse_sh(html, item, wb_url):
    g1 = re.findall(r"<td[^>]*rowspan=[\x27\"]?16[\x27\"]?[^>]*>([\s\S]*?)</td>", html, re.I)
    def cname(c):
        m = re.search(r"<a[^>]+href=[\x27\"][^\x27\"]*[\x27\"][^>]*>([\s\S]*?)</a>", c, re.I)
        if not m: return None
        v = strip_tags(m.group(1)).split("\n")[0].strip()
        return v or None
    sire = cname(g1[0]) if len(g1) >= 1 else None
    dam = cname(g1[1]) if len(g1) >= 2 else None
    txt = strip_tags(html)
    m_by = re.search(r"(?:Birth|Foaled|Born)\s*:\s*[^|]{0,20}?\b(1[89]\d{2}|20[0-2]\d)\b", txt[:6000], re.I)
    m_col = re.search(r"Colour\s*:\s*([A-Za-z /()-]{2,25}?)(?:\s+(?:Sex|Breed|Birth|UELN|Height|Country)|$)", txt[:6000], re.I)
    m_br = re.search(r"Breed\s*:\s*([A-Za-z0-9 ()/-]{2,40}?)(?:\s+(?:Colour|Color|Sex|Birth|UELN)|$)", txt[:6000], re.I)
    m_ueln = re.search(r"UELN Number\s*:\s*([A-Z0-9]{10,20})", txt[:6000], re.I)
    if not (sire or dam or m_by or m_col):
        return None
    return {
        "source": "wayback_sporthorse", "url": item["orig"], "wb_url": wb_url,
        "targets": item["targets"],
        "birth_year": int(m_by.group(1)) if m_by else None,
        "color": m_col.group(1).strip() if m_col else None,
        "breed": m_br.group(1).strip() if m_br else None,
        "ueln": m_ueln.group(1).strip() if m_ueln else None,
        "sire": sire, "dam": dam,
    }

def parse_ht(html, item, wb_url):
    blocks = re.findall(r"<td[^>]*class=[\x27\"]block\s+([^\x27\"]*level[01])[\x27\"][^>]*>([\s\S]{0,1500}?)<p\s+class=[\x27\"]sex[\x27\"]>([^<]+)</p>", html, re.I)
    if not blocks:
        return None
    name0 = sire = dam = by = col = sex = breed = ueln = None
    for cls, inner, sex_line in blocks:
        nm = re.search(r"class=[\x27\"][^\x27\"]*horsename[^\x27\"]*[\x27\"][^>]*>([^<]+)<", inner, re.I)
        n = html_mod.unescape(nm.group(1)).strip() if nm else None
        if "level0" in cls:
            name0 = n
            m_s = re.search(r"^(Stallion|Mare|Gelding|Colt|Filly)\b", sex_line.strip(), re.I)
            sex = m_s.group(1) if m_s else None
            m_y = re.search(r"\b(1[89]\d{2}|20[0-2]\d)\b", sex_line)
            by = int(m_y.group(1)) if m_y else None
            c_part = re.sub(r"^(?:Stallion|Mare|Gelding|Colt|Filly)\b", "", sex_line.strip(), flags=re.I)
            c_part = re.sub(r"\b(?:1[89]\d{2}|20[0-2]\d)\b", "", c_part)
            c_part = re.sub(r"\b\d+(?:\.\d+)?m\b", "", c_part).strip()
            col = c_part or None
            m_sb = re.search(r"<p\s+class=[\x27\"]studbook[\x27\"]>([^<]+)</p>", html, re.I)
            if m_sb:
                sb_txt = html_mod.unescape(m_sb.group(1)).strip()
                parts = sb_txt.split()
                if parts: breed = parts[0]
                m_u = re.search(r"\b(\d{15})\b", sb_txt)
                if m_u: ueln = m_u.group(1)
        elif "level1" in cls:
            if sire is None: sire = n
            elif dam is None: dam = n
    if not (sire or dam or by or col):
        return None
    return {
        "source": "wayback_horsetelex", "url": item["orig"], "wb_url": wb_url,
        "targets": item["targets"], "name": name0, "sex": sex,
        "birth_year": by, "color": col, "breed": breed, "ueln": ueln,
        "sire": sire, "dam": dam,
    }

def process(item):
    html, wb_url = fetch_wb(item["ts"], item["orig"])
    if not html:
        return None
    src = item["src"]
    if src == "ab": return parse_ab(html, item, wb_url)
    if src == "sh": return parse_sh(html, item, wb_url)
    return parse_ht(html, item, wb_url)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--total-shards", type=int, default=12)
    args = ap.parse_args()
    with gzip.open("external-enrich/wb_queue_flat.json.gz", "rt", encoding="utf-8") as f:
        items = json.load(f)
    mine = [x for i, x in enumerate(items) if i % args.total_shards == args.shard]
    os.makedirs("external-enrich/out", exist_ok=True)
    out_p = f"external-enrich/out/wb_shard_{args.shard}.jsonl"
    hits = 0
    t0 = time.time()
    with open(out_p, "w", encoding="utf-8") as out:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            for idx, res in enumerate(ex.map(process, mine), 1):
                if res:
                    hits += 1
                    out.write(json.dumps(res, ensure_ascii=False) + "\n")
                    out.flush()
                if idx % 100 == 0:
                    print(f"[shard {args.shard}] {idx}/{len(mine)} | hits={hits} | {time.time()-t0:.1f}s", flush=True)
    print(f"[shard {args.shard}] DONE: {hits}/{len(mine)} in {time.time()-t0:.1f}s")

if __name__ == "__main__":
    main()
