import json
import sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evaluation" / "official"))

from evaluation import Evaluator

dev_path = ROOT / "data" / "spider" / "dev.json"
sample_path = ROOT / "data" / "turkish" / "spider_500.jsonl"

dev = json.loads(dev_path.read_text(encoding="utf-8"))

rows = [
    json.loads(line)
    for line in sample_path.read_text(
        encoding="utf-8"
    ).splitlines()
    if line.strip()
]

assert len(dev) == 1034
assert len(rows) == 500

evaluator = Evaluator()

# Tum Spider dev sorularini siniflandir.
all_labels = [
    evaluator.eval_hardness(item["sql"])
    for item in dev
]

# Secilmis 500 sorunun etiketlerini ekle.
for row in rows:
    idx = row["source_index"]

    assert row["db_id"] == dev[idx]["db_id"]
    assert row["gold_sql"] == dev[idx]["query"]

    row["difficulty"] = all_labels[idx]

def show_distribution(title, labels):
    counts = Counter(labels)
    print("\n" + title)

    for level in ["easy", "medium", "hard", "extra"]:
        n = counts[level]
        pct = n / len(labels) * 100
        print(f"{level:8s}: {n:4d} ({pct:5.1f}%)")

show_distribution("FULL SPIDER DEV", all_labels)
show_distribution(
    "SELECTED 500",
    [r["difficulty"] for r in rows]
)

# Mevcut secimi ve cevirileri koru.
backup = sample_path.with_suffix(".before_hardness.bak")
backup.write_bytes(sample_path.read_bytes())

with sample_path.open("w", encoding="utf-8") as f:
    for row in rows:
        f.write(
            json.dumps(row, ensure_ascii=False)
            + "\n"
        )

print("\nSaved hardness labels.")
print("Backup:", backup)
print("Translations preserved:",
      sum(bool(r.get("question_tr")) for r in rows))
