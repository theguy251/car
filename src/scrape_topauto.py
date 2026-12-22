"""Collect every new car on TopAuto's price list: one row per variant.

Run:  python3 src/scrape_topauto.py --cache some/folder
Writes data/market_variants_raw.csv, with the values exactly as the site shows them.

Brand page -> model pages -> variant pages, plus the site's own "all cars" list, because
a brand page can leave a model out (MINI's leaves out the Cooper). One request at a time
with a pause in between. Pages are cached, so a stopped run carries on where it left off; use an
empty cache folder to get fresh prices.
"""
import argparse
import csv
import hashlib
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from html import unescape
from pathlib import Path
from urllib.parse import quote

SITE = "https://topauto.co.za"
START = SITE + "/car-prices/"
OUT = Path(__file__).resolve().parent.parent / "data" / "market_variants_raw.csv"
AGENT = "Mozilla/5.0 (compatible; car-research-bot/1.0)"
PAUSE = 0.7       # seconds between requests

BRAND = re.compile(r'href="([^/":]+/\d+)"')          # relative links on the first page
MODEL = re.compile(r'href="(?:https://topauto\.co\.za)?(/car-prices/[^/"]+/[^/"]+/\d+)"')
VARIANT = re.compile(r'href="(?:https://topauto\.co\.za)?(/car-prices/[^/"]+/[^/"]+/[^"]+/\d+)"')  # a name can hold a slash: "GT3 S/C"
ROW = re.compile(r'<th scope="row">(.*?)</th>\s*<td[^>]*>(.*?)</td>', re.S)


LIST_COLUMNS = ["title", "Price", "Body Shape", "Segment", "Engine Detail", "Doors", "Fuel Type",
                "Fuel Consumption (Average)", "Gearshift", "Driven Wheels", "Date Introduced",
                "Power Maximum Total", "Torque Maximum Total", "Service Plan"]


def clean(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def fetch(path, cache):
    """Return (html, date fetched)."""
    file = cache / (hashlib.sha1(path.encode()).hexdigest() + ".html")
    if not file.exists():
        url = path if path.startswith("http") else SITE + quote(unescape(path), safe="/%+:")
        for attempt in range(5):
            try:
                request = urllib.request.Request(url, headers={"User-Agent": AGENT})
                with urllib.request.urlopen(request, timeout=60) as reply:
                    file.write_bytes(reply.read())
                break
            except urllib.error.HTTPError as error:
                if error.code in (401, 403, 404, 410):
                    raise           # the site said no, or the page is gone
                time.sleep(10 * (attempt + 1))
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                time.sleep(10 * (attempt + 1))
        else:
            raise RuntimeError(f"gave up on {url}")
        time.sleep(PAUSE)
    fetched = datetime.fromtimestamp(file.stat().st_mtime).date()
    return file.read_text(errors="replace"), fetched.isoformat()


def links(pattern, html, start=""):
    """Links in page order, without repeats, that belong to the page we are on."""
    return [p for p in dict.fromkeys(pattern.findall(html)) if p.startswith(start)]


def full_list(cache):
    """Every variant on the paged "all cars" list, and the number of cars it says it has."""
    found, page, pages, total = [], 1, 1, 0
    while page <= pages:
        html = fetch(f"{START}cars.php?page={page}", cache)[0]
        stated = re.search(r"Page \d+ of (\d+) \(([\d,]+) cars\)", html)
        pages, total = int(stated[1]), int(stated[2].replace(",", ""))
        # Leave out the "Latest Models" adverts underneath the list
        listing = html[html.find("all-cars-container"):].split("Latest Models")[0]
        found += links(VARIANT, listing)
        page += 1
    return list(dict.fromkeys(found)), total, pages


def list_rows(cache, pages):
    """The specs shown on the "all cars" list, for a car whose own page is broken."""
    rows = {}
    for page in range(1, pages + 1):
        html, fetched = fetch(f"{START}cars.php?page={page}", cache)
        for row in re.findall(r"<tr class=\"small\">(.*?)</tr>", html, re.S):
            cells = [clean(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            link = links(VARIANT, row)
            if link and len(cells) == len(LIST_COLUMNS) + 1:      # the first cell is the photo
                _, _, brand, model, *_ = link[0].split("/")
                rows[link[0]] = {"url": SITE + link[0], "make_path": brand, "model_path": model,
                                 "date_fetched": fetched, **dict(zip(LIST_COLUMNS, cells[1:]))}
    return rows


def read_variant(variant, cache):
    html, fetched = fetch(variant, cache)
    specs = {clean(k): clean(v) for k, v in ROW.findall(html)}
    title = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    _, _, brand, model, *_ = variant.split("/")
    return {"url": SITE + variant, "make_path": brand, "model_path": model,
            "title": clean(title[1]) if title else "", "date_fetched": fetched, **specs}


def crawl(cache):
    variants, problems = [], []
    brands = ["/car-prices/" + b for b in links(BRAND, fetch(START, cache)[0])]
    print(f"{date.today()}: {len(brands)} brands", flush=True)
    for brand in brands:
        folder = brand.rsplit("/", 1)[0] + "/"
        models = links(MODEL, fetch(brand, cache)[0], folder)
        count = 0
        for model in models:
            page = fetch(model, cache)[0]
            listed = links(VARIANT, page, model.rsplit("/", 1)[0] + "/")
            if not listed:
                problems.append((model, "no variants listed"))
            variants += listed
            count += len(listed)
        print(f"{brand}: {len(models)} models, {count} variants", flush=True)

    listed, total, pages = full_list(cache)
    seen = {v.rsplit("/", 1)[1] for v in variants}
    extra = [v for v in listed if v.rsplit("/", 1)[1] not in seen]
    print(f"{len(extra)} more from the all-cars list; the site says it has {total}", flush=True)

    rows = []
    for variant in dict.fromkeys(variants + extra):
        try:
            rows.append(read_variant(variant, cache))
        except (urllib.error.HTTPError, RuntimeError) as error:
            row = list_rows(cache, pages).get(variant)
            if row:
                rows.append(row)
                print(f"{variant}: {error}, so its specs come from the all-cars list")
            else:
                problems.append((variant, str(error)))
    if len(rows) != total:
        problems.append(("total", f"collected {len(rows)}, the site says {total}"))
    return sorted(rows, key=lambda row: row["url"]), problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    cache = parser.parse_args().cache
    cache.mkdir(parents=True, exist_ok=True)
    rows, problems = crawl(cache)
    columns = list(dict.fromkeys(name for row in rows for name in row))
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, columns)
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} variants -> {OUT}")
    for path, reason in problems:
        print("PROBLEM", path, reason)


if __name__ == "__main__":
    main()
