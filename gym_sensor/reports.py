from __future__ import annotations

import hashlib

import html

import json

import os

import socket

import urllib.error

import urllib.request

from datetime import datetime

from pathlib import Path

from .data import TAIPEI

DEFAULT_MODEL = "deepseek-flash"

def load_env(path: Path) -> None:
    """僅讀 KEY=VALUE；不執行內容，也不覆蓋 shell 或容器已設定的值。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key.replace("_", "").isalnum() and key and not key[0].isdigit():
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            os.environ.setdefault(key, value)

def fmt(value, unit="") -> str:
    return "無有效值" if value is None else f"{value:,.2f}{unit}"

def facts_markdown(summary: dict) -> str:
    lines = ["# 健身房可能使用情況報告", "", f"資料性質：{summary['source']}。",
             f"期間：{summary['start']} 至 {summary['end_exclusive']}（終點不包含）。",
             f"時區：{summary['timezone']}。裝置：{'、'.join(summary['devices']) or '無'}。"]
    if summary["daily_start"]:
        lines.append(f"每日時段：{summary['daily_start']} 至 {summary['daily_end']}（跨午夜時依時鐘篩選）。")
    lines += ["", "## 程式計算的資料摘要", "",
              f"有效時間紀錄 {summary['sample_count']:,} 筆；預期取樣格 {summary['expected_slots']:,} 格。",
              f"資料覆蓋率 {fmt(summary['coverage_pct'], '%')}；缺少 {summary['missing_slots']:,} 格。"]
    for name, label, unit in [("temperature_c", "溫度", " °C"), ("humidity_pct", "相對濕度", " %RH"),
                              ("illuminance_lux", "亮度", " lx")]:
        stat = summary["metrics"][name]
        lines.append(f"- {label}：平均 {fmt(stat['mean'], unit)}；最低 {fmt(stat['min'], unit)}；"
                     f"最高 {fmt(stat['max'], unit)}；數值缺漏 {stat['missing']} 筆。")
    lines += [f"- 明亮樣本比例：{fmt(summary['bright_pct'], '%')}（門檻 {summary['light_threshold_lux']:g} lx，"
              "分母僅含有效亮度值；此數值不代表使用率）。"]
    return "\n".join(lines)

def offline_analysis(summary: dict) -> str:
    if not summary["sample_count"]:
        return "所選期間沒有資料，無法產生使用情況分析。"
    lines = ["## 觀察到的現象", "", "本段使用固定規則整理，未呼叫 AI。"]
    coverage = summary["coverage_pct"]
    if coverage is not None and coverage < 80:
        lines.append("此期間資料缺漏較多，應先確認取樣與上傳狀況。")
    valid = [p for p in summary["hour_of_day"] if p["temperature_c"] is not None]
    if valid:
        peak = max(valid, key=lambda p: p["temperature_c"])
        lines.append(f"按時鐘小時彙整後，{peak['time']} 的平均溫度最高，為 {peak['temperature_c']:.2f} °C。")
    lines += ["", "## 可能的使用情況", "",
              "明亮且溫濕度變化的時段可列為待核對時段。若要判斷是否有人使用，需再比對簽到紀錄。",
              "", "## 其他可能原因", "",
              "日照、空調調整、清潔及忘記關燈都可能影響讀值，現有感測資料無法區分。",
              "", "## 後續建議", "",
              "先檢查缺漏與感測器位置，再以相同時段的簽到紀錄核對；模擬數據用於功能測試。"]
    return "\n".join(lines)

def build_report(summary, use_ai=False, model=None, api_key=None):
    if not summary['sample_count']:
        raise ValueError('所選期間沒有資料')
    timestamp=datetime.now(TAIPEI).isoformat(timespec='seconds')
    markdown=facts_markdown(summary)+'\n\n'+offline_analysis(summary)+'\n\n## 判讀限制\n\n'+'\n'.join(summary['limitations'])
    digest=hashlib.sha256((markdown+timestamp).encode()).hexdigest()[:10]
    return {'id':datetime.now(TAIPEI).strftime('%Y%m%d_%H%M%S_')+digest,'markdown':markdown,
            'html':'','mode':'offline','model':None,'usage':{},'warning':'','cached':False,'generated_at':timestamp}

def save_report(report, directory):
    directory.mkdir(parents=True,exist_ok=True)
    (directory/(report['id']+'.md')).write_text(report['markdown'],encoding='utf-8')
