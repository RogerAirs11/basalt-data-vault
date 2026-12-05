#!/usr/bin/env python3
import json, re, time
from playwright.sync_api import sync_playwright

TARGETS = [
    ("feiri", "https://feiri.ir/"),
    ("feiri_www", "https://www.feiri.ir/"),
    ("sporthorse", "https://www.sporthorse-data.com/pedigree/cornet-obolensky"),
    ("horsetelex", "https://www.horsetelex.com/horses/pedigree/22337/cornet-obolensky"),
    ("allbreed", "https://www.allbreedpedigree.com/psytadel"),
    ("infochevaux", "https://infochevaux.ifce.fr/fr/info-chevaux"),
    ("paardenfokken", "https://www.paardenfokken.nl/"),
    ("rimondo", "https://www.rimondo.com/"),
    ("data_fei", "https://data.fei.org/Horse/Search.aspx"),
    ("blup_se", "https://www.blup.se/"),
    ("kfps_nl", "https://www.kfps.nl/"),
]

results = []
with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
    ctx = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        locale="en-US", viewport={"width": 1280, "height": 800}
    )
    ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    for name, url in TARGETS:
        page = ctx.new_page()
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=20000)
            time.sleep(3)
            status = resp.status if resp else 0
            title = page.title()
            txt = re.sub(r"\s+", " ", page.inner_text("body")[:500])
            html = page.content()[:1000]
            cf = any(k in (title + html + txt).lower() for k in ("just a moment", "attention required", "turnstile", "cf-browser-verification", "access denied", "cloudflare"))
            results.append({"name": name, "url": url, "status": status, "title": title[:120], "cf_or_block": cf, "snippet": txt[:250]})
            print(f"[{name}] status={status} block={cf} title={title[:60]} | {txt[:120]}")
        except Exception as e:
            results.append({"name": name, "url": url, "error": str(e)[:180]})
            print(f"[{name}] ERR: {str(e)[:150]}")
        finally:
            page.close()
    browser.close()

with open("probe_playwright_results.json", "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
