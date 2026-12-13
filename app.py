from pathlib import Path
import argparse
from gym_sensor import data
from gym_sensor.reports import build_report, save_report

parser = argparse.ArgumentParser(description="健身房感測資料工具")
parser.add_argument('--generate', action='store_true')
parser.add_argument('--start', default='2026-12-02')
parser.add_argument('--end', default='2026-12-03')
parser.add_argument('--output', type=Path, default=Path('slice.csv'))
parser.add_argument('--split', choices=['day','hour','device'])
parser.add_argument('--report', action='store_true')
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
if args.split and args.output.suffix != '.zip':
    parser.error('使用 --split 時，輸出請設為 .zip')
payload = data.partition_zip(rows,args.split) if args.split else data.csv_bytes(rows)
if args.report:
    summary = data.summarize(rows,args.start,args.end,sorted({r.device_id for r in dataset.rows}))
    result = build_report(summary)
    save_report(result,Path('reports'))
    print(result['markdown'])
else:
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(payload)
    print(f'已匯出：{args.output}')
