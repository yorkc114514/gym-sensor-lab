# Gym Sensor Lab

健身房感測資料工具。

## 功能

- 固定 seed 的溫度、濕度與亮度模擬資料，每分鐘一筆。
- CSV 欄位驗證、重複時間與缺漏處理。
- 依起訖時間篩選並匯出 CSV，起點包含、終點不包含。
- 按日期、小時或裝置分檔，匯出 ZIP。
- 數值統計、資料覆蓋率與離線分析報告。

## 執行環境

Python 3.12，無第三方執行套件。

## 執行

```cmd
py -3 app.py
```

Ubuntu 將 `py -3` 換為 `python3`。

## 資料

使用 2026/12/2 至 12/20 的模擬資料，共 27,340 筆，時區為 UTC+8。`is_simulated=true` 表示模擬資料；空白數值視為缺漏。

## 時間篩選

```cmd
py -3 app.py --start 2026-12-02T07:00 --end 2026-12-02T08:00 --output slice.csv
```

## 固定時段查詢範例

`query_example.py` 讀取 `examples/query_window.json`，輸出指定時段的資料筆數及首尾時間。預設 07:00 至 08:00 為 60 筆。
