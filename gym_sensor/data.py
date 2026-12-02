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
