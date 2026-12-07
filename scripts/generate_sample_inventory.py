"""Write data/sample_inventory.csv: a SYNTHETIC price/stock/demand snapshot for every
record in data/sample_materials.csv, so procurement intelligence can be demonstrated.

Values are randomly generated with a fixed seed. They are not real CPSE data.

    python scripts/generate_sample_inventory.py
"""
import csv
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE_PRICE = {"Bolts": 18, "Nuts": 6, "Fasteners": 12, "Bearings": 420, "Pipes": 950, "Valves": 7800,
              "Pumps": 68000, "Motors": 42000, "Electrical components": 1600}
SNAPSHOT_DATE = date(2026, 12, 1)


def main() -> None:
    random.seed(26099)
    rows = list(csv.DictReader(open(ROOT / "data" / "sample_materials.csv", encoding="utf-8")))
    out = []
    for row in rows:
        price = BASE_PRICE.get(row["category"], 500)
        scale = 200 if price < 50 else 20 if price < 2000 else 2
        idle = random.random() < 0.22
        out.append({
            "source_cpse": row["source_cpse"],
            "source_material_code": row["source_material_code"],
            "plant": f"{row['source_cpse']}-P{random.randint(1, 3)}",
            "unit_price": round(price * random.uniform(0.85, 1.45), 2),
            "stock_qty": random.choice([3, 5, 8]) * scale if idle else random.choice([0, 0, 1, 2, 4]) * scale,
            "annual_demand": 0 if idle else random.choice([1, 2, 3, 5, 8]) * scale,
            "last_issue_date": (SNAPSHOT_DATE - timedelta(days=random.randint(400, 1300) if idle
                                                           else random.randint(5, 180))).isoformat(),
        })
    path = ROOT / "data" / "sample_inventory.csv"
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    print(f"wrote {len(out)} synthetic inventory rows to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
