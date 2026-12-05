#!/usr/bin/env python3
import concurrent.futures, gzip, html as html_mod, json, os, re, ssl, time, urllib.error, urllib.parse, urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
OUT = "out_iran"
os.makedirs(OUT, exist_ok=True)
CTX = ssl._create_unverified_context()

def http_get(url, timeout=20, binary=False):
    for att in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                raw = r.read()
                return raw if binary else raw.decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                return None
            time.sleep(1.0 + att)
        except Exception:
            time.sleep(1.0 + att)
    return None

def gql(query, variables=None, timeout=25):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    for att in range(3):
        try:
            req = urllib.request.Request(
                "https://asbdavani.app/api/graphql",
                data=body,
                headers={"Content-Type": "application/json", "User-Agent": UA},
            )
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception:
            time.sleep(1.0 + att)
    return None

def strip_tags(s):
    s = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", html_mod.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

def run_asbdavani(state):
    print("=== A. asbdavani.app GraphQL ===", flush=True)
    known_weeks = set(state.get("week_ids") or [])
    known_hids = set(state.get("asb_hids") or [])
    gap_asb = state.get("gap_asb") or []

    # 1. Introspect Query fields
    intro = gql("""
    query IntrospectQuery {
      __schema {
        queryType {
          fields {
            name
            args { name type { name kind ofType { name kind } } }
          }
        }
      }
    }""")
    with open(f"{OUT}/asb_introspection.json", "w", encoding="utf-8") as f:
        json.dump(intro, f, ensure_ascii=False, indent=2)
    fields = ((intro or {}).get("data") or {}).get("__schema", {}).get("queryType", {}).get("fields") or []
    print("GQL Query fields:", [x["name"] for x in fields], flush=True)

    # 2. Fetch live /racecards page to discover all latest week IDs
    new_week_ids = set()
    rc_html = http_get("https://asbdavani.app/racecards")
    if rc_html:
        for wid in re.findall(r'/racecards/([a-z0-9]{20,})', rc_html):
            if wid not in known_weeks:
                new_week_ids.add(wid)
    # Also probe seasons/weeks via landingPage or leagues if available
    qnames = {x["name"] for x in fields}
    for qn in ("raceCardWeeks", "landingLeagues", "leagues"):
        if qn in qnames:
            try:
                res = gql(f"query {{ {qn} {{ id name }} }}")
                with open(f"{OUT}/asb_{qn}.json", "w", encoding="utf-8") as f:
                    json.dump(res, f, ensure_ascii=False)
                for item in ((res or {}).get("data") or {}).get(qn) or []:
                    if isinstance(item, dict) and item.get("id") and "week" in qn.lower() and item["id"] not in known_weeks:
                        new_week_ids.add(item["id"])
            except Exception as e:
                print(f"Probe {qn} err:", e, flush=True)

    # Also fetch ratings pages for TURKMEN, THORUGHBREAD, DOKHOON, ARAB to spot any new horse IDs
    extra_hids = set()
    for br in ("TURKMEN", "THORUGHBREAD", "DOKHOON", "ARAB"):
        rh = http_get(f"https://asbdavani.app/ratings/{br}")
        if rh:
            for hid in re.findall(r'/performance/horses/([a-z0-9]{20,})', rh):
                if hid not in known_hids:
                    extra_hids.add(hid)

    print(f"new_week_ids={len(new_week_ids)}, new_rating_hids={len(extra_hids)}, gap_asb={len(gap_asb)}", flush=True)

    # 3. Fetch any new weeks
    WEEK_INFO = '''
    query raceCardWeekInfo($weekId: ID!) {
      raceCardWeekInfo(weekId: $weekId) {
        id name date leagueId weekNumber
        league { season location { id name } }
        races {
          id round name status
          plan { id name distance age blood breed }
          raceHorses {
            id number rank isRun weight owner
            horse { id name birthdate sex starts p1 p2 p3 father { id name } mother { id name } owner { id name } }
            coach { id name }
            rider { id name }
          }
        }
      }
    }'''
    new_weeks = []
    for wid in sorted(new_week_ids):
        r = gql(WEEK_INFO, {"weekId": wid})
        w = ((r or {}).get("data") or {}).get("raceCardWeekInfo")
        if w:
            new_weeks.append(w)
            for rc in w.get("races") or []:
                for rh in rc.get("raceHorses") or []:
                    hid = (rh.get("horse") or {}).get("id")
                    if hid:
                        extra_hids.add(hid)
    with open(f"{OUT}/asb_weeks_delta.json", "w", encoding="utf-8") as f:
        json.dump(new_weeks, f, ensure_ascii=False)

    # 4. Query raceCardHorseInfo for all gap_asb + extra_hids
    target_hids = sorted({x["asb_id"] for x in gap_asb if x.get("asb_id")} | extra_hids)
    HORSE_INFO = '''
    query raceCardHorseInfo($horseId: ID!) {
      raceCardHorseInfo(horseId: $horseId) {
        id name birthdate sex blood breed tabarname
        starts p1 p2 p3 ior
        extra { pedigree }
        horseRating { ior_1000 ior_1200 ior_mile }
        father { id name } mother { id name }
        owner { id name } producer { id name }
      }
    }'''

    def fetch_h(hid):
        r = gql(HORSE_INFO, {"horseId": hid})
        return ((r or {}).get("data") or {}).get("raceCardHorseInfo")

    ok = 0
    with open(f"{OUT}/asb_horses_delta.jsonl", "w", encoding="utf-8") as out:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            for idx, h in enumerate(ex.map(fetch_h, target_hids), 1):
                if h:
                    ok += 1
                    out.write(json.dumps(h, ensure_ascii=False) + "\n")
                if idx % 300 == 0:
                    print(f"  asbdavani horses {idx}/{len(target_hids)} ok={ok}", flush=True)
    print(f"asbdavani DONE: {ok}/{len(target_hids)} horses, {len(new_weeks)} new weeks", flush=True)

def parse_sheyhe_page(slug, info_html, ped_html):
    rec = {"slug": slug}
    if info_html:
        txt = info_html
        # Extract key table pairs & title
        m = re.search(r"<title[^>]*>(.*?)</title>", txt, re.I | re.S)
        if m:
            rec["title"] = strip_tags(m.group(1))
        for tr in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", txt, re.I):
            tds = [strip_tags(x) for x in re.findall(r"<t[hd][^>]*>([\s\S]*?)</t[hd]>", tr, re.I)]
            if len(tds) >= 2:
                for i in range(0, len(tds) - 1, 2):
                    k, v = tds[i], tds[i + 1]
                    if k and v and k not in rec:
                        rec[f"info_{k}"] = v
    if ped_html:
        # Look for pedigree links/boxes
        links = re.findall(r'href=["\']https?://(?:www\.)?sheyhe\.com/horses/(?:info/index|pedigree)/([^"\'/?#]+)["\'][^>]*>([\s\S]*?)</a>', ped_html, re.I)
        rec["ped_links"] = [{"slug": s, "text": strip_tags(t)} for s, t in links[:20] if strip_tags(t)]
        # Also extract table/card text blocks
        m_main = re.search(r"<main[^>]*>([\s\S]*?)</main>", ped_html, re.I)
        if m_main:
            rec["ped_text"] = strip_tags(m_main.group(1))[:2000]
    return rec

def run_sheyhe(state):
    print("=== B. sheyhe.com sitemap + delta + gap check ===", flush=True)
    known_slugs = set(state.get("sheyhe_slugs") or [])
    discovered = set()

    # 1. Check sitemap(s)
    sm = http_get("https://www.sheyhe.com/sitemap.xml")
    if sm:
        sub_urls = re.findall(r"<loc>(https?://[^<]+)</loc>", sm)
        print(f"sheyhe sitemap.xml locs: {len(sub_urls)}", flush=True)
        for u in sub_urls:
            if ".xml" in u:
                sub = http_get(u)
                if sub:
                    for loc in re.findall(r"<loc>(https?://[^<]+)</loc>", sub):
                        m = re.search(r"/horses/(?:pedigree|info/index)/([^/?#]+)", loc)
                        if m:
                            discovered.add(m.group(1))
            else:
                m = re.search(r"/horses/(?:pedigree|info/index)/([^/?#]+)", u)
                if m:
                    discovered.add(m.group(1))

    # 2. Check stallions, broodmares, and first 25 pages of /horses/search
    for base in [
        "https://www.sheyhe.com/horses/stallions",
        "https://www.sheyhe.com/horses/broodmares",
        "https://www.sheyhe.com/horses/search",
    ]:
        for pg in range(1, 16):
            u = base if pg == 1 else f"{base}?page={pg}"
            h = http_get(u)
            if not h:
                break
            found = re.findall(r"/horses/(?:pedigree|info/index)/([a-zA-Z0-9_-]+)", h)
            if not found:
                break
            discovered.update(found)

    new_slugs = sorted(s for s in discovered if s not in known_slugs)
    gap_slugs = [x["source_slug"] for x in (state.get("gap_sheyhe") or []) if x.get("source_slug")][:1500]
    print(f"sheyhe discovered={len(discovered)}, new_slugs={len(new_slugs)}, gap_slugs_check={len(gap_slugs)}", flush=True)

    targets = [("new", s) for s in new_slugs] + [("gap", s) for s in gap_slugs]

    def fetch_s(item):
        kind, slug = item
        info_h = http_get(f"https://www.sheyhe.com/horses/info/index/{slug}", timeout=15)
        ped_h = http_get(f"https://www.sheyhe.com/horses/pedigree/{slug}", timeout=15)
        if not info_h and not ped_h:
            return None
        rec = parse_sheyhe_page(slug, info_h, ped_h)
        rec["kind"] = kind
        return rec

    ok = 0
    with open(f"{OUT}/sheyhe_delta.jsonl", "w", encoding="utf-8") as out:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            for idx, rec in enumerate(ex.map(fetch_s, targets), 1):
                if rec:
                    ok += 1
                    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                if idx % 200 == 0:
                    print(f"  sheyhe {idx}/{len(targets)} ok={ok}", flush=True)
    print(f"sheyhe DONE: {ok}/{len(targets)}", flush=True)

def run_caspian_and_other():
    print("=== C. caspianhorse.org ICSB PDF + asri.ir + telegram ===", flush=True)
    pdf_bytes = http_get("https://caspianhorse.org/wp-content/uploads/2018/05/CASPIANstudbook.pdf", timeout=45, binary=True)
    if pdf_bytes:
        with open(f"{OUT}/CASPIANstudbook.pdf", "wb") as f:
            f.write(pdf_bytes)
        print("Downloaded CASPIANstudbook.pdf:", len(pdf_bytes), "bytes", flush=True)
        try:
            import pypdf
            reader = pypdf.PdfReader(f"{OUT}/CASPIANstudbook.pdf")
            pages = [p.extract_text() or "" for p in reader.pages]
            with open(f"{OUT}/icsb_2017_pages.json", "w", encoding="utf-8") as f:
                json.dump({"num_pages": len(pages), "pages": pages}, f, ensure_ascii=False)
            print("Extracted ICSB PDF pages:", len(pages), flush=True)
        except Exception as e:
            print("PDF extract err:", e, flush=True)

    fc = http_get("https://caspianhorse.org/foundation-caspians/")
    if fc:
        with open(f"{OUT}/foundation_caspians.html", "w", encoding="utf-8") as f:
            f.write(fc)

    tg = http_get("https://t.me/s/feiri_asbdavani")
    if tg:
        msgs = re.findall(r'<div class="tgme_widget_message_text[^"]*"[^>]*>([\s\S]*?)</div>', tg)
        with open(f"{OUT}/feiri_tg.json", "w", encoding="utf-8") as f:
            json.dump([strip_tags(m) for m in msgs], f, ensure_ascii=False, indent=1)
        print("Telegram feiri_asbdavani msgs:", len(msgs), flush=True)

    # Check asri.ir WordPress JSON API for horse / studbook research posts
    for kw in ["اسب", "تبارنامه", "ترکمن", "کاسپین"]:
        u = f"https://asri.ir/wp-json/wp/v2/posts?search={urllib.parse.quote(kw)}&per_page=20"
        res = http_get(u)
        if res:
            with open(f"{OUT}/asri_{kw}.json", "w", encoding="utf-8") as f:
                f.write(res)

def main():
    with gzip.open("external-enrich/iran_known_state.json.gz", "rt", encoding="utf-8") as f:
        state = json.load(f)
    run_asbdavani(state)
    run_sheyhe(state)
    run_caspian_and_other()

if __name__ == "__main__":
    main()
