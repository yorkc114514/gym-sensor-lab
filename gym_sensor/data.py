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
