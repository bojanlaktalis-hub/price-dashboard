"""Turns prices_log.csv into ../data/prices.json for the dashboard."""
import csv, json, os, re

try:
    from chain_scraper import category_of, nz
except Exception:          # keeps the builder working even without the scraper helpers
    category_of = lambda name: None
    nz = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())


def is_powder(it):
    """Dry pudding mixes (sachets: Podravka, Dr. Oetker, Vitaminka) - not part of the ready-to-eat pudding comparison."""
    n = nz(it.get("name", "")) + " " + nz(it.get("brand", ""))
    return any(k in n for k in ("kesick", "prasok", "podravka", "vitaminka", "droetker", "dretker"))

UNITS = {"кг": ("kg", 1), "kg": ("kg", 1), "гр": ("kg", .001), "gr": ("kg", .001), "г": ("kg", .001), "g": ("kg", .001),
         "мл": ("l", .001), "ml": ("l", .001), "л": ("l", 1), "l": ("l", 1), "lt": ("l", 1)}
UNIT_RE = r"(кг|kg|гр|gr|мл|ml|lt|л|l|г|g)(?![a-zа-я])"


def load_manual(items):
    """Adds prices typed by hand in ../data/manual_prices.xlsx (sheet "Внес"). Returns how many rows were added."""
    import datetime as dt
    path = os.path.join("..", "data", "manual_prices.xlsx")
    if not os.path.exists(path):
        return 0
    try:
        from openpyxl import load_workbook
        ws = load_workbook(path, data_only=True)["Внес"]
    except Exception as e:
        print("manual prices skipped:", e)
        return 0
    conv = {"л": ("l", 1), "мл": ("l", .001), "кг": ("kg", 1), "г": ("kg", .001)}
    num = lambda v: float(str(v).replace(",", ".")) if v not in (None, "") else None
    added = 0
    for r in ws.iter_rows(min_row=2, max_col=13, values_only=True):
        date, chain, store, brand, cat, name, size, unit, fat, price, promo, reg, note = (list(r) + [None] * 13)[:13]
        if not (date and chain and brand and cat and name and price) or str(note or "").upper().startswith("ПРИМЕР"):
            continue
        try:
            if isinstance(date, (dt.datetime, dt.date)):
                day = date.date().isoformat() if isinstance(date, dt.datetime) else date.isoformat()
            else:
                d = str(date).strip()
                day = dt.datetime.strptime(d, "%d.%m.%Y").date().isoformat() if "." in d else d[:10]
            p = num(price)
            if not p or p <= 0:
                continue
        except Exception:
            continue
        name = str(name).strip()
        it = items.setdefault(f"{chain}|manual|{name}", {"id": "manual:" + name, "chain": str(chain).strip(), "src": "manual",
                              "store": "Рачен внес" + (" · " + str(store).strip() if store else ""), "h": []})
        it.update(name=name, category=str(cat).strip(), brand=str(brand).strip(), unit="")
        if size and unit in conv:
            kind, f = conv[unit]
            it["size"], it["kind"] = round(num(size) * f, 4), kind
        if fat not in (None, ""):
            it["fat"] = num(fat)
        it["h"].append([day, p, num(reg), str(promo or "").strip().lower() in ("да", "yes")])
        added += 1
    return added


def parse_fat(name):
    """'ЈОГУРТ 2,8% 1Л' -> 2.8 (fat percent), None if the name has no percentage."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%", name)
    if m:
        v = float(m.group(1).replace(",", "."))
        return v if v <= 100 else None
    return None


def parse_size(name):
    """'ЈОГУРТ 2,8% 1Л' -> (1.0, 'l'); '4х125гр' -> (0.5, 'kg'); None if no size in the name."""
    t = name.lower().replace(",", ".")
    m = re.search(r"(\d+)\s*[xх]\s*(\d+(?:\.\d+)?)\s*" + UNIT_RE, t)
    if m:
        kind, f = UNITS[m.group(3)]
        return round(int(m.group(1)) * float(m.group(2)) * f, 4), kind
    m = re.search(r"(\d+(?:\.\d+)?)\s*" + UNIT_RE, t)
    if m:
        kind, f = UNITS[m.group(2)]
        return round(float(m.group(1)) * f, 4), kind
    if re.search(r"(?<![\wа-я])кг\s*$", t):      # sold by weight: name ends with "КГ", price is per kg
        return 1.0, "kg"
    return None

items = {}
with open("prices_log.csv", encoding="utf-8-sig", newline="") as f:
    for r in csv.DictReader(f):
        k = f'{r["store_chain"]}|{r["store_name"]}|{r["product_name_raw"]}'
        it = items.setdefault(k, {"id": r["product_name_raw"], "chain": r["store_chain"], "store": r["store_name"], "h": []})
        it.update(name=r["product_name"], category=r["category"], unit=r["unit"])
        if r.get("brand"):
            it["brand"] = r["brand"]
        sell = float(r["selling_price"] or 0) or None
        reg = float(r["regular_price"] or 0) or None
        it["h"].append([r["date"], sell, reg, r["discount_price"] != ""])
manual_rows = load_manual(items)
print(manual_rows, "manual price rows added")
for it in items.values():
    it["h"].sort(key=lambda x: x[0])
    if category_of(it.get("name", "")) == "Пудинзи":
        it["category"] = "Пудинзи"
    f = parse_fat(it.get("name", ""))
    if f is not None and "fat" not in it:
        it["fat"] = f
    s = parse_size(it.get("name", ""))
    if s and "size" not in it and 0.02 <= s[0] <= 50:        # implausible sizes are treated as "no size" and listed for a manual check
        it["size"], it["kind"] = s
dropped = [k for k, it in items.items() if it.get("category") == "Пудинзи" and is_powder(it)]
for k in dropped:
    del items[k]
print(len(dropped), "powder pudding rows left out")
out = {"updated": max((i["h"][-1][0] for i in items.values()), default=""), "items": list(items.values())}
os.makedirs("../data", exist_ok=True)
json.dump(out, open("../data/prices.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(len(items), "products")
