"""CSV 模擬、驗證、時間切片、分檔與統計。僅用 Python 標準函式庫。"""
from __future__ import annotations

import csv
import io
import math
import random
import re
import statistics
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")
FIELDS = ("sampled_at", "device_id", "display_name", "temperature_c",
          "humidity_pct", "illuminance_lux", "is_simulated")
METRICS = ("temperature_c", "humidity_pct", "illuminance_lux")
LIMITS = {"temperature_c": (-40, 80), "humidity_pct": (0, 100),
          "illuminance_lux": (0, 200000)}


def parse_time(value: str) -> datetime:
    """沒有時區的輸入視為台灣時間；有時區則換算為 UTC+8。"""
    try:
        result = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (ValueError, TypeError):
        raise ValueError("時間格式須為 ISO 8601，例如 2026-12-02T07:00:00+08:00") from None
    if result.tzinfo is None:
        result = result.replace(tzinfo=TAIPEI)
    return result.astimezone(TAIPEI)


@dataclass(frozen=True)
class Sample:
    sampled_at: datetime
    device_id: str
    display_name: str
    temperature_c: float | None
    humidity_pct: float | None
    illuminance_lux: float | None
    is_simulated: bool | None


@dataclass(frozen=True)
class Dataset:
    rows: tuple[Sample, ...]
    quality: dict


def generate_demo(start: str = "2026-12-02", end: str = "2026-12-21",
                  seed: int = 42, devices: int = 1) -> tuple[Sample, ...]:
    """每分鐘一筆。end 不包含在內；不產生人數或真實使用標籤。"""
    first, last = parse_time(start), parse_time(end)
    if not 0 < (last - first).total_seconds() <= 366 * 86400:
        raise ValueError("模擬期間必須大於 0 且不超過 366 天")
    if not 1 <= devices <= 8:
        raise ValueError("模擬裝置數須為 1 至 8")
    rng = random.Random(seed)
    rows = []
    t = first
    while t < last:
        minute = t.hour * 60 + t.minute
        day_index = (t.date() - first.date()).days
        # 示範斷線：12/9 14:00–14:20 少了 20 筆，不拿前值填補。
        if t.strftime("%m-%d") == "12-09" and 14 * 60 <= minute < 14 * 60 + 20:
            t += timedelta(minutes=1)
            continue
        lit = 7 * 60 <= minute < 22 * 60 + 30
        evening = math.exp(-((minute - 19 * 60) / 100) ** 2)
        noon = math.exp(-((minute - 12 * 60) / 80) ** 2)
        for index in range(devices):
            temp = 22.2 + 1.4 * math.sin((minute - 8 * 60) / 1440 * 2 * math.pi)
            temp += 2.3 * evening + 0.7 * noon + 0.25 * math.sin(day_index) + index * .25
            humidity = 51 + 7 * evening + 2 * noon + rng.gauss(0, 1.2)
            # 一天的示範濕度升高，用於展示報告中的環境變化。
            if t.strftime("%m-%d") == "12-12" and 18 <= t.hour < 21:
                humidity += 10
            lux = (320 + 55 * math.sin(minute / 150) + rng.gauss(0, 13)) if lit else rng.uniform(0, 7)
            values = [round(temp + rng.gauss(0, .2), 2), round(humidity, 2), round(max(0, lux), 1)]
            # 數值缺漏保留空白；不以 0 假裝有效讀值。
            if rng.random() < .002:
                values[rng.randrange(3)] = None
            rows.append(Sample(t, f"gym-{index + 1:02d}", f"運科實驗室 {index + 1}", *values, True))
        t += timedelta(minutes=1)
    return tuple(rows)


def _csv_text(value) -> str:
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


def csv_bytes(rows) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(FIELDS)
    for row in rows:
        writer.writerow([row.sampled_at.isoformat(), _csv_text(row.device_id),
                         _csv_text(row.display_name), row.temperature_c if row.temperature_c is not None else "",
                         row.humidity_pct if row.humidity_pct is not None else "",
                         row.illuminance_lux if row.illuminance_lux is not None else "",
                         "true" if row.is_simulated is True else "false" if row.is_simulated is False else ""])
    return output.getvalue().encode("utf-8-sig")


def read_csv(source: bytes | Path) -> Dataset:
    raw = source.read_bytes() if isinstance(source, Path) else source
    if len(raw) > 15 * 1024 * 1024:
        raise ValueError("CSV 最大 15 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("請另存為 UTF-8 CSV 後再匯入") from None
    reader = csv.DictReader(io.StringIO(text, newline=""))
    required = {"sampled_at", "device_id", *METRICS}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise ValueError("CSV 缺少必要欄位：" + ", ".join(sorted(required - set(reader.fieldnames or []))))
    quality = {"input_rows": 0, "rejected_rows": 0, "duplicate_rows": 0, "invalid_cells": 0,
               "notes": []}
    unique = {}
    for line, record in enumerate(reader, start=2):
        quality["input_rows"] += 1
        if line > 250001:
            raise ValueError("CSV 最多 250,000 筆")
        try:
            t = parse_time(record.get("sampled_at") or "")
            device = (record.get("device_id") or "").strip()
            if not device or len(device) > 80:
                raise ValueError("裝置代碼空白或超過 80 字")
        except ValueError:
            quality["rejected_rows"] += 1
            if len(quality["notes"]) < 5:
                quality["notes"].append(f"第 {line} 列的時間或裝置代碼無效，已排除")
            continue
        vals = []
        for name in METRICS:
            cell = (record.get(name) or "").strip()
            value = None
            if cell:
                try:
                    number = float(cell)
                    lo, hi = LIMITS[name]
                    if not math.isfinite(number) or not lo <= number <= hi:
                        raise ValueError
                    value = number
                except ValueError:
                    quality["invalid_cells"] += 1
            vals.append(value)
        flag = (record.get("is_simulated") or "").strip().lower()
        simulated = True if flag == "true" else False if flag == "false" else None
        key = (device, t)
        if key in unique:
            quality["duplicate_rows"] += 1
        unique[key] = Sample(t, device, (record.get("display_name") or device)[:100], *vals, simulated)
    if not unique:
        raise ValueError("CSV 沒有可用的時間與裝置紀錄")
    rows = tuple(sorted(unique.values(), key=lambda r: (r.sampled_at, r.device_id)))
    return Dataset(rows, quality)


def clock_minutes(value: str) -> int:
    try:
        h, m = [int(x) for x in value.split(":")]
        if not (0 <= h <= 23 and 0 <= m < 60):
            raise ValueError
        return 60 * h + m
    except (ValueError, AttributeError):
        raise ValueError("每日時段須為 HH:MM，例如 18:00") from None


def in_daily_window(t: datetime, daily_start: str = "", daily_end: str = "") -> bool:
    if not daily_start and not daily_end:
        return True
    if not daily_start or not daily_end:
        raise ValueError("每日起訖時間請一起設定")
    start, end = clock_minutes(daily_start), clock_minutes(daily_end)
    minute = t.hour * 60 + t.minute
    if start == end:
        return True
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


def select_rows(rows, start: str, end: str, device: str = "all",
                daily_start: str = "", daily_end: str = "") -> tuple[Sample, ...]:
    first, last = parse_time(start), parse_time(end)
    if not 0 < (last - first).total_seconds() <= 366 * 86400:
        raise ValueError("結束時間須晚於開始時間，查詢最多 366 天")
    # 即使查詢沒有資料，也先驗證時段。
    in_daily_window(first, daily_start, daily_end)
    return tuple(r for r in rows if first <= r.sampled_at < last
                 and (device == "all" or r.device_id == device)
                 and in_daily_window(r.sampled_at, daily_start, daily_end))


def partition_zip(rows, by: str = "day") -> bytes:
    if by not in {"day", "hour", "device"}:
        raise ValueError("切分方式須為 day、hour 或 device")
    groups = defaultdict(list)
    for row in rows:
        if by == "device":
            # 加入穩定雜湊避免不同代碼經過清理後發生檔名碰撞。
            import hashlib
            safe = re.sub(r"[^a-zA-Z0-9_-]", "_", row.device_id)[:40]
            key = safe + "_" + hashlib.sha256(row.device_id.encode()).hexdigest()[:8]
        else:
            key = row.sampled_at.strftime("%Y-%m-%d" if by == "day" else "%Y-%m-%d_%H")
        groups[key].append(row)
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, items in sorted(groups.items()):
            archive.writestr(f"{name}.csv", csv_bytes(items))
        archive.writestr("README.txt", "時間均為 Asia/Taipei UTC+8。切片採起點包含、終點不包含。\n"
                         "is_simulated=true 代表模擬數據；空白數值保留為缺漏。\n")
    return result.getvalue()


def metric_stats(rows, name: str) -> dict:
    vals = [getattr(r, name) for r in rows if getattr(r, name) is not None]
    return {"mean": round(statistics.fmean(vals), 3) if vals else None,
            "min": min(vals) if vals else None, "max": max(vals) if vals else None,
            "valid": len(vals), "missing": len(rows) - len(vals)}


def summarize(rows, start: str, end: str, devices: list[str], *, threshold: float = 80,
              daily_start: str = "", daily_end: str = "", cadence: int = 1) -> dict:
    """覆蓋率使用裝置×預期取樣格；不把斷線時間推定為熄燈。"""
    first, last = parse_time(start), parse_time(end)
    if not math.isfinite(threshold) or threshold < 0 or threshold > 200000:
        raise ValueError("亮度門檻須為 0 至 200000 lx")
    if cadence != 1:
        raise ValueError("本版覆蓋率以每 1 分鐘取樣計算")
    groups = defaultdict(list)
    daily = defaultdict(list)
    hourly = defaultdict(list)
    # 15 分鐘或每小時聚合，網頁不載入數萬個點。
    bin_minutes = 15 if (last - first).total_seconds() <= 2 * 86400 else 60
    for row in rows:
        bucket = row.sampled_at.replace(minute=(row.sampled_at.minute // bin_minutes) * bin_minutes,
                                        second=0, microsecond=0)
        groups[bucket].append(row)
        daily[row.sampled_at.date().isoformat()].append(row)
        hourly[row.sampled_at.hour].append(row)
    def point(label, items):
        return {"time": label, "count": len(items),
                **{name: metric_stats(items, name)["mean"] for name in METRICS}}
    series = [point(t.isoformat(), items) for t, items in sorted(groups.items())]
    daily_stats = [point(day, items) for day, items in sorted(daily.items())]
    hourly_stats = [point(f"{h:02d}:00", items) for h, items in sorted(hourly.items())]
    # 使用時間格而非筆數，避免一分鐘內多次上傳導致覆蓋率超過 100%。
    observed = {(r.device_id, r.sampled_at.replace(second=0, microsecond=0)) for r in rows}
    expected_times = []
    cursor = first.replace(second=0, microsecond=0)
    if cursor < first:
        cursor += timedelta(minutes=1)
    while cursor < last:
        if in_daily_window(cursor, daily_start, daily_end):
            expected_times.append(cursor)
        cursor += timedelta(minutes=1)
    expected = len(expected_times) * len(devices)
    found = sum((dev, t) in observed for dev in devices for t in expected_times)
    lux_rows = [r for r in rows if r.illuminance_lux is not None]
    lit = sum(r.illuminance_lux >= threshold for r in lux_rows)
    flags = {r.is_simulated for r in rows}
    source = "全部為模擬數據" if flags == {True} else "混合或外部資料，真實性未驗證" if flags else "無資料"
    result = {"start": first.isoformat(), "end_exclusive": last.isoformat(), "timezone": "Asia/Taipei UTC+8",
              "daily_start": daily_start, "daily_end": daily_end, "devices": devices,
              "sample_count": len(rows), "source": source, "simulated": flags == {True},
              "expected_slots": expected, "observed_slots": found,
              "missing_slots": expected - found,
              "coverage_pct": round(found / expected * 100, 2) if expected else None,
              "cadence_minutes": 1, "light_threshold_lux": threshold,
              "bright_samples": lit, "valid_light_samples": len(lux_rows),
              "bright_pct": round(lit / len(lux_rows) * 100, 2) if lux_rows else None,
              "metrics": {name: metric_stats(rows, name) for name in METRICS},
              "series": series, "daily": daily_stats, "hour_of_day": hourly_stats,
              "limitations": ["溫度、濕度與亮度無法確認人數、運動種類或實際使用率。",
                              "亮度達門檻只代表明亮，日照、清潔及忘記關燈也可能造成。",
                              "覆蓋率假設每台裝置每分鐘一筆；外部 CSV 頻率不同時不適用。",
                              "觀測時間格的缺失不填補；平均值僅採有效數值。"]}
    return result


def ensure_demo(path: Path) -> None:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(csv_bytes(generate_demo()))
