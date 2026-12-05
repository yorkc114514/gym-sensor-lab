from pathlib import Path
import argparse
from gym_sensor import data

parser = argparse.ArgumentParser(description="健身房感測資料工具")
parser.add_argument('--generate', action='store_true')
parser.add_argument('--start', default='2026-12-02')
parser.add_argument('--end', default='2026-12-03')
parser.add_argument('--output', type=Path, default=Path('slice.csv'))
args = parser.parse_args()
path = Path(__file__).resolve().parent / 'data' / 'demo_sensor.csv'
if args.generate or not path.exists():
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = data.generate_demo()
    path.write_bytes(data.csv_bytes(generated))
    print(f'已產生 {len(generated):,} 筆模擬資料：{path}')
dataset = data.read_csv(path)
print(f'已讀取 {len(dataset.rows):,} 筆資料；檢查結果：{dataset.quality}')
rows = data.select_rows(dataset.rows, args.start, args.end)
print(f'選取 {len(rows):,} 筆')
payload = data.csv_bytes(rows)
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_bytes(payload)
print(f'已匯出：{args.output}')
