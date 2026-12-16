"""Feed ChatGPT (OpenAI product feed, TSV) pentru eRamis, generat din endpoint-ul public
https://eramis.ro/products.json. Nu are nevoie de token Shopify.

Rulare: python3 build_feed.py public/eramis-openai-feed.tsv
"""
import csv
import html
import json
import os
import re
import sys
import time
import urllib.request
from urllib.parse import quote

STORE = os.environ.get("STORE_URL", "https://eramis.ro")
SELLER = "eRamis"
COUNTRY = "RO"
CUR = "RON"
FREE_SHIP = 350.0      # livrare gratuită de la 350 lei
SHIP_FEE = 19.0        # sub 350 lei
RETURN_DAYS = 14
RETURN_URL = STORE + "/policies/refund-policy"
MIN_ROWS = 300         # sub acest număr de rânduri ceva e greșit: nu publicăm

FIELDS = [
    "item_id", "title", "description", "url", "brand", "seller_name", "image_url",
    "additional_image_urls", "availability", "price", "sale_price",
    "target_countries", "store_country", "group_id", "listing_has_variations",
    "variant_dict", "gtin", "condition", "seller_url", "accepts_returns",
    "return_deadline_in_days", "return_policy", "shipping_price", "is_eligible_search",
]


def fetch_products():
    out, page = [], 1
    while True:
        url = f"{STORE}/products.json?limit=250&page={page}"
        for attempt in range(5):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "eramis-feed/1.0"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    batch = json.load(r)["products"]
                break
            except Exception as e:  # 429 / erori temporare
                if attempt == 4:
                    raise
                time.sleep(5 * (attempt + 1))
        if not batch:
            return out
        out.extend(batch)
        page += 1
        time.sleep(1)


def clean(s):
    s = (s or "").replace("\t", " ").replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", s).strip()


def strip_html(h):
    h = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", " ", h or "")
    h = re.sub(r"<[^>]+>", " ", h)
    return clean(html.unescape(h))


def money(x):
    return f"{float(x):.2f} {CUR}"


def gtin_ok(s):
    s = (s or "").strip()
    if not re.fullmatch(r"\d{8}|\d{12}|\d{13}|\d{14}", s):
        return False
    d = [int(c) for c in s]
    body = d[:-1][::-1]
    tot = sum(x * (3 if i % 2 == 0 else 1) for i, x in enumerate(body))
    return (10 - tot % 10) % 10 == d[-1]


def build_rows(products):
    rows = []
    for p in products:
        variants = sorted(p.get("variants") or [], key=lambda v: v["id"])
        opt_names = [clean(o["name"]) for o in sorted(p.get("options") or [], key=lambda o: o["position"])]
        multi = len(variants) > 1
        imgs = [i["src"] for i in sorted(p.get("images") or [], key=lambda i: i.get("position", 0))]
        desc = strip_html(p.get("body_html")) or clean(p["title"])
        prod_url = f"{STORE}/products/{quote(p['handle'], safe='-')}"
        for v in variants:
            vimg = (v.get("featured_image") or {}).get("src")
            main_img = vimg or (imgs[0] if imgs else None)
            if not main_img:
                continue
            price = float(v["price"])
            if price <= 0:
                continue
            cmp_ = float(v["compare_at_price"]) if v.get("compare_at_price") else 0.0
            vals = [v.get("option1"), v.get("option2"), v.get("option3")]
            opts = {n: clean(val) for n, val in zip(opt_names, vals)
                    if n and n != "Title" and clean(val)}
            title = clean(p["title"])
            if multi and opts:
                suffix = " - " + ", ".join(opts.values())
                title = title[: 150 - len(suffix)].rstrip() + suffix
            extra = [u for u in imgs if u != main_img][:9]
            sku = (v.get("sku") or "").strip()
            rows.append({
                "item_id": str(v["id"]),
                "title": title[:150],
                "description": desc[:5000],
                "url": prod_url + (f"?variant={v['id']}" if multi else ""),
                "brand": clean(p.get("vendor")) or SELLER,
                "seller_name": SELLER,
                "image_url": main_img,
                "additional_image_urls": ",".join(u.replace(",", "%2C") for u in extra),
                "availability": "in_stock" if v.get("available") else "out_of_stock",
                "price": money(cmp_ if cmp_ > price else price),
                "sale_price": money(price) if cmp_ > price else "",
                "target_countries": json.dumps([COUNTRY]),
                "store_country": COUNTRY,
                "group_id": str(p["id"]) if multi else "",
                "listing_has_variations": "true" if multi else "",
                "variant_dict": json.dumps(opts, ensure_ascii=False) if multi and opts else "",
                "gtin": sku if gtin_ok(sku) else "",
                "condition": "new",
                "seller_url": STORE,
                "accepts_returns": "true",
                "return_deadline_in_days": str(RETURN_DAYS),
                "return_policy": RETURN_URL,
                "shipping_price": money(0 if price >= FREE_SHIP else SHIP_FEE),
                "is_eligible_search": "true",
            })
    rows.sort(key=lambda r: int(r["item_id"]))
    return rows


def write_tsv(rows, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, delimiter="\t",
                           quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "public/eramis-openai-feed.tsv"
    products = fetch_products()
    rows = build_rows(products)
    print(f"produse: {len(products)}  randuri: {len(rows)}")
    if len(rows) < MIN_ROWS:
        sys.exit(f"Prea putine randuri ({len(rows)}). Nu public un feed incomplet.")
    write_tsv(rows, out)


if __name__ == "__main__":
    main()
