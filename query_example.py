"""執行 examples/query_window.json 指定的感測資料查詢。"""
import json
from pathlib import Path
from gym_sensor.data import read_csv, select_rows

ROOT = Path(__file__).resolve().parent
config = json.loads((ROOT / "examples/query_window.json").read_text(encoding="utf-8-sig"))
dataset = read_csv(ROOT / "data/demo_sensor.csv")
rows = select_rows(dataset.rows, config["start"], config["end"])
print(f"{config['start']} ~ {config['end']}")
print(f"records={len(rows)}")
if rows:
    print(f"first={rows[0].sampled_at.isoformat()}")
    print(f"last={rows[-1].sampled_at.isoformat()}")
