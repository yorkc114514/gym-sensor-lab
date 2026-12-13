#!/usr/bin/env python3
"""啟動網頁或在終端機切分資料。Python 3.12，無第三方執行套件。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from gym_sensor.data import (METRICS, csv_bytes, ensure_demo, generate_demo,
                             parse_time, partition_zip, read_csv, select_rows, summarize)
from gym_sensor.reports import DEFAULT_MODEL, build_report, load_env, save_report

ROOT = Path(__file__).resolve().parent
load_env(ROOT / ".env")
DATA_DIR = Path(os.getenv("APP_DATA_DIR", str(ROOT / "data")))
REPORT_DIR = Path(os.getenv("APP_REPORT_DIR", str(ROOT / "reports")))


class AppState:
    def __init__(self, path: Path):
        self.lock = threading.RLock()
        self.report_lock = threading.Lock()
        self.dataset = read_csv(path)
        self.name = path.name
        self.cache = {}

    def replace(self, content: bytes):
        dataset = read_csv(content)
        with self.lock:
            self.dataset = dataset
            self.name = "匯入的 CSV"
            self.cache.clear()

    def meta(self):
        with self.lock:
            rows = self.dataset.rows
            return {"name": self.name, "count": len(rows), "devices": sorted({r.device_id for r in rows}),
                    "start": rows[0].sampled_at.isoformat(),
                    "end": (rows[-1].sampled_at.replace(second=0, microsecond=0) + timedelta(minutes=1)).isoformat(),
                    "quality": self.dataset.quality,
                    "simulated": all(r.is_simulated is True for r in rows),
                    "has_api_key": bool(os.getenv("DEEPSEEK_API_KEY", "").strip()),
                    "model": os.getenv("DEEPSEEK_MODEL", DEFAULT_MODEL)}

    def query(self, params: dict):
        with self.lock:
            dataset = self.dataset
        defaults = {"start": dataset.rows[0].sampled_at.isoformat(),
                    "end": (dataset.rows[-1].sampled_at + timedelta(minutes=1)).isoformat()}
        start, end = params.get("start", defaults["start"]), params.get("end", defaults["end"])
        device = params.get("device", "all")
        all_devices = sorted({r.device_id for r in dataset.rows})
        if device != "all" and device not in all_devices:
            raise ValueError("選擇的裝置不存在")
        daily_start, daily_end = params.get("daily_start", ""), params.get("daily_end", "")
        rows = select_rows(dataset.rows, start, end, device, daily_start, daily_end)
        try:
            threshold = float(params.get("threshold", 80))
        except (TypeError, ValueError):
            raise ValueError("亮度門檻必須為數值") from None
        summary = summarize(rows, start, end, all_devices if device == "all" else [device],
                            threshold=threshold, daily_start=daily_start, daily_end=daily_end)
        return rows, summary


def handler_class(state: AppState):
    class Handler(BaseHTTPRequestHandler):
        server_version = "GymSensorLab/1.0"

        def log_message(self, format, *args):
            # 不記錄請求內容、金鑰或 CSV。
            if args:
                print(f"[HTTP] {self.command} {urlsplit(self.path).path} {args[1] if len(args) > 1 else ''}", flush=True)

        def send_body(self, content: bytes, kind: str, status: int = 200, filename: str = ""):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(content)

        def json(self, value, status=200):
            self.send_body(json.dumps(value, ensure_ascii=False, allow_nan=False).encode(), "application/json; charset=utf-8", status)

        def params(self):
            return {k: v[-1] for k, v in parse_qs(urlsplit(self.path).query, keep_blank_values=True).items()}

        def do_GET(self):
            try:
                route = urlsplit(self.path).path
                if route == "/api/health":
                    return self.json({"ok": True})
                if route == "/api/meta":
                    return self.json(state.meta())
                if route in {"/api/query", "/api/export.csv", "/api/partition.zip"}:
                    rows, summary = state.query(self.params())
                    if route == "/api/query":
                        # 預覽只送前 100 筆；匯出仍使用全部篩選資料。
                        preview = [{"sampled_at": r.sampled_at.isoformat(), "device_id": r.device_id,
                                    **{m: getattr(r, m) for m in METRICS}} for r in rows[:100]]
                        return self.json({"summary": summary, "preview": preview})
                    if not rows:
                        raise ValueError("所選期間沒有資料，請調整時間")
                    if route == "/api/export.csv":
                        return self.send_body(csv_bytes(rows), "text/csv; charset=utf-8", filename="sensor_slice.csv")
                    return self.send_body(partition_zip(rows, self.params().get("by", "day")),
                                          "application/zip", filename="sensor_partitions.zip")
                if route.startswith("/api/reports/"):
                    name = route.removeprefix("/api/reports/")
                    if not re.fullmatch(r"\d{8}_\d{6}_[a-f0-9]{10}\.(md|html)", name):
                        return self.json({"error": "報告檔名無效"}, 404)
                    path = REPORT_DIR / name
                    if not path.is_file():
                        return self.json({"error": "報告不存在"}, 404)
                    return self.send_body(path.read_bytes(), "text/plain; charset=utf-8" if name.endswith(".md") else "text/html; charset=utf-8", filename=name)
                static = {"/": ("index.html", "text/html; charset=utf-8"),
                          "/style.css": ("style.css", "text/css; charset=utf-8"),
                          "/app.js": ("app.js", "text/javascript; charset=utf-8")}
                if route in static:
                    name, kind = static[route]
                    return self.send_body((ROOT / "web" / name).read_bytes(), kind)
                self.json({"error": "找不到此頁面"}, 404)
            except (ValueError, TypeError) as error:
                self.json({"error": str(error)}, 400)
            except OSError:
                self.json({"error": "讀取檔案失敗，請檢查資料夾權限"}, 500)

        def do_POST(self):
            try:
                # 僅接受本頁發起的 API 操作；伺服器預設只在本機開放。
                origin = self.headers.get("Origin")
                if self.headers.get("X-Gym-Request") != "1" or (origin and urlsplit(origin).netloc != self.headers.get("Host")):
                    return self.json({"error": "請由本機工具頁面操作"}, 403)
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 15 * 1024 * 1024:
                    return self.json({"error": "請求不可空白且最大 15 MB"}, 413)
                route = urlsplit(self.path).path
                raw = self.rfile.read(length)
                if route == "/api/upload":
                    state.replace(raw)
                    return self.json(state.meta())
                if route == "/api/reset":
                    path = DATA_DIR / "demo_sensor.csv"
                    ensure_demo(path)
                    state.replace(path.read_bytes())
                    state.name = "demo_sensor.csv"
                    return self.json(state.meta())
                if route == "/api/report":
                    params = json.loads(raw)
                    if not isinstance(params, dict):
                        raise ValueError("報告參數格式不符")
                    _, summary = state.query(params)
                    use_ai = params.get("use_ai") is True
                    key = hashlib.sha256(json.dumps([summary, use_ai, os.getenv("DEEPSEEK_MODEL", DEFAULT_MODEL)], sort_keys=True).encode()).hexdigest()
                    # 同一期間、相同數據、相同模式只呼叫一次；失敗結果不快取。
                    with state.report_lock:
                        with state.lock:
                            cached = state.cache.get(key)
                        if cached:
                            return self.json({**cached, "cached": True})
                        report = build_report(summary, use_ai=use_ai)
                        save_report(report, REPORT_DIR)
                        with state.lock:
                            if not report["warning"]:
                                if len(state.cache) >= 30:
                                    state.cache.pop(next(iter(state.cache)))
                                state.cache[key] = report
                    return self.json(report)
                self.json({"error": "找不到此操作"}, 404)
            except (ValueError, TypeError, KeyError) as error:
                self.json({"error": str(error)}, 400)
            except OSError:
                self.json({"error": "寫入報告失敗，請檢查 reports 資料夾權限"}, 500)
    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description="健身房感測資料切片與可能使用情況報告")
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="開啟本機網頁")
    serve.add_argument("--host", default=os.getenv("APP_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(os.getenv("APP_PORT", "8000")))
    serve.add_argument("--csv", type=Path)
    simulate = commands.add_parser("simulate", help="產生可重現的模擬 CSV")
    simulate.add_argument("--start", default="2026-12-02")
    simulate.add_argument("--end", default="2026-12-21")
    simulate.add_argument("--seed", type=int, default=42)
    simulate.add_argument("--devices", type=int, default=1)
    simulate.add_argument("--output", type=Path, default=DATA_DIR / "demo_sensor.csv")
    for command in ["slice", "report"]:
        action = commands.add_parser(command, help="切片資料" if command == "slice" else "產生報告")
        action.add_argument("--csv", type=Path, default=DATA_DIR / "demo_sensor.csv")
        action.add_argument("--start", required=True)
        action.add_argument("--end", required=True)
        action.add_argument("--device", default="all")
        action.add_argument("--daily-start", default="")
        action.add_argument("--daily-end", default="")
        action.add_argument("--threshold", type=float, default=80)
        if command == "slice":
            action.add_argument("--split", choices=["day", "hour", "device"])
            action.add_argument("--output", type=Path, default=Path("sensor_slice.csv"))
        else:
            action.add_argument("--ai", action="store_true")
            action.add_argument("--output-dir", type=Path, default=REPORT_DIR)
    args = parser.parse_args(argv if argv is not None else sys.argv[1:] or ["serve"])
    try:
        if args.command == "simulate":
            rows = generate_demo(args.start, args.end, args.seed, args.devices)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_bytes(csv_bytes(rows))
            print(f"已產生 {len(rows):,} 筆模擬數據：{args.output}")
            return 0
        if args.command in {"slice", "report"}:
            if args.csv == DATA_DIR / "demo_sensor.csv":
                ensure_demo(args.csv)
            state = AppState(args.csv)
            rows, summary = state.query(vars(args))
            if not rows:
                raise ValueError("所選期間沒有資料")
            if args.command == "slice":
                if args.split and args.output.suffix.lower() != ".zip":
                    raise ValueError("有 --split 時，--output 請使用 .zip 副檔名")
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_bytes(partition_zip(rows, args.split) if args.split else csv_bytes(rows))
                print(f"已匯出 {len(rows):,} 筆：{args.output}")
            else:
                report = build_report(summary, use_ai=args.ai)
                save_report(report, args.output_dir)
                print(report["markdown"])
                print(f"\n報告已存入：{args.output_dir}")
            return 0
        if args.command == "serve":
            default_csv = DATA_DIR / "demo_sensor.csv"
            ensure_demo(default_csv)
            state = AppState(args.csv or default_csv)
            server = ThreadingHTTPServer((args.host, args.port), handler_class(state))
            print(f"健身房感測資料工具：http://127.0.0.1:{args.port}", flush=True)
            print("資料時區 Asia/Taipei UTC+8；Ctrl+C 停止。", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
            return 0
        parser.print_help()
        return 0
    except (ValueError, OSError) as error:
        print(f"錯誤：{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
