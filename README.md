# Gym Sensor Lab

健身房感測資料工具。

## 功能

- 固定 seed 的溫度、濕度與亮度模擬資料，每分鐘一筆。

## 執行環境

Python 3.12，無第三方執行套件。

## 執行

```cmd
py -3 app.py
```

Ubuntu 將 `py -3` 換為 `python3`。

## 資料

使用 2026/12/2 至 12/20 的模擬資料，共 27,340 筆，時區為 UTC+8。`is_simulated=true` 表示模擬資料；空白數值視為缺漏。
