from pathlib import Path
import argparse
from gym_sensor import data

parser = argparse.ArgumentParser(description="健身房感測資料工具")
parser.add_argument('--generate', action='store_true')
args = parser.parse_args()
path = Path(__file__).resolve().parent / 'data' / 'demo_sensor.csv'
if args.generate or not path.exists():
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = data.generate_demo()
    path.write_bytes(data.csv_bytes(generated))
    print(f'已產生 {len(generated):,} 筆模擬資料：{path}')
dataset = data.read_csv(path)
print(f'已讀取 {len(dataset.rows):,} 筆資料；檢查結果：{dataset.quality}')
