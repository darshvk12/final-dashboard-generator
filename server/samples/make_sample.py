"""Creates the invented demo file used by "Try it with sample data"."""
import csv
import datetime as dt
import random
from pathlib import Path

random.seed(7)
P = {"Desk Lamp": ("Home", 32, .45), "Office Chair": ("Furniture", 185, .28), "Standing Desk": ("Furniture", 420, .22), "Notebook Set": ("Stationery", 14, .55),
     "Monitor Arm": ("Electronics", 95, .35), "Webcam": ("Electronics", 68, .30), "Bookshelf": ("Furniture", 240, -.06), "Pen Pack": ("Stationery", 8, .60),
     "Wall Clock": ("Home", 27, .40), "USB Hub": ("Electronics", 39, .38)}
R, W = ["North", "South", "East", "West"], [40, 25, 20, 15]
rows, start = [], dt.date(2023, 1, 1)
for i in range(4200):
    day = start + dt.timedelta(days=int(random.triangular(0, 729, 560)))
    name = random.choice(list(P))
    cat, price, margin = P[name]
    qty = random.choice([1, 1, 1, 2, 2, 3, 5])
    if day.month in (11, 12):
        qty += random.choice([0, 1, 2])
    sales = price * qty * random.uniform(.9, 1.1)
    region = random.choices(R, W)[0]
    if random.random() < .04:
        region = random.choice([region.lower(), region.upper(), region + " "])
    s = f"${sales:,.2f}" if random.random() < .3 else f"{sales:.2f}"
    rows.append([f"SO-{10000 + i // 2}", day.strftime("%d/%m/%Y"), region, cat, name, random.choice(["Online", "Store", "Partner"]) if random.random() > .02 else "",
                 qty if random.random() > .01 else "N/A", s, f"{sales * (margin + random.uniform(-.05, .05)):.2f}"])
rows += random.sample(rows, 18)
random.shuffle(rows)
with open(Path(__file__).parent / "sample_sales.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Order ID", "Order Date", "Region", "Category", "Product", "Channel", "Quantity", "Sales", "Profit"])
    w.writerows(rows)
