"""Deterministic synthetic sales data; reference sums use integer arithmetic."""
import csv
import json
from pathlib import Path


def generate(directory, rows=100_000):
    directory = Path(directory)
    expected = {str(i): 0 for i in range(4)}
    with (directory / "sales.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["id", "region", "quantity", "price_cents"])
        for i in range(rows):
            region, quantity, price = i % 4, 1 + i % 7, 100 + i % 900
            writer.writerow([i, region, quantity, price])
            expected[str(region)] += quantity * price
    reference = {"rows": rows, "revenue_cents_by_region": expected}
    (directory / "expected.json").write_text(json.dumps(reference, sort_keys=True))
    return reference


if __name__ == "__main__":
    generate(Path(__file__).parent)
